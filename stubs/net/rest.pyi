from typing import Any
from ..models import Payload
from .api import API
from .route import Route

USER_AGENT: Any

class RESTClient(API):
  """
  TODO

  Attributes:
    token: TODO
    application_id: TODO
    use_sync: TODO
    http: TODO
    ratelimiter: TODO
    cleanup_task: TODO
  """

  token: Any # TODO
  application_id: Any # TODO
  use_sync: Any # TODO
  http: Any # TODO
  ratelimiter: Any # TODO
  cleanup_task: Any # TODO

  def __init__(self, token = ..., application_id = ..., use_sync = ...) -> None: # TODO
    """
    TODO

    Args:
      token: TODO
      application_id: TODO
      use_sync: TODO
    """

  @classmethod
  def implicit(cls) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  async def request(self, route: Route, *, body: Payload | dict | None = ..., authorize: bool | str = ..., reason: str | None = ..., **params: Any) -> Any: # TODO
    """
    TODO

    Args:
      route: TODO
      body: TODO
      authorize: TODO
      reason: TODO
      **params: TODO

    Returns:
      TODO
    """

  async def __aenter__(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  async def __aexit__(self, *exc_info) -> Any: # TODO
    """
    TODO

    Args:
      *exc_info: TODO

    Returns:
      TODO
    """
