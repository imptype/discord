from ..models.params import Payload

lazy from ..deps import orjson

class Request:
  def __init__(self, app, scope, receive, send):
    self.app = app
    self.scope = scope
    self.receive = receive
    self.method = scope['method']
    self.path = scope['path']
    self.send = send
    self.is_sent = False

  def headers(self): # a call avoids an unnecessary iteration
    return {
      k.decode().lower(): v.decode()
      for k, v in self.scope['headers']
    }

  async def read(self):
    body = b'' # TODO: add security
    while True:
      event = await self.receive()
      body += event.get('body', b'')
      if not event.get('more_body'):
        return body

  async def __call__(self, obj = None, status = 200, headers = None, content_type = None):
    if self.is_sent:
      raise RuntimeError('response has already been sent')

    if isinstance(obj, Payload): # internally Payload resolves to either json or multipart
      payload_type, body = obj.encode()
      content_type = content_type or payload_type
    elif isinstance(obj, (dict, list)):
      body = orjson.dumps(obj)
      content_type = content_type or 'application/json'
    elif isinstance(obj, str):
      body = obj.encode()
      content_type = content_type or 'text/plain; charset=utf-8'
    elif isinstance(obj, bytes): # content_type can be overridden at any time, for PNGs etc.
      body = obj
      content_type = content_type or 'application/octet-stream'
    elif obj is None:
      body = b''
    else:
      raise TypeError(f'unsupported response body: {type(obj).__name__}')

    response_headers = []
    if content_type:
      response_headers.append((b'content-type', content_type.encode()))
    response_headers.append((b'content-length', str(len(body)).encode()))

    if headers:
      if isinstance(headers, dict):
        headers = headers.items()
      for key, value in headers:
        if isinstance(key, str):
          key = key.encode()
        if isinstance(value, str):
          value = value.encode()
        response_headers.append((key.lower(), value))

    self.is_sent = True
    await self.send({
      'type': 'http.response.start',
      'status': int(status),
      'headers': response_headers
    })
    await self.send({
      'type': 'http.response.body',
      'body': body
    }) # TODO: support streaming via 'more_body' (and in rest/http.py too)
