# This file was 50% AI-assisted-PC (See the `AI_DISCLOSURE.md` file for more information).
"""
ratelimit.py - Contains the code that handles Discord's ratelimits.

Main logic:
- Ratelimits are treated as leaky bucket (tokens are individual and expire independently).
- Probe with 1 request to discover, then dispense the rest after reading ratelimit headers.
- Uses 1 asyncio.Lock and 1 asyncio.Future per bucket, and 1 global auth lock to do the wait.

Strategy for unknown subratelimits & out-of-order responses & any kind of changing limits:
1. Each token stores their observed limit and reset_after.
2. A bucket calculates remaining by using the lowest limit value seen by all active (unexpired)
   tokens minus outgoing, and only increases the bucket's remaining when tokens expire, which
   is at the point after the longest reset_after seen by any active tokens, for all active tokens.
3. If a 429 occurs, through uncontrollable concurrency or just random bad luck, then wait the
   longest retry_after of the 429s if there's multiple, then probe with 1 and read headers, then
   resume operations as normal. This method has less throughput after a 429 but it is safer.

Strategy for global ratelimits:
- The 50 requests/sec throughput limit is hardcoded in to avoid 429s as much as possible due to
  concurrency. If you have access to a higher limit, you can monkeypatch the get_global_limit() method.
- The global limit is separate for different authorizations (webhooks auth are None aka "IP-based").

Reset_at vs reset_after:
- The "reset_after" header is used because clocks can desync and be seconds off (Docker)
  As a result, each token reset may reset like 0.1s later than what it can truly be.

Bucket key:
- Before probe, a key is route:major, then becomes hash:major and will update if hash changes again.
- If we know it's a subratelimit (subratelimit.py) then a :subratelimit string is appended too.

-- Extra stuff below:

Webhooks:
- Webhooks can be "clientless" if you don't pass an App in init. When you do this, it creates its own
  RESTClient (with its own HTTPClient, via implicit()), and a bucket Ratelimiter instance, so it's recommended 
  to pass in an App when you define webhooks if you can, like discord.Webhook(app = app).

Sync ratelimiting:
- There is support for SyncWebhook ratelimiting to do things like sending 5+ messages at once.
- However, since there are no plans for anything beyond SyncWebhooks like "sync Bot/App", auth
  is always None (IP-based) so sync HTTPClients always use the same shared SYNC_RATELIMITER object.
- This is thread safe too (for IPC it polls but do ipc(use_thread = true) to avoid the poll).

Brokers (see ext/broker.py):
- This lets you control how to burst out stacked requests concurrently.
- There's also RedisBroker in ipc/ to help control which routes should transmit to Redis/IPCs.

IPC (see ipc/ folder):
- You can pass an ipc param in App like this App(ipc = discord.Redis(etc)) to synchronize ratelimit
  state across processes. This is helpful in cases like context.send() queues in serverless functions.
- For Sync, IPC has to be started outside with ipc.start() and ipc.stop(), or via a "with:" block.
- Async pending requests that are suspended on bucket acquire will batch acquire on IPC in one roundtrip.
- Disclaimer: The IPC related files and entry points were AI-assisted.
"""

import logging
from contextlib import asynccontextmanager
from ..abc import LoopMixin
from ..ext import BrokerEvent, current_broker
from ..ipc import RemoteBucketMixin, RemoteRatelimiterMixin, RemoteTokenMixin, SyncRemoteBucketMixin
from .enums import HTTPStatus
from .subratelimit import get_subratelimit

lazy import json
lazy import time
lazy import asyncio
lazy import hashlib
lazy import threading
lazy from typing import Any
lazy from collections import deque

log = logging.getLogger(__name__)

DEFAULT_GLOBAL_THROUGHPUT = 50 # requests per GLOBAL_RESET_AFTER (Discord documents 50 per second)
GLOBAL_RESET_AFTER = 1 # seconds, how long after being sent a global slot comes back
BUCKET_IDLE_AFTER = 300 # seconds unused (and nothing in flight) before a bucket can be evicted
MAX_BUCKETS = 256 # idle buckets are cleaned up once there are this many
MAX_GLOBALS = 256 # same for global ratelimiters
AUTH_HASH_LENGTH = 16 # characters of the sha256 kept as the auth_id

