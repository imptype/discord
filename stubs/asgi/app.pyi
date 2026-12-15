from typing import Any
from ..core import AppBase
from ..deps import nacl

class App(AppBase):
  """
  TODO

  Attributes:
    verify_key: TODO
    pending_interactions: TODO
  """

  verify_key: nacl.signing.VerifyKey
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

  async def run_lifespan(self, receive, send) -> Any: # TODO
    """
    TODO

    Args:
      receive: TODO
      send: TODO

    Returns:
      TODO
    """

  async def respond(self, send, status, obj = ...) -> Any: # TODO
    """
    TODO

    Args:
      send: TODO
      status: TODO
      obj: TODO

    Returns:
      TODO
    """

  async def __call__(self, scope, receive, send) -> Any: # TODO
    """
    TODO

    Args:
      scope: TODO
      receive: TODO
      send: TODO

    Returns:
      TODO
    """
