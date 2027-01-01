from pathlib import Path
import discord

router = discord.Router('/images') # example of a router

IMAGE = Path(__file__).parents[2] / 'other' / 'image.png'

class RouteCog(discord.Cog):
  def __init__(self, app):
    self.app = app
    self.i = 0

  # Example of routing for discord.App(), does nothing if you load it on discord.Bot()
  # @app.route, @discord.route, app.add_routes(), .route/get/post/etc., cogs supported too.

  @discord.get('/ping')
  async def ping(self, request):
    await request('pong')

  @discord.get('/data')
  async def data(self, request):
    await request({'ok': True})

  @discord.get('/items')
  async def items(self, request):
    await request(['apple', 'banana', 'cherry'])

  @discord.get('/count')
  async def count(self, request):
    self.i += 1
    await request(self.i)

  @discord.route('/multi', methods = ['GET', 'POST'])
  async def multi(self, request):
    await request.json({'method': request.method})

  # Example of request response shortcuts:

  @discord.get('/text')
  async def text(self, request):
    await request.text('Hello!')

  @discord.get('/html')
  async def html(self, request):
    await request.html('<h1>Hello!</h1>')

  @discord.get('/css')
  async def css(self, request):
    await request.css('h1 { color: blue; }')

  @discord.get('/js')
  async def js(self, request):
    await request.js("console.log('Hello!')")

  @discord.get('/xml')
  async def xml(self, request):
    await request.xml('<greeting>Hello!</greeting>')

  @router.get('/png') # in /images/png
  async def png(self, request):
    await request.png(IMAGE.read_bytes())

  @router.get('/svg')
  async def svg(self, request):
    await request.svg('<svg xmlns="http://www.w3.org/2000/svg" width="50" height="50"><circle cx="25" cy="25" r="20"/></svg>')

  @discord.get('/file')
  async def file(self, request):
    await request.file(IMAGE)

  @discord.get('/download')
  async def download(self, request):
    await request.download(b'Hello!', 'hello.txt')

  @discord.get('/redirect')
  async def redirect(self, request):
    await request.redirect('/ping')

  @discord.get('/nothing')
  async def nothing(self, request):
    await request.no_content()

async def setup(app):
  await app.add_cogs(RouteCog)
