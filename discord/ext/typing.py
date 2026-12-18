"""
typing.py - for "async with typing:" blocks.

This is tied to an app, so it doesn't make unnecessary API requests in concurrrent cases.
And it can resume the typing animation quicker if we're still in a "with block".
"""

import logging

lazy import asyncio

log = logging.getLogger(__name__)

TYPING_INTERVAL = 5 # indicator lasts for 10 seconds, do 5 to not miss any

class TypingLoop:
  def __init__(self, app, channel_id):
    self.app = app
    self.channel_id = channel_id
    self.is_typing_count = 0
    self.probe_future = app.loop.create_future()
    self.resume_event = asyncio.Event()
    self.task = app.spawn(self.run())

  async def run(self):

    # Only raise an error if entering the "with typing():" block errors,
    # like a permission error. Future errors are logged as a task exception.
    try:
      await self.app.http.trigger_typing_indicator(self.channel_id)
    except Exception as error:
      self.probe_future.set_exception(error)
      return
    self.probe_future.set_result(None)

    # Start the loop.
    while True:
      try:
        await asyncio.wait_for(self.resume_event.wait(), TYPING_INTERVAL)
      except TimeoutError:
        pass
      self.resume_event.clear()
      try:
        await self.app.http.trigger_typing_indicator(self.channel_id)
      except Exception:
        log.exception(f'typing indicator failed in channel {self.channel_id}')

  def stop(self):
    self.task.cancel()

class TypingMixin:
  def __init__(self, **kwargs):
    super().__init__(**kwargs)
    self.typers = {} # {channel id: TypingLoop}

  async def start_typing(self, channel_id):
    loop = self.typers.get(channel_id)
    if loop is None:
      loop = self.typers[channel_id] = TypingLoop(self, channel_id)
    loop.is_typing_count += 1

    # Wait until the probe future is complete. If a waiter cancels while waiting,
    # the raise only applies to that one waiter, via the asyncio.shield(). This is
    # required to decrement the typing count for 1 waiter when it cancels on probe.
    try:
      await asyncio.shield(loop.probe_future)
    except BaseException:
      self.stop_typing(channel_id)
      raise

  def stop_typing(self, channel_id):
    loop = self.typers[channel_id]
    loop.is_typing_count -= 1
    if not loop.is_typing_count:
      del self.typers[channel_id]
      loop.stop()

  def schedule_resume_typing(self, channel_id):
    if loop := self.typers.get(channel_id):
      loop.resume_event.set()

  async def typing_lifespan(self):
    yield
    for loop in self.typers.values():
      loop.stop()
