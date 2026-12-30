# This file was 100% AI-assisted-PC (See the `AI_DISCLOSURE.md` file for more information).
"""
base.py - base classes for IPC backends (only Redis for now, see redis/).

A backend implements start(), stop(), load(), acquire(), write(), cleanup(), subscribe_inbox() and
publish_message(), and calls dispatch() / deliver() for what it receives.
An auth_id is a token hash, or None for the IP (no Authorization).

User messages between processes:
  await ipc.join(id)                         - name this process, after start
  await ipc.send(to, *args)                  - args must be json serializable
  sender, args = await ipc.receive(timeout)  - raises TimeoutError
  @ipc.listen                                - async def handler(sender, *args), replaces the inbox
"""

import logging
from contextlib import asynccontextmanager
from .remote import RemoteBroker

lazy import uuid
lazy import asyncio
lazy from typing import Any

log = logging.getLogger(__name__)

MAX_OUTBOX = 1000 # oldest batch is dropped past this

class IPC:
  def __init__(self, *, use_bucket_cache = True, use_global_cache = True, lazy_load = False):
    self.broker = RemoteBroker
    self.use_bucket_cache = use_bucket_cache # a RemoteBroker can override both per scope
    self.use_global_cache = use_global_cache
    self.lazy_load = lazy_load # True = read a route's state on its first use
    self.origin_id = uuid.uuid4().hex # to ignore our own messages coming back
    self.ratelimiter: Any = None # set by attach()
    self.loop: Any = None
    self.outbox: Any = None # queue of batches, None = stop
    self.loaded = {} # {auth_id: load task}, messages are only applied for these
    self.global_leases = {} # {auth_id: [slots left, valid until loop.time()]}
    self.id = None # process name, set by join()
    self.inbox = asyncio.Queue() # (sender, args), used when there are no listeners
    self.listeners = []
    self.listener_tasks = set() # kept so they aren't garbage collected

  # Lifecycle

  def attach(self, ratelimiter): # first thing start() calls
    if self.ratelimiter:
      raise ValueError(f'this {type(self).__name__} object is already attached to an app, make one per app')
    if not callable(getattr(ratelimiter, 'apply_remote', None)): # only the async ratelimiter has it
      raise ValueError(f'{type(self).__name__} only works with the async ratelimiter')
    self.loop = ratelimiter.rest.http.loop # attach() is called in an async loop / from async def start()
    self.ratelimiter = ratelimiter
    self.outbox = asyncio.Queue(MAX_OUTBOX)

  async def start(self, ratelimiter):
    raise NotImplementedError('Custom IPC needs to override start()!')

  async def stop(self):
    raise NotImplementedError('Custom IPC needs to override stop()!')

  async def load(self, auth_id): # subscribe and read the stored state, once per auth_id
    raise NotImplementedError('Custom IPC needs to override load()!')

  async def cleanup(self): # deletes all stored state and returns the key count, for tests and resets
    raise NotImplementedError('Custom IPC needs to override cleanup()!')

  # User messages

  async def join(self, id = 0): # call after start
    if self.ratelimiter is None:
      raise ValueError('the IPC has not started yet, join() after the app startup (for example inside bot.headless(main))')
    self.id = str(id)
    await self.subscribe_inbox(self.id)

  async def send(self, to, *args):
    if self.id is None:
      raise ValueError('call join() before send()')
    await self.publish_message(str(to), self.id, list(args))

  async def receive(self, timeout = None): # -> (sender, args)
    return await asyncio.wait_for(self.inbox.get(), timeout)

  def listen(self, callback = None):
    def wrap(callback):
      self.listeners.append(callback)
      return callback
    return wrap(callback) if callback else wrap

  def deliver(self, sender, args): # backend calls this for a message addressed to us
    if not self.listeners:
      self.inbox.put_nowait((sender, args))
      return
    for listener in list(self.listeners):
      task = self.loop.create_task(self.run_listener(listener, sender, args))
      self.listener_tasks.add(task)
      task.add_done_callback(self.listener_tasks.discard)

  async def run_listener(self, listener, sender, args):
    try:
      await listener(sender, *args)
    except Exception:
      log.exception(f'ipc listener {getattr(listener, "__name__", listener)!r} errored')

  async def subscribe_inbox(self, id): # returns once the server confirmed
    raise NotImplementedError('Custom IPC needs to override subscribe_inbox()!')

  async def publish_message(self, to, sender, args):
    raise NotImplementedError('Custom IPC needs to override publish_message()!')

  # Acquiring

  # -> (wait seconds, ticket, slots charged, lease seconds), 0 = go
  # ticket = place in the queue (0 = none), want = requests waiting, the backend may charge that many slots at once (a lease)
  # bucket False = only the global throughput, global_limit None = no Authorization (stays local)
  async def acquire(self, auth_id, key, ticket, global_limit, bucket, want, global_want):
    raise NotImplementedError('Custom IPC needs to override acquire()!')

  async def learn(self, auth_id): # once per auth_id, concurrent callers share the same load
    task = self.loaded.get(auth_id)
    if task is None:
      task = self.loaded[auth_id] = self.loop.create_task(self.load(auth_id)) # set before loading so messages during it are applied
    if not task.done():
      await asyncio.shield(task) # a cancelled caller shouldn't cancel the load for the others

  # Global leases: slots already booked in the backend, one lease serves every bucket of an auth_id

  def take_global_lease(self, auth_id): # True = used a booked slot, nothing to ask
    lease = self.global_leases.get(auth_id)
    if lease and lease[0] > 0 and self.loop.time() < lease[1]: # no await until the decrement, so a slot is never used twice
      lease[0] -= 1
      return True
    return False

  def put_back_global_lease(self, auth_id): # the request had to wait, it didn't use the slot
    lease = self.global_leases.get(auth_id)
    if lease and self.loop.time() < lease[1]:
      lease[0] += 1

  def drop_global_lease(self, auth_id): # a global 429 voids them
    self.global_leases.pop(auth_id, None)

  async def write(self, items): # [(kind, auth_id, key, value)] in order, called by drain()
    raise NotImplementedError('Custom IPC needs to override write()!')

  # Sending

  def push(self, kind, auth_id, key, value): # called by emit(), must never block or raise
    self.enqueue([(kind, auth_id, key, value)])

  def push_batch(self, items): # what a request learned + its release
    self.enqueue(list(items))

  def enqueue(self, item):
    if self.outbox.full(): # backend is slow
      self.outbox.get_nowait()
      self.outbox.task_done()
    self.outbox.put_nowait(item)

  async def drain(self): # writes in order until stop() sends None
    stopping = False
    while not stopping:
      item = await self.outbox.get()
      taken = 1 # each is marked done once written, acquire() waits on that
      batch = []
      while True: # takes everything already waiting in one go
        if item is None:
          stopping = True
          break
        batch.extend(item)
        try:
          item = self.outbox.get_nowait()
          taken += 1
        except asyncio.QueueEmpty:
          break
      try:
        if batch:
          await self.write(batch)
      except Exception:
        log.exception('failed to send a ratelimit sync message')
      finally:
        for _ in range(taken):
          self.outbox.task_done()

  def dispatch(self, kind, auth_id, key, value): # a message from another process
    try:
      self.ratelimiter.apply_remote(kind, auth_id, key, value)
    except Exception:
      log.exception(f'failed to apply ratelimit sync message {kind!r}')

  @asynccontextmanager
  async def __call__(self, ratelimiter): # "async with ipc(ratelimiter):" = start, then stop on exit
    await self.start(ratelimiter)
    try:
      yield self
    finally:
      await self.stop()

