# This file was 100% AI-assisted-PC (See the `AI_DISCLOSURE.md` file for more information).
"""
remote.py - the IPC side of the ratelimiter, mixed into Token, Bucket, SyncBucket and the ratelimiters in net/ratelimit.py.

Notes:
- apply_remote_*() never emit, or two processes would echo each other forever.
- Counting across processes is the IPC's acquire(), messages only teach the local state.

Messages (about one auth_id, None = the IP):
  hash     -> route key to discord bucket hash
  bucket   -> [limit, remaining, reset_after] a response another process saw
  block    -> [retry_after] a 429 another process saw
  one_shot -> the endpoint has no ratelimit headers
  release  -> [ticket, refunded] a request ended or a waiter gave up, only wakes our waiter
  grant    -> [tickets] a release freed slots already charged to these waiters
  global   -> retry_after for the auth_id, it has no key

Examples:
  async with discord.RedisBroker(use_bucket_cache = False): # share only the global throughput
    await channel.send('hi')

  async with discord.RedisBroker(discord.SpreadBroker()): # inner broker does the spacing
    await channel.send('hi')
"""

from contextlib import contextmanager
from ..ext.broker import BurstBroker, ParentBroker

lazy import asyncio
lazy from typing import TYPE_CHECKING

if TYPE_CHECKING:
  from ..net.ratelimit import BaseBucket, BaseRatelimiter, BaseToken
else:
  BaseBucket = BaseRatelimiter = BaseToken = object

POLL_SLICE = 0.25 # seconds, a sync waiter polls the IPC between sleeps this long
MAX_LEASE = 10 # most bucket slots one IPC call may charge in advance
MAX_GLOBAL_LEASE = 10 # most global slots one IPC call may book in advance
LEASE_MARGIN = 0.1 # seconds taken off a lease, our clock starts after the server's

class RemoteBroker(ParentBroker):
  def __init__(self, inner_broker = None, use_bucket_cache = True, use_global_cache = True):
    super().__init__(inner_broker) # decides the timing, None = burst
    self.use_bucket_cache = use_bucket_cache
    self.use_global_cache = use_global_cache

def is_burst(broker): # only a broker that sends at once may take slots in advance
  if isinstance(broker, RemoteBroker):
    broker = broker.inner_broker
  return broker is None or type(broker) is BurstBroker

class RemoteTokenMixin(BaseToken):
  def __init__(self, bucket):
    super().__init__(bucket)
    self.is_shared = False # is using IPC (for example RedisBroker to filter)
    self.sequence = 0 # place in the IPC's queue, 0 = none
    self.bucket_key = None # key it was taken under, a response can re-key the bucket after
    self.messages = [] # (kind, auth_id, key, value), sent by finish()

  def set_sharing(self, is_shared, sequence, bucket_key):
    self.is_shared = is_shared
    self.sequence = sequence
    self.bucket_key = bucket_key

  def emit(self, kind, key, value, is_429 = False): # queued for finish(), a global 429 is sent even if not shared (it belongs to the identity). Values should use retry_after (desynced clocks)
    if self.bucket.ratelimiter.ipc and (self.is_shared or is_429):
      self.messages.append((kind, self.bucket.auth_id, key, value))

  def finish(self, refunded): # refunded = never went out, give its slot back
    ipc = self.bucket.ratelimiter.ipc
    if not ipc:
      return
    if self.is_shared and (self.sequence or refunded):
      self.messages.append(('release', self.bucket.auth_id, self.bucket_key, [self.sequence, refunded]))
    if self.messages:
      ipc.push_batch(self.messages)
      self.messages = []

