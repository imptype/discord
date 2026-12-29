MAJOR_PARAMS = ('channel_id', 'guild_id', 'webhook_id', 'webhook_token')

class Route:
  def __init__(self, method, path, **params):
    self.method = method
    self.path = path.format(**params)
    self.key = f'{method} {path}' # key and major are used for ratelimit handling later
    self.major = '+'.join(str(params[key]) for key in MAJOR_PARAMS if key in params)
