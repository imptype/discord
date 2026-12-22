from pathlib import Path
import discord

lazy import io
lazy from PIL import Image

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

i = 0
@router.get('/count')
async def count(request):
  global i
  i += 1
  await request(i)

@router.route('/multi', methods = ['GET', 'POST'])
async def multi(request):
  await request.json({'method': request.method})

# Example of request response shortcuts:

@router.get('/text')
async def text(request):
  await request.text('Hello!')

@router.get('/html')
async def html(request):
  await request.html('<h1>Hello!</h1>')

@router.get('/css')
async def css(request):
  await request.css('h1 { color: blue; }')

@router.get('/js')
async def js(request):
  await request.js("console.log('Hello!')")

@router.get('/xml')
async def xml(request):
  await request.xml('<greeting>Hello!</greeting>')

@router.get('/png')
async def png(request):
  await request.png(IMAGE.read_bytes())

def convert(kind): # converts the example image.png to .gif .jpg etc
  buffer = io.BytesIO()
  Image.open(IMAGE).convert('RGB').save(buffer, kind)
  return buffer.getvalue()

@router.get('/jpeg')
async def jpeg(request):
  await request.jpeg(convert('JPEG'))

@router.get('/gif')
async def gif(request):
  await request.gif(convert('GIF'))

@router.get('/webp')
async def webp(request):
  await request.webp(convert('WEBP'))

@router.get('/svg')
async def svg(request):
  await request.svg('<svg xmlns="http://www.w3.org/2000/svg" width="50" height="50"><circle cx="25" cy="25" r="20"/></svg>')

@router.get('/file')
async def file(request):
  await request.file(IMAGE)

@router.get('/download')
async def download(request):
  await request.download(b'Hello!', 'hello.txt')

@router.get('/redirect')
async def redirect(request):
  await request.redirect('/ping')

@router.get('/nothing')
async def nothing(request):
  await request.no_content()
