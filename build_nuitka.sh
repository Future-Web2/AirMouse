#!/usr/bin/env bash
# Builds a COMPILED AirMouse with Nuitka: Python is translated to C and compiled to
# a native binary, so the source is not shipped as readable .py / .pyc files. This is
# the closed-source build; build.sh (PyInstaller) stays for the open/portable path.
#
# Output: dist/AirMouse.dist/AirMouse and dist/AirMouse-linux-x64.tar.gz
# Needs Python 3.12+ with Tk and a C compiler (Debian, Ubuntu:
#   sudo apt install python3-venv python3-tk build-essential patchelf).
#
# NOTE: compiling MediaPipe/OpenCV is slow (minutes) and memory-hungry. This runs in
# CI (.github/workflows/nuitka.yml); run it locally only on a machine with a toolchain.
set -euo pipefail
cd "$(dirname "$0")"

download() {
    if [ ! -f "$1" ]; then
        echo "Downloading $1..."
        mkdir -p "$(dirname "$1")"
        curl -fsSL -o "$1" "$2"
    fi
}
download models/hand_landmarker.task \
    https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task
download models/face_landmarker.task \
    https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task

if [ ! -x .venv/bin/python ]; then
    "${PYTHON:-python3}" -m venv .venv
fi
if ! .venv/bin/python -c "import tkinter" 2>/dev/null; then
    echo "Python has no Tk: install it (Debian, Ubuntu: sudo apt install python3-tk) and run again."
    exit 1
fi
.venv/bin/python -m pip install -q --no-deps -r requirements.txt
.venv/bin/python -m pip install -q nuitka==2.5.1 ordered-set zstandard

# --python-flag=no_docstrings drops docstrings; the compile already removes readable source.
# MediaPipe and OpenCV ship binaries and data that must be carried into the build.
.venv/bin/python -m nuitka \
    --standalone \
    --assume-yes-for-downloads \
    --python-flag=no_docstrings \
    --output-dir=dist \
    --output-filename=AirMouse \
    --enable-plugin=tk-inter \
    --include-package=mediapipe \
    --include-package-data=mediapipe \
    --include-package=cv2 \
    --include-package-data=sv_ttk \
    --include-package=Xlib \
    --include-data-dir=models=models \
    --include-data-files=assets/airmouse.ico=assets/airmouse.ico \
    --nofollow-import-to=matplotlib \
    --nofollow-import-to=sounddevice \
    --nofollow-import-to=PIL.ImageCms \
    main.py

# Next to the program: the menu entry, the udev rule and the icon (as build.sh does).
cp linux/install.sh linux/99-airmouse-uinput.rules dist/AirMouse.dist/
.venv/bin/python -c "from PIL import Image; Image.open('assets/airmouse.ico').save('dist/AirMouse.dist/airmouse.png')"
mv dist/AirMouse.dist dist/AirMouse
tar -C dist -czf dist/AirMouse-linux-x64.tar.gz AirMouse

echo
echo "Done: dist/AirMouse/AirMouse and dist/AirMouse-linux-x64.tar.gz"
