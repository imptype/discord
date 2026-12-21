from pathlib import Path
import discord

router = discord.Router()

IMAGE = Path(__file__).parents[2] / 'other' / 'image.png'

# Example of routing for discord.App(), does nothing if you load it on discord.Bot()
# @app.route, @discord.route, app.add_routes(), .route/get/post/etc., cogs supported too.

@router.get('/ping')
async def ping(request):
  await request('pong')

@router.get('/data')
async def data(request):
  await request({'ok': True})

@router.get('/items')
async def items(request):
  await request(['apple', 'banana', 'cherry'])

@router.get('/image')
async def image(request):
  await request(IMAGE.read_bytes(), content_type = 'image/png')

@router.get('/html')
async def html(request):
  await request('<h1>Hello!</h1>', content_type = 'text/html')

@router.route('/multi', methods = ['GET', 'POST'])
async def multi(request):
  await request({'method': request.method})
