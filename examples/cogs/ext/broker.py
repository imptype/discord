import discord

lazy import os
lazy import time
lazy import asyncio

MESSAGE_COUNT = 15

# This helps time the "async with discord.Broker:" sends, but in normal
# use there's no need to define a broker variable and touch @events at all
# The other syntax is "app.broker.spread" etc from app object.
async def gather(context, name, broker):
  lines = []
  start = time.perf_counter()

  @broker.event
  async def before_send():
    lines.append(f'{len(lines) + 1} - {time.perf_counter() - start:.2f}s')

  async with broker:
    await asyncio.gather(*(context.send(f'{name} {n}') for n in range(1, MESSAGE_COUNT + 1)))

  return f'{name} result:\n {'\n'.join(lines)}'

class BrokerCog(discord.Cog):
  def __init__(self, bot):
    self.bot = bot
    self.webhook = discord.SyncWebhook.from_url(os.getenv('WEBHOOK_URL'))

  @discord.command # default is burst
  async def burstbroker(self, context):
    result = await gather(context, 'burst', discord.BurstBroker())
    await context.send(result)

  @discord.command
  async def spreadbroker(self, context): # spreads evenly based on bucket remaining + reset_at
    result = await gather(context, 'spread', discord.SpreadBroker())
    await context.send(result)

  @discord.command
  async def twinbroker(self, context): # same as SpreadBroker, but in groups of 2
    result = await gather(context, 'twin', discord.TwinBroker())
    await context.send(result)

  @discord.command
  async def delaybroker(self, context): # waits at least 2 seconds between sends
    result = await gather(context, 'delay', discord.DelayBroker(seconds = 2))
    await context.send(result)

  @discord.command
  async def syncbroker(self, context): # use "with" instead of "async with" for sync
    def sync():
      name = 'sync spread'
      lines = []
      start = time.perf_counter()
      broker = discord.SpreadBroker()

      @broker.event
      def before_send():
        lines.append(f'{len(lines) + 1} - {time.perf_counter() - start:.2f}s')

      with broker:
        for i in range(1, MESSAGE_COUNT + 1):
          self.webhook.send(f'{name} {i}')
      return f'{name} result:\n {'\n'.join(lines)}'
    result = await asyncio.to_thread(sync)
    await context.send(result)

async def setup(bot):
  await bot.add_cogs(BrokerCog(bot))
