import os
from workers import asgi, env # ty: ignore[import-not-found]

# Inject Cloudflare environment variables
os.environ['PUBLIC_KEY'] = env.PUBLIC_KEY
os.environ['TOKEN'] = env.TOKEN
os.environ['APPLICATION_ID'] = env.APPLICATION_ID

# Import only after injecting variables
from main import app

# TODO: make a cloudflare worker request wrapper, we aren't using asgi anymore
# when it supports python 3.15
Default = asgi.entrypoint(app)
