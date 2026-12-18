import discord

lazy import asyncio

class TypingCog(discord.Cog):
  def __init__(self, bot):
    self.bot = bot

  @discord.command
  async def dotyping(self, context): # types for about 10 seconds
    await context.channel.typing()

  @discord.command
  async def longtyping(self, context): # continuously types in the with block, can stack
    async with context.typing():
      await asyncio.sleep(12)
      await context.send('25% done')
      await asyncio.sleep(12)
      await context.send('50% done')
      await asyncio.sleep(12)
      await context.send('75% done')
      await asyncio.sleep(12)
    await context.send('100% done')

  @discord.command
  async def dmtyping(self, context):
    async with context.author.typing():
      await asyncio.sleep(3) # show the is typing... animation in DMs when processing a long task before sending the message
      await context.author.send('hi')

async def setup(bot):
  await bot.add_cogs(TypingCog)
