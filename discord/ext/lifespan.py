import logging
from ..abc import BaseHandler, LoopMixin, RegistrarMixin

lazy import time
lazy import asyncio
lazy import inspect
lazy from contextlib import AsyncExitStack, asynccontextmanager

log = logging.getLogger(__name__)

class Lifespan(BaseHandler): # recognized by Cog
  def __init__(self, callback, name = None):
    if not inspect.isasyncgenfunction(callback):
      raise ValueError(f'a lifespan must be an async generator function (it needs a single yield): {callback!r}')
    super().__init__(callback, name)

class LifespanMixin(RegistrarMixin, LoopMixin):
  def __init__(self, *, rest, ipc = None, **kwargs):
    super().__init__(**kwargs)
    self.registrars[Lifespan] = (self.add_lifespans, self.remove_lifespans)
    self.rest = rest # made by AppBase, entered on startup
    self.http = rest.http
    self.ipc = ipc # like discord.Redis, starts after http session
    self.stack = AsyncExitStack()
    self.lifespan_handlers = {} # {LifespanHandler: manager, or None if not running}, ordered
    self.started_at = None # time.time() of app start

  def lifespan(self, callback = None): # @app.lifespan syntax
    def wrap(callback): # lets you add by object too (for sync context)
      handler = callback if isinstance(callback, Lifespan) else Lifespan(callback)
      if self.started_at:
        raise ValueError(f'cannot use @app.lifespan syntax when already started, use "await app.add_lifespans()" instead for: {handler.name}')
      self.lifespan_handlers.setdefault(handler, None)
      return handler
    return wrap(callback) if callback else wrap

  async def enter_lifespan(self, handler): # used on __aenter__ and post startup enter
    manager = asynccontextmanager(handler.callback)()
    await manager.__aenter__()
    self.lifespan_handlers[handler] = manager

  async def add_lifespans(self, *handlers):
    for handler in handlers:
      if not isinstance(handler, Lifespan):
        raise ValueError(f'not a lifespan: {handler!r}')
      if self.lifespan_handlers.get(handler):
        raise ValueError(f'lifespan already running: {handler.name}')
    for handler in handlers:
      self.lifespan_handlers.setdefault(handler, None)
      if self.started_at:
        try:
          await self.enter_lifespan(handler)
        except Exception:
          del self.lifespan_handlers[handler]
          raise

  async def remove_lifespans(self, *handlers):
    for handler in handlers:
      if not isinstance(handler, Lifespan):
        raise ValueError(f'not a lifespan: {handler!r}')
    for handler in handlers:
      if manager := self.lifespan_handlers.pop(handler, None):
        await manager.__aexit__(None, None, None)

  # Public APIs are implemented by AppBase
  async def fetch(self, is_startup = False): ...

  async def __aenter__(self): # startup
    self.started_at = time.time()
    self.loop = asyncio.get_running_loop()
    self.http.loop = self.loop # http can be standalone, so it has its own reference
    try:
      await self.stack.enter_async_context(self.rest)
      await self.fetch(is_startup = True) # will try fill if application id is missing
      if self.ipc:
        await self.stack.enter_async_context(self.ipc(self.rest.ratelimiter))
      for handler in list(self.lifespan_handlers):
        await self.enter_lifespan(handler)
    except BaseException: # base catches CTRL + C during startup, etc.
      try:
        await self.__aexit__() # try cleanup/shutdown any lifespans we entered on error
      except Exception: # if the shutdown errors too after startup errors, log it.
        log.exception('error during cleanup after failed startup')
      raise
    return self

  async def __aexit__(self, *exc_info): # shutdown
    for manager in self.lifespan_handlers.values():
      if manager:
        self.stack.push_async_exit(manager)
    self.lifespan_handlers = dict.fromkeys(self.lifespan_handlers)
    self.started_at = None
    await self.stack.aclose()

def lifespan(callback = None, *, name = None): # @discord.lifespan syntax
  def wrap(callback):
    return Lifespan(callback, name)
  return wrap(callback) if callback else wrap
