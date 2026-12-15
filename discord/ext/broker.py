"""
broker.py - Controls when a request goes out once the ratelimiter allows it.

Examples:
  async with discord.SpreadBroker: # spreads evenly over observed ratelimit "window" (rolling remaining + reset_after)
    await channel.send('hi')

  async with discord.DelayBroker(seconds = 1): # use () if it has params
    await channel.send('hi')

  with discord.SpreadBroker: # sync code uses just "with"
    webhook.send('hi')

  await channel.send('hi') # no broker will default to BurstBroker

Event examples (can be sync functions too):
  broker = discord.BurstBroker() # define broker variable 

  @broker.event
  async def before_send(): ... # runs before request

  @broker.event
  async def after_send(): ... # runs after request
  
  async with broker:
    await channel.send('hi')

Notes:
- Uses innermost broker, default is burst broker.
- To make a custom broker, subclass Broker and define delay() and optionally an after_delay()
  You have access to the bucket object which can be used to calculate stuff.
- Brokers that share state with other processes (RemoteBroker, RedisBroker) is in ipc/.
"""

import logging
from enum import StrEnum
from contextvars import ContextVar

lazy import math
lazy import inspect

log = logging.getLogger(__name__)

class BrokerEvent(StrEnum):
  BEFORE_SEND = 'before_send' # runs before http request
  AFTER_SEND = 'after_send' # runs after http request

var: ContextVar[tuple[Broker, ...]] = ContextVar('discord_broker', default = ())

def current_broker():
  stack = var.get()
  return stack[-1] if stack else DEFAULT_BROKER

class BrokerMeta(type): # metaclass allows for "with discord.SpreadBroker:" syntax
  async def __aenter__(cls):
    return await cls().__aenter__()

  async def __aexit__(cls, *exc_info):
    return await current_broker().__aexit__(*exc_info)

  def __enter__(cls):
    return cls().__enter__()

  def __exit__(cls, *exc_info):
    return current_broker().__exit__(*exc_info)

class Broker(metaclass = BrokerMeta):
  def __init__(self):
    self.handlers = {} # {event name: [callbacks]}

  def event(self, callback = None, *, name = None): # @broker.event or @broker.event(name = 'before_send')
    def wrap(callback):
      event_name = name or callback.__name__
      if event_name not in BrokerEvent:
        raise ValueError(f'unknown broker event {event_name!r}, expected one of: {", ".join(BrokerEvent)}')
      if not callable(callback):
        raise ValueError(f'broker event {event_name!r} must be a function')
      self.handlers.setdefault(BrokerEvent(event_name), []).append(callback)
      return callback
    return wrap(callback) if callback else wrap

  async def run_event(self, name, *args): # called by ratelimiter
    for callback in list(self.handlers.get(name, ())):
      try:
        result = callback(*args)
        if inspect.isawaitable(result):
          await result
      except Exception:
        log.exception(f'broker event {name!r} errored')

  def delay(self, bucket): # return a number for seconds to sleep
    raise NotImplementedError('Custom broker needs to override delay() and return a number!')

  def after_delay(self, bucket): # run something after sleep ends
    pass

  def __enter__(self):
    var.set(var.get() + (self,))
    return self

  def __exit__(self, *exc_info):
    var.set(var.get()[:-1])

  async def __aenter__(self):
    return self.__enter__()

  async def __aexit__(self, *exc_info):
    self.__exit__(*exc_info)

class BurstBroker(Broker): # default sends instantly (burst), can return as None too
  def delay(self, bucket):
    return 0

class GroupBroker(Broker):
  def __init__(self, size = 1):
    super().__init__()
    self.size = size

  def delay(self, bucket):
    if bucket.batch % self.size: # burst out chunk (for > 1 size like TwinBroker)
      return 0
    due = bucket.get_first_reset_at()
    if due is None: # is idle or still yet to probed, burst it out now
      return 0
    groups = math.ceil(bucket.remaining / self.size)
    allowed_at = bucket.last_sent + (due - bucket.last_sent) / (groups + 1)
    return max(allowed_at - bucket.ratelimiter.now(), 0.0)

  def after_delay(self, bucket):
    bucket.batch = (bucket.batch + 1) % self.size

class SpreadBroker(GroupBroker):
  def __init__(self):
    super().__init__(size = 1)

class TwinBroker(GroupBroker):
  def __init__(self):
    super().__init__(size = 2)

class DelayBroker(Broker):
  def __init__(self, seconds):
    super().__init__()
    self.seconds = seconds

  def delay(self, bucket):
    if bucket.last_sent is None:
      return 0
    return max(bucket.last_sent + self.seconds - bucket.ratelimiter.now(), 0)

class ParentBroker(Broker): # a broker that wraps the above brokers like ParentBroker(SpeadBroker())
  def __init__(self, inner_broker = None):
    super().__init__()
    if isinstance(inner_broker, ParentBroker):
      raise TypeError('ParentBroker cannot wrap itself!')
    self.inner_broker = inner_broker or DEFAULT_BROKER

  def delay(self, bucket):
    return self.inner_broker.delay(bucket) if self.inner_broker else 0

  def after_delay(self, bucket):
    if self.inner_broker:
      self.inner_broker.after_delay(bucket)

  async def run_event(self, name, *args):
    await super().run_event(name, *args)
    if self.inner_broker:
      await self.inner_broker.run_event(name, *args)

class BrokerNamespace:
  def __init__(self):
    self.burst = BurstBroker
    self.spread = SpreadBroker
    self.twin = TwinBroker
    self.delay = DelayBroker

class BrokerMixin:
  def __init__(self, **kwargs):
    super().__init__(**kwargs)
    self.broker = BrokerNamespace()

DEFAULT_BROKER = BurstBroker() # not expecting @broker.inner_broker.event usage
