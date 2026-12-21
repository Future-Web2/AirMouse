# Third-party notices

AirMouse itself is proprietary (all rights reserved). It is built on open-source
components that keep their own licenses even when AirMouse is distributed as a
compiled binary. Their license terms are reproduced with the component; the list
below names each one and the obligation it carries.

| Component | License | Note |
| --- | --- | --- |
| [MediaPipe](https://github.com/google-ai-edge/mediapipe) and its hand/face models | Apache-2.0 | Keep the license text and attribution. |
| [OpenCV (opencv-python-headless)](https://github.com/opencv/opencv-python) | Apache-2.0 | Keep the license text. |
| [NumPy](https://numpy.org/) | BSD-3-Clause | Keep the copyright and license. |
| [Pillow](https://python-pillow.org/) | MIT-CMU | Keep the copyright and license. |
| [sv-ttk](https://github.com/rdbende/Sun-Valley-ttk-theme) | MIT | Keep the copyright and license. Used by the Classic design until the Qt migration lands. |
| [absl-py](https://github.com/abseil/abseil-py) | Apache-2.0 | MediaPipe dependency. |
| [flatbuffers](https://github.com/google/flatbuffers) | Apache-2.0 | MediaPipe dependency. |
| [certifi](https://github.com/certifi/python-certifi) | MPL-2.0 | CA bundle for HTTPS. |
| [python-xlib](https://github.com/python-xlib/python-xlib) (Linux only) | LGPL-2.1 | See note below. |
| [six](https://github.com/benjaminp/six) (Linux only) | MIT | python-xlib dependency. |
| [PySide6 / Qt](https://www.qt.io/) *(planned, Qt migration)* | LGPL-3.0 | See note below. |

## LGPL components (python-xlib, and PySide6 after the migration)

LGPL allows use in a proprietary application on the condition that the user can
replace the LGPL component with their own version. Because AirMouse is a Python
program, python-xlib and PySide6 are shipped as separate, replaceable files inside
the build (not statically fused into AirMouse's own compiled code), which satisfies
that condition. Keep them as distinct files in the distribution, ship their license
text, and do not strip their module metadata.

If a future build inlines an LGPL component into AirMouse's own binary, that build
must instead offer the object files or source needed to relink — so keep LGPL
components as separate files.

## How this file is kept current

`tools/check_licenses.py` lists the installed packages and flags any whose license is
not covered above, so a new dependency cannot slip in unlisted. Run it in CI.
