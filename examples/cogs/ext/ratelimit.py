import discord

lazy import asyncio

class RatelimitCog(discord.Cog):
  def __init__(self, bot):
    self.bot = bot
    self.ratelimit = bot.ratelimit('name', limit = 3, reset_after = 10, timeout = 5)
    self.ratelimit2 = bot.ratelimit('name', limit = 3, reset_after = 10, timeout = 0) # on busy
    self.index = 0
    self.index2 = 0

  # A custom ratelimit is a type of cooldown, instead of rejecting on acquire it
  # can instead wait and then go through. Timeout = None means it waits forever.
  @discord.command
  async def customratelimit(self, context):
    index = self.index
    self.index += 1
    await context.send(f'{index} entering ratelimit...')
    try:
      async with self.ratelimit:
        await asyncio.sleep(10) # simulates like an external api fetch or something
    except discord.RatelimitTimeout:
      await context.send(f'{index} ratelimit timed out!')
    else:
      await context.send(f'{index} ratelimit finished without timing out')

  @discord.command
  async def customratelimit2(self, context): # example of just raise when busy instead of waiting
    index = self.index2
    self.index2 += 1
    await context.send(f'{index} entering ratelimit...')
    try:
      async with self.ratelimit2:
        await asyncio.sleep(10)
    except discord.RatelimitTimeout:
      await context.send(f'{index} too many people are using this resource right now, try again later!')
    else:
      await context.send(f'{index} ratelimit finished without timing out')

async def setup(bot):
  await bot.add_cogs(RatelimitCog(bot))
