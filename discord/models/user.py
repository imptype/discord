from .messageable import ModelMessageable

class PartialUser(ModelMessageable):
  async def fetch(self):
    return await self.app.model.http.user(self.id)

  async def create_dm(self):
    data = {'recipient_id': self.id}
    return self.app.model.channel(await self.app.http.create_dm(data))

  async def _get_channel(self):
    return await self.create_dm()

class User(PartialUser):
  def __init__(self, app, payload, **kwargs):
    super().__init__(app, payload['id'], **kwargs)
    self.data = payload
    self.username = payload['username']
    self.bot = payload.get('bot', False)
