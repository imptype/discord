from .types import MISSING
from .handler import Handler

lazy import uuid
lazy from typing import Any

def clean(data):
  return {key: value for key, value in data.items() if value is not None}

class Component:
  def children(self):
    return []

  def walk(self):
    yield self
    for child in self.children():
      yield from child.walk()

  def interactables(self):
    return [component for component in self.walk() if isinstance(component, Interactable)]

  def to_json(self) -> Any:
    pass

class Interactable(Component, Handler): # inherits .callback, bind() and __call__() from Handler
  def __init__(self, *, custom_id = None, disabled = False, timeout = MISSING, callback = None, id = None):
    super().__init__(callback)
    self.has_custom_id = bool(custom_id) # helps debug if it needs to be persistent
    self.custom_id = custom_id or uuid.uuid4().hex
    self.disabled = disabled
    self.timeout = timeout
    self.id = id
