# This file was 100% AI-assisted-PC (See the `AI_DISCLOSURE.md` file for more information).
"""
sync.py - Redis backend for the sync ratelimiter (only SyncWebhook uses it), blocking, no threads.
Same ratelimit.lua and keys as client.py, so sync and async processes share buckets.

  discord.SyncRedis('redis://localhost:6379').start() # or "with discord.SyncRedis(...):"
  webhook = discord.SyncWebhook.from_url(url)

Differences from the async client:
- only the IP (auth_id None, 'DEFAULT') is shared, its global throughput stays local
- no leases, no background tasks, no janitor
- writes when a request ends, reads (poll()) before each acquire and while waiting
- Redis is optional, on failure it limits locally and retries after RETRY_DELAY seconds
- blocks in a backlog older than STALE_AFTER seconds are ignored, they hold a relative retry_after
- threads share 1 pubsub connection, only 1 thread at a time reads or replaces it
- use_thread = True starts 1 daemon thread that blocks on the pubsub, so messages apply at once and nothing polls
"""

import logging
from ..base import SyncIPC
from .broker import RedisBroker
from .client import is_route_key, read_lua, BUCKET_KINDS, CHANNEL, DEFAULT_ID, KEY_BUCKET, KEY_HASH, KEY_QUEUE, KEY_ROUTE, SUBSCRIBE_TIMEOUT, WIRE_VERSION

lazy import time
lazy import atexit
lazy import threading
lazy from typing import Any
lazy from ...deps import orjson

log = logging.getLogger(__name__)

RETRY_DELAY = 5 # seconds without Redis after a failure
STALE_AFTER = 2.0 # seconds between polls after which backlog blocks are dropped
MAX_POLL = 1000 # messages one poll reads at most
READ_TIMEOUT = 0.25 # seconds the reader thread waits for a message before it checks if it should stop

def fmt(template, key = ''): # same as Redis.fmt(), always the IP
  return template % {'id': DEFAULT_ID, 'key': key}

def template_for(key): # route:major until Discord tells us the hash, then hash:major
  return KEY_ROUTE if is_route_key(key) else KEY_BUCKET

def extract(template, full_key): # inverse of fmt(), gets the key part back
  before, _, after = template.partition('%(key)s')
  before = fmt(before)
  after = fmt(after)
  return full_key[len(before):len(full_key) - len(after)]

def close_resource(resource):
  try:
    resource.close()
  except Exception:
    log.debug('error while closing redis', exc_info = True)

