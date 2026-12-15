# This file was 100% AI-assisted (See the `AI_DISCLOSURE.md` file for more information).
"""
aiohttp.py - A small built-in version of aiohttp when the package is not found.
"""

from enum import IntEnum
from contextlib import asynccontextmanager
from ..abc import __title__

lazy import os
lazy import ssl
lazy import sys
lazy import base64
lazy import asyncio
lazy import hashlib
lazy from types import SimpleNamespace
lazy from urllib.parse import quote, urlencode, urlsplit

DEFAULT_TIMEOUT = 300 # total request timeout, same as aiohttp
CONNECT_TIMEOUT = 30 # websocket connect + handshake
CLOSE_TIMEOUT = 10 # websocket close wait
KEEPALIVE_TIMEOUT = 15 # idle pooled connections expire after this
MAX_CONNECTIONS = 100
MAX_MESSAGE_SIZE = 4 * 1024 * 1024 # incoming websocket message limit, same as aiohttp
INLINE_LIMIT = 65536 # bodies smaller than this are sent together with the headers
USER_AGENT = f'Python/{sys.version_info.major}.{sys.version_info.minor} {__title__}-builtin-aiohttp'
IDEMPOTENT_METHODS = {'GET', 'HEAD', 'OPTIONS', 'PUT', 'DELETE'}
BODY_METHODS = {'POST', 'PUT', 'PATCH'}
PATH_SAFE = "/:@!$&'()*+,;=-._~%" # keeps % so encoded paths aren't doubled
WS_GUID = b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
WS_NO_STATUS = 1005
WS_CLOSED_ABNORMALLY = 1006
WS_MESSAGE_TOO_BIG = 1009

SSL_CONTEXT = None

def get_ssl_context():
  global SSL_CONTEXT
  if SSL_CONTEXT is None:
    SSL_CONTEXT = ssl.create_default_context()
  return SSL_CONTEXT

class WSMsgType(IntEnum):
  TEXT = 1
  BINARY = 2

class ClientError(Exception):
  pass

class ClientOSError(ClientError, OSError): # keeps the errno
  pass

class ServerDisconnectedError(ClientError): # not an OSError, so it is never retried
  pass

class ClientPayloadError(ClientError):
  pass

class MessageTooBig(Exception):
  pass

class Stale(Exception): # a pooled connection died before any response byte
  def __init__(self, error):
    super().__init__(error)
    self.error = error

class ClientTimeout:
  def __init__(self, total = None):
    self.total = total

class Headers: # case-insensitive
  def __init__(self, items):
    self.items = items

  def get(self, key, default = None):
    return self.items.get(key.lower(), default)

  def __getitem__(self, key):
    return self.items[key.lower()]

  def __contains__(self, key):
    return key.lower() in self.items

class ClientResponse:
  def __init__(self, status, headers, body):
    self.status = status
    self.headers = headers
    self.body = body

  async def read(self):
    return self.body

def check_header(name, value): # CR/LF would allow header injection
  for text in (str(name), str(value)):
    if '\r' in text or '\n' in text:
      raise ValueError(f'newline or carriage return in HTTP header: {name!r}')

def build_head(method, parts, headers, size, params = None):
  for name, value in headers.items():
    check_header(name, value)
  query = parts.query
  if params:
    encoded = urlencode(params, doseq = True, quote_via = quote)
    query = f'{query}&{encoded}' if query else encoded
  path = quote(parts.path or '/', safe = PATH_SAFE) + (f'?{query}' if query else '')
  names = {name.lower() for name in headers}
  lines = [f'{method} {path} HTTP/1.1', f'Host: {parts.netloc}']
  if 'user-agent' not in names:
    lines.append(f'User-Agent: {USER_AGENT}')
  if 'accept-encoding' not in names:
    lines.append('Accept-Encoding: identity')
  lines.extend(f'{name}: {value}' for name, value in headers.items())
  if size or method in BODY_METHODS:
    lines.append(f'Content-Length: {size}')
  return ('\r\n'.join(lines) + '\r\n\r\n').encode()

async def open_connection(host, port, secure):
  return await asyncio.open_connection(host, port, ssl = get_ssl_context() if secure else None)

async def read_head(reader):
  try:
    raw = await reader.readuntil(b'\r\n\r\n')
  except asyncio.LimitOverrunError as error:
    raise ClientPayloadError('response headers are too large') from error
  status_line, _, block = raw.decode('latin-1').partition('\r\n')
  version, _, rest = status_line.partition(' ')
  try:
    status = int(rest.split(' ', 1)[0])
  except ValueError as error:
    raise ClientPayloadError(f'invalid status line: {status_line!r}') from error
  items = {}
  for line in block.split('\r\n'):
    name, separator, value = line.partition(':')
    if separator:
      items[name.strip().lower()] = value.strip()
  return status, Headers(items), version

