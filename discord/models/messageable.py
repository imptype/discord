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

    async def coro():
      while True:
        await asyncio.sleep(5) # indicator lasts for 10 seconds
        await app.http.trigger_typing_indicator(channel.id)

    self.task = app.spawn(coro())
    return self

  async def __aexit__(self, *exc_info):
    self.task.cancel()

class Messageable(AppMixin):
  async def send(self, content = None, *, embed = None, embeds = None, file = None, files = None, view = None, components = None, flags = None):
    channel = await self._get_channel()
    body = send_params(content, app = self.app, embed = embed, embeds = embeds, file = file,
      files = files, view = view, components = components, flags = flags)
    data = await self.app.http.create_message(channel.id, body)
    return self.app.model.message(data, channel = channel, guild = channel.guild)

  def typing(self):
    return Typing(self)

  # implemented by subclasses
  async def _get_channel(self): ...

class ModelMessageable(Messageable, PartialModel): # to include snowflake and .fetch()
  pass
