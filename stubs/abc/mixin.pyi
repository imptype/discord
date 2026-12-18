import asyncio
from typing import Any

class RegistrarMixin:
  """
  TODO

  Attributes:
    registrars: TODO
  """

  registrars: Any # TODO

  def __init__(self, **kwargs) -> None: ... # TODO

class LoopMixin:
  """
  TODO

  Attributes:
    loop: TODO
  """

  loop: asyncio.AbstractEventLoop

  def __init__(self, **kwargs) -> None: ... # TODO

class AppMixin:
  """
  TODO

  Attributes:
    app: TODO
  """

  app: Any # TODO

  def __init__(self, app, **kwargs) -> None: ... # TODO