async def read_chunked(reader):
  body = bytearray()
  while True:
    line = await reader.readline()
    if not line.endswith(b'\n'):
      raise asyncio.IncompleteReadError(line, None)
    size = int(line.split(b';')[0], 16)
    if not size:
      while (await reader.readline()).strip(): # trailers
        pass
      return bytes(body)
    body += await reader.readexactly(size)
    await reader.readexactly(2)

async def read_body(reader, method, status, headers): # -> body, is the connection reusable
  if method == 'HEAD' or status in (204, 304) or 100 <= status < 200:
    return b'', True
  if 'chunked' in headers.get('transfer-encoding', '').lower():
    return await read_chunked(reader), True
  if (length := headers.get('content-length')) is not None:
    return await reader.readexactly(int(length)), True
  return await reader.read(), False

async def exchange(reader, writer, method, head, data, reused):
  try:
    if len(data) < INLINE_LIMIT:
      writer.write(head + data)
    else:
      writer.write(head)
      writer.write(data)
    await writer.drain()
    status, headers, version = await read_head(reader)
  except asyncio.IncompleteReadError as error:
    exc = ServerDisconnectedError('server disconnected')
    if reused and not error.partial:
      raise Stale(exc) from error
    raise exc from error
  except ConnectionError as error:
    exc = ClientOSError(*error.args)
    if reused:
      raise Stale(exc) from error
    raise exc from error
  try:
    body, reusable = await read_body(reader, method, status, headers)
  except (asyncio.IncompleteReadError, ValueError) as error:
    raise ClientPayloadError('response payload is not completed') from error
  reusable = reusable and version == 'HTTP/1.1' and 'close' not in headers.get('connection', '').lower()
  return status, headers, body, reusable

def accept_key(key):
  return base64.b64encode(hashlib.sha1(key + WS_GUID).digest()).decode()

class ClientWebSocketResponse:
  def __init__(self, reader, writer):
    self.reader = reader
    self.writer = writer
    self.close_code = None
    self.sent_close = False
    self.is_reading = False # __anext__ owns the reader, close() must not read too

  async def send_frame(self, opcode, payload):
    if self.writer.is_closing():
      raise ConnectionResetError('cannot write to a closing websocket')
    size = len(payload)
    if size < 126:
      length = bytes([128 | size])
    elif size < 65536:
      length = bytes([128 | 126]) + size.to_bytes(2)
    else:
      length = bytes([128 | 127]) + size.to_bytes(8)
    mask = os.urandom(4)
    masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    self.writer.write(bytes([128 | opcode]) + length + mask + masked)
    await self.writer.drain()

  async def send_str(self, data):
    await self.send_frame(1, data.encode())

  async def read_frame(self, limit = MAX_MESSAGE_SIZE):
    first, second = await self.reader.readexactly(2)
    size = second & 127
    if size == 126:
      size = int.from_bytes(await self.reader.readexactly(2))
    elif size == 127:
      size = int.from_bytes(await self.reader.readexactly(8))
    if size > limit:
      raise MessageTooBig(size)
    return first, await self.reader.readexactly(size)

  async def close(self, *, code = 1000):
    if self.close_code is None: # the server's code wins if it closed first
      self.close_code = code
    if self.writer.is_closing():
      return
    try:
      if not self.sent_close:
        self.sent_close = True
        await self.send_frame(8, code.to_bytes(2))
      if self.is_reading: # the reader sees the reply, the timer covers a silent server
        asyncio.get_running_loop().call_later(CLOSE_TIMEOUT, self.writer.close)
        return
      async with asyncio.timeout(CLOSE_TIMEOUT):
        while (await self.read_frame())[0] & 15 != 8:
          pass
    except (OSError, asyncio.IncompleteReadError, MessageTooBig):
      pass
    self.writer.close()

  def __aiter__(self):
    return self

  async def __anext__(self):
    data = b''
    kind = None
    self.is_reading = True
    try:
      while True:
        first, payload = await self.read_frame(MAX_MESSAGE_SIZE - len(data))
        opcode = first & 15
        if opcode == 8:
          if self.close_code is None:
            self.close_code = int.from_bytes(payload[:2]) if len(payload) >= 2 else WS_NO_STATUS
          break
        if opcode == 9:
          await self.send_frame(10, payload)
        elif opcode in (0, 1, 2): # continuation, text, binary
          if opcode:
            kind = WSMsgType.TEXT if opcode == 1 else WSMsgType.BINARY
          data += payload
          if first & 128:
            return SimpleNamespace(type = kind, data = data.decode() if kind == WSMsgType.TEXT else data)
    except MessageTooBig:
      self.close_code = WS_MESSAGE_TOO_BIG
      await self.close(code = WS_MESSAGE_TOO_BIG)
    except (OSError, asyncio.IncompleteReadError): # an abrupt drop ends the loop, like aiohttp
      if self.close_code is None:
        self.close_code = WS_CLOSED_ABNORMALLY
    finally:
      self.is_reading = False
    raise StopAsyncIteration

