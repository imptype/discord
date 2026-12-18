from typing import Any
from .messageable import ModelMessageable

class PartialChannel(ModelMessageable):
  """
  TODO

  Attributes:
    guild: TODO
  """

  guild: Any # TODO

  def __init__(self, app, channel_id, guild = ...) -> None: # TODO
    """
    TODO

    Args:
      app: TODO
      channel_id: TODO
      guild: TODO
    """

  async def fetch(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

class Channel(PartialChannel):
  """
  TODO

  Attributes:
    data: TODO
    name: TODO
  """

  data: Any # TODO
  name: Any # TODO

  def __init__(self, app, payload, guild = ...) -> None: # TODO
    """
    TODO

    Args:
      app: TODO
      payload: TODO
      guild: TODO
    """
