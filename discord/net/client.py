# This file was 80% AI-assisted-PC (See the `AI_DISCLOSURE.md` file for more information).
"""
client.py - Minimal implementation for outgoing HTTP/1.1 requests and websocket support.

Expecting this format:
```
HTTP/1.1 200 OK
content-type: application/json
content-length: 10

{"type":1}
```

Usage:
```
async with HTTPClient() as client:
  async with client.request('GET', 'https://example.com') as response:
    headers, body = await response.read_both()

  async with client.websocket('wss://example.com/socket') as websocket:
    async for message in websocket: # str for text, bytes for binary
      ...
```
"""
import asyncio
from enum import IntEnum
from ..abc import LoopMixin

lazy import os
lazy import base64
lazy import hashlib
lazy from typing import cast
lazy from urllib.parse import quote, urlsplit

MAX_FIRST_LINE_SIZE = 1024 # 1 KiB, these are approximate
MAX_HEADERS_SIZE = 64 * 1024 # 64 KiB
KEEPALIVE_TIMEOUT = 15 # seconds (for requests to be reused)
REQUEST_TIMEOUT = 60 # seconds (to make the request)
WEBSOCKET_CONNECT_TIMEOUT = 30 # seconds (for websocket to connect + handshake)
WEBSOCKET_CLOSE_TIMEOUT = 10 # seconds (websocket give up trying to close gracefully)
PATH_SAFE = "/:@!$&'()*+,;=-._~%" # keeps % so encoded URLs aren't encoded twice
QUERY_SAFE = PATH_SAFE + '?'
SCHEMES = {'http': (80, False), 'https': (443, True), 'ws': (80, False), 'wss': (443, True)}
WS_GUID = b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11'

class WSOpcode(IntEnum):
  TEXT = 1
  BINARY = 2
  CLOSE = 8
  PING = 9
  PONG = 10

class HTTPClientConnection(asyncio.Protocol):
  def __init__(self, http):
    self.http = http
    self.buffer = bytearray()
    self.transport = cast(asyncio.Transport, None)
    self.read_future = None
    self.read_lock = asyncio.Lock() # websocket iteration and close() both read
    self.can_write = asyncio.Event() # many tasks can wait on this
    self.can_write.set()
    self.error = None
    self.is_connection_lost = False
    self.expiry = None # timer that closes it while idle
    self.keep_alive = True # False once it can't be reused

  # Asyncio callbacks:
  def connection_made(self, transport):
    self.transport = transport

  def data_received(self, data):
    self.buffer += data
    self.transport.pause_reading()
    self.wake_waiter(self.read_future)

  def connection_lost(self, exc):
    self.error = exc
    self.is_connection_lost = True
    self.can_write.set()
    self.wake_waiter(self.read_future)

  def pause_writing(self):
    self.can_write.clear()

  def resume_writing(self):
    self.can_write.set()

  # Helpers:
  def wake_waiter(self, future):
    if future and not future.done():
      future.set_result(None)

  def disconnected(self): # keeps the errno, so callers can tell a reset apart
    number = getattr(self.error, 'errno', None)
    args = (number, 'server disconnected') if number else ('server disconnected',)
    return ConnectionResetError(*args)

  def take(self, size):
    data = bytes(self.buffer[:size])
    del self.buffer[:size]
    return data

  async def read_until(self, check, max_size = None):
    while not check():
      if max_size and len(self.buffer) > max_size:
        raise ValueError('response line or headers too large')
      if self.is_connection_lost:
        raise self.disconnected() from self.error
      self.read_future = self.http.loop.create_future()
      self.transport.resume_reading()
      await self.read_future

  async def read_line(self): # -> line without the \r\n
    await self.read_until(lambda: b'\r\n' in self.buffer, MAX_FIRST_LINE_SIZE)
    return self.take(self.buffer.find(b'\r\n') + 2)[:-2]

  async def parse_first_line(self): # -> version, status
    await self.read_until(lambda: b'\r\n' in self.buffer, MAX_FIRST_LINE_SIZE)
    # leaves the \r\n, because for no headers \r\n\r\n would start on the first line
    version, status = self.take(self.buffer.find(b'\r\n')).decode('latin-1').split()[:2]
    return version, int(status)

  # Public API:
  async def read_headers(self):
    await self.read_until(lambda: b'\r\n\r\n' in self.buffer, MAX_HEADERS_SIZE)
    data = self.take(self.buffer.find(b'\r\n\r\n') + 4)

    headers = {}
    for line in data.decode('latin-1').split('\r\n')[1:-2]: # trim the empty ends
      name, value = line.split(':', 1)
      name, value = name.lower(), value.strip()
      headers[name] = f'{headers[name]}, {value}' if name in headers else value
    return headers

  async def read_body(self, length): # length None means until the server closes
    if length is not None:
      await self.read_until(lambda: len(self.buffer) >= length)
      return self.take(length)

    # no length given, the body ends when the server closes
    await self.read_until(lambda: self.is_connection_lost)
    if self.error:
      raise self.disconnected() from self.error
    return self.take(len(self.buffer))

  async def read_chunked_body(self):
    body = bytearray()
    # each chunk is a hex size line, the data, then \r\n. size 0 is the last one
    while size := int((await self.read_line()).split(b';')[0], 16):
      if size < 0:
        raise ValueError('negative chunk size')
      await self.read_until(lambda size = size: len(self.buffer) >= size + 2)
      body += self.take(size)
      if self.take(2) != b'\r\n':
        raise ValueError('bad chunk ending')
    while await self.read_line(): # skip trailers, up to the empty line
      pass
    return bytes(body)

  async def read_frame(self): # -> first byte, payload
    async with self.read_lock:
      await self.read_until(lambda: len(self.buffer) >= 2)
      first, second = self.take(2)
      size = second & 127
      if size > 125:
        width = 2 if size == 126 else 8
        await self.read_until(lambda: len(self.buffer) >= width)
        size = int.from_bytes(self.take(width))
      await self.read_until(lambda: len(self.buffer) >= size)
      return first, self.take(size)

  async def write(self, data):
    if self.transport.is_closing():
      raise ConnectionResetError('connection is closing')
    self.transport.write(data)
    await self.can_write.wait()
    if self.is_connection_lost:
      raise self.disconnected() from self.error

