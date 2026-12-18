from typing import Any

class TypingLoop:
  app: Any
  channel_id: Any
  is_typing_count: int
  probe_future: Any
  resume_event: Any
  task: Any

  def __init__(self, app, channel_id) -> None: ...

  async def run(self) -> Any: ...

  def stop(self) -> Any: ...

class TypingMixin:
  """
  TODO

  Attributes:
    typers: TODO
  """

  typers: Any # TODO

  def __init__(self, **kwargs) -> None: ... # TODO

  async def start_typing(self, channel_id) -> Any: # TODO
    """
    TODO

    Args:
      channel_id: TODO

    Returns:
      TODO
    """

  def stop_typing(self, channel_id) -> Any: # TODO
    """
    TODO

    Args:
      channel_id: TODO

    Returns:
      TODO
    """

  def schedule_resume_typing(self, channel_id) -> Any: # TODO
    """
    TODO

    Args:
      channel_id: TODO

    Returns:
      TODO
    """

  async def typing_lifespan(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """
