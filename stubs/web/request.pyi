from typing import Any

class RequestError(Exception):
  """
  TODO

  Attributes:
    status: TODO
  """

  status: Any

  def __init__(self, status) -> None: # TODO
    """
    TODO

    Args:
      status: TODO
    """

class Request:
  """
  TODO

  Attributes:
    protocol: TODO
    app: TODO
    method: TODO
    path: TODO
    is_headers_read: TODO
    is_body_read: TODO
    is_sent: TODO
    content_length: TODO
    has_transfer_encoding: TODO
  """

  protocol: Any
  app: Any
  method: Any
  path: Any
  is_headers_read: bool
  is_body_read: bool
  is_sent: bool
  content_length: int
  has_transfer_encoding: bool

  def __init__(self, protocol) -> None: # TODO
    """
    TODO

    Args:
      protocol: TODO
    """

  async def error(self, exception, status = ...) -> Any: # TODO
    """
    TODO

    Args:
      exception: TODO
      status: TODO

    Returns:
      TODO
    """

  async def headers(self) -> Any:
    """
    TODO

    Returns:
      TODO
    """

  async def body(self, max_size = ...) -> Any: # TODO
    """
    TODO

    Args:
      max_size: TODO

    Returns:
      TODO
    """

  async def read_both(self) -> Any:
    """
    TODO

    Returns:
      TODO
    """

  async def text(self, text, status = ..., headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      text: TODO
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def html(self, text, status = ..., headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      text: TODO
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def css(self, text, status = ..., headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      text: TODO
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def js(self, text, status = ..., headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      text: TODO
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def xml(self, text, status = ..., headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      text: TODO
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def json(self, obj, status = ..., headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      obj: TODO
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def png(self, data, status = ..., headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      data: TODO
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def jpeg(self, data, status = ..., headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      data: TODO
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def gif(self, data, status = ..., headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      data: TODO
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def webp(self, data, status = ..., headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      data: TODO
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def svg(self, data, status = ..., headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      data: TODO
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def file(self, path, status = ..., headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      path: TODO
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def redirect(self, url, status = ..., headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      url: TODO
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def download(self, data, filename, status = ..., headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      data: TODO
      filename: TODO
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def status(self, status, headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      status: TODO
      headers: TODO

    Returns:
      TODO
    """

  async def no_content(self, headers = ...) -> Any: # TODO
    """
    TODO

    Args:
      headers: TODO

    Returns:
      TODO
    """

  async def __call__(self, obj = ..., status = ..., headers = ..., content_type = ...) -> Any: # TODO
    """
    TODO

    Args:
      obj: TODO
      status: TODO
      headers: TODO
      content_type: TODO

    Returns:
      TODO
    """
