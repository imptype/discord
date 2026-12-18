from typing import Any
from .messageable import ModelMessageable

class PartialUser(ModelMessageable):
  """
  TODO
  """

  async def fetch(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  async def create_dm(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

class User(PartialUser):
  """
  TODO

  Attributes:
    data: TODO
    username: TODO
    bot: TODO
  """

  data: Any # TODO
  username: Any # TODO
  bot: Any # TODO

  def __init__(self, app, payload, **kwargs) -> None: # TODO
    """
    TODO

    Args:
      app: TODO
      payload: TODO
      **kwargs: TODO
    """
