from typing import Any
from ..abc import Component
from .enums import SeparatorSpacing

class LayoutComponent(Component):
  """
  TODO

  Attributes:
    id: TODO
  """

  id: Any # TODO

  def __init__(self, *, id = ...) -> None: # TODO
    """
    TODO

    Args:
      id: TODO
    """

class ActionRow(LayoutComponent):
  """
  TODO

  Attributes:
    components: TODO
  """

  components: Any # TODO

  def __init__(self, *components, id = ...) -> None: # TODO
    """
    TODO

    Args:
      *components: TODO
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

class Section(LayoutComponent):
  """
  TODO

  Attributes:
    components: TODO
    accessory: TODO
  """

  components: Any # TODO
  accessory: Any # TODO

  def __init__(self, *components, accessory, id = ...) -> None: # TODO
    """
    TODO

    Args:
      *components: TODO
      accessory: TODO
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

class Separator(LayoutComponent):
  """
  TODO

  Attributes:
    divider: TODO
    spacing: TODO
  """

  divider: Any # TODO
  spacing: SeparatorSpacing

  def __init__(self, *, divider = ..., spacing = ..., id = ...) -> None: # TODO
    """
    TODO

    Args:
      divider: TODO
      spacing: TODO
      id: TODO
    """

  def to_json(self) -> Any: # TODO
    """
    TODO

    Returns:
      TODO
    """

class Container(LayoutComponent):
  """
  TODO

  Attributes:
    components: TODO
    accent_color: TODO
    spoiler: TODO
  """

  components: Any # TODO
  accent_color: Any # TODO
  spoiler: Any # TODO

  def __init__(self, *components, accent_color = ..., spoiler = ..., id = ...) -> None: # TODO
    """
    TODO

    Args:
      *components: TODO
      accent_color: TODO
      spoiler: TODO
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

class Label(LayoutComponent):
  """
  TODO

  Attributes:
    component: TODO
    label: TODO
    description: TODO
  """

  component: Any # TODO
  label: Any # TODO
  description: Any # TODO

  def __init__(self, component, *, label, description = ..., id = ...) -> None: # TODO
    """
    TODO

    Args:
      component: TODO
      label: TODO
      description: TODO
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

class CollapsibleItem(Component):
  """
  TODO

  Attributes:
    components: TODO
    label: TODO
    description: TODO
    expanded: TODO
  """

  components: Any # TODO
  label: Any # TODO
  description: Any # TODO
  expanded: Any # TODO

  def __init__(self, *components, label, description = ..., expanded = ...) -> None: # TODO
    """
    TODO

    Args:
      *components: TODO
      label: TODO
      description: TODO
      expanded: TODO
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

class Collapsible(LayoutComponent):
  """
  TODO

  Attributes:
    items: TODO
  """

  items: Any # TODO

  def __init__(self, *items, id = ...) -> None: # TODO
    """
    TODO

    Args:
      *items: TODO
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