class BaseToken:
  def __init__(self, bucket):

    # Response values
    self.limit = None # the limit that the Token observed
    self.reset_after = None # the reset_after (seconds) that the Token observed
    self.expires_at = None # (now() time), from the longest reset_after of the bucket's live tokens or an estimate made by release(), None = no word yet

    # The request, set by __call__()
    self.bucket = bucket
    self.sent_at = bucket.ratelimiter.now()
    self.is_sent = False # the request went out, False = it was cancelled or failed while waiting on the global limiter, so finish() refunds its slot
    self.global_ratelimiter = None # the global ratelimiter this request went through, a global 429 blocks this exact one
    self.subratelimit = None # the Subratelimit of this request (None = a normal one), a re-key after learning a hash keeps it

class Token(RemoteTokenMixin, BaseToken): # the IPC fields and emit() and finish() come from the mixin
  pass

class BaseBucket: # state + merge logic shared by Bucket and SyncBucket, subclasses provide acquire(), and is_waiting(), wake_waiter() and schedule_timer() if they need them
  def __init__(self, ratelimiter, auth_id, key):

    # Identity
    self.ratelimiter = ratelimiter # owner, gives the clock (ratelimiter.now()) and the loop when async
    self.auth_id = auth_id # whose state this is, the first part of the redis keys, None = the IP
    self.key = key

    # Budget
    self.limit = 1 # the highest Limit reported by a response that is still live
    self.remaining = 1
    self.max_token_reset_after = 0.0 # the longest reset_after seen, estimates when a token whose request got no response comes back, 0.0 = not learned yet
    self.active_tokens = deque() # Tokens still out, oldest first
    self.outgoing = 0
    self.is_one_shot = False # endpoint has no ratelimit headers

    # Hard block after a 429
    self.blocked_until = 0.0 # hard block after a 429 (now() time), 0.0 = not blocked

    # Probing
    self.is_probing = True # no word yet or just left a hard block: 1 probe is released, the next response's headers decide what comes after

    # Waiters, async only
    self.pending = 0 # requests waiting for the lock, sizes the lease

    # Read by brokers
    self.last_sent = None # when the last token was taken (now() time), None = never, read by brokers
    self.batch = 0 # free counter for brokers, GroupBroker uses it to count sends inside its current group

    # Upkeep
    self.last_used = self.ratelimiter.now() # for evicting idle buckets, set on every use
    self.timer = None # async: the call_at handle, always None for sync

  def wake_waiter(self): # async: let the request at the head of the lock re-check, sync has nobody waiting
    pass

  def schedule_timer(self): # async: (re)schedule the timer, sync has no timer
    pass

  def is_waiting(self): # a request is inside acquire() and has not got its token yet. Bucket and SyncBucket override this
    return False

  def is_idle(self): # safe to evict: unused for BUCKET_IDLE_AFTER seconds, nothing in flight and nobody waiting. BaseRemoteBucketMixin also checks its lease
    return self.ratelimiter.now() - self.last_used >= BUCKET_IDLE_AFTER and not self.outgoing and not self.is_waiting()

  def get_lowest_limit(self): # lowest limit in force: lowest Limit of any live token, else the latest limit
    return min((t.limit for t in self.active_tokens if t.limit), default = self.limit)

  def get_longest_reset_after(self, reset_after): # longest reset_after among live tokens, plus the one being applied (it may be an orphan that is no longer in active_tokens)
    return max([reset_after] + [t.reset_after for t in self.active_tokens if t.reset_after])

  def get_first_reset_at(self): # when try_replenish() next has something to do (the end of a hard block, else the earliest token expiry), None = nothing scheduled
    if self.blocked_until:
      return self.blocked_until
    expiries = [t.expires_at for t in self.active_tokens if t.expires_at is not None]
    return min(expiries) if expiries else None

  def try_replenish(self): # apply whatever came due, returns how many tokens it freed
    now = self.ratelimiter.now()
    freed = 0
    if not self.blocked_until:
      for token in [t for t in self.active_tokens if t.expires_at is not None and t.expires_at <= now]:
        self.active_tokens.remove(token)
        freed += 1
      self.remaining = min(self.remaining + freed, self.get_lowest_limit() - len(self.active_tokens))
    elif now >= self.blocked_until: # the block is over: start again like a fresh bucket, with exactly 1 probe
      self.blocked_until = 0.0
      self.is_probing = True
      self.remaining = freed = 1
    return freed

  def take_token(self, broker): # the broker said go: take a token, shared by acquire() of both buckets
    token = Token(self)
    if not self.is_one_shot:
      self.remaining = max(self.remaining - 1, 0)
      self.active_tokens.append(token)
    self.outgoing += 1
    self.last_sent = self.last_used = token.sent_at
    broker.after_delay(self)
    return token

  def update(self, token, limit, remaining, reset_after): # per response (never a 429), reset_after is in seconds
    if reset_after <= 0: # window already over, stale
      return False
    token.limit = limit
    token.reset_after = reset_after
    self.limit = max([limit] + [t.limit for t in self.active_tokens if t.limit])
    self.is_one_shot = False
    self.max_token_reset_after = max(self.max_token_reset_after, reset_after)
    token.expires_at = self.ratelimiter.now() + self.get_longest_reset_after(reset_after)
    if self.is_probing: # the probe is back, its headers are the new truth. The probe is still counted in active_tokens
      self.is_probing = False
      self.remaining = max(min(remaining, self.get_lowest_limit() - len(self.active_tokens)), 0)
    else:
      # counter out-of-order responses + sub ratelimits by using the lowest remaining
      self.remaining = min(self.remaining, remaining, self.get_lowest_limit() - self.outgoing)
    self.wake_waiter()
    self.schedule_timer()
    return True

  def reset(self, until): # 429: forget every token and wait, then try_replenish() reprobes with 1 like a fresh bucket
    self.active_tokens.clear() # tokens still in flight are orphans now, update and release tolerate that
    self.remaining = 0
    self.blocked_until = max(self.blocked_until, until) # longest block
    self.is_probing = False
    self.schedule_timer()

  def release(self, token):
    self.outgoing -= 1
    self.last_used = self.ratelimiter.now() # the request just ended, idle time counts from here
    if token.expires_at is None and not self.is_one_shot and token in self.active_tokens: # request told us nothing
      if self.max_token_reset_after: # keep the slot busy until one lifetime after it was sent
        token.expires_at = token.sent_at + self.max_token_reset_after
        self.schedule_timer()
      else: # lifetime not learned yet, give the token back
        self.active_tokens.remove(token)
        self.remaining += 1
        self.wake_waiter()

