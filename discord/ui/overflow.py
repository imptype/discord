"""
overflow.py - A "..." button that when clicked, opens a window of up to 8 buttons.

Usage:

  @discord.overflow_item('hello', custom_id = 'overflow:hello')
  async def hello_item(interaction):
    await interaction.response.send('clicked hello in overflow button')

  button = OverflowButton(OverflowGroup(hello_item))
  
  view = LayoutView(ActionRow(button))

  or as accessory:
  view = LayoutView(Section(TextDisplay('etc'), accessory = button))
"""

from ..abc import Component, Interactable, clean, MISSING
from .enums import ComponentType, OverflowItemStyle

class OverflowItem(Interactable):
  def __init__(self, label, *, style = OverflowItemStyle.Default, description = None, url = None,
    custom_id = None, disabled = False, timeout = MISSING, callback = None, id = None):
    if not label:
      raise ValueError('overflow item label is required')
    if url:
      if custom_id:
        raise ValueError('overflow link item must not have a custom_id')
    super().__init__(custom_id = custom_id, disabled = disabled, timeout = timeout, callback = callback, id = id)
    self.label = label
    self.style = OverflowItemStyle.Link if url else OverflowItemStyle(style) # auto
    self.description = description
    self.url = url

  def to_json(self):
    return clean({
      'type': ComponentType.MENU_ACTION_ITEM,
      'id': self.id,
      'style': self.style,
      'label': self.label,
      'description': self.description,
      'custom_id': None if self.url else self.custom_id,
      'url': self.url,
      'disabled': self.disabled
    })

class OverflowGroup(Component):
  def __init__(self, *items, label = None):
    self.items = list(items)
    self.label = label

  def children(self):
    return self.items

  def to_json(self):
    return clean({'label': self.label, 'components': [item.to_json() for item in self.items]})

class OverflowButton(Component):
  def __init__(self, *groups, row = None, id = None):
    self.groups = list(groups)
    self.row = row
    self.id = id

  def children(self):
    return self.groups

  def to_json(self):
    return clean({
      'type': ComponentType.OVERFLOW_MENU,
      'id': self.id,
      'groups': [group.to_json() for group in self.groups]
    })

def overflow_item(label, *, style = OverflowItemStyle.Default, description = None, custom_id = None,
  disabled = False, timeout = MISSING, callback = None, id = None):
  def wrap(callback):
    return OverflowItem(label, style = style, description = description, custom_id = custom_id,
      disabled = disabled, timeout = timeout, callback = callback, id = id)
  return wrap(callback) if callback else wrap
