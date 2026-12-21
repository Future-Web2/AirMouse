#!/usr/bin/env python3
"""Obfuscate the airmouse package with PyArmor into build/obf, for a protected build.

Called by build.sh / build.bat only when OBFUSCATE=1 and PyArmor is installed.
See docs/OBFUSCATION.md. Does nothing (exit 0) if PyArmor is missing, so an
ordinary build is never blocked.

    python tools/obfuscate.py          # default options (rft + mix-str)
    python tools/obfuscate.py --strong # also enable bcc (needs a C compiler + paid PyArmor)
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "obf"


def have_pyarmor():
    return shutil.which("pyarmor") is not None or _module_pyarmor()


def _module_pyarmor():
    try:
        import pyarmor  # noqa: F401
        return True
    except Exception:
        return False


def main(argv):
    if not have_pyarmor():
        print("PyArmor not installed; skipping obfuscation (see docs/OBFUSCATION.md).")
        return 0

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    cmd = [sys.executable, "-m", "pyarmor.cli", "gen",
           "--output", str(OUT), "--recursive",
           "--enable-rft", "--mix-str", "--restrict"]
    if "--strong" in argv:
        cmd += ["--enable-bcc"]
    cmd += [str(ROOT / "airmouse"), str(ROOT / "main.py")]

    print("Running:", " ".join(cmd))
    result = subprocess.run(cmd)
    if result.returncode != 0:
        print("PyArmor failed; build should stop.", file=sys.stderr)
        return result.returncode
    print("Obfuscated sources in", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
