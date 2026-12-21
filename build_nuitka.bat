@echo off
rem Builds a COMPILED AirMouse with Nuitka on Windows: Python is translated to C and
rem compiled to a native .exe, so the source is not shipped as readable .py / .pyc.
rem This is the closed-source build; build.bat (PyInstaller) stays for the portable path.
rem
rem Output: dist\AirMouse.dist\AirMouse.exe
rem Needs Python 3.12+ and a C compiler. Nuitka downloads a MinGW toolchain on first run
rem (--assume-yes-for-downloads), or uses an installed MSVC.
rem
rem NOTE: compiling MediaPipe/OpenCV is slow and memory-hungry; it runs in CI
rem (.github\workflows\nuitka.yml). Build in a folder with a short path (C:\src\AirMouse).
setlocal
cd /d "%~dp0"

if not exist models\hand_landmarker.task (
    echo Downloading the hand model...
    curl.exe -sSL --create-dirs -o models\hand_landmarker.task ^
        https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task || goto :error
)
if not exist models\face_landmarker.task (
    echo Downloading the face model...
    curl.exe -sSL --create-dirs -o models\face_landmarker.task ^
        https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task || goto :error
)
if not exist .venv\Scripts\python.exe (
    python -m venv .venv || goto :error
)
.venv\Scripts\python.exe -m pip install -q --no-deps -r requirements.txt || goto :error
.venv\Scripts\python.exe -m pip install -q nuitka==2.5.1 ordered-set zstandard || goto :error

.venv\Scripts\python.exe -m nuitka ^
    --standalone ^
    --assume-yes-for-downloads ^
    --python-flag=no_docstrings ^
    --output-dir=dist ^
    --output-filename=AirMouse ^
    --windows-console-mode=disable ^
    --windows-icon-from-ico=assets\airmouse.ico ^
    --enable-plugin=tk-inter ^
    --include-package=mediapipe ^
    --include-package-data=mediapipe ^
    --include-package=cv2 ^
    --include-package-data=sv_ttk ^
    --include-data-dir=models=models ^
    --include-data-files=assets\airmouse.ico=assets\airmouse.ico ^
    --nofollow-import-to=matplotlib ^
    --nofollow-import-to=sounddevice ^
    --nofollow-import-to=PIL.ImageCms ^
    main.py || goto :error

echo.
echo Done: dist\AirMouse.dist\AirMouse.exe
exit /b 0

:error
echo Build failed.
exit /b 1
