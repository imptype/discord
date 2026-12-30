lazy import asyncio
lazy from typing import cast

class RegistrarMixin:
  def __init__(self, **kwargs):
    super().__init__(**kwargs)
    self.registrars = {} # {kind: (add, remove)}, for CogMixin (cog loads)

class LoopMixin:
  def __init__(self, **kwargs):
    super().__init__(**kwargs)
    self.loop = cast(asyncio.AbstractEventLoop, None) # set by LifespanMixin.__aenter__()

class AppMixin: # used for model classes
  def __init__(self, app, **kwargs):
    super().__init__(**kwargs)
    self.app = app
