"""
test_ratelimit_ipc - tests ratelimiting handling across processes.

There are 2 processes that asyncio.gather()'s channel.send()'s X times, with a 0.5 second 
gap between each message, which forces both workers to interleave their sends, and checks
if it hits any 429s or still has good throughput.

You may notice that they acquire in batches at some point instead of perfectly alternating,
and this is intended to reduce Redis trips (requests will accumulate when suspended in the
acquire state, then make one trip to Redis with the ticket count or so).

A nice use case for this is in serverless functions too. (Consider filtering with RedisBroker!)
"""

import time
import asyncio
import logging
import multiprocessing
import discord

WORKERS = 2 # number of processes
MESSAGE_COUNT = 15 # X messages (per process)
ELAPSED_TOLERANCE = 1.2 # account for extra time for staggers at the start
STAGGER = 0.5 # seconds between each message send to stagger the asyncio.gather

MAX_ELAPSED = WORKERS * MESSAGE_COUNT * ELAPSED_TOLERANCE

class Capture(logging.Handler):
  def __init__(self):
    super().__init__(logging.WARNING)
    self.messages = []

  def emit(self, record):
    self.messages.append(record.getMessage())

def worker(worker_id, barrier, results, token, application_id, channel_ipc_id):
  capture = Capture()
  logging.getLogger('discord').addHandler(capture)
  bot = discord.Bot(token = token, application_id = application_id, ipc = discord.Redis())

  async def send(channel, n, start):
    await asyncio.sleep(STAGGER * (n - 1))
    await channel.send(f'Worker {worker_id + 1} - {n}')
    return f'{n} - {time.perf_counter() - start:.1f}s'

  async def main():
    channel = bot.model.partial_channel(channel_ipc_id)
    await asyncio.to_thread(barrier.wait, 30) # block until all workers are ready, don't block IPC events tho
    start = time.perf_counter()
    lines = await asyncio.gather(*(
      send(channel, n, start)
      for n in range(1, MESSAGE_COUNT + 1)
    ))
    worker_elapsed = time.perf_counter() - start
    await asyncio.to_thread(barrier.wait, 30) # block again until all workers are done
    await channel.send(f'Worker {worker_id + 1} result:\n' + '\n'.join(lines))
    results.put((worker_elapsed, capture.messages))

  bot.headless(main)

def test_ratelimiter_ipc(token, application_id, channel_ipc_id):
  context = multiprocessing.get_context('spawn')
  barrier = context.Barrier(WORKERS)
  results = context.Queue()
  processes = [
    context.Process(
      target = worker,
      args = (worker_id, barrier, results, token, application_id, channel_ipc_id)
    )
    for worker_id in range(WORKERS)
  ]
  for process in processes:
    process.start()
  for process in processes:
    process.join(MAX_ELAPSED + 20)
  unfinished = [process for process in processes if process.is_alive()]
  for process in unfinished:
    process.terminate()
  assert not unfinished, 'a process hung (did not finish)'

  warnings = []
  slowest = 0
  for process in processes: # noqa: B007
    worker_elapsed, worker_messages = results.get(timeout = 5)
    warnings.extend(worker_messages)
    slowest = max(slowest, worker_elapsed)

  assert not warnings, f'ratelimiter hit warnings: {warnings}'

  assert slowest < MAX_ELAPSED, (
    f'Took {slowest:.1f}s for {MESSAGE_COUNT} messages on a worker '
    f'(limit: {MAX_ELAPSED:.1f}s)'
  )
