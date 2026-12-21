"""
route.py - lets you serve custom HTTP paths.

Example:
  @app.get('/ping')
  async def ping(request):
    await request({'pong')

Router example:
  route = Router('/api')

  @route.get('/ping') # serves /api/ping
  async def ping(request): ...
  app.add_routers(route)

In cog example:
  @discord.get('/ping')
  async def ping(self, request): ...

Notes:
- Cog's load_extension(file) & hot reload, loads Routers, but ignores Routes not from a Router.
- In a cog, @router.get, @discord.get etc. works too.
"""

from ..abc import Handler, RegistrarMixin

lazy from ..rest import HTTPStatus

class Route(Handler):
  def __init__(self, callback = None, path = None, name = None, methods = None):
    if not path or not path.startswith('/'):
      raise ValueError(f'a route path must start with a /: {path!r}')
    super().__init__(callback, name or path)
    self.path = path
    self.methods = methods or []

  async def __call__(self, request):
    if request.method not in self.methods:
      headers = {'allow': ', '.join(self.methods)}
      return await request({'error': 'method not allowed'}, HTTPStatus.METHOD_NOT_ALLOWED_405, headers)
    await self.callback(request)

class RouteMethods: # inherited by RouteMixin and Router, must implement route()
  def route(self, path, callback = None, *, name = None, methods = None):
    raise NotImplementedError

  def get(self, path, callback = None, *, name = None):
    return self.route(path, callback, name = name, methods = ['GET'])

  def post(self, path, callback = None, *, name = None):
    return self.route(path, callback, name = name, methods = ['POST'])

  def put(self, path, callback = None, *, name = None):
    return self.route(path, callback, name = name, methods = ['PUT'])

  def patch(self, path, callback = None, *, name = None):
    return self.route(path, callback, name = name, methods = ['PATCH'])

  def delete(self, path, callback = None, *, name = None):
    return self.route(path, callback, name = name, methods = ['DELETE'])

  def options(self, path, callback = None, *, name = None):
    return self.route(path, callback, name = name, methods = ['OPTIONS'])

  def head(self, path, callback = None, *, name = None):
    return self.route(path, callback, name = name, methods = ['HEAD'])

class Router(RouteMethods): # lets you prefix a path, and loadable by cog
  def __init__(self, prefix = ''):
    if prefix and not prefix.startswith('/'):
      raise ValueError(f'a router prefix must start with a /: {prefix!r}')
    self.prefix = prefix.rstrip('/')
    self.routes = []

  def route(self, path, callback = None, *, name = None, methods = None):
    def wrap(callback):
      handler = Route(callback, self.prefix + path, name, methods)
      self.routes.append(handler)
      return handler
    return wrap(callback) if callback else wrap

class RouteMixin(RouteMethods, RegistrarMixin):
  def __init__(self, **kwargs):
    super().__init__(**kwargs)
    self.registrars.update({
      Route: (self.add_routes, self.remove_routes),
      Router: (self.add_routers, self.remove_routers)
    })
    self.routes = {} # {path: Route}

  def route(self, path, callback = None, *, name = None, methods = None):
    def wrap(callback):
      handler = Route(callback, path, name, methods)
      self.add_routes(handler)
      return handler
    return wrap(callback) if callback else wrap

  def add_routes(self, *routes):
    for handler in routes:
      if not isinstance(handler, Route):
        raise ValueError(f'not a route: {handler!r}')
    for handler in routes: # allows replacement like commands, modals, components.
      handler.app = self
      self.routes[handler.path] = handler

  def remove_routes(self, *routes):
    for handler in routes:
      if not isinstance(handler, Route):
        raise ValueError(f'not a route: {handler!r}')
    for handler in routes:
      if self.routes.get(handler.path) is handler:
        handler.app = None
        del self.routes[handler.path]

  def add_routers(self, *routers):
    for router in routers:
      if not isinstance(router, Router):
        raise ValueError(f'not a router: {router!r}')
    self.add_routes(*(route for router in routers for route in router.routes))

  def remove_routers(self, *routers):
    for router in routers:
      if not isinstance(router, Router):
        raise ValueError(f'not a router: {router!r}')
    self.remove_routes(*(route for router in routers for route in router.routes))

def route(path, callback = None, *, name = None, methods = None):
  def wrap(callback):
    return Route(callback, path, name, methods)
  return wrap(callback) if callback else wrap

def get(path, callback = None, *, name = None):
  return route(path, callback, name = name, methods = ['GET'])

def post(path, callback = None, *, name = None):
  return route(path, callback, name = name, methods = ['POST'])

def put(path, callback = None, *, name = None):
  return route(path, callback, name = name, methods = ['PUT'])

def patch(path, callback = None, *, name = None):
  return route(path, callback, name = name, methods = ['PATCH'])

def delete(path, callback = None, *, name = None):
  return route(path, callback, name = name, methods = ['DELETE'])

def options(path, callback = None, *, name = None):
  return route(path, callback, name = name, methods = ['OPTIONS'])

def head(path, callback = None, *, name = None):
  return route(path, callback, name = name, methods = ['HEAD'])
