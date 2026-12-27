from .setup import load

lazy from typing import TYPE_CHECKING

if TYPE_CHECKING:
  from . import _aiohttp as aiohttp
else:
  def __getattr__(name):
    value = globals()[name] = load(name)
    return value
