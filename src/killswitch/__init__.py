"""kill-switch: stop jobs and agents from one place, and fail closed when unsure."""

from .core import Decision, Killed, KillSwitch
from .sources import EnvSource, FileSource, HttpSource, SourceError

__all__ = ["Decision", "EnvSource", "FileSource", "HttpSource", "KillSwitch", "Killed", "SourceError"]
__version__ = "0.1.0"
