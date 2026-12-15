from typing import Any
from ..abc import API
from ..abc import Route
from ..deps import aiohttp
from ..models import Payload

class Response:
  status: Any
  headers: Any
  content: Any

  def __init__(self, status, headers, content) -> None: ...

def sync_request(route: Route, params: dict[str, Any], headers: dict[str, str], data: bytes | None) -> Response: ...

async def async_request(session: aiohttp.ClientSession, route: Route, params: dict[str, Any], headers: dict[str, str], data: bytes | None) -> Response: ...

class HTTPClient(API):
  """
  TODO

  Attributes:
    token: The token used to make authorized HTTP requests.
    application_id: TODO
    use_sync: TODO
    ratelimiter: TODO
    cleanup_task: TODO
  """

  token: str | None
  application_id: Any # TODO
  use_sync: Any # TODO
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
