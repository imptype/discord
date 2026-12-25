"""
server.py - Minimal implementation for parsing incoming HTTP requests.

Expecting this format:
```
POST /interactions HTTP/1.1
Host: example.com
Content-Type: application/json
Content-Length: 10

{"type":1}
```
"""

import asyncio
import logging
from .request import Request, RequestError

lazy from typing import cast
lazy from ..rest import HTTPStatus

log = logging.getLogger(__name__)

MAX_FIRST_LINE_SIZE = 1024 # 1 KiB, these are approximate
MAX_HEADERS_SIZE = 4 * 1024 # 4 KiB
MAX_BODY_SIZE = 1024 * 1024 # 1 MiB
READ_FIRST_LINE_TIMEOUT = 1 # seconds
READ_HEADERS_TIMEOUT = 1 # seconds
READ_BODY_TIMEOUT = 3 # seconds
WRITE_TIMEOUT = 5 # seconds

class HTTPServerConnection(asyncio.Protocol):
  def __init__(self, app):
    self.app = app
    self.buffer = bytearray()
    self.transport = cast(asyncio.Transport, None)
    self.local = None
    self.peer = None
    self.read_future = None
    self.write_future = None
    self.is_receive_eof = False
    self.is_connection_lost = False
    self.is_writing_paused = False

  # Asyncio callbacks:
  def connection_made(self, transport):
    self.transport = transport
    self.local = '{}:{}'.format(*transport.get_extra_info('sockname'))

    # Check peer is resolvable
    peername = transport.get_extra_info('peername') # returns None if disconnected
    if not peername:
      self.log_recv(logging.WARNING, 'connection closed: no peername')
      transport.abort()
      return
    self.peer = '{}:{}'.format(*peername)

    async def callback():
      request = Request(self)
      try:
        request.method, request.path = await self.read_first_line()
        await self.app.on_request(request)
      except RequestError as error:
        reason = error.reason or 'unhandled exception' # unrelated http protocol code
        if error.is_connection_error or request.has_responded:
          self.log_send(error.level, f'connection closed: {reason}', error.__cause__)
        else:
          try: # attempt to make a response
            if error.status_code == HTTPStatus.INTERNAL_SERVER_ERROR_500:
              await self.app.on_request_error(request, error)
            else:
              await request(status = error.status_code, error = error)
          except RequestError as disconnect:
            self.log_send(error.level, f'connection closed: {disconnect.reason} while sending: {reason}', error.__cause__)
      finally:
        transport.close()

    self.app.spawn(callback())

  def data_received(self, data):
    self.buffer += data
    self.transport.pause_reading()
    self.wake_waiter(self.read_future)

  def eof_received(self):
    self.is_receive_eof = True
    self.wake_waiter(self.read_future)
    return True # keep transport open

  def connection_lost(self, exc):
    self.is_receive_eof = True
    self.is_connection_lost = True
    self.wake_waiter(self.read_future)
    self.wake_waiter(self.write_future)

  def pause_writing(self):
    self.is_writing_paused = True

  def resume_writing(self):
    self.is_writing_paused = False
    self.wake_waiter(self.write_future)

  # Helpers:
  def log(self, arrow, level, text, exc_info = None):
    text = ''.join(
      char if char.isprintable() else '?' # check user input
      for char in text
    )
    log.log(level, f'{self.local} {arrow} {self.peer or 'unknown'} - {text}', exc_info = exc_info)

  def log_send(self, level, text, exc_info = None):
    self.log('->', level, text, exc_info)

  def log_recv(self, level, text):
    self.log('<-', level, text)

  def wake_waiter(self, future):
    if future and not future.done():
      future.set_result(None)

  async def read_until(self, name, check, size, timeout, overflow_status = None):
    try:
      async with asyncio.timeout(timeout):
        while not check():
          if len(self.buffer) > size:
            raise RequestError(f'{name} too large', overflow_status)
          if self.is_receive_eof:
            raise RequestError(f'client stopped sending {name}', is_connection_error = True)
          self.transport.resume_reading()
          self.read_future = self.app.loop.create_future()
          await self.read_future
    except TimeoutError:
      raise RequestError(f'timed out reading {name}', HTTPStatus.REQUEST_TIMEOUT_408) from None

  # Public API:
  async def read_first_line(self):
    await self.read_until(
      'first line',
      lambda: b'\r\n' in self.buffer,
      MAX_FIRST_LINE_SIZE,
      READ_FIRST_LINE_TIMEOUT,
      HTTPStatus.URI_TOO_LONG_414
    )

    end = self.buffer.find(b'\r\n')
    try:
      line = self.buffer[:end].decode()
      method, path = line.split()[:2]
    except ValueError:
      raise RequestError('malformed first line', HTTPStatus.BAD_REQUEST_400) from None

    # cut up to the \r\n, 'POST /interactions HTTP/1.1\r\n' -> '\r\n'
    # because for no headers \r\n\r\n would be on first line
    del self.buffer[:end]

    self.log_recv(logging.INFO, line)
    self.log_recv(logging.DEBUG, 'read first line')
    return method, path

  async def read_headers(self):
    await self.read_until(
      'headers',
      lambda: b'\r\n\r\n' in self.buffer,
      MAX_HEADERS_SIZE,
      READ_HEADERS_TIMEOUT,
      HTTPStatus.REQUEST_HEADER_FIELDS_TOO_LARGE_431
    )

    end = self.buffer.find(b'\r\n\r\n')
    data = bytes(self.buffer[:end])
    del self.buffer[:end + 4] # trim \r\n\r\n

    headers = {}
    try:
      for line in data.decode().split('\r\n')[1:]: # trim first line's \r\n
        k, v = line.split(':', 1) # ['Content-Type', ' application/json']
        headers[k.lower()] = v.strip() # {'content-type': 'application/json'}
    except ValueError:
      raise RequestError('malformed headers', HTTPStatus.BAD_REQUEST_400) from None

    self.log_recv(logging.DEBUG, 'read headers')
    return headers

  async def read_body(self, length): # size check is in request.py's body()
    await self.read_until('body', lambda: len(self.buffer) >= length, length, READ_BODY_TIMEOUT)
    data = bytes(self.buffer[:length])
    del self.buffer[:length]

    self.log_recv(logging.DEBUG, 'read body')
    return data

  async def write(self, data):
    if self.transport.is_closing():
      raise RequestError('client closed before writing', is_connection_error = True)
    self.transport.write(data)
    if self.is_writing_paused:
      self.write_future = self.app.loop.create_future()
      try:
        async with asyncio.timeout(WRITE_TIMEOUT):
          await self.write_future
      except TimeoutError:
        self.transport.abort()
        raise RequestError('client stopped reading', is_connection_error = True) from None
      if self.is_connection_lost:
        raise RequestError('client closed while writing', is_connection_error = True)

async def serve(app, host, port):
  async with app:
    loop = asyncio.get_running_loop()
    server = await loop.create_server(lambda: HTTPServerConnection(app), host, port)
    async with server:
      log.info(f'listening on {host}:{port}')
      await server.serve_forever()
