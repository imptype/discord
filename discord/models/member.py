from .user import PartialUser, User

lazy from datetime import datetime

class PartialMember(PartialUser):
  def __init__(self, app, user_id, guild):
    super().__init__(app, user_id)
    self.guild = guild

  async def fetch(self):
    return await self.app.model.http.member(self.id, self.guild)

class Member(User, PartialMember):
  def __init__(self, app, payload, *, author_payload = None, guild = None):
    if not guild and (guild_id := payload.get('guild_id')):
      guild = app.model.partial_guild(guild_id)

    # Note: In MESSAGE_CREATE, the user payload is in a separate 'author'
    # key instead of in a 'user' key within the member's payload.
    super().__init__(app, author_payload or payload['user'], guild = guild)
    self.data = payload

    self.joined_at = None
    if joined_at := payload.get('joined_at'):
      self.joined_at = datetime.fromisoformat(joined_at)
