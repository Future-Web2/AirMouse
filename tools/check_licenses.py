"""Fail if an installed dependency is not listed in THIRD_PARTY_NOTICES.md.

Keeps the notices file honest: a new dependency that is not acknowledged stops CI.
Run: python -I tools/check_licenses.py
"""

import importlib.metadata as md
import pathlib
import sys

# Distributions AirMouse pulls in that are acknowledged in THIRD_PARTY_NOTICES.md.
# Names are normalised (lower-case, '-' and '_' and '.' folded to '-').
KNOWN = {
    "mediapipe", "opencv-python-headless", "numpy", "pillow", "sv-ttk",
    "absl-py", "flatbuffers", "certifi", "python-xlib", "six",
    # build/runtime helpers that ship no code of their own into the app or are std-ish:
    "pyside6", "pyside6-essentials", "pyside6-addons", "shiboken6",
}


def normalise(name):
    return name.lower().replace("_", "-").replace(".", "-")


def main():
    notices = pathlib.Path(__file__).resolve().parent.parent / "THIRD_PARTY_NOTICES.md"
    if not notices.exists():
        print("THIRD_PARTY_NOTICES.md is missing", file=sys.stderr)
        return 1

    unknown = []
    for dist in md.distributions():
        name = normalise(dist.metadata["Name"] or "")
        if not name or name in KNOWN:
            continue
        unknown.append(name)

    if unknown:
        print("Not listed in THIRD_PARTY_NOTICES.md (add them, or exclude from the build):",
              file=sys.stderr)
        for name in sorted(set(unknown)):
            print(f"  - {name}", file=sys.stderr)
        return 1

    print("All installed dependencies are acknowledged.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
