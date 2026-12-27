from enum import IntEnum

class HTTPStatus(IntEnum):
  OK_200 = 200
  ACCEPTED_202 = 202
  NO_CONTENT_204 = 204

  FOUND_302 = 302

  BAD_REQUEST_400 = 400
  UNAUTHORIZED_401 = 401
  NOT_FOUND_404 = 404
  METHOD_NOT_ALLOWED_405 = 405
  REQUEST_TIMEOUT_408 = 408
  CONFLICT_409 = 409
  CONTENT_TOO_LARGE_413 = 413
  URI_TOO_LONG_414 = 414
  TOO_MANY_REQUESTS_429 = 429
  REQUEST_HEADER_FIELDS_TOO_LARGE_431 = 431

  INTERNAL_SERVER_ERROR_500 = 500
  NOT_IMPLEMENTED_501 = 501
  BAD_GATEWAY_502 = 502
  GATEWAY_TIMEOUT_504 = 504

  # Cloudflare's custom "524 A Timeout Occurred" status:
  CLOUDFLARE_TIMEOUT_524 = 524

  def __str__(self): # converts enum object to a '200 Ok' string
    phrase = self.name.removesuffix(f'_{self.value}').replace('_', ' ').title()
    return f'{self.value} {phrase}'
