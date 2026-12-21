"""AirMouse: control the Windows mouse with hand gestures in front of a webcam."""

import sys
from pathlib import Path

__version__ = "1.7.0"     # keep in step with tools/build_site.py VERSION and the release tag


def resource_path(relative):
    """Path to a bundled file, both when run from source and from the built .exe."""
    base = getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parent.parent
    return Path(base) / relative