class Bucket(RemoteBucketMixin, BaseBucket):
  def __init__(self, ratelimiter, auth_id, key):
    super().__init__(ratelimiter, auth_id, key)
    self.lock = asyncio.Lock() # ensures that 1 waiter is waited on at a time, other requests are queued behind it
    self.future = None # an asyncio.Future is our waiter to suspend a request if we need to wait

  def is_waiting(self): # the lock is held for the whole of acquire(), including its sleeps and awaits, until the token is taken
    return self.lock.locked()

  def wake_waiter(self):
    if self.future and not self.future.done():
      self.future.set_result(None)

  def schedule_timer(self):
    if self.timer:
      self.timer.cancel()
      self.timer = None
    if (when := self.get_first_reset_at()) is not None:
      def on_timer_end():
        self.timer = None
        if self.try_replenish():
          self.wake_waiter()
        self.schedule_timer()
      self.timer = self.ratelimiter.rest.http.loop.call_at(when, on_timer_end)

  @asynccontextmanager
  async def in_line(self): # a request waits for its turn: counted while it waits (both counts size the leases), then it holds the lock, 1 waiter at a time
    try:
      with self.ratelimiter.waiting_for(self.auth_id): # every request of this identity inside acquire()
        self.pending += 1 # waiting for the lock
        try:
          await self.lock.acquire()
        finally:
          self.pending -= 1
        try:
          self.granted.clear() # only the request that holds the lock can be waiting for one
          yield
        finally:
          self.lock.release()
    finally:
      if self.lease and not self.pending and not self.lock.locked(): # nobody is left to use what is charged in advance
        self.return_lease()

  async def acquire(self, broker, auth):
    self.last_used = self.ratelimiter.now()
    async with self.in_line():
      with self.remote_claim() as claim: # gives back the queue place and the lease slot if this is cancelled
        while True:

          # A paid bucket slot skips the local wait below, only the global throughput is left
          if claim.is_charged:
            if await self.ask_global(claim, broker):
              break
            continue

          # Suspend if none is remaining
          while self.remaining <= 0 and not self.is_one_shot:
            self.future = self.ratelimiter.rest.http.loop.create_future()

            # No except CancelledError needed: if the timer wakes us up but we get cancelled, the lock
            # passes to the next request, which checks remaining itself, so no wake-up is lost
            await self.future

          # Let the broker space it out, then check everything again since a response or a 429 may have
          # landed while sleeping, and the token is only made afterwards so sent_at stays accurate
          if delay := broker.delay(self):
            await asyncio.sleep(delay)
            continue

          # Ask the IPC (other processes), if it says wait then sleep and check everything again
          if await self.ask_ipc(claim, broker, auth):
            break

        token = self.take_token(broker)
        claim.hand_over(token)
        if not self.is_one_shot and not self.timer:
          self.schedule_timer()
        return token

