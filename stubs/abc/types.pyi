from typing import Any
from typing import Concatenate
from collections.abc import Callable
from collections.abc import Coroutine

MISSING: Any # TODO

def run_sync(coro) -> Any: ...

type Method[**P, R] = Callable[Concatenate[Any, P], R]

def wrap_sync[**P, R](method: Method[P, Coroutine[Any, Any, R]]) -> Method[P, R]: ...
