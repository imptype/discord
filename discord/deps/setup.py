import logging

lazy from importlib import import_module

log = logging.getLogger(__name__)

LIBRARIES = {'aiohttp', 'orjson', 'nacl'}

def load(module):

  # Guard for accidental accesses.
  if module not in LIBRARIES:
    raise AttributeError(module)

  # Try import the package.
  try:
    result = import_module(module)
  except ModuleNotFoundError as error:

    # If the package exists but fails to import, raise, it's a package issue.
    if error.name != module:
      raise

    # If the package does not exist, fall back to our version.
    log.info(f'using built-in {module}')
    return import_module(f'._{module}', __package__)

  # For PyNaCl, import the submodules. Our built-in version uses SimpleNamespace.
  if module == 'nacl':
    import_module('nacl.signing')
    import_module('nacl.exceptions')

  # Expects real dependencies to have .__version__ attribute on them.
  log.info(f'using {module} v{getattr(result, '__version__', '?')}')
  return result
