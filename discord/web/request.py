"""
request.py - Provides the API to interact with the request object.

Reading (one way):
  await request.headers() # returns headers
  await request.body() # returns body
  headers, body = await request.read_both() # shortcut to read both

Writing aka responding:
  await request() # bytes, str, dict, list, int, float, bool, Payload or None

Writing shortcuts:
  await request.text(str)
  await request.html(str)
  await request.css(str)
  await request.js(str)
  await request.xml(str)
  await request.json(obj) # not to be confused with reading body aka json.loads(await request.body())
  await request.png(bytes)
  await request.jpeg(bytes)
  await request.gif(bytes)
  await request.webp(bytes)
  await request.svg(str or bytes)
  await request.file(path) # content type is guessed from the extension
  await request.download(bytes, filename) # browser saves it as a file
  await request.redirect(url) # status 302
  await request.no_content() # status 204
"""

import logging
from ..rest import HTTPStatus
from ..models.params import Payload

lazy import json
lazy import asyncio
lazy import mimetypes
lazy from pathlib import Path
lazy from urllib.parse import quote

log = logging.getLogger(__name__)

MAX_BODY_SIZE = 1024 * 1024 # 1 MiB, can be configured in body()

class RequestError(Exception): # raised when the incoming request is bad, not the app's fault
  def __init__(self, status):
    super().__init__(status)
    self.status = status

