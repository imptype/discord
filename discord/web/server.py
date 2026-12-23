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
from .request import Request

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

class ServerProtocol(asyncio.Protocol):
  def __init__(self, app):
    self.app = app
    self.buffer = bytearray()
    self.transport = cast(asyncio.Transport, None)
    self.read_future = None
    self.write_future = None
    self.is_receive_eof = False
    self.is_connection_lost = False
    self.is_writing_paused = False

  # Asyncio callbacks:
  def connection_made(self, transport):
    self.transport = transport

    async def callback():
      try:

        # 1. Extract method and path from first line
        method = None
        path = None
        error_status = None
        try:
          method, path = await self.read_first_line()
        except TimeoutError: # timed out
          error_status = HTTPStatus.REQUEST_TIMEOUT_408
        except (OverflowError, ValueError): # too long or bad format
          error_status = HTTPStatus.BAD_REQUEST_400

        # 2. If at this point the request is still valid, give it to app to route and handle
        request = Request(self.app, method, path, self)
        if error_status:
          await request(status = error_status)
        else:
          await self.app.on_request(request)

      except ConnectionError as e: # no reply on connection error
        log.info(f'connection error: {e}')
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
    return True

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
  def wake_waiter(self, future):
    if future and not future.done():
      future.set_result(None)

  async def read_until(self, check, size, timeout):
    async with asyncio.timeout(timeout):
      while True:
        if check():
          return
        if len(self.buffer) > size:
          raise OverflowError(f'read exceeded {size} bytes')
        if self.is_receive_eof:
          raise ConnectionError('client stopped sending')
        self.read_future = self.app.loop.create_future()
        self.transport.resume_reading()
        await self.read_future

  # Public API:
  async def read_first_line(self):
    await self.read_until(lambda: b'\r\n' in self.buffer, MAX_FIRST_LINE_SIZE, READ_FIRST_LINE_TIMEOUT)

    end = self.buffer.find(b'\r\n')
    method, path = self.buffer[:end].decode().split()[:2]

    # cut up to the \r\n, 'POST /interactions HTTP/1.1\r\n' -> '\r\n'
    # because for no headers \r\n\r\n would be on first line
    del self.buffer[:end]
    return method, path

  async def read_headers(self):
    await self.read_until(lambda: b'\r\n\r\n' in self.buffer, MAX_HEADERS_SIZE, READ_HEADERS_TIMEOUT)

    end = self.buffer.find(b'\r\n\r\n')
    data = bytes(self.buffer[:end])
    del self.buffer[:end + 4] # trim \r\n\r\n

    headers = {}
    for line in data.decode().split('\r\n')[1:]: # trim first line's \r\n
      k, v = line.split(':', 1) # ['Content-Type', ' application/json']
      headers[k.lower()] = v.strip() # {'content-type': 'application/json'}
    return headers

  async def read_body(self, size):
    if size > MAX_BODY_SIZE:
      raise OverflowError('request body too large')

    await self.read_until(lambda: len(self.buffer) >= size, size, READ_BODY_TIMEOUT)

    data = bytes(self.buffer[:size])
    del self.buffer[:size]
    return data

  async def write(self, data):
    if self.transport.is_closing():
      raise ConnectionError('client closed the connection')
    self.transport.write(data)
    if self.is_writing_paused:
      self.write_future = self.app.loop.create_future()
      try:
        async with asyncio.timeout(WRITE_TIMEOUT):
          await self.write_future
      except TimeoutError:
        self.transport.abort()
        raise ConnectionError('client stopped reading') from None
      if self.is_connection_lost:
        raise ConnectionError('client closed while writing')

async def serve(app, host, port):
  async with app:
    loop = asyncio.get_running_loop()
    server = await loop.create_server(lambda: ServerProtocol(app), host, port)
    async with server:
      log.info(f'listening on {host}:{port}')
      await server.serve_forever()
