from enum import StrEnum
from typing import Any

class BrokerEvent(StrEnum):
  BEFORE_SEND = ...
  AFTER_SEND = ...

def current_broker() -> Any: ...

class BrokerMeta(type):
  async def __aenter__(cls) -> Any: ...

  async def __aexit__(cls, *exc_info) -> Any: ...

  def __enter__(cls) -> Any: ...

  def __exit__(cls, *exc_info) -> Any: ...

class Broker(metaclass=BrokerMeta):
  """
  TODO

  Attributes:
    handlers: TODO
  """

  handlers: Any # TODO

  def __init__(self) -> None:
    """
    TODO
    """

  def event(self, callback = ..., *, name = ...) -> Any: # TODO
    """
    TODO

    Args:
      callback: TODO
      name: TODO

    Returns:
      TODO
    """

  async def run_event(self, name, *args) -> Any: # TODO
    """
    TODO

    Args:
      name: TODO
      *args: TODO

    Returns:
      TODO
    """

  def delay(self, bucket) -> Any: # TODO
    """
    TODO

    Args:
      bucket: TODO

    Returns:
      TODO
    """

  def after_delay(self, bucket) -> Any: # TODO
    """
    TODO

    Args:
      bucket: TODO

    Returns:
      TODO
    """

  def __enter__(self) -> Any:
    """
    TODO

    Returns:
      TODO
    """

  def __exit__(self, *exc_info) -> Any: # TODO
    """
    TODO

    Args:
      *exc_info: TODO

    Returns:
      TODO
    """

  async def __aenter__(self) -> Any:
    """
    TODO

    Returns:
      TODO
    """

  async def __aexit__(self, *exc_info) -> Any: # TODO
    """
    TODO

    Args:
      *exc_info: TODO

    Returns:
      TODO
    """

class BurstBroker(Broker):
  """
  TODO
  """

  def delay(self, bucket) -> Any: # TODO
    """
    TODO

    Args:
      bucket: TODO

    Returns:
      TODO
    """

class GroupBroker(Broker):
  """
  TODO

  Attributes:
    size: TODO
  """

  size: int

  def __init__(self, size = ...) -> None: # TODO
    """
    TODO

    Args:
      size: TODO
    """

  def delay(self, bucket) -> Any: # TODO
    """
    TODO

    Args:
      bucket: TODO

    Returns:
      TODO
    """

  def after_delay(self, bucket) -> Any: # TODO
    """
    TODO

    Args:
      bucket: TODO

    Returns:
      TODO
    """

class SpreadBroker(GroupBroker):
  """
  TODO
  """

  def __init__(self) -> None:
    """
    TODO
    """

class TwinBroker(GroupBroker):
  """
  TODO
  """

  def __init__(self) -> None:
    """
    TODO
    """

class DelayBroker(Broker):
  """
  TODO

  Attributes:
    seconds: TODO
  """

  seconds: Any # TODO

  def __init__(self, seconds) -> None: # TODO
    """
    TODO

    Args:
      seconds: TODO
    """

  def delay(self, bucket) -> Any: # TODO
    """
    TODO

    Args:
      bucket: TODO

    Returns:
      TODO
    """

class ParentBroker(Broker):
  inner_broker: Any

  def __init__(self, inner_broker = ...) -> None: ...

  def delay(self, bucket) -> Any: ...

  def after_delay(self, bucket) -> Any: ...

  async def run_event(self, name, *args) -> Any: ...

class BrokerNamespace:
  burst: Any
  spread: Any
  twin: Any
  delay: Any

  def __init__(self) -> None: ...

class BrokerMixin:
  """
  TODO

  Attributes:
    broker: TODO
  """

  broker: BrokerNamespace

  def __init__(self, **kwargs) -> None: ... # TODO