class SyncBucket(SyncRemoteBucketMixin, BaseBucket):
  def __init__(self, ratelimiter, auth_id, key):
    super().__init__(ratelimiter, auth_id, key)
    self.turn = threading.Lock() # 1 thread at a time waits for a token of this bucket, the others queue behind it
    self.waiters = 0 # threads that looked this bucket up and have no token yet
    self.senders = [] # thread ids of the tokens still out

  def is_waiting(self):
    return self.waiters > 0

  def wake_waiter(self): # the condition is held by whoever changed the state
    self.ratelimiter.condition.notify_all()

  def local_wait(self, broker): # condition held. 0 = go, else seconds to wait, None = until another thread's response
    if self.is_one_shot:
      return 0
    self.try_replenish()
    if self.remaining <= 0:
      if (when := self.get_first_reset_at()) is not None:
        return max(when - self.ratelimiter.now(), 0.001)
      me = threading.get_ident() # never wait on ourselves, a broker event can send from inside a send
      if any(sender != me for sender in self.senders):
        return None # like the probe, its headers decide what comes after
      return 0 # nothing to wait for (lifetime not learned yet), let it through, the response teaches us
    return broker.delay(self) or 0 # let the broker space it out

  async def acquire(self, broker, auth):
    condition = self.ratelimiter.condition
    try:
      with self.turn, self.remote_claim() as claim: # gives back the queue place if this is interrupted
        while True:
          with condition: # local checks first, waiting releases the condition
            while (wait := self.local_wait(broker)) != 0:
              condition.wait(wait)

          # Ask the IPC (other processes) without the condition, if it says wait then check everything again
          if not self.ask_ipc(claim, broker, auth):
            continue

          with condition:
            if self.local_wait(broker) == 0: # the IPC may have taken a while, a response or a 429 may have landed meanwhile
              token = self.take_token(broker)
              self.senders.append(threading.get_ident())
              claim.hand_over(token)
              return token

          if claim.is_shared: # something changed while we asked, give the IPC its slot back
            claim.ipc.push('release', self.auth_id, claim.bucket_key, [claim.sequence, True])
            claim.sequence = 0
    finally:
      with condition:
        self.waiters -= 1

  def release(self, token):
    with self.ratelimiter.condition:
      try:
        self.senders.remove(threading.get_ident())
      except ValueError: # released from another thread than it was taken on, keep the count right anyway
        if self.senders:
          self.senders.pop()
      try:
        super().release(token)
      finally:
        self.ratelimiter.condition.notify_all()

class BaseGlobalRatelimiter: # one per identity, counts sends up front so queued requests never stampede into a global 429, used as "async with", subclasses provide now() and __aenter__()
  def __init__(self, limit):
    self.limit = limit # requests allowed per GLOBAL_RESET_AFTER (Discord documents 50 per second)
    self.sent = deque() # send times from the last GLOBAL_RESET_AFTER, oldest first
    self.until = 0.0 # hard block after a global 429 (now() time), 0.0 = not blocked

  def now(self): ... # async: loop.time(), sync: time.monotonic(), never the owning ratelimiter, shared ones would keep the first owner and its buckets alive forever

  def block(self, until): # a global 429: nothing goes out until then
    self.until = max(self.until, until)

  def is_idle(self): # safe to evict: nothing sent in the last GLOBAL_RESET_AFTER and no block running, GlobalRatelimiter also checks its lock
    now = self.now()
    return self.until <= now and (not self.sent or self.sent[-1] <= now - GLOBAL_RESET_AFTER)

  def reserve(self): # books a slot and returns 0 if one is free, else the seconds to wait before asking again
    now = self.now()
    if (wait := self.until - now) > 0:
      return wait
    while self.sent and self.sent[0] <= now - GLOBAL_RESET_AFTER:
      self.sent.popleft()
    if len(self.sent) < self.limit:
      self.sent.append(now) # no await between the check and the append, so a slot is never booked twice
      return 0
    return self.sent[0] + GLOBAL_RESET_AFTER - now # when the oldest slot frees

  async def __aexit__(self, *exc_info): # a slot is booked for good on entry, nothing to give back
    return False

