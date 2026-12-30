# This file was 50% AI-assisted-PC (See the `AI_DISCLOSURE.md` file for more information).
"""
ratelimit.py - Lets you implement your own leaky bucket ratelimits and use our broker API.

Example:
  broker = discord.DelayBroker(seconds = 2)
  ratelimit = app.ratelimit('scraper', limit = 5, reset_after = 10, inner_broker = broker, timeout = 30)
  async with ratelimit:
    await fetch_something()

  with ratelimit: # thread safe
    do_something()
"""

from ..abc import run_sync
from .broker import BrokerEvent, ParentBroker

lazy import time
lazy import asyncio
lazy import threading
lazy from collections import deque

BUCKET_IDLE_AFTER = 300
MAX_BUCKETS = 256

class RatelimitTimeout(TimeoutError):
  pass

class TokenProxy:
  def __init__(self, sent_at, reset_after):
    self.expires_at = sent_at + reset_after

class BucketProxy:
  def __init__(self, lock, limit, reset_after):
    self.lock = lock
    self.limit = self.remaining = limit
    self.reset_after = reset_after
    self.tokens = deque()
    self.batch = 0
    self.last_sent = None
    self.ratelimiter = self # brokers call bucket.ratelimiter.now()
    self.last_used = self.now()

  def now(self):
    return time.monotonic()

  def is_idle(self):
    now = self.now()
    return (
      not self.lock.locked()
      and now - self.last_used >= BUCKET_IDLE_AFTER
      and (not self.tokens or self.tokens[-1].expires_at <= now)
    )

  def get_first_reset_at(self):
    return self.tokens[0].expires_at if self.tokens else None

  def try_take(self, broker):
    now = self.last_used = self.now()
    while self.tokens and self.tokens[0].expires_at <= now:
      self.tokens.popleft()
    self.remaining = self.limit - len(self.tokens)
    delay = self.tokens[0].expires_at - now if self.remaining <= 0 else broker.delay(self)
    if not delay:
      self.last_sent = self.now()
      self.remaining -= 1
      self.tokens.append(TokenProxy(self.last_sent, self.reset_after))
      broker.after_delay(self)
    return delay

class CustomRatelimiter(ParentBroker):
  def __init__(self, app, name, limit, reset_after, inner_broker = None, timeout = None):
    super().__init__(inner_broker)
    self.app = app
    self.name = name
    self.limit = limit
    self.reset_after = reset_after
    self.timeout = timeout

  def try_cleanup_buckets(self): # only called while holding app.custom_bucket_lock
    cache = self.app.custom_bucket_cache
    if len(cache) >= MAX_BUCKETS:
      for key, bucket in list(cache.items()):
        if bucket.is_idle():
          del cache[key]

  def bucket(self, loop, lock_class):
    key = (loop, self.name)
    with self.app.custom_bucket_lock:
      if not (bucket := self.app.custom_bucket_cache.get(key)):
        self.try_cleanup_buckets()
        bucket = self.app.custom_bucket_cache[key] = BucketProxy(lock_class(), self.limit, self.reset_after)
      bucket.last_used = bucket.now()
    return bucket

  def on_timed_out(self):
    return RatelimitTimeout(f'{self.name!r} timed out')

  async def __aenter__(self):
    bucket = self.bucket(self.app.loop, asyncio.Lock)
    deadline = None if self.timeout is None else time.monotonic() + self.timeout
    if self.timeout == 0 and bucket.lock.locked():
      raise self.on_timed_out()
    try:
      async with asyncio.timeout(self.timeout), bucket.lock:
        while delay := bucket.try_take(self.inner_broker):
          if deadline is not None and time.monotonic() + delay > deadline:
            raise TimeoutError
          await asyncio.sleep(delay)
    except TimeoutError as error:
      raise self.on_timed_out() from error
    await self.run_event(BrokerEvent.BEFORE_SEND)

  async def __aexit__(self, *exc_info):
    await self.run_event(BrokerEvent.AFTER_SEND)

  def __enter__(self):
    bucket = self.bucket(None, threading.Lock)
    has_timeout = self.timeout is not None
    start = time.monotonic()
    if not bucket.lock.acquire(timeout = self.timeout if has_timeout else -1):
      raise self.on_timed_out()
    try:
      while delay := bucket.try_take(self.inner_broker):
        if has_timeout and time.monotonic() + delay > start + self.timeout:
          raise self.on_timed_out()
        time.sleep(delay)
    finally:
      bucket.lock.release()
    run_sync(self.run_event(BrokerEvent.BEFORE_SEND))
    return self

  def __exit__(self, *exc_info):
    run_sync(self.run_event(BrokerEvent.AFTER_SEND))

class CustomRatelimitMixin:
  def __init__(self, **kwargs):
    super().__init__(**kwargs)
    self.custom_bucket_cache = {} # {(event loop/None, name): BucketProxy}
    self.custom_bucket_lock = threading.Lock() # guards custom_bucket_cache, sync code can come from many threads

  def ratelimit(self, name, limit, reset_after, inner_broker = None, timeout = None):
    return CustomRatelimiter(self, name, limit, reset_after, inner_broker, timeout)
