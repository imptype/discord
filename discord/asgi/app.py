import logging
from ..core import AppBase
from ..models.params import Payload
from .server import serve
from .handler import handler

lazy import asyncio
lazy from ..deps import nacl, orjson
lazy from ..rest import HTTPStatus

log = logging.getLogger(__name__)

class App(AppBase):
  def __init__(self, public_key = None, token = None, application_id = None, reload = False, ipc = None):
    if not public_key and not token:
      raise ValueError('Expecting at least a public_key or a token param (which fetches public_key internally)')
    super().__init__(token, application_id, reload, ipc = ipc)
    self.verify_key = nacl.signing.VerifyKey(bytes.fromhex(public_key)) if public_key else None # None = fetched on startup
    self.pending_interactions = {} # {interaction id: (response_future, response_ack_future)}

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

  async def run_lifespan(self, receive, send): # used when running with uvicorn, etc.
    while True:
      event = await receive()
      if event['type'] == 'lifespan.startup':
        try:
          await self.startup_lifespans()
        except Exception as e:
          await self.shutdown_lifespans()
          return await send({'type': 'lifespan.startup.failed', 'message': str(e)})
        await send({'type': 'lifespan.startup.complete'})
      elif event['type'] == 'lifespan.shutdown':
        await self.shutdown_lifespans()
        await send({'type': 'lifespan.shutdown.complete'})
        return

  async def respond(self, send, status, obj = None): # obj is a Payload (json or multipart), or a plain dict or None
    if isinstance(obj, Payload):
      content_type, body = obj.encode()
    else:
      content_type = 'application/json'
      body = orjson.dumps(obj) if obj else b''
    await send({'type': 'http.response.start', 'status': status,
      'headers': [
        (b'content-type', content_type.encode()),
        (b'content-length', str(len(body)).encode())
      ]})
    await send({'type': 'http.response.body', 'body': body})

  async def __call__(self, scope, receive, send):
    if scope['type'] == 'lifespan':
      return await self.run_lifespan(receive, send)
    if scope['type'] != 'http':
      return
    if scope['path'] != '/interactions' or scope['method'] != 'POST':
      return await self.respond(send, HTTPStatus.NOT_FOUND_404, {'error': 'not found'})
    if self.verify_key is None: # the public key is fetched on startup, so the lifespan never ran
      log.error('the public key is not loaded yet, was the app startup (lifespan) skipped?')
      return await self.respond(send, HTTPStatus.INTERNAL_SERVER_ERROR_500, {'error': 'app not started'})

    body = b''
    while True: # TODO: add security
      event = await receive()
      body += event.get('body', b'')
      if not event.get('more_body'):
        break

    headers = {k.decode().lower(): v.decode() for k, v in scope['headers']}
    try:
      self.verify_key.verify(headers.get('x-signature-timestamp', '').encode() + body,
        bytes.fromhex(headers.get('x-signature-ed25519', '')))
    except nacl.exceptions.BadSignatureError, ValueError:
      return await self.respond(send, HTTPStatus.UNAUTHORIZED_401, {'error': 'invalid signature'})

    payload = orjson.loads(body)
    response_ack_future = asyncio.get_running_loop().create_future()
    try:
      status, body = await handler(self, payload, response_ack_future)
      await self.respond(send, status, body)
    finally:
      if not response_ack_future.done():
        response_ack_future.set_result(None)
