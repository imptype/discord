# This file was 99% AI-assisted (See the `AI_DISCLOSURE.md` file for more information).
"""
verify.py - Ed25519 signature verification for HTTP interactions (RFC 8032).

Reference: https://www.rfc-editor.org/rfc/rfc8032.html
"""

lazy from hashlib import sha512

FIELD_PRIME = 2 ** 255 - 19
GROUP_ORDER = 2 ** 252 + 27742317777372353535851937790883648493
CURVE_D = -121665 * pow(121666, -1, FIELD_PRIME) % FIELD_PRIME
SQRT_MINUS_ONE = pow(2, (FIELD_PRIME - 1) // 4, FIELD_PRIME)

def add_points(first, second): # points are (x, y, z_scale, xy_product)
  x1, y1, z_scale1, xy_product1 = first
  x2, y2, z_scale2, xy_product2 = second
  difference_product = (y1 - x1) * (y2 - x2) % FIELD_PRIME
  sum_product = (y1 + x1) * (y2 + x2) % FIELD_PRIME
  curve_term = 2 * CURVE_D * xy_product1 * xy_product2 % FIELD_PRIME
  scale_term = 2 * z_scale1 * z_scale2 % FIELD_PRIME
  x_numerator = sum_product - difference_product
  x_denominator = scale_term + curve_term
  y_numerator = sum_product + difference_product
  y_denominator = scale_term - curve_term
  return (
    x_numerator * y_denominator % FIELD_PRIME,
    y_numerator * x_denominator % FIELD_PRIME,
    y_denominator * x_denominator % FIELD_PRIME,
    x_numerator * y_numerator % FIELD_PRIME
  )

def double_point(point):
  x, y, z_scale, _ = point
  x_squared = x * x % FIELD_PRIME
  y_squared = y * y % FIELD_PRIME
  double_z_squared = 2 * z_scale * z_scale % FIELD_PRIME
  x_numerator = (x + y) ** 2 - x_squared - y_squared
  x_denominator = y_squared - x_squared
  y_numerator = -x_squared - y_squared
  y_denominator = x_denominator - double_z_squared
  return (
    x_numerator * y_denominator % FIELD_PRIME,
    x_denominator * y_numerator % FIELD_PRIME,
    y_denominator * x_denominator % FIELD_PRIME,
    x_numerator * y_numerator % FIELD_PRIME
  )

def decode_point(data): # None if it isn't a valid point
  number = int.from_bytes(data, 'little')
  sign = number >> 255
  y = number & (1 << 255) - 1
  if y >= FIELD_PRIME:
    return None
  x_squared_numerator = (y * y - 1) % FIELD_PRIME
  x_squared_denominator = (CURVE_D * y * y + 1) % FIELD_PRIME
  x = x_squared_numerator * x_squared_denominator ** 3 * pow(x_squared_numerator * x_squared_denominator ** 7, (FIELD_PRIME - 5) // 8, FIELD_PRIME) % FIELD_PRIME
  if x_squared_denominator * x * x % FIELD_PRIME != x_squared_numerator:
    x = x * SQRT_MINUS_ONE % FIELD_PRIME
  if x_squared_denominator * x * x % FIELD_PRIME != x_squared_numerator or (not x and sign):
    return None
  if x & 1 != sign:
    x = FIELD_PRIME - x
  return x, y, 1, x * y % FIELD_PRIME

def encode_point(point):
  x, y, z_scale, _ = point
  inverse = pow(z_scale, -1, FIELD_PRIME)
  return ((y * inverse % FIELD_PRIME) | (x * inverse % FIELD_PRIME & 1) << 255).to_bytes(32, 'little')

BASE_POINT = decode_point((4 * pow(5, -1, FIELD_PRIME) % FIELD_PRIME).to_bytes(32, 'little'))

def make_verify_key(public_key): # hex string -> (key bytes, lookup table)
  key = bytes.fromhex(public_key)
  point = decode_point(key) if len(key) == 32 else None
  if point is None:
    raise ValueError('the public key must be 32 bytes and a valid point')
  x, y, z_scale, xy_product = point
  negated = -x % FIELD_PRIME, y, z_scale, -xy_product % FIELD_PRIME # to check signature_scalar*B - challenge*A == R
  return key, (None, BASE_POINT, negated, add_points(BASE_POINT, negated))

def verify_request(verify_key, signature_timestamp, signature_ed25519, body):
  if not signature_timestamp or not signature_ed25519:
    return False

  try:
    signature = bytes.fromhex(signature_ed25519)
  except ValueError:
    return False
  if len(signature) != 64:
    return False
  encoded_r = signature[:32]
  signature_scalar = int.from_bytes(signature[32:], 'little')
  if signature_scalar >= GROUP_ORDER:
    return False

  key, table = verify_key
  message = signature_timestamp.encode() + body
  challenge = int.from_bytes(sha512(encoded_r + key + message).digest(), 'little') % GROUP_ORDER
  result = 0, 1, 1, 0
  for bit in range(max(signature_scalar.bit_length(), challenge.bit_length()) - 1, -1, -1):
    result = double_point(result)
    if index := (signature_scalar >> bit & 1) | (challenge >> bit & 1) << 1:
      result = add_points(result, table[index])
  return encode_point(result) == encoded_r