class SyncIPC:
  def __init__(self, *, use_bucket_cache = True, lazy_load = False):
    self.broker = RemoteBroker
    self.use_bucket_cache = use_bucket_cache
    self.use_global_cache = False # the IP's global throughput stays local
    self.lazy_load = lazy_load
    self.origin_id = uuid.uuid4().hex
    self.ratelimiter: Any = None # set by attach()

  def attach(self, ratelimiter):
    if self.ratelimiter:
      raise ValueError(f'this {type(self).__name__} object is already started, stop() it first')
    if getattr(ratelimiter, 'ipc', None) is not None:
      raise ValueError('the sync ratelimiter already has an IPC, there is only one per process')
    if not callable(getattr(ratelimiter, 'apply_remote', None)):
      raise ValueError(f'{type(self).__name__} needs a ratelimiter that can apply remote messages')
    self.ratelimiter = ratelimiter

  def start(self, ratelimiter = None):
    raise NotImplementedError('Custom sync IPC needs to override start()!')

  def stop(self):
    raise NotImplementedError('Custom sync IPC needs to override stop()!')

  def acquire(self, auth_id, key, ticket): # -> (wait seconds, ticket), 0 = go, no leases
    raise NotImplementedError('Custom sync IPC needs to override acquire()!')

  def drop_global_lease(self, auth_id): # nothing is booked ahead
    pass

  def poll(self): # apply what other processes sent, never waits
    raise NotImplementedError('Custom sync IPC needs to override poll()!')

  def write(self, items): # blocks until written
    raise NotImplementedError('Custom sync IPC needs to override write()!')

  def push(self, kind, auth_id, key, value):
    self.write([(kind, auth_id, key, value)])

  def push_batch(self, items):
    self.write(list(items))

  def dispatch(self, kind, auth_id, key, value):
    try:
      self.ratelimiter.apply_remote(kind, auth_id, key, value)
    except Exception:
      log.exception(f'failed to apply ratelimit sync message {kind!r}')

  def __enter__(self):
    self.start()
    return self

  def __exit__(self, *exc_info):
    self.stop()
