# This file was 100% AI-assisted-PC (See the `AI_DISCLOSURE.md` file for more information).
"""
client.py - Redis backend for the async IPC, shares ratelimit state between processes.

  bot = discord.Bot(token, ipc = discord.Redis('redis://localhost:6379'))
  bot = discord.Bot(token, ipc = discord.Redis.from_client(client)) # decode_responses = True, never closed by us

Needs `pip install redis` and Redis 8.0+ (hash field expiration), works on Cluster too.
The server logic is in ratelimit.lua, loaded with FUNCTION LOAD REPLACE and called with FCALL.
Every key of an auth_id has the {auth_id} hash tag (one cluster slot), None (the IP) is stored as 'DEFAULT'.
Pubsub payload: {'v': wire version, 'o': origin id, 'm': [[kind, auth_id, key, value], ...]}, kinds are in remote.py.
"""

import logging
from ..base import IPC
from .broker import RedisBroker

lazy import asyncio
lazy import itertools
lazy from typing import Any
lazy from pathlib import Path
lazy from ...deps import orjson

log = logging.getLogger(__name__)

LUA_FILE = 'ratelimit.lua' # next to this file

KEY_HASH = 'discord:{%(id)s}:ratelimit:hash:%(key)s'
KEY_ROUTE = 'discord:{%(id)s}:ratelimit:route:%(key)s' # route:major, hash not learned yet (or one shot)
KEY_BUCKET = 'discord:{%(id)s}:ratelimit:bucket:%(key)s' # hash:major
KEY_QUEUE = 'discord:{%(id)s}:ratelimit:queue:%(key)s'
KEY_GLOBAL = 'discord:{%(id)s}:ratelimit:global'
KEY_GLOBALBLOCK = 'discord:{%(id)s}:ratelimit:globalblock'
CHANNEL = 'discord:{%(id)s}:ratelimit:pubsub'
CHANNEL_INBOX = 'discord:{ipc}:inbox:%(id)s' # shared {ipc} tag keeps them in one slot
KEEPALIVE = 'discord:ratelimit:keepalive' # nobody publishes here, an empty pubsub connection can't be read
CLEANUP_PATTERN = 'discord:{*}:ratelimit:*' # braces aren't special in a redis glob

DEFAULT_ID = 'DEFAULT' # auth_id None (the IP) in keys and messages
WIRE_VERSION = 3 # bump when the envelope or a message shape changes, unknown versions are ignored
STOP_TIMEOUT = 5 # seconds stop() waits for the last writes
RECONNECT_DELAY = 5
POLL_TIMEOUT = 0.25 # seconds one pubsub read waits
SUBSCRIBE_TIMEOUT = 10
IDLE_CHECK = 60 # seconds between janitor() runs
BUCKET_KINDS = {'bucket', 'block', 'one_shot', 'release', 'drop'} # state lives in a bucket hash + queue
METHODS = {'GET', 'POST', 'PUT', 'PATCH', 'DELETE'}

def is_route_key(key): # only route keys start with an http method, hash keys have no space
  return key.partition(' ')[0] in METHODS

def read_lua():
  return Path(__file__).with_name(LUA_FILE).read_text(encoding = 'utf-8')

def encode_id(auth_id):
  return DEFAULT_ID if auth_id is None else str(auth_id)

def decode_id(auth_id):
  return None if auth_id == DEFAULT_ID else auth_id

async def close_resource(resource): # redis-py renamed close() to aclose()
  try:
    await (getattr(resource, 'aclose', None) or resource.close)()
  except Exception:
    log.debug('error while closing redis', exc_info = True)

