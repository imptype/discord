import logging
from ..ext import RouteMixin
from ..core import AppBase
from .server import serve
from .interactions import interactions

lazy import asyncio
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

  async def on_request(self, request):

    # 1. Route the request otherwise it's a 404
    try:
      if route := self.routes.get(request.path):
        await route(request)
      else:
        await request({'error': 'not found'}, HTTPStatus.NOT_FOUND_404)

    # 2. Log unhandled exception or forgot to respond
    except Exception:
      log.exception(f'{request.method} {request.path} failed')
    else:
      if not request.is_sent:
        log.error(f'{request.method} {request.path} forgot to respond')
    if not request.is_sent:
      await request({'error': 'internal server error'}, HTTPStatus.INTERNAL_SERVER_ERROR_500)
