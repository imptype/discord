import time
import asyncio
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Any
from importlib.metadata import version
import orjson
import aiohttp
from ..abc import Route, API
from ..models import Payload
from .enums import HTTPStatus
from .ratelimit import Ratelimiter, SYNC_RATELIMITER

log = logging.getLogger(__name__)

URL = 'https://discord.com/api/v10'
USER_AGENT = f'DiscordBot (https://github.com/imptype/discord, v{version('idiscord')})'

MAX_RETRIES = 5 # max attempts per request
REQUEST_TIMEOUT = 60 # max seconds to wait for a http request to finish

RETRY_STATUS = {
  HTTPStatus.INTERNAL_SERVER_ERROR_500,
  HTTPStatus.BAD_GATEWAY_502,
  HTTPStatus.GATEWAY_TIMEOUT_504,
  HTTPStatus.CLOUDFLARE_TIMEOUT_524
}
RESET_ERRNOS = {54, 10054} # unix vs windows connection reset by peer

class Response:
  def __init__(self, status, headers, content):
    self.status = status
    self.headers = headers
    self.content = content

def sync_request(route, params, headers, data):
  url = f'{URL}{route.path}'
  if params:
    url += f'?{urllib.parse.urlencode(params)}'
  request = urllib.request.Request(url, data = data, headers = headers, method = route.method)
  try:
    with urllib.request.urlopen(request, timeout = REQUEST_TIMEOUT) as response:
      return Response(response.status, response.headers, response.read())
  except urllib.error.HTTPError as error: # urllib raises on 4xx/5xx unlike aiohttp
    return Response(error.code, error.headers, error.read())

async def async_request(session, route, params, headers, data):
  timeout = aiohttp.ClientTimeout(total = REQUEST_TIMEOUT)
  async with session.request(route.method, f'{URL}{route.path}', params = params, headers = headers, data = data, timeout = timeout) as response:
    return Response(response.status, response.headers, await response.read())

class HTTPClient(API):
  def __init__(self, token = None, application_id = None, use_sync = False):
    super().__init__()
    self.token = token
    self.application_id = application_id # can also be set later, by lifespan startup fetch or READY
    self.use_sync = use_sync # init for SyncWebhook
    self.ratelimiter = SYNC_RATELIMITER if use_sync else Ratelimiter()
    self.cleanup_task = None

  @classmethod
  def implicit(cls): # init without context manager, for standalone async Webhooks
    self = cls()
    self.session = aiohttp.ClientSession()
    loop = asyncio.get_running_loop()
    self.ratelimiter.loop = loop # ty: ignore[invalid-assignment] # should exist in async
    async def cleanup(): # closes as cancelled at the end of asyncio.run()
      try:
        await loop.create_future()
      finally:
        await self.session.close()
    self.cleanup_task = asyncio.create_task(cleanup())
    return self

  async def request(
    self,
    route: Route,
    *,
    body: Any = None, # a Payload | dict | None
    authorize: bool | str = False,
    reason: str | None = None,
    **params: Any
  ):

    # 1. Prepare the request headers and body
    headers = {'User-Agent': USER_AGENT}
    auth = None # used for IPC, hashes this string to make a auth_id
    if isinstance(authorize, str):
      auth = headers['Authorization'] = authorize # supports 'Bearer <token>' string
    elif authorize:
      auth = headers['Authorization'] = f'Bot {self.token}'
    if reason:
      headers['X-Audit-Log-Reason'] = reason
    data = None
    if isinstance(body, Payload):
      headers['Content-Type'], data = body.encode()
    elif body is not None:
      headers['Content-Type'] = 'application/json'
      data = orjson.dumps(body) # bytes, so retries can reuse it

    # 2. Prepare query string, drop None values and make bools lowercase (aiohttp type errors)
    params = {
      k: str(v).lower() if isinstance(v, bool) else v
      for k, v in params.items() if v is not None
    }

    # 3. Make the request
    url = f'{URL}{route.path}' # for logging only, no query string
    for tries in range(MAX_RETRIES):

      # 3.1. Do the actual request with urrlib or aiohttp
      is_last_try = tries == MAX_RETRIES - 1
      try:
        async with self.ratelimiter(route, auth, body) as token: # suspends
          if self.use_sync: # used by SyncWebhook
            response = sync_request(route, params, headers, data)
          else:
            response = await async_request(self.session, route, params, headers, data)
          self.ratelimiter.update(route, token, response) # updates state

      # 3.2. If OSError, raise, unless it's a 'connection reset by peer' then retry until retries exceeded
      except OSError as error:
        delay = 1 + tries * 2
        if is_last_try or error.errno not in RESET_ERRNOS:
          raise
        log.info(f'Connection reset (attempt {tries + 1}/{MAX_RETRIES}, retry in {delay:.1f}s) {route.method} {url}')

      # 3.3. Handle http response
      else:

        # 3.3.1. Handle 429s (already handled via ratelimiter in ratelimit.py)
        if response.status == HTTPStatus.TOO_MANY_REQUESTS_429:
          delay = 0 # retry loop immediately, it'll wait in the "async with" part

        # 3.3.2. Handle a code that isn't 429 but should be retried
        elif response.status in RETRY_STATUS:
          delay = 1 + tries * 2
          if not is_last_try:
            log.info(f'{response.status} (attempt {tries + 1}/{MAX_RETRIES}, retry in {delay:.1f}s) {route.method} {url}')

        # 3.3.3. Handle other codes, like 200 success, exit the loop
        else:
          log.debug(f'{response.status} {route.method} {url}')
          break

      # 3.4. Sleep if retrying
      if is_last_try:
        log.error(f'{response.status} {route.method} (retries exhausted) {url}')
        break
      elif delay:
        if self.use_sync:
          time.sleep(delay)
        else:
          await asyncio.sleep(delay)

    # 4. Return the response
    if response.status >= 400: # TODO: raise a custom error from error.py to .status it too (check 429s etc)
      raise ValueError(f'HTTP {response.status}: {response.content.decode()}')
    elif response.status == HTTPStatus.NO_CONTENT_204:
      return None
    else:
      return orjson.loads(response.content)

  async def __aenter__(self):
    self.session = aiohttp.ClientSession()
    return self

  async def __aexit__(self, *exc_info):
    await self.session.close()
