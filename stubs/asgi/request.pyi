from typing import Any

class Request:
  app: Any
  scope: Any
  receive: Any
  method: Any
  path: Any
  send: Any
  is_sent: bool

  def __init__(self, app, scope, receive, send) -> None: ...

  def headers(self) -> Any: ...

  async def read(self) -> Any: ...

  async def __call__(self, obj = ..., status = ..., headers = ..., content_type = ...) -> Any: ...
