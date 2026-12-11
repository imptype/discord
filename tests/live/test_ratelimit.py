"""
test_ratelimit.py - tests ratelimit handling for basic channel.send()'s.

It sends X messages sequentially (for loop) in one channel, and X messages
concurrently (asyncio.gather) in another channel, and checks if it hits any 429s 
or if it took too long.
"""

import time
import asyncio
import logging
import discord

MESSAGE_COUNT = 15 # x messages to send (x2 for seq and gather)
ELAPSED_TOLERANCE = 1.1

async def seq(channel, start):
  for i in range(1, MESSAGE_COUNT + 1):
    await channel.send(f'{i} - {time.perf_counter() - start:.1f}s')

async def gather(channel, start):
  async def send(i):
    await channel.send(str(i))
    return f'{i} - {time.perf_counter() - start:.1f}s'

  lines = await asyncio.gather(*(send(i) for i in range(1, MESSAGE_COUNT + 1)))
  await channel.send('Result:\n' + '\n'.join(lines))

def test_ratelimiter(caplog, token, application_id, channel_seq_id, channel_gather_id):
  bot = discord.Bot(token = token, application_id = application_id)

  async def main():
    start = time.perf_counter()
    async with asyncio.timeout(MESSAGE_COUNT * ELAPSED_TOLERANCE + 30):
      await asyncio.gather(
        seq(bot.model.partial_channel(channel_seq_id), start),
        gather(bot.model.partial_channel(channel_gather_id), start)
      )
    return time.perf_counter() - start

  elapsed = bot.headless(main)

  warnings = [
    record.getMessage()
    for record in caplog.records
    if record.levelno >= logging.WARNING
  ]
  assert not warnings, f'ratelimiter hit warnings: {warnings}'

  assert elapsed < MESSAGE_COUNT * ELAPSED_TOLERANCE, (
    f'Took {elapsed:.1f}s for {MESSAGE_COUNT} messages '
    f'(limit: {MESSAGE_COUNT * ELAPSED_TOLERANCE:.0f}s)'
  )
