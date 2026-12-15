lazy from typing import Any, Concatenate
lazy from collections.abc import Callable, Coroutine

MISSING = sentinel('MISSING')

def run_sync(coro):
  try:
    coro.send(None)
  except StopIteration as stop:
    return stop.value
  coro.close()
  raise RuntimeError('coroutine tried to suspend in sync mode')

# typehints help preserve the autocomplete for local development
type Method[**P, R] = Callable[Concatenate[Any, P], R]
def wrap_sync[**P, R](method: Method[P, Coroutine[Any, Any, R]]) -> Method[P, R]:
  def wrapper(self, *args, **kwargs):
    return run_sync(method(self, *args, **kwargs))
  return wrapper
