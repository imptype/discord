from typing import Any
from ..base import IPC

KEY_HASH: str
KEY_ROUTE: str
KEY_BUCKET: str
KEY_QUEUE: str
CHANNEL: str
DEFAULT_ID: str
WIRE_VERSION: int
SUBSCRIBE_TIMEOUT: int
BUCKET_KINDS: Any

def is_route_key(key) -> Any: ...

def read_lua() -> Any: ...

def encode_id(auth_id) -> Any: ...

def decode_id(auth_id) -> Any: ...

async def close_resource(resource) -> Any: ...

class Redis(IPC):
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
    counter: TODO
    pending_subs: TODO
    catchup_tasks: TODO
    inbox_channel: TODO
    tasks: TODO
    routes: TODO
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
  counter: Any # TODO
  pending_subs: Any # TODO
  catchup_tasks: Any # TODO
  inbox_channel: Any # TODO
  tasks: Any # TODO
  routes: Any # TODO

  def __init__(self, url = ..., *, use_bucket_cache = ..., use_global_cache = ..., lazy_load = ..., **options) -> None: # TODO
    """
    TODO

    Args:
      url: TODO
      use_bucket_cache: TODO
      use_global_cache: TODO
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

  async def start(self, ratelimiter) -> Any: # TODO
    """
    TODO

    Args:
      ratelimiter: TODO

    Returns:
      TODO
    """

  async def check_hsetex(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  async def load_functions(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  async def load_function(self, target, code) -> Any: # TODO
    """
    TODO

    Args:
      target: TODO
      code: TODO

    Returns:
      TODO
    """

  async def call_function(self, name, keys, args) -> Any: # TODO
    """
    TODO

    Args:
      name: TODO
      keys: TODO
      args: TODO

    Returns:
      TODO
    """

  async def stop(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  async def close(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  async def cleanup(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  async def subscribe(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def expect_subscribe(self, channel) -> Any: # TODO
    """
    TODO

    Args:
      channel: TODO

    Returns:
      TODO
    """

  def confirm_subscribe(self, channel) -> Any: # TODO
    """
    TODO

    Args:
      channel: TODO

    Returns:
      TODO
    """

  def fmt(self, template, auth_id = ..., key = ...) -> Any: # TODO
    """
    TODO

    Args:
      template: TODO
      auth_id: TODO
      key: TODO

    Returns:
      TODO
    """

  def extract(self, template, auth_id, full_key) -> Any: # TODO
    """
    TODO

    Args:
      template: TODO
      auth_id: TODO
      full_key: TODO

    Returns:
      TODO
    """

  def state_key(self, kind, auth_id, key = ...) -> Any: # TODO
    """
    TODO

    Args:
      kind: TODO
      auth_id: TODO
      key: TODO

    Returns:
      TODO
    """

  def queue_key(self, auth_id, key) -> Any: # TODO
    """
    TODO

    Args:
      auth_id: TODO
      key: TODO

    Returns:
      TODO
    """

  async def subscribe_inbox(self, id) -> Any: # TODO
    """
    TODO

    Args:
      id: TODO

    Returns:
      TODO
    """

  async def publish_message(self, to, sender, args) -> Any: # TODO
    """
    TODO

    Args:
      to: TODO
      sender: TODO
      args: TODO

    Returns:
      TODO
    """

  def on_inbox_message(self, payload) -> Any: # TODO
    """
    TODO

    Args:
      payload: TODO

    Returns:
      TODO
    """

  def global_member(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  async def load(self, auth_id) -> Any: # TODO
    """
    TODO

    Args:
      auth_id: TODO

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

  async def load_route(self, auth_id, route_key) -> Any: # TODO
    """
    TODO

    Args:
      auth_id: TODO
      route_key: TODO

    Returns:
      TODO
    """

  async def acquire(self, auth_id, key, ticket, global_limit, bucket, want, global_want) -> Any: # TODO
    """
    TODO

    Args:
      auth_id: TODO
      key: TODO
      ticket: TODO
      global_limit: TODO
      bucket: TODO
      want: TODO
      global_want: TODO

    Returns:
      TODO
    """

  async def write(self, items) -> Any: # TODO
    """
    TODO

    Args:
      items: TODO

    Returns:
      TODO
    """

  async def write_group(self, items) -> Any: # TODO
    """
    TODO

    Args:
      items: TODO

    Returns:
      TODO
    """

  async def read_pubsub(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  async def read_loop(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  async def reconnect(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  async def catch_up(self, auth_ids, confirmed) -> Any: # TODO
    """
    TODO

    Args:
      auth_ids: TODO
      confirmed: TODO

    Returns:
      TODO
    """

  async def janitor(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def on_ratelimit_message(self, payload) -> Any: # TODO
    """
    TODO

    Args:
      payload: TODO

    Returns:
      TODO
    """

  async def server_time_ms(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  async def read_state(self, auth_id) -> Any: # TODO
    """
    TODO

    Args:
      auth_id: TODO

    Returns:
      TODO
    """