class Redis(IPC):
  def __init__(self, url = 'redis://localhost:6379', *, use_bucket_cache = True, use_global_cache = True, lazy_load = False, **options):
    super().__init__(use_bucket_cache = use_bucket_cache, use_global_cache = use_global_cache, lazy_load = lazy_load)
    self.broker = RedisBroker
    self.url = url
    self.options = {'decode_responses': True, **options} # for redis.asyncio.Redis.from_url
    self.lua = read_lua()
    self.cluster = None # set by start()
    self.user_client: Any = None # from from_client(), used instead of making one
    self.owns_client = True # False = close() leaves it open
    self.client: Any = None
    self.pubsub: Any = None
    self.counter = itertools.count() # unique members for the global zset
    self.pending_subs = {} # {channel: [futures]} waiting for the server to confirm
    self.catchup_tasks = set() # kept so they aren't garbage collected
    self.inbox_channel = None # set by subscribe_inbox()
    self.tasks = [] # drain, read_loop, janitor
    self.routes = {} # {(auth_id, route_key): load task}, only used with lazy_load

  @classmethod
  def from_client(cls, client, **kwargs): # redis.asyncio.Redis or RedisCluster with decode_responses = True
    self = cls(**kwargs)
    self.user_client = client
    return self

  # Lifecycle

  async def start(self, ratelimiter):
    self.attach(ratelimiter)
    try:
      try:
        from redis.asyncio import Redis as AsyncRedis
        from redis.asyncio.cluster import RedisCluster
      except ImportError as error:
        raise ImportError('discord.Redis needs the redis package: pip install redis') from error
      if self.user_client is not None:
        self.client = self.user_client
        self.owns_client = False
        self.cluster = isinstance(self.client, RedisCluster)
        await self.client.ping()
      else:
        self.client = AsyncRedis.from_url(self.url, **self.options)
        await self.client.ping()
        self.cluster = int((await self.client.info('cluster')).get('cluster_enabled', 0)) == 1
        if self.cluster: # the cluster client sends each command to the node of its slot
          await close_resource(self.client)
          self.client = RedisCluster.from_url(self.url, **self.options)
          await self.client.initialize()
      await self.check_hsetex()
      await self.load_functions()
      await self.subscribe()
    except BaseException:
      self.ratelimiter = None
      await self.close()
      raise
    self.tasks = [self.loop.create_task(self.drain()), self.loop.create_task(self.read_loop()), self.loop.create_task(self.janitor())]
    ratelimiter.ipc = self # from here emit() and the acquires reach us

  async def check_hsetex(self): # tried instead of reading the version so forks with the command work too
    key = self.fmt('discord:selftest')
    try:
      await self.client.execute_command('HSETEX', key, 'PX', 1000, 'FIELDS', 1, 'probe', 1)
    except Exception as error:
      raise ValueError('discord.Redis needs a server with hash field expiration (HSETEX), which is Redis 8.0 or newer') from error

  async def load_functions(self): # every primary on a cluster, replicas get it from their primary
    if self.cluster:
      await asyncio.gather(*(self.load_function(node, self.lua) for node in self.client.get_primaries()))
    else:
      await self.load_function(self.client, self.lua)

  async def load_function(self, target, code): # REPLACE makes every start safe and picks up changed code
    await target.execute_command('FUNCTION', 'LOAD', 'REPLACE', code)

  async def call_function(self, name, keys, args): # FCALL, reloads the library once if the server lost it
    from redis.exceptions import ResponseError
    for attempt in range(2):
      try:
        return await self.client.fcall(name, len(keys), *keys, *args)
      except ResponseError as error:
        if attempt or 'Function not found' not in str(error):
          raise
        log.info('ratelimit functions missing on the server, loading discord_ratelimit again')
        await self.load_functions()

  async def stop(self): # flushes the last messages (often a block) before closing
    if not self.ratelimiter:
      return
    self.ratelimiter.ipc = None
    self.enqueue(None) # tells drain() to finish after the last message
    drain, reader, janitor = self.tasks
    reader.cancel()
    janitor.cancel()
    try:
      await asyncio.wait_for(drain, STOP_TIMEOUT)
    except TimeoutError:
      log.warning('ratelimit sync did not finish sending before shutdown')
    await asyncio.gather(reader, janitor, return_exceptions = True)
    for task in [*self.loaded.values(), *self.catchup_tasks, *self.listener_tasks]:
      task.cancel()
    self.loaded.clear()
    self.global_leases.clear()
    self.pending_subs.clear()
    self.inbox_channel = None
    self.tasks = []
    self.ratelimiter = None
    await self.close()

  async def close(self):
    pubsub, self.pubsub = self.pubsub, None
    client, self.client = self.client, None
    if not self.owns_client: # the user's client stays open, only the pubsub is ours
      client = None
    for resource in (pubsub, client):
      if resource is not None:
        await close_resource(resource)

  async def cleanup(self): # works before start() too (own connection), so tests can call it before spawning workers
    client = self.client
    owns = False
    if client is None:
      if self.user_client is not None:
        client = self.user_client
      else:
        from redis.asyncio import Redis as AsyncRedis
        client = AsyncRedis.from_url(self.url, **self.options)
        owns = True
    try:
      count = 0
      async for key in client.scan_iter(match = CLEANUP_PATTERN, count = 500):
        await client.unlink(key) # one per call, so a cluster doesn't raise CROSSSLOT
        count += 1
      return count
    finally:
      if owns:
        await close_resource(client)

  async def subscribe(self): # new connection with only the keepalive channel
    if self.pubsub is not None:
      await close_resource(self.pubsub)
    self.pubsub = self.client.pubsub()
    await self.pubsub.ssubscribe(self.fmt(KEEPALIVE))

  def expect_subscribe(self, channel): # done when read_loop() sees the server's confirm
    future = self.loop.create_future()
    self.pending_subs.setdefault(channel, []).append(future)
    return future

  def confirm_subscribe(self, channel):
    for future in self.pending_subs.pop(channel, []):
      if not future.done():
        future.set_result(None)

  # Keys

  def fmt(self, template, auth_id = '', key = ''): # '' = no id (keepalive, selftest keys)
    return template % {'id': '' if auth_id == '' else encode_id(auth_id), 'key': key}

  def extract(self, template, auth_id, full_key): # inverse of fmt(), gets the key part back
    before, _, after = template.partition('%(key)s')
    before = self.fmt(before, auth_id)
    after = self.fmt(after, auth_id)
    return full_key[len(before):len(full_key) - len(after)]

  def state_key(self, kind, auth_id, key = ''):
    match kind:
      case 'hash':
        return self.fmt(KEY_HASH, auth_id, key)
      case 'global':
        return self.fmt(KEY_GLOBALBLOCK, auth_id)
      case _:
        return self.fmt(KEY_ROUTE if is_route_key(key) else KEY_BUCKET, auth_id, key)

  def queue_key(self, auth_id, key):
    return self.fmt(KEY_QUEUE, auth_id, key)

  # User messages

  async def subscribe_inbox(self, id):
    channel = CHANNEL_INBOX % {'id': id}
    confirmed = self.expect_subscribe(channel)
    await self.pubsub.ssubscribe(channel)
    await asyncio.wait_for(confirmed, SUBSCRIBE_TIMEOUT)
    self.inbox_channel = channel

  async def publish_message(self, to, sender, args):
    data = orjson.dumps([sender, args]).decode()
    await self.client.execute_command('SPUBLISH', CHANNEL_INBOX % {'id': to}, data)

  def on_inbox_message(self, payload):
    try:
      sender, args = orjson.loads(payload)
    except Exception:
      log.warning('dropped an unreadable ipc message', exc_info = True)
      return
    self.deliver(sender, args)

  # Acquiring

  def global_member(self): # unique per send, so two in the same ms both count
    return f'{self.origin_id}:{next(self.counter)}'

  async def load(self, auth_id):
    try:
      channel = self.fmt(CHANNEL, auth_id)
      confirmed = self.expect_subscribe(channel)
      await self.pubsub.ssubscribe(channel) # subscribe before reading so nothing is lost in between
      await asyncio.wait_for(confirmed, SUBSCRIBE_TIMEOUT)
      await self.read_state(auth_id)
    except Exception:
      log.warning(f'could not subscribe to or read the ratelimit state of {auth_id!r}, will try again on its next request', exc_info = True)
      self.loaded.pop(auth_id, None)

  async def learn_route(self, auth_id, route_key): # once per route, concurrent callers share the same load
    await self.learn(auth_id) # subscribe first so no hash update is missed
    task = self.routes.get((auth_id, route_key))
    if task is None:
      task = self.routes[(auth_id, route_key)] = self.loop.create_task(self.load_route(auth_id, route_key))
    await asyncio.shield(task)

  async def load_route(self, auth_id, route_key):
    try:
      if name := await self.client.get(self.fmt(KEY_HASH, auth_id, route_key)):
        self.dispatch('hash', auth_id, route_key, name)
    except Exception:
      log.warning('could not read a route hash, will try again', exc_info = True)
      self.routes.pop((auth_id, route_key), None)

  async def acquire(self, auth_id, key, ticket, global_limit, bucket, want, global_want):
    leased = bool(global_limit) and self.take_global_lease(auth_id) # a slot booked ahead, nothing to book now
    if leased and not bucket:
      return 0.0, 0, 1, 0.0
    await self.outbox.join() # our own reports go first, or the function won't know what we just learned
    keys = [self.state_key('bucket', auth_id, key), self.queue_key(auth_id, key)] # untouched when global only, they keep the layout fixed
    args = [ticket, global_limit or 0, '', int(bucket), want, global_want] # ARGV, see ratelimit.lua
    if global_limit and not leased: # same call, so the bucket is only charged if the global slot is free too
      keys += [self.fmt(KEY_GLOBAL, auth_id), self.state_key('global', auth_id)]
      args[2] = self.global_member()
    started = self.loop.time() # a booked slot counts from when the server booked it
    try:
      wait, ticket, granted, lease_ms, extras, extras_ms = await self.call_function('ratelimit_enter', keys, args)
    except BaseException:
      if leased:
        self.put_back_global_lease(auth_id)
      raise
    if leased and wait: # the bucket said wait, the slot wasn't used
      self.put_back_global_lease(auth_id)
    if extras: # booked more than this call needed, the next requests use them
      self.global_leases[auth_id] = [extras, started + extras_ms / 1000]
    return wait / 1000, ticket, granted, lease_ms / 1000

  # Sending

  async def write(self, items): # one call per auth_id, since all keys of a call share a hash tag
    groups = {}
    for item in items:
      groups.setdefault(item[1], []).append(item)
    await asyncio.gather(*(self.write_group(group) for group in groups.values()))

  async def write_group(self, items): # state writes + the publish are atomic in ratelimit_exit
    keys = {} # {redis key: 1 based index in KEYS}
    messages = []
    for kind, auth_id, key, value in items:
      state = self.state_key(kind, auth_id, key)
      queue = self.queue_key(auth_id, key) if kind in BUCKET_KINDS else state
      messages.append([kind, value, keys.setdefault(state, len(keys) + 1), keys.setdefault(queue, len(keys) + 1), key])
    group_id = items[0][1]
    envelope = orjson.dumps({'v': WIRE_VERSION, 'o': self.origin_id, 'm': [[kind, encode_id(auth_id), key, value] for kind, auth_id, key, value in items]}).decode()
    channel = self.fmt(CHANNEL, group_id)
    await self.call_function('ratelimit_exit', list(keys), [orjson.dumps(messages).decode(), envelope, channel, self.origin_id, WIRE_VERSION, encode_id(group_id)])

  # Receiving

  async def read_pubsub(self): # next message or None, waits up to POLL_TIMEOUT
    if self.cluster:
      return await self.pubsub.get_sharded_message(timeout = POLL_TIMEOUT)
    return await self.pubsub.get_message(timeout = POLL_TIMEOUT)

  async def read_loop(self):
    while True:
      try:
        while True:
          started = self.loop.time()
          message = await self.read_pubsub()
          if message is None:
            if self.loop.time() - started < 0.01: # returned without waiting, don't spin
              await asyncio.sleep(0.05)
            continue
          match message['type']:
            case 'smessage':
              if message['channel'] == self.inbox_channel:
                self.on_inbox_message(message['data'])
              else:
                self.on_ratelimit_message(message['data'])
            case 'ssubscribe':
              self.confirm_subscribe(message['channel'])
      except Exception:
        log.warning('ratelimit sync subscription lost', exc_info = True)
      await self.reconnect()

  async def reconnect(self): # subscribes again to everything we listen to
    while True:
      await asyncio.sleep(RECONNECT_DELAY)
      try:
        await self.subscribe()
        if self.inbox_channel: # pubsub doesn't keep what was sent while we were away
          await self.pubsub.ssubscribe(self.inbox_channel)
        auth_ids = list(self.loaded)
        if auth_ids:
          channels = [self.fmt(CHANNEL, auth_id) for auth_id in auth_ids]
          confirmed = [self.expect_subscribe(channel) for channel in channels]
          await self.pubsub.ssubscribe(*channels)
          task = self.loop.create_task(self.catch_up(auth_ids, confirmed)) # separate task, read_loop has to run to see the confirms
          self.catchup_tasks.add(task)
          task.add_done_callback(self.catchup_tasks.discard)
        return
      except Exception:
        log.warning('ratelimit sync could not reconnect, retrying', exc_info = True)

  async def catch_up(self, auth_ids, confirmed): # once confirmed, read what we missed
    try:
      await asyncio.wait_for(asyncio.gather(*confirmed), SUBSCRIBE_TIMEOUT)
      await asyncio.gather(*(self.read_state(auth_id) for auth_id in auth_ids))
    except Exception:
      log.warning('ratelimit sync could not catch up after reconnecting', exc_info = True)

  async def janitor(self): # stops listening to idle auth_ids, bearer tokens would pile up otherwise
    while True:
      await asyncio.sleep(IDLE_CHECK)
      for auth_id, task in list(self.loaded.items()):
        if not task.done(): # still loading
          continue
        if self.ratelimiter.forget(auth_id): # only if every bucket of it is idle
          del self.loaded[auth_id]
          self.global_leases.pop(auth_id, None)
          try:
            await self.pubsub.sunsubscribe(self.fmt(CHANNEL, auth_id))
          except Exception:
            log.debug('could not unsubscribe', exc_info = True)

  def on_ratelimit_message(self, payload): # wire format is Redis specific for now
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
      if origin_id == self.origin_id and kind != 'grant': # our own message, except grant (our waiter may be the granted one)
        continue
      auth_id = decode_id(auth_id)
      if auth_id in self.loaded: # an auth_id we never used is none of our business
        self.dispatch(kind, auth_id, key, value)

  async def server_time_ms(self):
    if self.cluster:
      from redis.asyncio.cluster import RedisCluster
      seconds, microseconds = await self.client.time(target_nodes = RedisCluster.RANDOM)
    else:
      seconds, microseconds = await self.client.time()
    return seconds * 1000 + microseconds // 1000

  async def read_state(self, auth_id): # on first use and after a reconnect
    if self.lazy_load: # hashes are read again on each route's next use
      self.routes = {k: v for k, v in self.routes.items() if k[0] != auth_id}
      block = await self.client.pttl(self.fmt(KEY_GLOBALBLOCK, auth_id))
      if block > 0:
        self.dispatch('global', auth_id, '', block / 1000)
      return
    now = await self.server_time_ms()
    target = {'target_nodes': self.client.get_node_from_key(self.fmt(KEY_BUCKET, auth_id))} if self.cluster else {} # one slot, so one node has all of it
    found = [] # (kind, key, redis key)
    for kind, template in (('hash', KEY_HASH), ('route', KEY_ROUTE), ('bucket', KEY_BUCKET)): # queues and the global zset only matter to calls in flight
      async for full_key in self.client.scan_iter(match = self.fmt(template, auth_id, '*'), count = 500, **target):
        found.append((kind, self.extract(template, auth_id, full_key), full_key))
    reads = [self.client.get(full_key) if kind == 'hash' else self.client.hgetall(full_key) for kind, _, full_key in found]
    reads.append(self.client.pttl(self.fmt(KEY_GLOBALBLOCK, auth_id))) # a global 429 that's still running
    *results, global_block = await asyncio.gather(*reads)
    for (kind, key, _), result in zip(found, results, strict = True): # hashes first so the bucket keys exist
      if kind == 'hash' and result:
        self.dispatch('hash', auth_id, key, result)
    for (kind, key, _), result in zip(found, results, strict = True):
      if kind in ('route', 'bucket') and result:
        if result.get('one_shot') == '1':
          self.dispatch('one_shot', auth_id, key, None)
        elif 'limit' in result:
          reset_after = (int(float(result['reset_at'])) - now) / 1000
          if reset_after > 0:
            self.dispatch('bucket', auth_id, key, [int(result['limit']), int(result['remaining']), reset_after])
        blocked = int(float(result.get('blocked_until', 0))) - now # after the bucket message, a block overrides it
        if blocked > 0:
          self.dispatch('block', auth_id, key, [blocked / 1000])
    if global_block > 0:
      self.dispatch('global', auth_id, '', global_block / 1000)