class ClientSession:
  def __init__(self):
    self.idle = {} # {(host, port, secure): [(reader, writer, idle since)]}
    self.limit = asyncio.Semaphore(MAX_CONNECTIONS)
    self.cleanup_handle = None
    self.closed = False

  async def acquire(self, key, fresh = False): # -> reader, writer, was it reused
    pool = self.idle.get(key, [])
    now = asyncio.get_running_loop().time()
    while pool and not fresh:
      reader, writer, since = pool.pop()
      if now - since < KEEPALIVE_TIMEOUT and not writer.is_closing() and not reader.at_eof():
        return reader, writer, True
      writer.close()
    reader, writer = await open_connection(*key)
    return reader, writer, False

  def release(self, key, reader, writer):
    if self.closed:
      writer.close()
      return
    loop = asyncio.get_running_loop()
    self.idle.setdefault(key, []).append((reader, writer, loop.time()))
    if self.cleanup_handle is None:
      self.cleanup_handle = loop.call_later(KEEPALIVE_TIMEOUT, self.cleanup)

  def cleanup(self): # closes expired idle connections, re-arms while any are left
    self.cleanup_handle = None
    now = asyncio.get_running_loop().time()
    for key, pool in list(self.idle.items()):
      alive = []
      for reader, writer, since in pool:
        if now - since < KEEPALIVE_TIMEOUT and not writer.is_closing():
          alive.append((reader, writer, since))
        else:
          writer.close()
      if alive:
        self.idle[key] = alive
      else:
        del self.idle[key]
    if self.idle and not self.closed:
      self.cleanup_handle = asyncio.get_running_loop().call_later(KEEPALIVE_TIMEOUT, self.cleanup)

  async def fetch(self, method, url, headers, data, params):
    parts = urlsplit(url)
    secure = parts.scheme == 'https'
    key = (parts.hostname, parts.port or (443 if secure else 80), secure)
    head = build_head(method, parts, headers, len(data), params)
    retryable = method in IDEMPOTENT_METHODS
    for attempt in range(2):
      writer = None
      keep = False
      try:
        reader, writer, reused = await self.acquire(key, fresh = attempt > 0)
        status, response_headers, body, keep = await exchange(reader, writer, method, head, data, reused)
        return ClientResponse(status, response_headers, body)
      except Stale as stale:
        if retryable and attempt == 0:
          continue
        raise stale.error from None
      except (ClientError, TimeoutError):
        raise
      except OSError as error:
        raise ClientOSError(*error.args) from error
      finally:
        if writer is not None:
          if keep:
            self.release(key, reader, writer)
          else:
            writer.close()

  @asynccontextmanager
  async def request(self, method, url, *, params = None, headers = None, data = None, timeout = None):
    total = timeout.total if timeout else DEFAULT_TIMEOUT
    async with asyncio.timeout(total):
      async with self.limit:
        response = await self.fetch(method, url, headers or {}, data or b'', params)
    yield response

  async def ws_connect(self, url, *, headers = None):
    parts = urlsplit(url)
    secure = parts.scheme in ('https', 'wss')
    key = base64.b64encode(os.urandom(16))
    head = build_head('GET', parts, {
      **(headers or {}),
      'Connection': 'Upgrade',
      'Upgrade': 'websocket',
      'Sec-WebSocket-Key': key.decode(),
      'Sec-WebSocket-Version': '13'
    }, 0)
    writer = None
    try:
      async with asyncio.timeout(CONNECT_TIMEOUT):
        try:
          reader, writer = await open_connection(parts.hostname, parts.port or (443 if secure else 80), secure)
          writer.write(head)
          await writer.drain()
          status, response_headers, _ = await read_head(reader)
        except asyncio.IncompleteReadError as error:
          raise ServerDisconnectedError('server disconnected') from error
        except OSError as error:
          raise ClientOSError(*error.args) from error
      if status != 101:
        raise ClientError(f'websocket handshake failed with status {status}')
      if response_headers.get('sec-websocket-accept') != accept_key(key):
        raise ClientError('websocket handshake failed: invalid Sec-WebSocket-Accept')
      response = ClientWebSocketResponse(reader, writer)
      writer = None # the response owns it now
      return response
    finally:
      if writer is not None:
        writer.close()

  async def close(self):
    self.closed = True
    if self.cleanup_handle:
      self.cleanup_handle.cancel()
      self.cleanup_handle = None
    for pool in self.idle.values():
      for _, writer, _ in pool:
        writer.close()
    self.idle.clear()
