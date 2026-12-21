#!/usr/bin/env python3
"""Proof of concept: obfuscate the airmouse package with PyArmor before PyInstaller.

This is **opt-in** and separate from the normal build (build.bat / build.sh). The
default build ships readable bytecode; run this only when you want a protected
build and have a PyArmor license (the free trial caps big scripts — see the report).

What it does:
  1. Copies the `airmouse/` package to `build/obf/airmouse/`.
  2. Runs `pyarmor gen` over that copy in place (RFT mode when a Pro license is
     present; plain obfuscation otherwise), leaving `pyarmor_runtime_*` beside it.
  3. Prints the PyInstaller flags to point a build at the obfuscated copy.

Usage:
    pip install pyarmor
    python tools/obfuscate.py            # obfuscate into build/obf
    python tools/obfuscate.py --pro      # add RFT/BCC irreversible modes (Pro license)

The real integration (wiring this into build.sh/build.bat behind a flag) is left
for the owner once a license is chosen; see docs/TELEMETRY.md's sibling notes and
the protection report. Keep this out of CI until then.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "airmouse"
OUT = ROOT / "build" / "obf"

# bench.py is a developer benchmark, not part of the shipped app; the audit
# recommends dropping it from the package. It is also the one file the PyArmor
# trial refuses (too big), so excluding it lets the trial cover everything shipped.
EXCLUDE = {"bench.py"}


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pro", action="store_true",
                        help="use RFT + BCC irreversible modes (needs a PyArmor Pro license)")
    args = parser.parse_args(argv)

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    # Stage a copy of the package without the excluded files, then obfuscate that,
    # so PyArmor never sees the files we drop from the shipped app.
    stage = OUT / "_src" / "airmouse"
    stage.mkdir(parents=True)
    sources = [p for p in SRC.glob("*.py") if p.name not in EXCLUDE]
    for p in sources:
        shutil.copy2(p, stage / p.name)
    print("Obfuscating %d modules (excluding %s)..." % (len(sources), ", ".join(sorted(EXCLUDE))))

    pkg_out = OUT / "airmouse"
    cmd = [sys.executable, "-m", "pyarmor.cli", "gen",
           "--output", str(OUT), "--recursive"]
    if args.pro:
        cmd += ["--enable-rft", "--enable-bcc", "--mix-str"]
    cmd.append(str(stage))

    try:
        subprocess.run(cmd, check=True)
    except FileNotFoundError:
        sys.exit("PyArmor is not installed. Run: pip install pyarmor")
    except subprocess.CalledProcessError as exc:
        sys.exit("PyArmor failed (%s). The free trial caps big scripts; a Basic license removes the cap." % exc)

    print("\nObfuscated package written to:", pkg_out)
    print("\nThen build pointing PyInstaller at the obfuscated copy, e.g.:")
    print("  pyinstaller ... --paths %s --add-data \"%s:.\" main.py"
          % (OUT, OUT / "pyarmor_runtime_000000"))


if __name__ == "__main__":
    main(sys.argv[1:])
