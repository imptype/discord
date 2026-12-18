"""
messageable.py - A helper that provides the .send() method.

This helps avoid rewriting the same code again for these 4 classes:
- Context
- PartialChannel
- PartialMessage
- PartialUser

However, this requires subclasses to implement a private ._get_channel() method.
"""

from ..abc import AppMixin, PartialModel
from .params import send_params

class Messageable(AppMixin):
  async def send(self, content = None, *, embed = None, embeds = None, file = None, files = None, view = None, components = None, flags = None):
    channel = await self._get_channel()
    body = send_params(content, app = self.app, embed = embed, embeds = embeds, file = file,
      files = files, view = view, components = components, flags = flags)
    data = await self.app.http.create_message(channel.id, body)
    return self.app.model.message(data, channel = channel, guild = channel.guild)

  # implemented by subclasses
  async def _get_channel(self): ...

class ModelMessageable(Messageable, PartialModel): # to include snowflake and .fetch()
  pass
