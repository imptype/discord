import asyncio
from enum import IntEnum
from typing import Any
from ..abc import LoopMixin

class WSOpcode(IntEnum):
  TEXT = ...
  BINARY = ...
  CLOSE = ...
  PING = ...
  PONG = ...

class HTTPClientConnection(asyncio.Protocol):
  http: Any
  buffer: Any
  transport: asyncio.Transport
  read_future: Any
  read_lock: Any
  can_write: Any
  error: Any
  is_connection_lost: bool
  expiry: Any
  keep_alive: bool

  def __init__(self, http) -> None: ...

  def connection_made(self, transport) -> Any: ...

  def data_received(self, data) -> Any: ...

  def connection_lost(self, exc) -> Any: ...

  def pause_writing(self) -> Any: ...

  def resume_writing(self) -> Any: ...

  def wake_waiter(self, future) -> Any: ...

  def disconnected(self) -> Any: ...

  def take(self, size) -> Any: ...

  async def read_until(self, check, max_size = ...) -> Any: ...

  async def read_line(self) -> Any: ...

  async def parse_first_line(self) -> Any: ...

  async def read_headers(self) -> Any: ...

  async def read_body(self, length) -> Any: ...

  async def read_chunked_body(self) -> Any: ...

  async def read_frame(self) -> Any: ...

  async def write(self, data) -> Any: ...

class Response:
  http: Any
  loop: Any
  method: Any
  host: Any
  port: Any
  ssl: Any
  data: Any
  timeout: Any
  deadline: Any
  connection: Any
  status: Any
  content_length: Any
  is_chunked: bool
  is_headers_read: bool
  is_body_read: bool

  def __init__(self, http, method, host, port, ssl, data, timeout) -> None: ...

  async def read(self, want_body) -> Any: ...

  async def headers(self) -> Any: ...

  async def body(self) -> Any: ...

  async def read_both(self) -> Any: ...

  def release(self) -> Any: ...

  async def __aenter__(self) -> Any: ...

  async def __aexit__(self, exc_type, exc, traceback) -> Any: ...

class WebSocket:
  http: Any
  host: Any
  port: Any
  ssl: Any
  data: Any
  key: Any
  timeout: Any
  connection: HTTPClientConnection
  close_code: Any
  is_closing: bool

  def __init__(self, http, host, port, ssl, data, key, timeout) -> None: ...

  async def send_frame(self, opcode, payload) -> Any: ...

  async def send_str(self, text) -> Any: ...

  async def send_bytes(self, data) -> Any: ...

  async def close(self, code = ...) -> Any: ...

  async def __aenter__(self) -> Any: ...

  async def __aiter__(self) -> Any: ...

  async def __aexit__(self, *exc_info) -> Any: ...

class HTTPClient(LoopMixin):
  """
  TODO

  Attributes:
    loop: TODO
    idle: TODO
    active: TODO
    websockets: TODO
    is_closed: TODO
  """

  loop: Any # TODO
  idle: Any # TODO
  active: Any # TODO
  websockets: Any # TODO
  is_closed: bool

  def __init__(self) -> None:
    """
    TODO
    """

  def request(self, method, url, headers = ..., body = ..., timeout = ...) -> Any: # TODO
    """
    TODO

    Args:
      method: TODO
      url: TODO
      headers: TODO
      body: TODO
      timeout: TODO

    Returns:
      TODO
    """

  def get(self, url, headers = ..., body = ..., timeout = ...) -> Any: # TODO
    """
    TODO

    Args:
      url: TODO
      headers: TODO
      body: TODO
      timeout: TODO

    Returns:
      TODO
    """

  def post(self, url, headers = ..., body = ..., timeout = ...) -> Any: # TODO
    """
    TODO

    Args:
      url: TODO
      headers: TODO
      body: TODO
      timeout: TODO

    Returns:
      TODO
    """

  def put(self, url, headers = ..., body = ..., timeout = ...) -> Any: # TODO
    """
    TODO

    Args:
      url: TODO
      headers: TODO
      body: TODO
      timeout: TODO

    Returns:
      TODO
    """

  def patch(self, url, headers = ..., body = ..., timeout = ...) -> Any: # TODO
    """
    TODO

    Args:
      url: TODO
      headers: TODO
      body: TODO
      timeout: TODO

    Returns:
      TODO
    """

  def delete(self, url, headers = ..., body = ..., timeout = ...) -> Any: # TODO
    """
    TODO

    Args:
      url: TODO
      headers: TODO
      body: TODO
      timeout: TODO

    Returns:
      TODO
    """

  def options(self, url, headers = ..., body = ..., timeout = ...) -> Any: # TODO
    """
    TODO

    Args:
      url: TODO
      headers: TODO
      body: TODO
      timeout: TODO

    Returns:
      TODO
    """

  def head(self, url, headers = ..., body = ..., timeout = ...) -> Any: # TODO
    """
    TODO

    Args:
      url: TODO
      headers: TODO
      body: TODO
      timeout: TODO

    Returns:
      TODO
    """

  def websocket(self, url, headers = ..., timeout = ...) -> Any: # TODO
    """
    TODO

    Args:
      url: TODO
      headers: TODO
      timeout: TODO

    Returns:
      TODO
    """

  async def close(self) -> Any: # TODO
    """
    TODO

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
