#!/usr/bin/env python3
"""Build Everyome-Setup.exe on Windows: fetch the pinned uv, write the version and icon, run Inno Setup.

    python installers/windows/build.py [OUT]        (default OUT: build/installers) -> OUT/Everyome-Setup.exe

Needs Inno Setup 6 (https://jrsoftware.org/isinfo.php; GitHub's Windows machines have it, or `choco install
innosetup`) and Pillow for the icon. Signing, from the environment, is done afterwards by the release workflow when
the signing account exists (docs/RELEASING.md); unsigned, Windows shows "Windows protected your PC" and people click
More info → Run anyway once. Created by Helen R Horkan PhD. GPL-3.0-or-later.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "installers"))
import fetch_uv  # noqa: E402


def iscc() -> str:
    for c in [shutil.which("iscc"), r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe", r"C:\Program Files\Inno Setup 6\ISCC.exe"]:
        if c and Path(c).exists():
            return c
    raise SystemExit("Inno Setup 6 isn't installed (https://jrsoftware.org/isinfo.php, or: choco install innosetup)")


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "build" / "installers").resolve()
    work = out / "windows"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    version = re.search(r'__version__ = "([^"]+)"', (ROOT / "everyome" / "__init__.py").read_text())[1]
    fetch_uv.fetch("windows", work)
    (work / "version.txt").write_text(version)  # Intent: no newline, so setup.cmd's `set /p` reads it exactly
    from PIL import Image
    Image.open(ROOT / "everyome" / "static" / "icon-512.png").save(
        work / "everyome.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    env = {**os.environ, "EVERYOME_VERSION": version, "EVERYOME_BUILD": str(work)}
    subprocess.run([iscc(), "/Q", str(HERE / "everyome.iss")], env=env, check=True)
    shutil.move(str(work / "Everyome-Setup.exe"), out / "Everyome-Setup.exe")
    print(out / "Everyome-Setup.exe")


if __name__ == "__main__":
    main()