class Request:
  def __init__(self, protocol):
    self.protocol = protocol
    self.app = protocol.app

    # Strings set after read_first_line is a success
    self.method = None
    self.path = None

    # Set when using read/respond operations
    self.is_headers_read = False
    self.is_body_read = False
    self.is_sent = False

    # Set by headers() for body() without caching headers
    self.content_length = 0
    self.has_transfer_encoding = False

  async def error(self, exception, status = HTTPStatus.INTERNAL_SERVER_ERROR_500):
    if not self.is_sent: # if they respond first then read later
      await self(status = status)
    raise exception

  # Reading:
  async def headers(self):
    if self.is_headers_read:
      raise ValueError('headers was already read')
    self.is_headers_read = True

    try:
      headers = await self.protocol.read_headers()
      try:
        self.content_length = int(headers.get('content-length', 0))
      except ValueError:
        raise RequestError(HTTPStatus.BAD_REQUEST_400) from None
      if self.content_length < 0:
        raise RequestError(HTTPStatus.BAD_REQUEST_400)
    except RequestError as e:
      await self.error(e, e.status)

    self.has_transfer_encoding = 'transfer-encoding' in headers
    return headers

  async def body(self, max_size = MAX_BODY_SIZE):
    if not self.is_headers_read: # if they don't need headers and just did .body() first
      await self.headers()
    if self.is_body_read:
      await self.error(ValueError('body was already read'))
    self.is_body_read = True

    if self.has_transfer_encoding: # TODO: support tranfer encoding
      await self.error(NotImplementedError('transfer-encoding not supported'), HTTPStatus.NOT_IMPLEMENTED_501)
    if self.content_length > max_size:
      await self.error(OverflowError('request body too large'), HTTPStatus.CONTENT_TOO_LARGE_413)

    try:
      return await self.protocol.read_body(self.content_length)
    except RequestError as e:
      await self.error(e, e.status)

  async def read_both(self):
    return await self.headers(), await self.body()

  # Writing shortcuts:
  async def text(self, text, status = HTTPStatus.OK_200, headers = None):
    await self(text, status, headers, 'text/plain')

  async def html(self, text, status = HTTPStatus.OK_200, headers = None):
    await self(text, status, headers, 'text/html')

  async def css(self, text, status = HTTPStatus.OK_200, headers = None):
    await self(text, status, headers, 'text/css')

  async def js(self, text, status = HTTPStatus.OK_200, headers = None):
    await self(text, status, headers, 'text/javascript')

  async def xml(self, text, status = HTTPStatus.OK_200, headers = None):
    await self(text, status, headers, 'application/xml')

  async def json(self, obj, status = HTTPStatus.OK_200, headers = None): # force json.dumps() on custom objects
    await self(json.dumps(obj).encode(), status, headers, 'application/json')

  async def png(self, data, status = HTTPStatus.OK_200, headers = None):
    await self(data, status, headers, 'image/png')

  async def jpeg(self, data, status = HTTPStatus.OK_200, headers = None):
    await self(data, status, headers, 'image/jpeg')

  async def gif(self, data, status = HTTPStatus.OK_200, headers = None):
    await self(data, status, headers, 'image/gif')

  async def webp(self, data, status = HTTPStatus.OK_200, headers = None):
    await self(data, status, headers, 'image/webp')

  async def svg(self, data, status = HTTPStatus.OK_200, headers = None):
    await self(data, status, headers, 'image/svg+xml')

  async def file(self, path, status = HTTPStatus.OK_200, headers = None):
    data = await asyncio.to_thread(Path(path).read_bytes)
    content_type = mimetypes.guess_type(str(path))[0] # not found is None, then as octet-stream
    await self(data, status, headers, content_type)

  async def redirect(self, url, status = HTTPStatus.FOUND_302, headers = None):
    headers = {**(headers or {})} # makes a copy
    headers['location'] = quote(url, safe = ":/?#[]@!$&'()*+,;=%")
    await self(status = status, headers = headers)

  async def download(self, data, filename, status = HTTPStatus.OK_200, headers = None):
    if (
      not filename.isascii() # non-ASCII chars (prefer ASCII-only file names)
      or not filename.isprintable() # unprintable chars like \n \r
      or '"' in filename # breaks the header
      or '\\' in filename # escapes char in header
    ):
      await self.error(ValueError(f'invalid filename: {filename!r}'))
    headers = {**(headers or {})}
    headers['content-disposition'] = f'attachment; filename="{filename}"'
    content_type = mimetypes.guess_type(filename)[0]
    await self(data, status, headers, content_type)

  async def status(self, status, headers = None):
    await self(status = status, headers = headers)

  async def no_content(self, headers = None):
    await self.status(HTTPStatus.NO_CONTENT_204, headers)

  # Writing:
  async def __call__(self, obj = None, status = HTTPStatus.OK_200, headers = None, content_type = None):
    if self.is_sent:
      raise RuntimeError('response was already sent')

    match obj:
      case Payload(): # internally Payload resolves to either json or multipart
        payload_type, body = obj.encode()
        content_type = content_type or payload_type
      case dict() | list() | int() | float(): # int() includes bool
        body = json.dumps(obj).encode()
        content_type = content_type or 'application/json'
      case str():
        body = obj.encode()
        content_type = content_type or 'text/plain'
      case bytes(): # content_type can be overridden at any time, for PNGs etc.
        body = obj
        content_type = content_type or 'application/octet-stream'
      case None:
        body = b''
      case _:
        await self.error(TypeError(f'unsupported response body: {type(obj).__name__}'))

    status = HTTPStatus(status)
    response = (
      f'HTTP/1.1 {status}\n'
      'connection: close\n' # TODO: try reuse connection
    ).encode()
    if content_type:
      response += b'content-type: ' + content_type.encode() + b'\n'

    # A 204 no content must not have a body, or content-length header.
    if status == HTTPStatus.NO_CONTENT_204:
      if body:
        await self.error(ValueError('204 is not expecting a body'))
    else:
      response += f'content-length: {len(body)}\n'.encode()

    if headers: # dict of {'key': 'value'}
      for key, value in headers.items():
        key = key.lower()
        if key in ('content-length', 'content-type', 'connection'):
          await self.error(ValueError(f'{key} cannot be set in headers'))
        response += f'{key}: {value}\n'.encode()

    response += b'\n' + body

    self.is_sent = True

    await self.protocol.write(response)
    self.protocol.transport.close()

    log.info(f'{self.method} {self.path} {status}')
