"""
orjson.py - Defaults to Python's standard json library when orjson is not found.
"""

from json import JSONDecodeError, loads # noqa: F401

lazy import json

def dumps(obj):
  return json.dumps(
    obj,
    separators = (',', ':'), # orjson does not put space after , or :
    ensure_ascii = False, # orjson does not escape (use é over \u00e9)
    allow_nan = False # orjson converts NaN to None but we raise ValueError instead
  ).encode() # orjson returns as bytes
