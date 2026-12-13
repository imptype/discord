from typing import Any
from .broker import ParentBroker

class RatelimitTimeout(TimeoutError):
  """
  TODO
  """

class TokenProxy:
  expires_at: Any

  def __init__(self, sent_at, reset_after) -> None: ...

class BucketProxy:
  lock: Any
  limit: Any
  remaining: Any
  reset_after: Any
  tokens: Any
  batch: int
  last_sent: Any
  ratelimiter: Any
  last_used: Any

  def __init__(self, lock, limit, reset_after) -> None: ...

  def now(self) -> Any: ...

  def is_idle(self) -> Any: ...

  def get_first_reset_at(self) -> Any: ...

  def try_take(self, broker) -> Any: ...

class CustomRatelimiter(ParentBroker):
  """
  TODO

  Attributes:
    app: TODO
    name: TODO
    limit: TODO
    reset_after: TODO
    timeout: TODO
  """

  app: Any # TODO
  name: Any
  limit: Any
  reset_after: Any
  timeout: Any

  def __init__(self, app, name, limit, reset_after, inner_broker = ..., timeout = ...) -> None: # TODO
    """
    TODO

    Args:
      app: TODO
      name: TODO
      limit: TODO
      reset_after: TODO
      inner_broker: TODO
      timeout: TODO
    """

  def try_cleanup_buckets(self) -> Any:
    """
    TODO

    Returns:
      TODO
    """

  def bucket(self, loop, lock_class) -> Any: # TODO
    """
    TODO

    Args:
      loop: TODO
      lock_class: TODO

    Returns:
      TODO
    """

  def on_timed_out(self) -> Any:
    """
    TODO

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

class CustomRatelimitMixin:
  """
  TODO

  Attributes:
    custom_bucket_cache: TODO
    custom_bucket_lock: TODO
  """

  custom_bucket_cache: Any # TODO
  custom_bucket_lock: Any # TODO

  def __init__(self, **kwargs) -> None: ... # TODO

  def ratelimit(self, name, limit, reset_after, inner_broker = ..., timeout = ...) -> Any: # TODO
    """
    TODO

    Args:
      name: TODO
      limit: TODO
      reset_after: TODO
      inner_broker: TODO
      timeout: TODO

    Returns:
      TODO
    """
