from typing import Any

P: Any
L: Any
D: Any
SQRT_M1: Any

def add(first, second) -> Any: ...

def double(point) -> Any: ...

def decode(data) -> Any: ...

def encode(point) -> Any: ...

BASE: Any

class BadSignatureError(Exception): ...

class VerifyKey:
  key: Any
  table: Any

  def __init__(self, key) -> None: ...

  def verify(self, message, signature) -> Any: ...

class signing:
  VerifyKey = VerifyKey

class exceptions:
  BadSignatureError = BadSignatureError
