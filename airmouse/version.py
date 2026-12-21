"""Single source of truth for the AirMouse version.

Everything that needs the version (the «О программе» window, the exe resource,
telemetry) reads it from here, so there is one place to change on a release.
"""

__version__ = "1.7.0"
