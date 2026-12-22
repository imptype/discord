"""
request.py - Provides the API to interact with the request object.

Reading (one way):
  await request.headers() # returns headers
  await request.body() # returns body
  headers, body = await request.read_both() # shortcut to read both

Writing aka responding:
  await request() # bytes
"""

import logging
from ..models.params import Payload

lazy import asyncio
lazy from ..deps import orjson
lazy from ..rest import HTTPStatus

MAX_HEADERS_SIZE = 4 * 1024 # 4 KiB
MAX_BODY_SIZE = 1024 * 1024 # 1 MiB
READ_HEADERS_TIMEOUT = 1 # seconds
READ_BODY_TIMEOUT = 3 # seconds
WRITE_TIMEOUT = 10 # seconds

log = logging.getLogger(__name__)

class Request:
  def __init__(self, app, method, path, reader, writer):
    self.app = app
    self.method = method
    self.path = path
    self.reader = reader
    self.writer = writer

    # Set when using read/respond operations
    self.is_headers_read = False
    self.is_body_read = False
    self.is_sent = False

    # Set by headers() for body() without caching headers
    self.content_length = 0
    self.has_transfer_encoding = False

  async def error(self, exception, status):
    if not self.is_sent: # if they respond first then read later
      await self(status = status)
    raise exception

  async def headers(self, max_size = MAX_HEADERS_SIZE, timeout = READ_HEADERS_TIMEOUT):
    if self.is_headers_read:
      raise ValueError('headers was already read')
    self.is_headers_read = True

    headers = {}
    size = 0
    try:
      async with asyncio.timeout(timeout):
        while True:
          if not (line := await self.reader.readline()): # b'Content-Type: application/json\n' or \r\n
            raise ConnectionError('client closed while reading headers')
          if (size := size + len(line)) > max_size:
            await self.error(OverflowError('headers too large'), HTTPStatus.REQUEST_HEADER_FIELDS_TOO_LARGE_431)
          if line in (b'\n', b'\r\n'): # blank line marks end of headers
            break
          k, v = line.decode().split(':', 1) # [b'Content-Type', ' application/json\n']
          headers[k.lower()] = v.strip() # {'content-type': 'application/json'}
        self.content_length = int(headers.get('content-length', 0))
    except TimeoutError as e:
      await self.error(e, HTTPStatus.REQUEST_TIMEOUT_408)
    except ValueError as e:
      await self.error(e, HTTPStatus.BAD_REQUEST_400)

    self.has_transfer_encoding = 'transfer-encoding' in headers
    return headers

  async def body(self, max_size = MAX_BODY_SIZE, timeout = READ_BODY_TIMEOUT):
    if not self.is_headers_read: # if they don't need headers and just do .body() first
      await self.headers()
    if self.is_body_read:
      await self.error(ValueError('body was already read'), HTTPStatus.INTERNAL_SERVER_ERROR_500)
    self.is_body_read = True

    if self.has_transfer_encoding: # TODO: support tranfer encoding
      await self.error(NotImplementedError('transfer-encoding not supported'), HTTPStatus.NOT_IMPLEMENTED_501)
    if self.content_length > max_size:
      await self.error(OverflowError('request body too large'), HTTPStatus.CONTENT_TOO_LARGE_413)

    try:
      async with asyncio.timeout(timeout):
        return await self.reader.readexactly(self.content_length)
    except TimeoutError as e:
      await self.error(e, HTTPStatus.REQUEST_TIMEOUT_408)
    except EOFError as e:
      await self.error(e, HTTPStatus.BAD_REQUEST_400)

  async def read_both(self):
    return await self.headers(), await self.body()

  async def __call__(self, obj = None, status = 200, headers = None, content_type = None):
    if self.is_sent:
      raise RuntimeError('response was already sent')

    match obj:
      case Payload(): # internally Payload resolves to either json or multipart
        payload_type, body = obj.encode()
        content_type = content_type or payload_type
      case dict() | list():
        body = orjson.dumps(obj)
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
        await self.error(TypeError(f'unsupported response body: {type(obj).__name__}'), HTTPStatus.INTERNAL_SERVER_ERROR_500)

    status = HTTPStatus(status)
    response = (
      f'HTTP/1.1 {status}\n'
      'connection: close\n' # TODO: try reuse connection
      f'content-length: {len(body)}\n'
    ).encode()
    if content_type:
      response += b'content-type: ' + content_type.encode() + b'\n'

    if headers: # dict or [[key, val]] of str or bytes
      if isinstance(headers, dict):
        headers = headers.items()
      for key, value in headers:
        if isinstance(key, str):
          key = key.encode()
        if isinstance(value, str):
          value = value.encode()
        response += key.lower() + b': ' + value + b'\n'

    response += b'\n' + body

    self.is_sent = True
    self.writer.write(response)

    try:
      async with asyncio.timeout(WRITE_TIMEOUT):
        await self.writer.drain()
    except TimeoutError:
      self.writer.transport.abort()
      raise ConnectionError('client stopped reading') from None
    self.writer.close()

    log.info(f'{self.method} {self.path} {status}')
