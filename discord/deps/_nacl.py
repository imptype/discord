# This file was 99% AI-assisted (See the `AI_DISCLOSURE.md` file for more information).
"""
nacl.py - Contains built-in Ed25519 verification, useful when PyNaCl cannot be imported.
"""

from types import SimpleNamespace

lazy from hashlib import sha512

P = 2 ** 255 - 19
L = 2 ** 252 + 27742317777372353535851937790883648493
D = -121665 * pow(121666, -1, P) % P
SQRT_M1 = pow(2, (P - 1) // 4, P)

def add(first, second): # points are (x, y, z, t)
  x1, y1, z1, t1 = first
  x2, y2, z2, t2 = second
  a = (y1 - x1) * (y2 - x2) % P
  b = (y1 + x1) * (y2 + x2) % P
  c = 2 * D * t1 * t2 % P
  d = 2 * z1 * z2 % P
  e, f, g, h = b - a, d - c, d + c, b + a
  return e * f % P, g * h % P, f * g % P, e * h % P

def double(point):
  x, y, z, _ = point
  a, b, c = x * x % P, y * y % P, 2 * z * z % P
  e, g = (x + y) ** 2 - a - b, b - a
  f, h = g - c, -a - b
  return e * f % P, g * h % P, f * g % P, e * h % P

def decode(data): # None if it isn't a valid point
  number = int.from_bytes(data, 'little')
  sign, y = number >> 255, number & (1 << 255) - 1
  if y >= P:
    return None
  u, v = (y * y - 1) % P, (D * y * y + 1) % P
  x = u * v ** 3 * pow(u * v ** 7, (P - 5) // 8, P) % P
  if v * x * x % P != u:
    x = x * SQRT_M1 % P
  if v * x * x % P != u or (not x and sign):
    return None
  if x & 1 != sign:
    x = P - x
  return x, y, 1, x * y % P

def encode(point):
  x, y, z, _ = point
  inverse = pow(z, -1, P)
  return ((y * inverse % P) | (x * inverse % P & 1) << 255).to_bytes(32, 'little')

BASE = decode((4 * pow(5, -1, P) % P).to_bytes(32, 'little'))

class BadSignatureError(Exception):
  pass

class VerifyKey:

  def __init__(self, key):
    point = decode(key) if len(key) == 32 else None
    if point is None:
      raise ValueError('the public key must be 32 bytes and a valid point')
    self.key = bytes(key)
    x, y, z, t = point
    neg_a = -x % P, y, z, -t % P # checks s*B - k*A == R
    self.table = None, BASE, neg_a, add(BASE, neg_a)

  def verify(self, message, signature):
    if len(signature) != 64:
      raise BadSignatureError('signature was forged or corrupt')
    r, s = signature[:32], int.from_bytes(signature[32:], 'little')
    if s >= L:
      raise BadSignatureError('signature was forged or corrupt')
    k = int.from_bytes(sha512(r + self.key + message).digest(), 'little') % L
    result = 0, 1, 1, 0
    for bit in range(max(s.bit_length(), k.bit_length()) - 1, -1, -1):
      result = double(result)
      if index := (s >> bit & 1) | (k >> bit & 1) << 1:
        result = add(result, self.table[index])
    if encode(result) != r:
      raise BadSignatureError('signature was forged or corrupt')
    return message

signing = SimpleNamespace(VerifyKey = VerifyKey)
exceptions = SimpleNamespace(BadSignatureError = BadSignatureError)
