from typing import Any
from ..ext import CogMixin
from ..ext import TaskMixin
from ..ext import BrokerMixin
from ..ext import SignalMixin
from ..ext import TypingMixin
from ..ext import LifespanMixin
from ..ext import SchedulerMixin
from ..ext import CustomRatelimitMixin
from .command import CommandMixin
from .factory import ModelFactory
from .component import ComponentMixin

class AppBase(CommandMixin, LifespanMixin, ComponentMixin, CogMixin, SignalMixin, TaskMixin, TypingMixin, SchedulerMixin, BrokerMixin, CustomRatelimitMixin):
  model: ModelFactory

  def __init__(self, token = ..., application_id = ..., reload = ..., ipc = ...) -> None: ...

  def set_loop(self, loop = ...) -> Any: ...

  def headless(self, main = ...) -> Any: ...

  async def fetch(self, is_startup = ...) -> Any: ...

  async def sync(self) -> Any: ...
