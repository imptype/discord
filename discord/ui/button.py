from ..abc import Interactable, clean, MISSING
from .enums import ButtonStyle, ComponentType

class Button(Interactable):
  def __init__(self, label, *, style = ButtonStyle.Primary, custom_id = None, disabled = False, timeout = MISSING, callback = None, row = None, id = None):
    if not label: # TODO: add emoji support, label is not required if you pass an emoji (unlike overflows)
      raise ValueError('button label is required')
    super().__init__(custom_id = custom_id, disabled = disabled, timeout = timeout, callback = callback, id = id)
    self.label = label
    self.style = ButtonStyle(style)
    self.row = row # action row index using regular View

  def to_json(self):
    return clean({
      'type': ComponentType.BUTTON,
      'id': self.id,
      'style': self.style,
      'label': self.label,
      'custom_id': self.custom_id,
      'disabled': self.disabled
    })

def button(label, *, style = ButtonStyle.Primary, custom_id = None, disabled = False, timeout = MISSING, callback = None, row = None, id = None):
  def wrap(callback):
    return Button(label, style = style, custom_id = custom_id, disabled = disabled, timeout = timeout, callback = callback, row = row, id = id)
  return wrap(callback) if callback else wrap
