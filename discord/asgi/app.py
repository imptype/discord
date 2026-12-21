import logging
from ..ext import RouteMixin
from ..core import AppBase
from .server import serve
from .request import Request
from .interactions import interactions

lazy import asyncio
lazy import traceback
lazy from ..deps import nacl
lazy from ..rest import HTTPStatus

log = logging.getLogger(__name__)

class App(AppBase, RouteMixin):
  def __init__(self, public_key = None, token = None, application_id = None, reload = False, ipc = None):
    if not public_key and not token:
      raise ValueError('Expecting at least a public_key or a token param (which fetches public_key internally)')
    super().__init__(token, application_id, reload, ipc = ipc)
    self.verify_key = nacl.signing.VerifyKey(bytes.fromhex(public_key)) if public_key else None # None = fetched on startup
    self.pending_interactions = {} # {interaction id: (response_future, response_ack_future)}
    self.add_routes(interactions)

  async def fetch(self, is_startup = False):
    if is_startup and self.verify_key:
      return
    data = await super().fetch(is_startup)
    public_key = data['verify_key']
    if not self.verify_key:
      self.verify_key = nacl.signing.VerifyKey(bytes.fromhex(public_key))
      log.info(f'set public key: {public_key}')
    return data

  def run(self, host = '127.0.0.1', port = 8000):
    try:
      asyncio.run(serve(self, host, port))
    except KeyboardInterrupt:
      pass

  async def __call__(self, scope, receive, send):
    match (scope_type := scope['type']):

      # An external ASGI server like Uvicorn will call with the type 'lifespan',
      # and expects us await using the the receive() for the lifetime of the app.
      case 'lifespan':
        await receive()
        phase = 'startup'
        try:
          async with self:
            await send({'type': 'lifespan.startup.complete'})
            phase = 'shutdown'
            await receive()
        except BaseException:
          await send({'type': f'lifespan.{phase}.failed', 'message': traceback.format_exc()})
          raise
        await send({'type': 'lifespan.shutdown.complete'})

      # Route the HTTP request if the path is supported like /interactions otherwise it's a 404.
      case 'http':
        request = Request(self, scope, receive, send)
        if route := self.routes.get(request.path):
          await route(request)
        else:
          await request({'error': 'not found'}, HTTPStatus.NOT_FOUND_404)

      case 'websocket': # TODO: websocket type
        raise NotImplementedError

      case _:
        raise ValueError(f'unknown scope: {scope_type!r}')