class RemoteClaim: # state of one acquire(), as a "with" it gives it back on an error
  def __init__(self, bucket):
    self.bucket = bucket
    self.ipc = None # set by ask_ipc(), the cleanup uses the same
    self.sequence = 0
    self.bucket_key = None
    self.is_shared = False
    self.is_charged = False # bucket slot already paid (granted or from our lease), only the global is left
    self.resets = 0 # bucket.resets when it was paid
    self.holds_lease = False # the slot is from our lease, no token used it yet
    self.global_limit = None

  def hand_over(self, token): # the slot is a token now
    self.holds_lease = False
    token.set_sharing(self.is_shared, 0 if self.is_charged else self.sequence, self.bucket_key) # granted = nothing left in the queue

  def __enter__(self):
    return self

  def __exit__(self, exc_type, exc, tb):
    if exc_type: # cancelled while queued
      bucket = self.bucket
      if self.sequence and self.ipc:
        self.ipc.push('release', bucket.auth_id, self.bucket_key, [self.sequence, False])
      if self.holds_lease and bucket.ratelimiter.now() < bucket.lease_until: # unless a 429 or the window ended it
        bucket.lease += 1
    return False

class BaseRemoteBucketMixin(BaseBucket):
  def __init__(self, ratelimiter, auth_id, key):
    super().__init__(ratelimiter, auth_id, key)
    self.lease = 0 # slots charged by the IPC in advance, no token used them yet
    self.lease_key = None # key they were charged under
    self.lease_until = 0.0 # (now() time), end of their window

  def remote_claim(self):
    return RemoteClaim(self)

  def is_idle(self):
    return super().is_idle() and not self.has_lease()

  def reset(self, until): # the block wipes the IPC's count too
    super().reset(until)
    self.lease = 0
    self.lease_until = 0.0

  def is_blocked(self):
    return self.blocked_until > self.ratelimiter.now()

  def has_lease(self):
    return self.lease > 0 and self.ratelimiter.now() < self.lease_until

  def keep_lease(self, key, count, seconds):
    seconds -= LEASE_MARGIN
    if key != self.key or seconds <= 0: # bucket moved, or the window is about to end
      if ipc := self.ratelimiter.ipc:
        ipc.push('release', self.auth_id, key, [0, count])
      return
    self.lease = count
    self.lease_key = key
    self.lease_until = self.ratelimiter.now() + seconds

  def return_lease(self): # nobody left to use it, or the key is changing
    count, key, is_live = self.lease, self.lease_key, self.has_lease()
    self.lease = 0
    self.lease_until = 0.0
    if is_live and (ipc := self.ratelimiter.ipc):
      ipc.push('release', self.auth_id, key, [0, count])

  def get_sharing(self, broker, auth): # returns (is_shared, global_limit), a RemoteBroker overrides the IPC's defaults
    ipc = self.ratelimiter.ipc
    if isinstance(broker, RemoteBroker):
      if not ipc:
        raise ValueError(f'{type(broker).__name__} needs a remote IPC, like discord.Redis on an async client or discord.SyncRedis on a sync one')
      use_bucket_cache, use_global_cache = broker.use_bucket_cache, broker.use_global_cache
    elif ipc:
      use_bucket_cache, use_global_cache = ipc.use_bucket_cache, ipc.use_global_cache
    else:
      use_bucket_cache = use_global_cache = False
    is_shared = bool(use_bucket_cache and not self.is_one_shot)
    global_limit = self.ratelimiter.get_global_limit(auth) if use_global_cache and auth else None # no Authorization = the IP, local only
    return is_shared, global_limit

  def apply_remote_one_shot(self):
    self.is_one_shot = True
    self.wake_waiter()

  def apply_remote_bucket(self, limit, remaining, reset_after): # remaining is the IPC's job
    if reset_after <= 0 or self.is_blocked():
      return
    self.is_one_shot = False
    self.limit = max([limit] + [t.limit for t in self.active_tokens if t.limit])
    self.max_token_reset_after = max(self.max_token_reset_after, reset_after)
    if self.is_probing and not self.outgoing: # nothing left to discover, skip our probe
      self.is_probing = False
      self.remaining = max(self.get_lowest_limit() - len(self.active_tokens), 0)
      self.wake_waiter()
      self.schedule_timer()

  def apply_remote_block(self, retry_after):
    self.reset(self.ratelimiter.now() + retry_after)