class GlobalRatelimiter(LoopMixin, BaseGlobalRatelimiter): # async, requests queue on a lock in order, only the one at the head waits. LoopMixin goes first so its __init__ is reached through super()
  def __init__(self, limit):
    super().__init__(limit = limit)
    self.lock = asyncio.Lock()

  def now(self):
    return self.loop.time()

  def is_idle(self):
    return super().is_idle() and not self.lock.locked()

  async def __aenter__(self):
    async with self.lock:
      while wait := self.reserve():
        await asyncio.sleep(wait)
    return self

class SyncGlobalRatelimiter(BaseGlobalRatelimiter):
  def __init__(self, limit):
    super().__init__(limit)
    self.lock = threading.Lock() # held to read or book, never while sleeping

  def block(self, until):
    with self.lock:
      super().block(until)

  def is_idle(self):
    with self.lock:
      return super().is_idle()

  def reserve(self):
    with self.lock:
      return super().reserve()

  def now(self):
    return time.monotonic()

  async def __aenter__(self):
    while wait := self.reserve():
      time.sleep(wait)
    return self

class GlobalRatelimiterManager: # process wide home of the shared global ratelimiters, since those limits belong to the IP or token and not to one client
  def __init__(self):
    self.ratelimiters = {} # auth_id -> global ratelimiter, auth_id None for the IP
    self.lock = threading.Lock() # so 2 threads never make 2 limiters for 1 identity

  @staticmethod
  def hash_auth(auth):
    if auth:
      return hashlib.sha256(auth.encode()).hexdigest()[:AUTH_HASH_LENGTH]

  @staticmethod
  def get_global_limit(auth):
    """
    You can monkeypatch GLOBAL_MANAGER.get_global_limit() to set a higher global limit
    for a bot if you have increased limits. Auth is the entire authorization string or None.
    """
    return DEFAULT_GLOBAL_THROUGHPUT

  def try_cleanup_globals(self):
    if len(self.ratelimiters) >= MAX_GLOBALS: # realistically unreachable but just in case
      for old_key, old in list(self.ratelimiters.items()):
        if old.is_idle():
          del self.ratelimiters[old_key]

  def __call__(self, auth_id, auth, global_class, loop = None):
    with self.lock:
      ratelimiter = self.ratelimiters.get(auth_id)
      if ratelimiter is None:
        self.try_cleanup_globals()
        ratelimiter = self.ratelimiters[auth_id] = global_class(self.get_global_limit(auth))
        if loop: # only set on creation, sync passes none
          ratelimiter.loop = loop
      return ratelimiter

