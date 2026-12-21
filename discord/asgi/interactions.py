import logging
from ..ext import post
from ..core import InteractionType, ResponseType

lazy import asyncio
lazy from ..deps import nacl, orjson
lazy from ..rest import HTTPStatus

log = logging.getLogger(__name__)

@post('/interactions')
async def interactions(request):

  # Ensure verify_key exists. It should be set either on app.__init__(), or fetched dynamically on startup
  # so if it doesn't exist, it means the lifespan never ran, which happens in older versions of Vercel.
  app = request.app
  if app.verify_key is None:
    log.error('the public key is not loaded yet, was the app startup (lifespan) skipped?')
    return await request({'error': 'app not started'}, HTTPStatus.INTERNAL_SERVER_ERROR_500)

  # Validate the request is from Discord.
  headers = request.headers()
  body = await request.read()
  try:
    app.verify_key.verify(
      headers.get('x-signature-timestamp', '').encode() + body,
      bytes.fromhex(headers.get('x-signature-ed25519', ''))
    )
  except nacl.exceptions.BadSignatureError, ValueError:
    return await request({'error': 'invalid signature'}, HTTPStatus.UNAUTHORIZED_401)

  # Now handle the interaction! (The double futures lets us respond midway in the interaction's callback)
  payload = orjson.loads(body)
  response_ack_future = app.loop.create_future()
  try:
    match kind := payload['type']:
      case InteractionType.PING:
        return await request({'type': ResponseType.PONG}, HTTPStatus.OK_200)
      case InteractionType.APPLICATION_COMMAND:
        coro = app.run_command
      case InteractionType.MESSAGE_COMPONENT:
        coro = app.run_component
      case InteractionType.APPLICATION_COMMAND_AUTOCOMPLETE:
        coro = app.run_autocomplete
      case InteractionType.MODAL_SUBMIT:
        coro = app.run_modal
      case _:
        log.error(f'unsupported interaction type: {kind!r}')
        return await request({'error': 'unsupported interaction type'}, HTTPStatus.NOT_IMPLEMENTED_501)

    interaction_id = int(payload['id'])
    response_future = app.loop.create_future()
    app.pending_interactions[interaction_id] = (response_future, response_ack_future)
    task = app.spawn(coro(payload, is_from_http = True))
    try:
      await asyncio.wait({response_future, task}, return_when = asyncio.FIRST_COMPLETED)
    finally:
      app.pending_interactions.pop(interaction_id, None)
    if response_future.done():
      result = response_future.result()
      if result:
        return await request(result, HTTPStatus.OK_200)
      return await request(None, HTTPStatus.ACCEPTED_202)

    error = task.exception()
    data = payload['data']
    name = data.get('name') or data.get('custom_id')
    if error:
      log.error(f'{name!r} errored before it could respond to the interaction', exc_info = error)
    else:
      log.warning(f'{name!r} completed but forgot to respond to the interaction')
    return await request({'error': 'interaction failed'}, HTTPStatus.INTERNAL_SERVER_ERROR_500)
  finally:
    if not response_ack_future.done():
      response_ack_future.set_result(None)
