"""
test_ratelimit.py - tests ratelimit handling for basic channel.send()'s.

It sends X messages sequentially (for loop) in one channel, and X messages
concurrently (asyncio.gather) in another channel, and checks if it hits any 429s 
or if it took too long.
"""

import discord

lazy import time
lazy import asyncio
lazy import logging
lazy from io import StringIO

MESSAGE_COUNT = 20 # x messages to send (x2 for seq and gather)
STRESS_MESSAGE_COUNT = 200 # --stress count
ELAPSED_TOLERANCE = 1.1
DISCORD_MAX_CHARS = 2000

async def send_result(channel, text):
  if len(text) > DISCORD_MAX_CHARS:
    await channel.send(file = discord.File(StringIO(text), 'results.txt'))
  else:
    await channel.send(text)

async def seq(channel, start, count):
  for i in range(1, count + 1):
    await channel.send(f'{i} - {time.perf_counter() - start:.1f}s')

async def gather(channel, start, count):
  async def send(i):
    await channel.send(str(i))
    return f'{i} - {time.perf_counter() - start:.1f}s'

  lines = await asyncio.gather(*(send(i) for i in range(1, count + 1)))
  await send_result(channel, 'Result:\n' + '\n'.join(lines))

def test_ratelimiter(caplog, is_stress, token, application_id, channel_seq_id, channel_gather_id):
  count = STRESS_MESSAGE_COUNT if is_stress else MESSAGE_COUNT
  limit = count * ELAPSED_TOLERANCE
  bot = discord.Bot(token = token, application_id = application_id)

  async def main():
    start = time.perf_counter()
    async with asyncio.timeout(limit + 30):
      await asyncio.gather(
        seq(bot.model.partial_channel(channel_seq_id), start, count),
        gather(bot.model.partial_channel(channel_gather_id), start, count)
      )
    return time.perf_counter() - start

  elapsed = bot.headless(main)

  warnings = [
    record.getMessage()
    for record in caplog.records
    if record.levelno >= logging.WARNING
  ]
  assert not warnings, f'ratelimiter hit warnings: {warnings}'

  assert elapsed < limit, (
    f'Took {elapsed:.1f}s for {count} messages '
    f'(limit: {limit:.0f}s)'
  )
