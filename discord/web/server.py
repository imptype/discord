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

import logging
from .request import Request

lazy import asyncio
lazy from ..rest import HTTPStatus

log = logging.getLogger(__name__)

MAX_FIRST_LINE_SIZE = 1024 # 1 KiB
READ_TIMEOUT = 1 # max seconds to spend on reading the first line

async def serve(app, host, port):
  async def callback(reader, writer):
    try:

      # 1. Extract method and path from first line
      method = None
      path = None
      error_status = None
      try:
        async with asyncio.timeout(READ_TIMEOUT):
          line = await reader.readline() # 'POST /interactions HTTP/1.1'
        if len(line) > MAX_FIRST_LINE_SIZE:
          error_status = HTTPStatus.URI_TOO_LONG_414
        else:
          method, path = line.decode().split()[:2] # ['POST', '/interactions']
      except TimeoutError: # timed out
        error_status = HTTPStatus.REQUEST_TIMEOUT_408
      except ValueError: # bad format
        error_status = HTTPStatus.BAD_REQUEST_400

      # 2. If at this point the request is still valid, give it to app to route and handle
      request = Request(app, method, path, reader, writer)
      if error_status:
        await request(status = error_status)
      else:
        await app.on_request(request)
    finally:
      writer.close()

  async with app:
    server = await asyncio.start_server(callback, host, port)
    async with server:
      log.info(f'listening on {host}:{port}')
      await server.serve_forever()
