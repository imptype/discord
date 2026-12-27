import logging
from ..ext import post
from ..core import InteractionType, ResponseType
from .verify import verify_request

lazy import json
lazy import time
lazy import asyncio
lazy from ..rest import HTTPStatus

log = logging.getLogger(__name__)

MAX_TIMESTAMP_AGE = 3 # seconds
seen_interaction_ids = set() # prevents processing duplicate interactions

@post('/interactions')
async def interactions(request):

  # Ensure verify_key exists. It should be set either on app.__init__(), or fetched dynamically on startup
  app = request.app
  if app.verify_key is None:
    log.error('the public key is not loaded yet, was the app startup skipped?')
    return await request({'error': 'app not started'}, HTTPStatus.INTERNAL_SERVER_ERROR_500)

  # Validate the request is from Discord.
  headers, body = await request.read_both()
  signature_timestamp = headers.get('x-signature-timestamp')
  signature_ed25519 = headers.get('x-signature-ed25519')
  if not verify_request(app.verify_key, signature_timestamp, signature_ed25519, body):
    # log.warning(f'invalid signature, maybe you set the interactions endpoint URL on the wrong bot?') # discord occasionally tests invalid sigs
    return await request({'error': 'invalid signature'}, HTTPStatus.UNAUTHORIZED_401)

  # Reject requests older than + 3 seconds of being created at.
  age = time.time() - int(signature_timestamp)
  if not 0 <= age <= MAX_TIMESTAMP_AGE:
    log.warning(f'ignoring stale interaction (age: {age:.2f}s), maybe your clock is desynced?')
    return await request({'error': 'stale request'}, HTTPStatus.UNAUTHORIZED_401)

  # Reject if the interaction is a duplicate.
  payload = json.loads(body)
  interaction_id = int(payload['id'])
  if interaction_id in seen_interaction_ids:
    log.warning(f'ignoring duplicate interaction (id: {interaction_id})')
    return await request({'error': 'duplicate request'}, HTTPStatus.CONFLICT_409)
  seen_interaction_ids.add(interaction_id)
  app.loop.call_later(MAX_TIMESTAMP_AGE - age, seen_interaction_ids.discard, interaction_id)

  # Now handle the interaction! (The double futures lets us respond midway in the interaction's callback)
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
      return await request.status(HTTPStatus.ACCEPTED_202) # 202 suggests still processing (may followup the defer)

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
