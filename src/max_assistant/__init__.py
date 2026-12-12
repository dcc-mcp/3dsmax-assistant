"""DCC Buddy for 3ds Max. Importing this package requires no host SDK."""

from ._host import close, open_assistant, show

__all__ = ["close", "open_assistant", "show"]
__version__ = "0.1.0"