class RemoteBucketMixin(BaseRemoteBucketMixin):
  def __init__(self, ratelimiter, auth_id, key):
    super().__init__(ratelimiter, auth_id, key)
    self.nudged = asyncio.Event() # cuts short the sleep of a waiter the IPC told to wait
    self.granted = set() # sequences the IPC charged a slot to

  def nudge(self):
    self.nudged.set()

  def reset(self, until):
    super().reset(until)
    self.granted.clear()

  def grant(self, sequences):
    self.granted.update(sequences)
    self.nudged.set()

  async def sleep_until_nudged(self, seconds):
    try:
      await asyncio.wait_for(self.nudged.wait(), seconds)
    except TimeoutError:
      pass

  def get_want(self, broker): # bucket slots to ask for, this request + the ones queued
    if not is_burst(broker):
      return 1
    return 1 + min(self.pending, MAX_LEASE - 1)

  def get_global_want(self, broker): # global slots to ask for, every request of this identity on any bucket
    if not is_burst(broker):
      return 1
    return min(self.ratelimiter.waiting.get(self.auth_id, 1), MAX_GLOBAL_LEASE)

  async def ask_global(self, claim, broker): # True = go, False = slept, check again
    if claim.global_limit:
      wait, *_ = await claim.ipc.acquire(self.auth_id, self.key, claim.sequence, claim.global_limit, False, 1, self.get_global_want(broker))
      if wait:
        await asyncio.sleep(wait)
        return False
    return True

  async def ask_ipc(self, claim, broker, auth): # True = go, False = slept or the claim changed, check again
    ipc = claim.ipc = self.ratelimiter.ipc
    claim.is_shared, claim.global_limit = self.get_sharing(broker, auth)
    if not (claim.is_shared or claim.global_limit):
      return True

    await ipc.learn(self.auth_id) # first use of this auth_id
    if claim.sequence and (not claim.is_shared or claim.bucket_key != self.key): # the queue is not ours anymore
      ipc.push('release', self.auth_id, claim.bucket_key, [claim.sequence, False])
      claim.sequence = 0
    if claim.is_shared:
      claim.bucket_key = self.key
      if not claim.sequence and self.has_lease(): # slot charged in advance, only the global is left
        self.lease -= 1
        claim.holds_lease = claim.is_charged = True
        claim.resets = self.resets
        return False
    self.nudged.clear() # before asking, so a message that lands meanwhile is not lost
    ask_key = self.key
    want = self.get_want(broker) if claim.is_shared else 1
    global_want = self.get_global_want(broker) if claim.global_limit else 1
    wait, claim.sequence, granted, lease_for = await ipc.acquire(self.auth_id, ask_key, claim.sequence, claim.global_limit, claim.is_shared, want, global_want)
    if wait:
      await self.sleep_until_nudged(wait) # the IPC's answer is exact, also our timeout if a message is lost
      if claim.sequence and claim.sequence in self.granted:
        self.granted.discard(claim.sequence)
        claim.is_charged = True
        claim.resets = self.resets
      return False
    if granted > 1: # charged for the requests queued behind us too
      self.keep_lease(ask_key, granted - 1, lease_for)
    return True

