from typing import Any
from ..base import SyncIPC

def fmt(template, key = ...) -> Any: ...

def template_for(key) -> Any: ...

def extract(template, full_key) -> Any: ...

def close_resource(resource) -> Any: ...

class SyncRedis(SyncIPC):
  """
  TODO

  Attributes:
    broker: TODO
    url: TODO
    options: TODO
    lua: TODO
    cluster: TODO
    user_client: TODO
    owns_client: TODO
    client: TODO
    pubsub: TODO
    lock: TODO
    channel: TODO
    last_poll: TODO
    down_until: TODO
    routes: TODO
    use_thread: TODO
    reader: TODO
    stopping: TODO
  """

  broker: Any # TODO
  url: Any # TODO
  options: Any # TODO
  lua: Any # TODO
  cluster: Any # TODO
  user_client: Any
  owns_client: bool
  client: Any
  pubsub: Any
  lock: Any # TODO
  channel: Any # TODO
  last_poll: float
  down_until: float
  routes: Any # TODO
  use_thread: Any # TODO
  reader: Any
  stopping: Any # TODO

  def __init__(self, url = ..., *, use_bucket_cache = ..., use_thread = ..., lazy_load = ..., **options) -> None: # TODO
    """
    TODO

    Args:
      url: TODO
      use_bucket_cache: TODO
      use_thread: TODO
      lazy_load: TODO
      **options: TODO
    """

  @classmethod
  def from_client(cls, client, **kwargs) -> Any: # TODO
    """
    TODO

    Args:
      client: TODO
      **kwargs: TODO

    Returns:
      TODO
    """

  def start(self, ratelimiter = ...) -> Any: # TODO
    """
    TODO

    Args:
      ratelimiter: TODO

    Returns:
      TODO
    """

  def stop(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def close(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def check_hsetex(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def load_functions(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def call_function(self, name, keys, args) -> Any: # TODO
    """
    TODO

    Args:
      name: TODO
      keys: TODO
      args: TODO

    Returns:
      TODO
    """

  def mark_down(self, what) -> Any: # TODO
    """
    TODO

    Args:
      what: TODO

    Returns:
      TODO
    """

  def is_ready(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def read_pubsub(self, timeout = ...) -> Any: # TODO
    """
    TODO

    Args:
      timeout: TODO

    Returns:
      TODO
    """

  def connect(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def server_time_ms(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def load_state(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def start_reader(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def stop_reader(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def read_loop(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def poll(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def apply_message(self, payload, fresh) -> Any: # TODO
    """
    TODO

    Args:
      payload: TODO
      fresh: TODO

    Returns:
      TODO
    """

  async def learn_route(self, auth_id, route_key) -> Any: # TODO
    """
    TODO

    Args:
      auth_id: TODO
      route_key: TODO

    Returns:
      TODO
    """

  def acquire(self, auth_id, key, ticket) -> Any: # TODO
    """
    TODO

    Args:
      auth_id: TODO
      key: TODO
      ticket: TODO

    Returns:
      TODO
    """

  def write(self, items) -> Any: # TODO
    """
    TODO

    Args:
      items: TODO

    Returns:
      TODO
    """
