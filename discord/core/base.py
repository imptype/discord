import logging
from ..abc import __title__, __version__
from ..ext import BrokerMixin, CogMixin, CustomRatelimitMixin, Lifespan, LifespanMixin, SchedulerMixin, SignalMixin, TaskMixin, TypingMixin
from .command import CommandMixin
from .factory import ModelFactory
from .component import ComponentMixin

lazy import asyncio
lazy from ..rest import HTTPClient

log = logging.getLogger(__name__)

class AppBase(CommandMixin, LifespanMixin, ComponentMixin, CogMixin, SignalMixin, TaskMixin, TypingMixin, SchedulerMixin, BrokerMixin, CustomRatelimitMixin):
  def __init__(self, token = None, application_id = None, reload = False, ipc = None):
    log.info(f'using {__title__} v{__version__}')
    super().__init__(http = HTTPClient(token, application_id), reload = reload, ipc = ipc)
    self.lifespan_handlers[Lifespan(self.task_lifespan)] = None
    self.lifespan_handlers[Lifespan(self.typing_lifespan)] = None
    self.model = ModelFactory(self)

  def set_loop(self, loop = None):
    self.loop = loop or asyncio.get_running_loop()
    self.http.ratelimiter.loop = self.loop

  def headless(self, main = None):
    async def runner():
      await self.startup_lifespans()
      try:
        if main:
          return await main()
      finally:
        await self.shutdown_lifespans()
    return asyncio.run(runner())

  async def fetch(self, is_startup = False):
    if is_startup and not self.http.application_id:
      log.info('fetching application...')
    data = await self.http.get_my_application()
    if not self.http.application_id:
      self.http.application_id = data['id']
      log.info(f'set application id: {self.http.application_id}')
    return data

  async def sync(self):
    body = [command.to_json() for command in self.registry.values()]
    return await self.http.bulk_overwrite_global_commands(self.http.application_id, body)
