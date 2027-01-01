from typing import Any
from ..core import AppBase
from .route import RouteMixin

class App(AppBase, RouteMixin):
  """
  TODO

  Attributes:
    verify_key: TODO
    pending_interactions: TODO
  """

  verify_key: Any # TODO
  pending_interactions: Any # TODO

  def __init__(self, public_key = ..., token = ..., application_id = ..., reload = ..., ipc = ...) -> None: # TODO
    """
    TODO

    Args:
      public_key: TODO
      token: TODO
      application_id: TODO
      reload: TODO
      ipc: TODO
    """

  async def fetch(self, is_startup = ...) -> Any: # TODO
    """
    TODO

    Args:
      is_startup: TODO

    Returns:
      TODO
    """

  def run(self, host = ..., port = ...) -> Any: # TODO
    """
    TODO

    Args:
      host: TODO
      port: TODO

    Returns:
      TODO
    """

  async def on_request(self, request) -> Any: # TODO
    """
    TODO

    Args:
      request: TODO

    Returns:
      TODO
    """

  async def on_request_error(self, request, error) -> Any: # TODO
    """
    TODO

    Args:
      request: TODO
      error: TODO

    Returns:
      TODO
    """
