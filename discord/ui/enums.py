from enum import IntEnum

class ComponentType(IntEnum):
  ACTION_ROW = 1
  BUTTON = 2
  STRING_SELECT = 3
  TEXT_INPUT = 4
  USER_SELECT = 5
  ROLE_SELECT = 6
  MENTIONABLE_SELECT = 7
  CHANNEL_SELECT = 8
  SECTION = 9
  TEXT_DISPLAY = 10
  THUMBNAIL = 11
  MEDIA_GALLERY = 12
  FILE = 13
  SEPARATOR = 14
  CONTAINER = 17
  LABEL = 18
  FILE_UPLOAD = 19
  RADIO_GROUP = 21
  CHECKBOX_GROUP = 22
  CHECKBOX = 23
  COLLAPSIBLE = 24
  OVERFLOW_MENU = 25
  MENU_ACTION_ITEM = 26
  COLOR_PICKER = 28

class ButtonStyle(IntEnum):
  Primary = 1
  Blurple = 1
  Secondary = 2
  Grey = 2

class OverflowItemStyle(IntEnum):
  Default = 1
  Danger = 2
  Link = 3

class SeparatorSpacing(IntEnum):
  Small = 1
  Large = 2

class TextInputStyle(IntEnum):
  Short = 1
  Paragraph = 2

class ChannelType(IntEnum): # used for channel select
  GUILD_TEXT = 0
  DM = 1
  GUILD_VOICE = 2
  GROUP_DM = 3
  GUILD_CATEGORY = 4
  GUILD_ANNOUNCEMENT = 5
  ANNOUNCEMENT_THREAD = 10
  PUBLIC_THREAD = 11
  PRIVATE_THREAD = 12
  GUILD_STAGE_VOICE = 13
  GUILD_DIRECTORY = 14
  GUILD_FORUM = 15
  GUILD_MEDIA = 16

class ThumbnailSize(IntEnum): # responsive means can shrink
  LargeResponsive = 0 # default
  Large = 1
  MediumResponsive = 2
  Medium = 3
  Small = 4