class BaseRatelimiter:
  def __init__(self, bucket_class, global_class):
    self.bucket_class = bucket_class # Bucket or SyncBucket
    self.global_class = global_class # GlobalRatelimiter or SyncGlobalRatelimiter
    self.hashes = {} # (auth_id, route.key) -> discord bucket hash
    self.buckets = {} # (auth_id, f'{hash or route.key}:{major}') -> Bucket or SyncBucket
    self.ipc: Any = None # set by passing ipc in App(ipc = etc) or ipc.start() for sync ratelimiter, Any because acquire() is async on one IPC and sync on the other

  def key(self, route, auth_id, subratelimit): # route:major or hash:major, and :subratelimit? append
    left = self.hashes.get((auth_id, route.key)) or route.key
    key = f'{left}:{route.major}'
    if subratelimit:
      return f'{key}:{subratelimit}'
    return key

  # implemented by Ratelimiter and SyncRatelimiter
  def now(self): ...

  # overridden by Ratelimiter to also pass its loop
  def get_global_ratelimiter(self, auth_id, auth):
    return GLOBAL_MANAGER(auth_id, auth, self.global_class)

  # reused by remote.py outside, which cannot import GLOBAL_MANAGER (circular)
  def get_global_limit(self, auth): # looked up on every call so a monkeypatched GLOBAL_MANAGER.get_global_limit() is used
    return GLOBAL_MANAGER.get_global_limit(auth)

  # reused by remote.py outside
  def learn_hash(self, auth_id, route_key, name): # returns True if the hash is new or changed, False if we already knew it. Never emits, remote.py calls this too
    if self.hashes.get((auth_id, route_key)) == name:
      return False
    self.hashes[(auth_id, route_key)] = name
    return True

  # reused by remote.py outside
  def move_bucket(self, bucket, new_key): # returns True if the bucket moved, False if it was already there or the new key is held by a bucket in use (retried on the next response, or message). Never emits, remote.py calls this too
    if new_key == bucket.key:
      return False
    existing = self.buckets.get((bucket.auth_id, new_key))
    if existing is not None:
      if existing.outgoing or existing.active_tokens or existing.is_waiting():
        return False # both are in use, moving would orphan the tokens of the other one
      bucket.limit = max(bucket.limit, existing.limit) # what the unused one learned from other processes
      bucket.max_token_reset_after = max(bucket.max_token_reset_after, existing.max_token_reset_after)
      existing.return_lease()
      if existing.timer:
        existing.timer.cancel()
    bucket.return_lease() # slots charged in advance belong to the old key, which is about to change
    self.buckets.pop((bucket.auth_id, bucket.key), None)
    bucket.key = new_key
    self.buckets[(bucket.auth_id, new_key)] = bucket
    bucket.nudge() # a waiter that asked the IPC under the old key asks again under the new one
    return True

  def on_hash(self, token, route, name): # local only, a response taught us a hash: learn it, move the bucket if it is on the wrong key (even when the hash was already known, a remote message may have learned it first), and tell the other processes only if the hash was new to us
    bucket = token.bucket
    old_key = bucket.key
    is_new = self.learn_hash(bucket.auth_id, route.key, name)
    moved = self.move_bucket(bucket, self.key(route, bucket.auth_id, token.subratelimit))
    if moved and old_key.startswith(f'{route.key}:'): # it left its route:major key (never a hash key, other routes may share that one), the stored one is dead too
      token.emit('drop', old_key, None)
    if is_new:
      token.emit('hash', route.key, name)

  def block_global(self, auth_id, retry_after): # a global 429 another process saw, we may never have used this identity, still keep its block
    self.get_global_ratelimiter(auth_id, None).block(self.now() + retry_after)
    if self.ipc:
      self.ipc.drop_global_lease(auth_id) # slots booked ahead are void

  def try_cleanup_buckets(self):
    if len(self.buckets) >= MAX_BUCKETS:
      for old_key, old in list(self.buckets.items()):
        if old.is_idle():
          if old.timer:
            old.timer.cancel()
          del self.buckets[old_key]

  def create_bucket(self, auth_id, key):
    self.try_cleanup_buckets()
    return self.bucket_class(self, auth_id, key)

  def bucket(self, route, auth_id, subratelimit):
    key = self.key(route, auth_id, subratelimit)
    bucket = self.buckets.get((auth_id, key))
    if bucket is None:
      bucket = self.buckets[(auth_id, key)] = self.create_bucket(auth_id, key)
    return bucket

  def update(self, route, token, status, headers, body): # learn from a response while its token is still out: the bucket hash and state from its headers, and the block from a 429. Everything learned goes out in the same batch as the token's release. The identity and the global limiter both come off the token, they were fixed by __call__(). A Cloudflare 429 (no Via header) is not ours to handle, it raises
    bucket = token.bucket
    name = headers.get('x-ratelimit-bucket')

    # 1. A 429: Retry-After is the only clock used, a bucket block also covers sub and shared ratelimits
    if status == HTTPStatus.TOO_MANY_REQUESTS_429:
      if 'via' not in headers: # give up on cloudflare 429, it's either a ban with a long wait (1015) or limits exceeded (1025)
        log.error(f'429 {route.method} (cloudflare) {route.path}')
        raise ValueError(f'HTTP 429 (Cloudflare): {body.decode()[:200]}')
      if name: # its numbers are a penalty and the block below wipes the bucket anyway, so only its hash is learned
        self.on_hash(token, route, name)
      error_data = json.loads(body)
      retry_after = float(error_data['retry_after'])
      is_global = error_data.get('global', False)
      scope = headers['x-ratelimit-scope'] # user/shared/global
      log.warning(f'429 ({scope}) {route.method} {route.path}')
      until = self.now() + retry_after
      if is_global or scope == 'global':
        token.global_ratelimiter.block(until) # the exact limiter this request went through, an IP 429 on a webhook must not freeze the bot
        if self.ipc:
          self.ipc.drop_global_lease(bucket.auth_id) # slots booked ahead are void
        token.emit('global', '', retry_after, is_429 = True) # auth_id is None for the IP
      else:
        bucket.reset(until) # token.bucket is already re-keyed above if a new hash was learned and the move was possible, reset() also drops its lease
        token.emit('block', bucket.key, [retry_after]) # a list, apply_remote() splats it into apply_remote_block()

    # 2. Any other response with ratelimit headers: learn the bucket hash and state
    elif name:
      state = (int(headers['x-ratelimit-limit']), int(headers['x-ratelimit-remaining']), float(headers['x-ratelimit-reset-after']))
      if bucket.update(token, *state):
        self.on_hash(token, route, name)
        token.emit('bucket', bucket.key, state) # the response's own numbers, bucket.remaining is stale while probing

    # 3. Any other response without them is one shot, like interaction response
    elif not bucket.is_one_shot:
      bucket.is_one_shot = True
      token.emit('one_shot', bucket.key, None)
      bucket.wake_waiter()

  @asynccontextmanager
  async def __call__(self, route, auth, body):
    broker = current_broker()
    auth_id = GLOBAL_MANAGER.hash_auth(auth) # returns hash or None for no auth like standalone webhook
    subratelimit = get_subratelimit(route, body) # recalculated because a message age can change on retries
    if self.ipc and self.ipc.lazy_load:
      await self.ipc.learn_route(auth_id, route.key)
    bucket = self.bucket(route, auth_id, subratelimit)
    token = await bucket.acquire(broker, auth)
    try:
      global_ratelimiter = self.get_global_ratelimiter(auth_id, auth)
      async with global_ratelimiter:
        token.global_ratelimiter = global_ratelimiter # used in update()
        token.subratelimit = subratelimit
        token.sent_at = bucket.last_sent = self.now() # update sent_at again in case we waited
        token.is_sent = True
        await broker.run_event(BrokerEvent.BEFORE_SEND)
        try:
          yield token
        finally:
          await broker.run_event(BrokerEvent.AFTER_SEND)
    finally: # ensure a release on errors and cancels
      bucket.release(token)
      token.finish(refunded = not token.is_sent and not bucket.is_one_shot)