class SyncRemoteBucketMixin(BaseRemoteBucketMixin):
  def __init__(self, ratelimiter, auth_id, key):
    super().__init__(ratelimiter, auth_id, key)
    self.nudged = False

  def nudge(self):
    self.nudged = True

  def grant(self, sequences): # asking again with our sequence sees it
    self.nudged = True

  def sleep_until_nudged(self, seconds, ipc): # nothing else reads the IPC, so poll between slices
    condition = self.ratelimiter.condition
    deadline = self.ratelimiter.now() + seconds
    while not self.nudged and (left := deadline - self.ratelimiter.now()) > 0:
      polls = getattr(ipc, 'reader', None) is None # with a reader thread nothing has to poll
      with condition: # the reader (or another thread's poll()) may nudge us, its notify wakes us early
        if not self.nudged:
          condition.wait(min(left, POLL_SLICE) if polls else left)
      if polls:
        ipc.poll() # never while holding the condition, poll() takes its own lock first

  def ask_ipc(self, claim, broker, auth): # True = go, False = slept, check again. Only the IP is shared
    ipc = claim.ipc = self.ratelimiter.ipc
    claim.is_shared, _ = self.get_sharing(broker, auth)
    claim.is_shared = claim.is_shared and self.auth_id is None
    if claim.sequence and ipc and (not claim.is_shared or claim.bucket_key != self.key):
      ipc.push('release', self.auth_id, claim.bucket_key, [claim.sequence, False])
      claim.sequence = 0
    if claim.is_shared:
      claim.bucket_key = self.key
      self.nudged = False # before asking, so a message that lands meanwhile is not lost
      wait, claim.sequence = ipc.acquire(self.auth_id, claim.bucket_key, claim.sequence) # not self.key, another thread can re-key
      if wait:
        self.sleep_until_nudged(wait, ipc)
        return False
    return True

class RemoteRatelimiterMixin(BaseRatelimiter):
  def __init__(self, bucket_class):
    super().__init__(bucket_class)
    self.waiting = {} # auth_id -> requests inside Bucket.acquire() on any bucket, sizes the global lease

  @contextmanager
  def waiting_for(self, auth_id):
    self.waiting[auth_id] = self.waiting.get(auth_id, 0) + 1
    try:
      yield
    finally:
      self.waiting[auth_id] -= 1
      if not self.waiting[auth_id]:
        del self.waiting[auth_id]

  def rekey_buckets(self, auth_id, route_key, old, name): # another process learned a route's hash, move its buckets to the hash key. Buckets under the old hash only move if no other route uses it. A refused move is retried by the next response or message
    prefixes = [f'{route_key}:']
    if old and old != name:
      is_shared = any(hash_ == old for (rid, other_route_key), hash_ in self.hashes.items() if rid == auth_id and other_route_key != route_key)
      if not is_shared:
        prefixes.append(f'{old}:')
    for (rid, key), bucket in list(self.buckets.items()):
      if rid != auth_id:
        continue
      for prefix in prefixes:
        if key.startswith(prefix):
          self.move_bucket(bucket, f'{name}:{key[len(prefix):]}')
          break

  def forget(self, auth_id): # the IPC stopped listening to auth_id, drops its local state if all idle, returns if it did
    mine = [(key, bucket) for key, bucket in self.buckets.items() if key[0] == auth_id]
    if not all(bucket.is_idle() for _, bucket in mine):
      return False
    for key, bucket in mine:
      if bucket.timer:
        bucket.timer.cancel()
      del self.buckets[key]
    for key in [key for key in self.hashes if key[0] == auth_id]:
      del self.hashes[key]
    return True

  def apply_remote(self, kind, auth_id, key, value): # called by the IPC
    match kind:
      case 'hash':
        old = self.hashes.get((auth_id, key)) # before learn_hash() overwrites it
        self.learn_hash(auth_id, key, value)
        self.rekey_buckets(auth_id, key, old, value) # also for a known hash, a state read after a reconnect retries a refused move
      case 'global':
        self.block_global(auth_id, value)
      case 'release':
        if bucket := self.buckets.get((auth_id, key)):
          bucket.nudge()
      case 'grant':
        if bucket := self.buckets.get((auth_id, key)):
          bucket.grant(value)
      case 'bucket' | 'block' | 'one_shot': # we may never have used this route, keep its state anyway
        bucket = self.buckets.get((auth_id, key))
        if bucket is None:
          if self.ipc and self.ipc.lazy_load:
            return # never used here, ratelimit_enter is the authority when we do
          bucket = self.buckets[(auth_id, key)] = self.create_bucket(auth_id, key)
        getattr(bucket, f'apply_remote_{kind}')(*(value or ()))
        bucket.nudge()
