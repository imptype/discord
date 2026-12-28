import sys
import logging
from enum import IntEnum
from ..abc import __title__
from ..core import format_json
from ..rest.http import USER_AGENT

lazy import json
lazy import time
lazy import random
lazy import asyncio
lazy from typing import cast
lazy from ..rest.client import WebSocket

log = logging.getLogger(__name__)

QUERY = '/?v=10&encoding=json'
URL = f'wss://gateway.discord.gg{QUERY}'
HEADERS = {'user-agent': USER_AGENT}

IDENTIFY_PROPERTIES = {'os': sys.platform, 'browser': __title__, 'device': __title__}
IDENTIFY_LOG_TEXT = ' '.join(f'{key}={value}' for key, value in IDENTIFY_PROPERTIES.items())

class CloseCode(IntEnum):
  AUTHENTICATION_FAILED = 4004
  INVALID_SHARD = 4010
  SHARDING_REQUIRED = 4011
  INVALID_API_VERSION = 4012
  INVALID_INTENTS = 4013
  DISALLOWED_INTENTS = 4014
FATAL_CODES = set(CloseCode)

class ReconnectCode(IntEnum):
  UNKNOWN_ERROR = 4000

class ResetCode(IntEnum):
  INVALID_SEQUENCE = 4007
  SESSION_TIMED_OUT = 4009
RESET_CODES = set(ResetCode)

class Opcode(IntEnum):
  DISPATCH = 0
  HEARTBEAT = 1
  IDENTIFY = 2
  RESUME = 6
  RECONNECT = 7
  INVALID_SESSION = 9
  HELLO = 10
  HEARTBEAT_ACK = 11

def try_log(level, func): # helps avoid an expensive format_debug log for no reason
  if log.isEnabledFor(level):
    log.log(level, func())

def format_debug(payload, redact = None):
  op = payload['op']
  try:
    name = Opcode(op).name
  except ValueError:
    name = 'UNKNOWN'
  text = f'op {int(op)} {name}'
  if event := payload.get('t'):
    seq = payload.get('s')
    text += f' seq={seq} {event}'
  data = format_json(payload.get('d'), redact = redact)
  return f'{text} {data}'

class Connection:
  def __init__(self, http, token, intents, on_event):
    self.http = http
    self.token = token
    self.masked_token = f'REDACTED_TOKEN_{len(token)}_CHARS'
    self.intents = intents
    self.on_event = on_event
    self.ws = cast(WebSocket, None) # set by run()
    self.sequence = None
    self.last_beat = None

  async def run(self):
    session_id = None
    resume_url = None
    while True:
      close_code = None
      is_failed = False
      is_reset = False
      is_acked = True
      self.last_beat = None
      url = f'{resume_url}{QUERY}' if resume_url else URL
      try:
        log.info(f'connecting to {url}')
        async with self.http.client.websocket(url, HEADERS) as ws:
          self.ws = ws
          heartbeat_task = None
          try:
            async for message in ws:
              if not isinstance(message, str):
                log.warning(f'ignoring unexpected {type(message).__name__} frame')
                continue
              payload = json.loads(message)
              try_log(logging.DEBUG, lambda: f'receive {format_debug(payload)}') # noqa: B023
              if payload.get('s') is not None:
                self.sequence = payload['s']

              match op := payload['op']:
                case Opcode.HELLO:
                  interval = payload['d']['heartbeat_interval'] / 1000
                  log.info(f'connected, heartbeat is every {interval:.1f}s')

                  async def heartbeat():
                    nonlocal is_acked
                    await asyncio.sleep(interval * random.random()) # add stagger # noqa: B023
                    while is_acked:
                      is_acked = False
                      try:
                        await self.beat()
                      except OSError:
                        return # socket is going away, run() handles the reconnect
                      await asyncio.sleep(interval) # noqa: B023
                    log.warning('no heartbeat ack, connection is dead')
                    await ws.close(code = ReconnectCode.UNKNOWN_ERROR)

                  heartbeat_task = asyncio.create_task(heartbeat())
                  if session_id:
                    log.info(f'resume session {session_id} from seq={self.sequence} using {resume_url}')
                    await self.send({'op': Opcode.RESUME, 'd': {
                      'token': self.token,
                      'session_id': session_id,
                      'seq': self.sequence
                    }})
                  else:
                    log.info(f'identify using auth token with properties {IDENTIFY_LOG_TEXT}')
                    log.info(str(self.intents))
                    await self.send({'op': Opcode.IDENTIFY, 'd': {
                      'token': self.token,
                      'intents': int(self.intents),
                      'properties': IDENTIFY_PROPERTIES
                    }})
                case Opcode.HEARTBEAT:
                  log.info(f'server asked for heartbeat {self.since_beat()}')
                  await self.beat()
                case Opcode.HEARTBEAT_ACK:
                  log.info(f'heartbeat ack {self.since_beat()}')
                  is_acked = True
                case Opcode.RECONNECT | Opcode.INVALID_SESSION:
                  log.warning(f'server sent {Opcode(op).name}, will close and reconnect')
                  if op == Opcode.INVALID_SESSION and not payload['d']:
                    is_reset = True
                  await ws.close(code = ReconnectCode.UNKNOWN_ERROR)
                case Opcode.DISPATCH:
                  event = payload['t']
                  match event:
                    case 'READY':
                      session_id = payload['d']['session_id']
                      resume_url = payload['d']['resume_gateway_url']
                      log.info('ready')
                    case 'RESUMED':
                      log.info('resumed')
                  await self.on_event(event, payload['d'])

          finally:
            if heartbeat_task:
              heartbeat_task.cancel()
            await ws.close(code = ReconnectCode.UNKNOWN_ERROR) # do a 4000 close so we can still resume later
        close_code = ws.close_code
      except OSError as e: # includes ConnectionError and TimeoutError
        log.warning(f'connection error: {e!r}')
        is_failed = True

      log.warning(f'closed ({close_code = })')
      if close_code in FATAL_CODES:
        raise ConnectionError(f'gateway closed with fatal code {CloseCode(close_code).name}')

      if is_reset or close_code in RESET_CODES:
        self.sequence = None
        session_id = None
        resume_url = None

      if is_failed or not session_id:
        log.warning('reconnecting in 5s')
        await asyncio.sleep(5)
      else:
        log.warning('resuming now')

  def since_beat(self):
    return f'{time.monotonic() - self.last_beat:.1f}s' if self.last_beat else 'N/A'

  async def beat(self):
    log.info(f'heartbeat {self.since_beat()}')
    self.last_beat = time.monotonic()
    await self.send({'op': Opcode.HEARTBEAT, 'd': self.sequence})

  async def send(self, payload):
    data = json.dumps(payload)
    try_log(logging.DEBUG, lambda: f'send {format_debug(payload, redact = {self.token: self.masked_token})}')
    await self.ws.send_str(data)
