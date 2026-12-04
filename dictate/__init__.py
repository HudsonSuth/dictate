"""dictate — clean-room local transcription/dictation (see SPEC.md)."""

from .errors import DictateError
from .session import Dictation, Event
from .textmerge import merge

__all__ = ["DictateError", "Dictation", "Event", "merge"]
__version__ = "0.1.0"