class Response:
  def __init__(self, http, method, host, port, ssl, data, timeout):
    self.http = http
    self.loop = http.loop
    self.method = method
    self.host = host
    self.port = port
    self.ssl = ssl
    self.data = data
    self.timeout = timeout
    self.deadline = None
    self.connection = None # None before sending and once released
    self.status = None
    self.content_length = None
    self.is_chunked = False
    self.is_headers_read = False
    self.is_body_read = False

  async def read(self, want_body): # -> body if wanted, else headers
    if self.is_body_read if want_body else self.is_headers_read:
      raise RuntimeError(f'{'body' if want_body else 'headers'} already read')
    if not self.connection:
      raise ConnectionError('response is closed')
    try:
      async with asyncio.timeout_at(self.deadline):
        if not self.is_headers_read:
          headers = await self.connection.read_headers()
          if 'close' in headers.get('connection', '').lower():
            self.connection.keep_alive = False
          if self.method == 'HEAD' or self.status in (204, 304): # never has a body
            self.content_length = 0
          elif 'chunked' in headers.get('transfer-encoding', '').lower():
            self.is_chunked = True
          elif 'content-length' in headers:
            self.content_length = int(headers['content-length'])
          else:
            self.connection.keep_alive = False
          self.is_headers_read = True
        if not want_body:
          return headers
        if self.is_chunked:
          body = await self.connection.read_chunked_body()
        else:
          body = await self.connection.read_body(self.content_length)
    except BaseException as error: # including cancels, the connection is half read
      self.release()
      if isinstance(error, ValueError):
        raise ConnectionError('invalid response') from error
      raise
    self.is_body_read = True
    self.release()
    return body

  async def headers(self):
    return await self.read(False)

  async def body(self):
    return await self.read(True)

  async def read_both(self):
    return await self.headers(), await self.body()

  def release(self): # pools the connection if it was fully read, else closes it
    connection = self.connection
    if not connection:
      return
    self.connection = None
    self.http.active.discard(connection)
    if not (connection.keep_alive and self.is_body_read) or self.http.is_closed or connection.transport.is_closing():
      connection.transport.close()
      return
    connection.expiry = self.http.loop.call_later(KEEPALIVE_TIMEOUT, lambda: connection.transport.close())
    connection.transport.resume_reading() # so we notice if the server closes it
    self.http.idle.setdefault((self.host, self.port, self.ssl), []).append(connection)

  async def __aenter__(self): # sends the request and reads the first line only
    self.deadline = None if self.timeout is None else self.http.loop.time() + self.timeout
    async with asyncio.timeout_at(self.deadline):
      if self.http.is_closed:
        raise RuntimeError('HTTPClient is closed')

      # take an idle connection, or open one
      pool = self.http.idle.get((self.host, self.port, self.ssl), [])
      while pool:
        connection = pool.pop()
        connection.expiry.cancel()
        if not (connection.is_connection_lost or connection.transport.is_closing() or connection.buffer):
          break
        connection.transport.close()
      else:
        transport, connection = await self.http.loop.create_connection(lambda: HTTPClientConnection(self.http), self.host, self.port, ssl = self.ssl)

      self.http.active.add(connection)
      try:
        await connection.write(self.data)
        version, status = await connection.parse_first_line()
        while 100 <= status < 200: # skip interim responses
          await connection.read_headers()
          version, status = await connection.parse_first_line()
        if version != 'HTTP/1.1':
          raise NotImplementedError(f'unsupported version: {version}')
      except BaseException as error:
        self.http.active.discard(connection)
        connection.transport.close()
        if isinstance(error, ValueError):
          raise ConnectionError('invalid response') from error
        raise
      self.connection, self.status = connection, status
      return self

  async def __aexit__(self, exc_type, exc, traceback): # flushes what is unread, so the connection can be reused
    try:
      if not exc_type: # don't flush while an error is propagating
        if self.connection and not self.is_headers_read:
          await self.headers()
        if self.connection and self.connection.keep_alive:
          await self.body()
    except OSError:
      pass # nothing wanted this data
    finally:
      self.release()