class Ratelimiter(RemoteRatelimiterMixin, BaseRatelimiter):
  def __init__(self, rest): # rest is to access loop via rest.http.loop, set in LifespanMixin.__aenter__() or rest.implicit()
    self.rest = rest
    super().__init__(Bucket, GlobalRatelimiter)

  def now(self):
    return self.rest.http.loop.time()

  def get_global_ratelimiter(self, auth_id, auth): # globalratelimiter's .loop is always accessed at runtime
    return GLOBAL_MANAGER(auth_id, auth, self.global_class, self.rest.http.loop)

class SyncRatelimiter(RemoteRatelimiterMixin, BaseRatelimiter):
  def __init__(self):
    super().__init__(SyncBucket, SyncGlobalRatelimiter)
    self.condition = threading.Condition() # guards the state here and in the buckets

  def now(self):
    return time.monotonic()

  def bucket(self, route, auth_id, subratelimit): # counted in the same step, so it is not evicted or replaced before acquire()
    with self.condition:
      bucket = super().bucket(route, auth_id, subratelimit)
      bucket.waiters += 1
      return bucket

  def update(self, route, token, status, headers, body):
    with self.condition:
      super().update(route, token, status, headers, body)
      self.condition.notify_all()

  def apply_remote(self, kind, auth_id, key, value):
    with self.condition:
      super().apply_remote(kind, auth_id, key, value)
      self.condition.notify_all()

GLOBAL_MANAGER = GlobalRatelimiterManager() # global ratelimiter is not tied to a client, on library/process basis
SYNC_RATELIMITER = SyncRatelimiter() # sync ratelimiter is shared (since auth is always None)
