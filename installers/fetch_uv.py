#!/usr/bin/env python3
"""Fetch the pinned uv for an installer build, checking each download against installers/uv.json.

    python installers/fetch_uv.py mac DEST       -> DEST/uv      (one universal binary: Apple silicon and Intel)
    python installers/fetch_uv.py windows DEST   -> DEST/uv.exe  (64-bit Intel/AMD; ARM PCs run it emulated)
    python installers/fetch_uv.py --repin        -> rewrite the checksums after changing "version" in uv.json

Only the standard library, so it runs before anything is installed. Created by Helen R Horkan PhD. GPL-3.0-or-later.
"""
import hashlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

PIN = Path(__file__).with_name("uv.json")
TARGETS = {"mac": ["uv-aarch64-apple-darwin.tar.gz", "uv-x86_64-apple-darwin.tar.gz"],
           "windows": ["uv-x86_64-pc-windows-msvc.zip"]}


def download(name: str, pin: dict) -> bytes:
    """The archive's bytes, refused unless they match the pinned SHA-256."""
    entry = pin["files"][name]
    data = urllib.request.urlopen(entry["url"], timeout=120).read()
    got = hashlib.sha256(data).hexdigest()
    if got != entry["sha256"]:
        raise SystemExit(f"{name}: SHA-256 {got} is not the pinned {entry['sha256']}; refusing it")
    return data


def member(data: bytes, name: str, wanted: str) -> bytes:
    """One file (by its base name) out of a .tar.gz or .zip."""
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return z.read(next(n for n in z.namelist() if n.rsplit("/", 1)[-1] == wanted))
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        m = next(m for m in t.getmembers() if m.isfile() and m.name.rsplit("/", 1)[-1] == wanted)
        return t.extractfile(m).read()


def fetch(target: str, dest: Path) -> Path:
    pin = json.loads(PIN.read_text())
    dest.mkdir(parents=True, exist_ok=True)
    if target == "windows":
        name = TARGETS[target][0]
        out = dest / "uv.exe"
        out.write_bytes(member(download(name, pin), name, "uv.exe"))
        return out
    # Intent: one binary for both kinds of Mac, like the app itself.
    with tempfile.TemporaryDirectory() as tmp:
        parts = []
        for name in TARGETS["mac"]:
            p = Path(tmp) / name.split("-")[1]
            p.write_bytes(member(download(name, pin), name, "uv"))
            parts.append(str(p))
        out = dest / "uv"
        subprocess.run(["lipo", "-create", *parts, "-output", str(out)], check=True)
    out.chmod(0o755)
    return out


def repin() -> None:
    """Rewrite URLs and checksums from uv's published .sha256 files for the version in uv.json."""
    pin = json.loads(PIN.read_text())
    v = pin["version"]
    for name in pin["files"]:
        url = f"https://github.com/astral-sh/uv/releases/download/{v}/{name}"
        sha = urllib.request.urlopen(url + ".sha256", timeout=60).read().decode().split()[0]
        pin["files"][name] = {"url": url, "sha256": sha}
    PIN.write_text(json.dumps(pin, indent=2) + "\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["--repin"]:
        repin()
    elif len(sys.argv) == 3 and sys.argv[1] in TARGETS:
        print(fetch(sys.argv[1], Path(sys.argv[2])))
    else:
        raise SystemExit(__doc__)