class SyncRedis(SyncIPC):
  def __init__(self, url = 'redis://localhost:6379', *, use_bucket_cache = True, use_thread = False, lazy_load = False, **options):
    super().__init__(use_bucket_cache = use_bucket_cache, lazy_load = lazy_load)
    self.broker = RedisBroker
    self.url = url
    self.options = {'decode_responses': True, **options} # for redis.Redis.from_url
    self.lua = read_lua()
    self.cluster = None # set by start()
    self.user_client: Any = None # from from_client(), used instead of making one
    self.owns_client = True # False = close() leaves it open
    self.client: Any = None
    self.pubsub: Any = None
    self.lock = threading.RLock() # guards the pubsub. Order: this, then the ratelimiter's condition
    self.channel = fmt(CHANNEL)
    self.last_poll = 0.0 # time.monotonic()
    self.down_until = 0.0 # time.monotonic(), 0.0 = up
    self.routes = set() # route keys whose hash we already read
    self.use_thread = use_thread # True = a daemon thread reads the pubsub instead of poll()
    self.reader: Any = None # the reader thread while it runs
    self.stopping = threading.Event()

  @classmethod
  def from_client(cls, client, **kwargs): # redis.Redis or RedisCluster with decode_responses = True
    self = cls(**kwargs)
    self.user_client = client
    return self

  # Lifecycle

  def start(self, ratelimiter = None): # None = the process wide sync ratelimiter
    if ratelimiter is None:
      from ...core.ratelimit import SYNC_RATELIMITER
      ratelimiter = SYNC_RATELIMITER
    self.attach(ratelimiter)
    try:
      try:
        from redis import Redis as SyncClient
        from redis.cluster import RedisCluster
      except ImportError as error:
        raise ImportError('discord.SyncRedis needs the redis package: pip install redis') from error
      if self.user_client is not None:
        self.client = self.user_client
        self.owns_client = False
        self.cluster = isinstance(self.client, RedisCluster)
        self.client.ping()
      else:
        self.client = SyncClient.from_url(self.url, **self.options)
        self.client.ping()
        self.cluster = int(self.client.info('cluster').get('cluster_enabled', 0)) == 1
        if self.cluster: # the cluster client sends each command to the node of its slot
          close_resource(self.client)
          self.client = RedisCluster.from_url(self.url, **self.options)
      self.check_hsetex()
      self.load_functions()
      self.connect()
    except BaseException:
      self.ratelimiter = None
      self.close()
      raise
    atexit.register(self.stop) # SyncWebhook is often used without "with"
    ratelimiter.ipc = self # from here emit() and the acquires reach us
    if self.use_thread:
      self.start_reader()

  def stop(self):
    if not self.ratelimiter:
      return
    self.stop_reader() # first, it dispatches into the ratelimiter
    self.ratelimiter.ipc = None # nothing is queued, every write is already done
    self.ratelimiter = None
    atexit.unregister(self.stop)
    self.close()

  def close(self):
    with self.lock:
      pubsub, self.pubsub = self.pubsub, None
      client, self.client = self.client, None
    if not self.owns_client: # the user's client stays open, only the pubsub is ours
      client = None
    for resource in (pubsub, client):
      if resource is not None:
        close_resource(resource)

  def check_hsetex(self):
    key = fmt('discord:selftest')
    try:
      self.client.execute_command('HSETEX', key, 'PX', 1000, 'FIELDS', 1, 'probe', 1)
    except Exception as error:
      raise ValueError('discord.SyncRedis needs a server with hash field expiration (HSETEX), which is Redis 8.0 or newer') from error

  def load_functions(self): # every primary on a cluster, replicas get it from their primary
    if self.cluster:
      from redis.cluster import RedisCluster
      self.client.execute_command('FUNCTION', 'LOAD', 'REPLACE', self.lua, target_nodes = RedisCluster.PRIMARIES)
    else:
      self.client.execute_command('FUNCTION', 'LOAD', 'REPLACE', self.lua)

  def call_function(self, name, keys, args): # FCALL, reloads the library once if the server lost it
    from redis.exceptions import ResponseError
    for attempt in range(2):
      try:
        return self.client.fcall(name, len(keys), *keys, *args)
      except ResponseError as error:
        if attempt or 'Function not found' not in str(error):
          raise
        log.info('ratelimit functions missing on the server, loading discord_ratelimit again')
        self.load_functions()

  # Connection state

  def mark_down(self, what): # limit locally for a while, then come back
    log.warning(f'redis sync {what} failed, limiting locally for {RETRY_DELAY}s', exc_info = True)
    self.down_until = time.monotonic() + RETRY_DELAY

  def is_ready(self): # False = limit locally. After the delay it reconnects first
    if self.client is None:
      return False
    if not self.down_until:
      return True
    if time.monotonic() < self.down_until or not self.lock.acquire(blocking = False):
      return False # still down, or another thread is reconnecting
    try:
      if not self.down_until: # another thread just did
        return True
      if time.monotonic() < self.down_until:
        return False
      try:
        self.connect()
      except Exception:
        self.mark_down('reconnect')
        return False
      self.down_until = 0.0
      return True
    finally:
      self.lock.release()

  def read_pubsub(self, timeout = 0.0): # next message or None, 0.0 doesn't wait
    if self.cluster:
      return self.pubsub.get_sharded_message(timeout = timeout)
    return self.pubsub.get_message(timeout = timeout)

  def connect(self): # fresh subscription (drops any backlog) + stored state, on start and after a failure
    pubsub, self.pubsub = self.pubsub, None
    if pubsub is not None:
      close_resource(pubsub)
    self.pubsub = self.client.pubsub()
    self.pubsub.ssubscribe(self.channel) # subscribe before reading so nothing is lost in between
    deadline = time.monotonic() + SUBSCRIBE_TIMEOUT
    while True: # wait for the server's confirm
      message = self.read_pubsub(0.1)
      if message is not None and message['type'] == 'ssubscribe':
        break
      if time.monotonic() >= deadline:
        raise TimeoutError('the server did not confirm the ratelimit subscription')
    self.load_state()
    self.last_poll = time.monotonic()

  def server_time_ms(self):
    if self.cluster:
      from redis.cluster import RedisCluster
      seconds, microseconds = self.client.time(target_nodes = RedisCluster.RANDOM)
    else:
      seconds, microseconds = self.client.time()
    return seconds * 1000 + microseconds // 1000

  def load_state(self): # same as Redis.read_state() for the IP, but one by one
    if self.lazy_load: # hashes are read again on each route's next use
      self.routes.clear()
      return
    now = self.server_time_ms()
    target = {'target_nodes': self.client.get_node_from_key(fmt(KEY_BUCKET))} if self.cluster else {} # one slot, so one node has all of it
    found = [] # (kind, key, redis key)
    for kind, template in (('hash', KEY_HASH), ('route', KEY_ROUTE), ('bucket', KEY_BUCKET)): # queues only matter to calls in flight
      for full_key in self.client.scan_iter(match = fmt(template, '*'), count = 500, **target):
        found.append((kind, extract(template, full_key), full_key))
    results = [self.client.get(full_key) if kind == 'hash' else self.client.hgetall(full_key) for kind, _, full_key in found]
    for (kind, key, _), result in zip(found, results, strict = True): # hashes first so the bucket keys exist
      if kind == 'hash' and result:
        self.dispatch('hash', None, key, result)
    for (kind, key, _), result in zip(found, results, strict = True):
      if kind in ('route', 'bucket') and result:
        if result.get('one_shot') == '1':
          self.dispatch('one_shot', None, key, None)
        elif 'limit' in result:
          reset_after = (int(float(result['reset_at'])) - now) / 1000
          if reset_after > 0:
            self.dispatch('bucket', None, key, [int(result['limit']), int(result['remaining']), reset_after])
        blocked = int(float(result.get('blocked_until', 0))) - now # after the bucket message, a block overrides it
        if blocked > 0:
          self.dispatch('block', None, key, [blocked / 1000])

  # Receiving

  def start_reader(self):
    self.stopping.clear()
    self.reader = threading.Thread(target = self.read_loop, name = 'discord-sync-redis', daemon = True)
    self.reader.start()

  def stop_reader(self):
    reader, self.reader = self.reader, None # waiters see None and go back to polling
    self.stopping.set()
    if reader is not None and reader is not threading.current_thread():
      reader.join(READ_TIMEOUT * 4)

  def read_loop(self): # the only reader with use_thread, a message is applied the moment it arrives
    while not self.stopping.is_set():
      try:
        if not self.is_ready(): # also reconnects after RETRY_DELAY, never while holding the lock
          self.stopping.wait(0.5)
          continue
        started = time.monotonic()
        with self.lock: # only held while waiting for one message, so close() and connect() are never blocked for long
          message = self.read_pubsub(READ_TIMEOUT) if self.pubsub is not None else None
        if message is not None:
          if message['type'] == 'smessage':
            self.apply_message(message['data'], True) # always fresh, connect() drops the backlog
        elif time.monotonic() - started < 0.01: # returned without waiting, don't spin
          self.stopping.wait(0.05)
      except Exception:
        self.mark_down('read')

  def poll(self): # applies what other processes published, never waits
    if self.reader is not None:
      return # the reader thread does this
    if not self.is_ready() or not self.lock.acquire(blocking = False):
      return # down, or another thread is already reading
    try:
      now = time.monotonic()
      fresh = now - self.last_poll <= STALE_AFTER
      self.last_poll = now
      for _ in range(MAX_POLL):
        message = self.read_pubsub()
        if message is None:
          break
        if message['type'] == 'smessage':
          self.apply_message(message['data'], fresh)
    except Exception:
      self.mark_down('poll')
    finally:
      self.lock.release()

  def apply_message(self, payload, fresh): # same wire format as the async client
    try:
      envelope = orjson.loads(payload)
      if envelope.get('v') != WIRE_VERSION:
        return
      origin_id = envelope['o']
      messages = envelope['m']
    except Exception:
      log.warning('dropped an unreadable ratelimit sync message', exc_info = True)
      return
    for kind, auth_id, key, value in messages:
      if origin_id == self.origin_id and kind != 'grant': # our own message coming back
        continue
      if auth_id != DEFAULT_ID: # only the IP is ours
        continue
      if kind == 'block' and not fresh: # retry_after is relative to when it was sent, an old one would block too long
        continue
      self.dispatch(kind, None, key, value)

  # Acquiring

  async def learn_route(self, auth_id, route_key): # async to match Redis, never suspends
    if auth_id is not None or not self.is_ready() or route_key in self.routes:
      return
    try:
      if name := self.client.get(fmt(KEY_HASH, route_key)):
        self.dispatch('hash', None, route_key, name)
      self.routes.add(route_key)
    except Exception:
      self.mark_down('hash read')

  def acquire(self, auth_id, key, ticket): # without Redis it's always 0, the request is limited locally
    if not self.is_ready():
      return 0.0, 0
    try:
      self.poll()
      keys = [fmt(template_for(key), key), fmt(KEY_QUEUE, key)]
      args = [ticket, 0, '', 1] # ARGV: ticket, global limit (0 = none), global member, use the bucket, slots wanted default to 1
      wait, ticket, *_ = self.call_function('ratelimit_enter', keys, args) # 6 values, only the first 2 matter without leases
      return wait / 1000, ticket
    except Exception:
      self.mark_down('acquire')
      return 0.0, 0

  # Sending

  def write(self, items): # state writes + the publish are atomic in ratelimit_exit
    items = [item for item in items if item[1] is None and item[0] != 'global'] # only the IP is shared, its global throughput is local
    if not items or not self.is_ready():
      return
    try:
      keys = {} # {redis key: 1 based index in KEYS}
      messages = []
      for kind, _, key, value in items:
        state = fmt(KEY_HASH if kind == 'hash' else template_for(key), key)
        queue = fmt(KEY_QUEUE, key) if kind in BUCKET_KINDS else state
        messages.append([kind, value, keys.setdefault(state, len(keys) + 1), keys.setdefault(queue, len(keys) + 1), key])
      envelope = orjson.dumps({'v': WIRE_VERSION, 'o': self.origin_id, 'm': [[kind, DEFAULT_ID, key, value] for kind, _, key, value in items]}).decode()
      self.call_function('ratelimit_exit', list(keys), [orjson.dumps(messages).decode(), envelope, self.channel, self.origin_id, WIRE_VERSION, DEFAULT_ID])
    except Exception:
      self.mark_down('write')
