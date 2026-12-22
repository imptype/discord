from typing import Any

class Request:
  app: Any
  method: Any
  path: Any
  reader: Any
  writer: Any
  is_headers_read: bool
  is_body_read: bool
  is_sent: bool
  content_length: int
  has_transfer_encoding: bool

  def __init__(self, app, method, path, reader, writer) -> None: ...

  async def error(self, exception, status) -> Any: ...

  async def headers(self, max_size = ..., timeout = ...) -> Any: ...

  async def body(self, max_size = ..., timeout = ...) -> Any: ...

  async def read_both(self) -> Any: ...

  async def __call__(self, obj = ..., status = ..., headers = ..., content_type = ...) -> Any: ...
