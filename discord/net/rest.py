import logging
from ..abc import __url__, __version__
from ..models import Payload
from .api import API
from .enums import HTTPStatus
from .route import Route
from .client import HTTPClient
from .ratelimit import Ratelimiter, SYNC_RATELIMITER

lazy import json
lazy import time
lazy import errno
lazy import asyncio
lazy import urllib.error
lazy import urllib.parse
lazy import urllib.request
lazy from typing import Any, cast

log = logging.getLogger(__name__)

BASE_URL = 'https://discord.com/api/v10'
USER_AGENT = f'DiscordBot ({__url__}, v{__version__})'

MAX_RETRIES = 5 # max attempts per request
REQUEST_TIMEOUT = 60 # max seconds to wait for a http request to finish

RETRY_STATUS = {
  HTTPStatus.INTERNAL_SERVER_ERROR_500,
  HTTPStatus.BAD_GATEWAY_502,
  HTTPStatus.GATEWAY_TIMEOUT_504,
  HTTPStatus.CLOUDFLARE_TIMEOUT_524
}

class RESTClient(API):
  def __init__(self, token = None, application_id = None, use_sync = False):
    super().__init__()
    self.token = token
    self.application_id = application_id # can also be set later, by lifespan startup fetch or READY
    self.use_sync = use_sync # init for SyncWebhook
    self.http = cast(HTTPClient, None) if use_sync else HTTPClient() # sync uses urllib, HTTPClient interally is for async
    self.ratelimiter = SYNC_RATELIMITER if use_sync else Ratelimiter()
    self.cleanup_task = None

  @classmethod
  def implicit(cls): # init without context manager, for standalone async Webhooks
    self = cls()
    loop = asyncio.get_running_loop()
    self.ratelimiter.loop = loop # ty: ignore[invalid-assignment] # should exist in async
    async def cleanup(): # closes as cancelled at the end of asyncio.run()
      try:
        await loop.create_future()
      finally:
        await self.http.close()
    self.cleanup_task = asyncio.create_task(cleanup())
    return self

  async def request(
    self,
    route: Route,
    *,
    body: Payload | dict | None = None,
    authorize: bool | str = False,
    reason: str | None = None,
    **params: Any
  ):

    # 1. Prepare the URL with ?query string, drop None values and make bools lowercase
    params = {
      k: str(v).lower() if isinstance(v, bool) else v
      for k, v in params.items() if v is not None
    }
    url = f'{BASE_URL}{route.path}' # show url without query string in logs
    full_url = f'{url}?{urllib.parse.urlencode(params)}' if params else url

    # 2. Prepare the request headers and body
    headers = {'User-Agent': USER_AGENT}
    auth = None # used for IPC, hashes this string to make the auth_id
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
      data = json.dumps(body).encode() # bytes, so retries can reuse it

    # 3. Make the request
    for tries in range(MAX_RETRIES):

      # 3.1. Do the actual request with urllib (sync) or .client/HTTPClient (async)
      is_last_try = tries == MAX_RETRIES - 1
      try:
        async with self.ratelimiter(route, auth, body) as token: # suspends
          if self.use_sync: # used by SyncWebhook
            request = urllib.request.Request(full_url, data = data, headers = headers, method = route.method)
            try:
              with urllib.request.urlopen(request, timeout = REQUEST_TIMEOUT) as response:
                status, response_headers, response_body = response.status, response.headers, response.read()
            except urllib.error.HTTPError as error: # urllib raises on 4xx/5xx
              status, response_headers, response_body = error.code, error.headers, error.read()
          else:
            async with self.http.request(route.method, full_url, headers, data, timeout = REQUEST_TIMEOUT) as response:
              response_headers, response_body = await response.read_both()
              status = response.status
          self.ratelimiter.update(route, token, status, response_headers, response_body) # updates state

      # 3.2. If OSError, raise, unless it's a 'connection reset by peer' then retry until retries exceeded
      except OSError as error:
        delay = 1 + tries * 2
        if is_last_try or error.errno != errno.ECONNRESET:
          raise
        log.info(f'Connection reset (attempt {tries + 1}/{MAX_RETRIES}, retry in {delay:.1f}s) {route.method} {url}')

      # 3.3. Handle http response
      else:

        # 3.3.1. Handle 429s (already handled via ratelimiter in ratelimit.py)
        if status == HTTPStatus.TOO_MANY_REQUESTS_429:
          delay = 0 # retry loop immediately, it'll wait in the "async with" part

        # 3.3.2. Handle a code that isn't 429 but should be retried
        elif status in RETRY_STATUS:
          delay = 1 + tries * 2
          if not is_last_try:
            log.info(f'{status} (attempt {tries + 1}/{MAX_RETRIES}, retry in {delay:.1f}s) {route.method} {url}')

        # 3.3.3. Handle other codes, like 200 success, exit the loop
        else:
          log.debug(f'{status} {route.method} {url}')
          break

      # 3.4. Sleep if retrying
      if is_last_try:
        log.error(f'{status} {route.method} (retries exhausted) {url}')
        break
      elif delay:
        if self.use_sync:
          time.sleep(delay)
        else:
          await asyncio.sleep(delay)

    # 4. Return the response
    if status >= 400: # TODO: raise a custom error from error.py to .status it too (check 429s etc)
      raise ValueError(f'HTTP {status}: {response_body.decode()}')
    elif status == HTTPStatus.NO_CONTENT_204:
      return None
    else:
      return json.loads(response_body)

  async def __aenter__(self):
    await self.http.__aenter__()
    return self

  async def __aexit__(self, *exc_info):
    await self.http.close()