class WebSocket:
  def __init__(self, http, host, port, ssl, data, key, timeout):
    self.http = http
    self.host = host
    self.port = port
    self.ssl = ssl
    self.data = data
    self.key = key
    self.timeout = timeout
    self.connection = cast(HTTPClientConnection, None) # set in __aenter__
    self.close_code = None
    self.is_closing = False

  async def send_frame(self, opcode, payload):
    size = len(payload)
    if size < 126:
      length = bytes([128 | size])
    elif size < 65536:
      length = bytes([254]) + size.to_bytes(2)
    else:
      length = bytes([255]) + size.to_bytes(8)
    mask = os.urandom(4)
    repeated = (mask * (size // 4 + 1))[:size]
    masked = (int.from_bytes(payload) ^ int.from_bytes(repeated)).to_bytes(size)
    await self.connection.write(bytes([128 | opcode]) + length + mask + masked)

  async def send_str(self, text):
    if self.is_closing:
      raise ConnectionResetError('websocket is closing')
    await self.send_frame(WSOpcode.TEXT, text.encode())

  async def send_bytes(self, data):
    if self.is_closing:
      raise ConnectionResetError('websocket is closing')
    await self.send_frame(WSOpcode.BINARY, data)

  async def close(self, code = 1000):
    if self.close_code is None:
      self.close_code = code
    transport = self.connection.transport
    if self.is_closing or transport.is_closing():
      return
    self.is_closing = True
    self.http.loop.call_later(WEBSOCKET_CLOSE_TIMEOUT, transport.abort) # if no reply
    try:
      await self.send_frame(WSOpcode.CLOSE, code.to_bytes(2))
      if not self.connection.read_lock.locked(): # nobody is iterating, so wait for the reply here
        while (await self.connection.read_frame())[0] & 15 != WSOpcode.CLOSE:
          pass
        transport.close()
    except (OSError, ValueError):
      transport.abort()

  async def __aenter__(self):
    if self.http.is_closed:
      raise RuntimeError('HTTPClient is closed')
    async with asyncio.timeout(self.timeout):
      transport, connection = await self.http.loop.create_connection(lambda: HTTPClientConnection(self.http), self.host, self.port, ssl = self.ssl)
      try:
        await connection.write(self.data)
        version, status = await connection.parse_first_line()
        headers = await connection.read_headers()
        accept = base64.b64encode(hashlib.sha1(self.key + WS_GUID).digest()).decode()
        if status != 101 or headers.get('sec-websocket-accept') != accept:
          raise ConnectionError(f'websocket handshake failed with status {status}')
      except BaseException as error:
        connection.transport.close()
        if isinstance(error, ValueError):
          raise ConnectionError('websocket handshake failed') from error
        raise
    self.connection = connection
    self.http.websockets = {ws for ws in self.http.websockets if not ws.connection.is_connection_lost}
    self.http.websockets.add(self)
    return self

  async def __aiter__(self): # yields messages until closed
    message = bytearray()
    kind = WSOpcode.TEXT
    try:
      while True:
        first, payload = await self.connection.read_frame()
        is_final, opcode = first & 128, first & 15
        if opcode == WSOpcode.CLOSE:
          if self.close_code is None:
            self.close_code = int.from_bytes(payload[:2]) if payload else 1005
          if not self.is_closing:
            self.is_closing = True
            await self.send_frame(WSOpcode.CLOSE, payload[:2])
          break
        if opcode == WSOpcode.PING:
          await self.send_frame(WSOpcode.PONG, payload)
        elif opcode < 8: # text, binary or continuation
          kind = opcode or kind
          message += payload
          if is_final:
            data = bytes(message)
            message.clear()
            yield data.decode() if kind == WSOpcode.TEXT else data
    except (OSError, ValueError): # dropped or bad data
      if self.close_code is None:
        self.close_code = 1006
    self.connection.transport.close()

  async def __aexit__(self, *exc_info):
    await self.close()

class HTTPClient(LoopMixin):
  def __init__(self):
    super().__init__()

    # Allows for http = HTTPClient() syntax, it automatically sets the .loop attribute if it's in an
    # async context already, otherwise it expects .loop to be set later (like via LifespanMixin.__aenter__)
    try:
      self.loop = asyncio.get_running_loop()
    except RuntimeError:
      pass

    self.idle = {} # {(host, port, ssl): [connection]}
    self.active = set() # connections with a request in flight
    self.websockets = set()
    self.is_closed = False

  def request(self, method, url, headers = None, body = None, timeout = REQUEST_TIMEOUT):
    method, body = method.upper(), body or b''

    parts = urlsplit(url)
    if parts.scheme not in SCHEMES or not parts.hostname:
      raise ValueError(f'invalid URL: {url!r}')
    default_port, ssl = SCHEMES[parts.scheme]
    host, port = parts.hostname, parts.port or default_port
    path = quote(parts.path or '/', safe = PATH_SAFE)
    if parts.query:
      path += f'?{quote(parts.query, safe = QUERY_SAFE)}'

    defaults = {'host': parts.netloc.rpartition('@')[2]}
    if body or method in ('POST', 'PUT', 'PATCH'):
      defaults['content-length'] = len(body)
    headers = {**defaults, **(headers or {})}
    lines = [f'{method} {path} HTTP/1.1', *(f'{name}: {value}' for name, value in headers.items())]
    if any('\r' in line or '\n' in line for line in lines): # header injection
      raise ValueError('newline in HTTP request line or header')
    data = ('\r\n'.join(lines) + '\r\n\r\n').encode() + body
    return Response(self, method, host, port, ssl, data, timeout)

  # Shortcuts for .request():
  def get(self, url, headers = None, body = None, timeout = REQUEST_TIMEOUT):
    return self.request('GET', url, headers, body, timeout = timeout)

  def post(self, url, headers = None, body = None, timeout = REQUEST_TIMEOUT):
    return self.request('POST', url, headers, body, timeout = timeout)

  def put(self, url, headers = None, body = None, timeout = REQUEST_TIMEOUT):
    return self.request('PUT', url, headers, body, timeout = timeout)

  def patch(self, url, headers = None, body = None, timeout = REQUEST_TIMEOUT):
    return self.request('PATCH', url, headers, body, timeout = timeout)

  def delete(self, url, headers = None, body = None, timeout = REQUEST_TIMEOUT):
    return self.request('DELETE', url, headers, body, timeout = timeout)

  def options(self, url, headers = None, body = None, timeout = REQUEST_TIMEOUT):
    return self.request('OPTIONS', url, headers, body, timeout = timeout)

  def head(self, url, headers = None, body = None, timeout = REQUEST_TIMEOUT):
    return self.request('HEAD', url, headers, body, timeout = timeout)

  def websocket(self, url, headers = None, timeout = WEBSOCKET_CONNECT_TIMEOUT):
    parts = urlsplit(url)
    if parts.scheme not in SCHEMES or not parts.hostname:
      raise ValueError(f'invalid URL: {url!r}')
    default_port, ssl = SCHEMES[parts.scheme]
    host, port = parts.hostname, parts.port or default_port
    path = quote(parts.path or '/', safe = PATH_SAFE)
    if parts.query:
      path += f'?{quote(parts.query, safe = QUERY_SAFE)}'

    key = base64.b64encode(os.urandom(16))
    headers = {
      'host': parts.netloc.rpartition('@')[2],
      **(headers or {}),
      'connection': 'Upgrade',
      'upgrade': 'websocket',
      'sec-websocket-key': key.decode(),
      'sec-websocket-version': '13'
    }
    lines = [f'GET {path} HTTP/1.1', *(f'{name}: {value}' for name, value in headers.items())]
    if any('\r' in line or '\n' in line for line in lines): # header injection
      raise ValueError('newline in HTTP request line or header')
    data = ('\r\n'.join(lines) + '\r\n\r\n').encode()
    return WebSocket(self, host, port, ssl, data, key, timeout)

  async def close(self):
    self.is_closed = True
    websockets, self.websockets = self.websockets, set()
    for websocket in websockets:
      await websocket.close()
    for pool in self.idle.values():
      for connection in pool:
        connection.expiry.cancel()
        connection.transport.close()
    self.idle.clear()
    for connection in self.active:
      connection.transport.close()
    self.active.clear()

  async def __aenter__(self):
    self.is_closed = False # allows reopening after close()
    return self

  async def __aexit__(self, *exc_info):
    await self.close()
