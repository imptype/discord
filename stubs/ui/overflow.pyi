from typing import Any
from ..abc import Component
from ..abc import Interactable

class OverflowItem(Interactable):
  """
  TODO

  Attributes:
    label: TODO
    style: TODO
    description: TODO
    url: TODO
  """

  label: Any # TODO
  style: Any # TODO
  description: Any # TODO
  url: Any # TODO

  def __init__(self, label, *, style = ..., description = ..., url = ..., custom_id = ..., disabled = ..., timeout = ..., callback = ..., id = ...) -> None: # TODO
    """
    TODO

    Args:
      label: TODO
      style: TODO
      description: TODO
      url: TODO
      custom_id: TODO
      disabled: TODO
      timeout: TODO
      callback: TODO
      id: TODO
    """

  def to_json(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

class OverflowGroup(Component):
  """
  TODO

  Attributes:
    items: TODO
    label: TODO
  """

  items: Any # TODO
  label: Any # TODO

  def __init__(self, *items, label = ...) -> None: # TODO
    """
    TODO

    Args:
      *items: TODO
      label: TODO
    """

  def children(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def to_json(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

class OverflowButton(Component):
  """
  TODO

  Attributes:
    groups: TODO
    row: TODO
    id: TODO
  """

  groups: Any # TODO
  row: Any # TODO
  id: Any # TODO

  def __init__(self, *groups, row = ..., id = ...) -> None: # TODO
    """
    TODO

    Args:
      *groups: TODO
      row: TODO
      id: TODO
    """

  def children(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

  def to_json(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

def overflow_item(label, *, style = ..., description = ..., custom_id = ..., disabled = ..., timeout = ..., callback = ..., id = ...) -> Any: # TODO
  """
  TODO

  Args:
    label: TODO
    style: TODO
    description: TODO
    custom_id: TODO
    disabled: TODO
    timeout: TODO
    callback: TODO
    id: TODO

  Returns:
    TODO
  """
