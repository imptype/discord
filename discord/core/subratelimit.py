"""
subratelimit.py - Contains known subratelimits for Discord's ratelimits.

This file is separate because these are hard-coded and are unoffically documented. However,
these limits are nice to handle, to get extra throughput or reduce 429s, so it's included.
"""

from enum import StrEnum
from ..abc import snowflake_time

lazy from datetime import datetime, UTC

EDIT_CHANNEL = 'PATCH /channels/{channel_id}'
DELETE_MESSAGE = 'DELETE /channels/{channel_id}/messages/{message_id}'

MESSAGE_AGE_YOUNG = 10
MESSAGE_AGE_OLD = 14 * 24 * 60 * 60

class Subratelimit(StrEnum):
  STRICT_EDIT_CHANNEL = 'strict-channel-edit'
  # When you PATCH (edit) a channel with `name` or `topic` in JSON body.

  LENIENT_DELETE_MESSAGE = 'sub-10-seconds'
  # When you DELETE a message younger than 10 seconds.
  # * Maybe intended for mod bots to delete new messages with less limits.

  STRICT_DELETE_MESSAGE = 'older-than-two-weeks'
  # When you DELETE a message older than 2 weeks.
  # * Mirrors how you can't purge messages older than 2 weeks.

def get_subratelimit(route, body):
  if route.key == EDIT_CHANNEL:
    if isinstance(body, dict) and ('name' in body or 'topic' in body):
      return Subratelimit.STRICT_EDIT_CHANNEL
  elif route.key == DELETE_MESSAGE:
    message_id = route.path.rpartition('/')[2]
    age = (datetime.now(UTC) - snowflake_time(message_id)).total_seconds()
    if age < MESSAGE_AGE_YOUNG:
      return Subratelimit.LENIENT_DELETE_MESSAGE
    if age >= MESSAGE_AGE_OLD:
      return Subratelimit.STRICT_DELETE_MESSAGE
  return None
