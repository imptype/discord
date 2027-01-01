from typing import Any
from ..abc import Handler
from ..abc import RegistrarMixin

class Route(Handler):
  path: Any
  methods: Any

  def __init__(self, callback = ..., path = ..., name = ..., methods = ...) -> None: ...

  async def __call__(self, request) -> Any: ...

class RouteMethods:
  def route(self, path, callback = ..., *, name = ..., methods = ...) -> Any: ...

  def get(self, path, callback = ..., *, name = ...) -> Any: ...

  def post(self, path, callback = ..., *, name = ...) -> Any: ...

  def put(self, path, callback = ..., *, name = ...) -> Any: ...

  def patch(self, path, callback = ..., *, name = ...) -> Any: ...

  def delete(self, path, callback = ..., *, name = ...) -> Any: ...

  def options(self, path, callback = ..., *, name = ...) -> Any: ...

  def head(self, path, callback = ..., *, name = ...) -> Any: ...

class Router(RouteMethods):
  """
  TODO

  Attributes:
    prefix: TODO
    routes: TODO
  """

  prefix: Any # TODO
  routes: Any # TODO

  def __init__(self, prefix = ...) -> None: # TODO
    """
    TODO

    Args:
      prefix: TODO
    """

  def route(self, path, callback = ..., *, name = ..., methods = ...) -> Any: # TODO
    """
    TODO

    Args:
      path: TODO
      callback: TODO
      name: TODO
      methods: TODO

    Returns:
      TODO
    """

class RouteMixin(RouteMethods, RegistrarMixin):
  """
  TODO

  Attributes:
    routes: TODO
  """

  routes: Any # TODO

  def __init__(self, **kwargs) -> None: ... # TODO

  def route(self, path, callback = ..., *, name = ..., methods = ...) -> Any: # TODO
    """
    TODO

    Args:
      path: TODO
      callback: TODO
      name: TODO
      methods: TODO

    Returns:
      TODO
    """

  def add_routes(self, *routes) -> Any: # TODO
    """
    TODO

    Args:
      *routes: TODO

    Returns:
      TODO
    """

  def remove_routes(self, *routes) -> Any: # TODO
    """
    TODO

    Args:
      *routes: TODO

    Returns:
      TODO
    """

  def add_routers(self, *routers) -> Any: # TODO
    """
    TODO

    Args:
      *routers: TODO

    Returns:
      TODO
    """

  def remove_routers(self, *routers) -> Any: # TODO
    """
    TODO

    Args:
      *routers: TODO

    Returns:
      TODO
    """

def route(path, callback = ..., *, name = ..., methods = ...) -> Any: # TODO
  """
  TODO

  Args:
    path: TODO
    callback: TODO
    name: TODO
    methods: TODO

  Returns:
    TODO
  """

def get(path, callback = ..., *, name = ...) -> Any: # TODO
  """
  TODO

  Args:
    path: TODO
    callback: TODO
    name: TODO

  Returns:
    TODO
  """

def post(path, callback = ..., *, name = ...) -> Any: # TODO
  """
  TODO

  Args:
    path: TODO
    callback: TODO
    name: TODO

  Returns:
    TODO
  """

def put(path, callback = ..., *, name = ...) -> Any: # TODO
  """
  TODO

  Args:
    path: TODO
    callback: TODO
    name: TODO

  Returns:
    TODO
  """

def patch(path, callback = ..., *, name = ...) -> Any: # TODO
  """
  TODO

  Args:
    path: TODO
    callback: TODO
    name: TODO

  Returns:
    TODO
  """

def delete(path, callback = ..., *, name = ...) -> Any: # TODO
  """
  TODO

  Args:
    path: TODO
    callback: TODO
    name: TODO

  Returns:
    TODO
  """

def options(path, callback = ..., *, name = ...) -> Any: # TODO
  """
  TODO

  Args:
    path: TODO
    callback: TODO
    name: TODO

  Returns:
    TODO
  """

def head(path, callback = ..., *, name = ...) -> Any: # TODO
  """
  TODO

  Args:
    path: TODO
    callback: TODO
    name: TODO

  Returns:
    TODO
  """
