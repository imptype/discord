"""
messageable.py - A helper that provides .send() and .typing() methods.

This helps avoid rewriting the same code again for these 4 classes:
- Context
- PartialChannel
- PartialMessage
- PartialUser

However, this requires subclasses to implement a private ._get_channel() method.
"""

from ..abc import AppMixin, PartialModel
from .params import send_params

lazy import asyncio
lazy from typing import cast

typers = {} # {(app, channel_id): {asyncio.Event}}

class Typing:
  def __init__(self, messageable):
    self.messageable = messageable
    self.task = cast(asyncio.Task, None)

  def __await__(self):
    async def coro():
      channel = await self.messageable._get_channel()
      await self.messageable.app.http.trigger_typing_indicator(channel.id)
    return coro().__await__()

  async def __aenter__(self):
    app = self.messageable.app
    channel = await self.messageable._get_channel()
    await app.http.trigger_typing_indicator(channel.id)

    key = (app, channel.id)
    sent = asyncio.Event()
    typers.setdefault(key, set()).add(sent)

    async def coro():
      while True:
        try:
          await asyncio.wait_for(sent.wait(), 5) # indicator lasts for 10 seconds, do 5 to not miss any
        except TimeoutError:
          pass
        sent.clear()
        await app.http.trigger_typing_indicator(channel.id)

    def cleanup(task):
      typers[key].discard(sent)
      if not typers[key]:
        del typers[key]

    self.task = app.spawn(coro())
    self.task.add_done_callback(cleanup)
    return self

  async def __aexit__(self, *exc_info):
    self.task.cancel() # will cancel any resumes if we leave the block

class Messageable(AppMixin):
  async def send(self, content = None, *, embed = None, embeds = None, file = None, files = None, view = None, components = None, flags = None):
    channel = await self._get_channel()
    body = send_params(content, app = self.app, embed = embed, embeds = embeds, file = file,
      files = files, view = view, components = components, flags = flags)
    data = await self.app.http.create_message(channel.id, body)

    # A .send() cancels a typing immediately, so to avoid the visible pause as much as
    # possible, if still in a "with typing():" block, schedule a resume on next event loop
    for sent in typers.get((self.app, channel.id), ()):
      sent.set()

    return self.app.model.message(data, channel = channel, guild = channel.guild)

  def typing(self):
    return Typing(self)

  # implemented by subclasses
  async def _get_channel(self): ...

class ModelMessageable(Messageable, PartialModel): # to include snowflake and .fetch()
  pass
