from typing import Any
from .messageable import Messageable

def parse_arguments(parameters, text, name) -> Any: ...

class Context(Messageable):
  """
  TODO

  Attributes:
    message: TODO
    arguments: TODO
    author: TODO
    channel: TODO
    guild: TODO
  """

  message: Any # TODO
  arguments: Any # TODO
  author: Any # TODO
  channel: Any # TODO
  guild: Any # TODO

  def __init__(self, app, message, arguments = ...) -> None: # TODO
    """
    TODO

    Args:
      app: TODO
      message: TODO
      arguments: TODO
    """
