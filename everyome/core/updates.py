"""Tell people when a newer Everyome is out, and update it from the page.

About once a day Everyome asks PyPI (https://pypi.org/pypi/everyome/json) for its newest version. The request carries
only "Everyome/<version>" as its user agent: no name, project or data. People turn the check off on the Settings page
(saved in ~/.everyome/updates.json), and EVERYOME_NO_UPDATE_CHECK=1 turns it off for a
whole computer (IT, tests). EVERYOME_UPDATE_INDEX points the check at a PyPI mirror's JSON page instead.

How Everyome updates depends on how it was installed (`kind()`):
  mac-app      the Everyome Mac app's own Python; the app updates it (the page asks it through WebWindow.swift)
  windows-app  Everyome-Setup.exe's own Python; installers/windows/setup.cmd --update, which also reopens Everyome
  pip          pip, install.sh or conda; the page shows the one command to run
  source       a git checkout (editable install); no notice, the developer updates with git
Created by Helen R Horkan PhD. GPL-3.0-or-later.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx

from everyome import __version__

PYPI = "https://pypi.org/pypi/everyome/json"
CACHE = Path.home() / ".everyome" / "update-check.json"
PREFS = Path.home() / ".everyome" / "updates.json"   # {"check": false} when the user turned the check off
EVERY = 24 * 3600      # seconds between checks
FAILED_RETRY = 3600    # after a failed check (offline), try again an hour later rather than a day

# Intent: PEP 440 versions as Everyome publishes them: 0.1.0a12, 0.1.0rc1, 1.0.0, 1.0.0.post1 (no epochs or locals).
_V = re.compile(r"^(\d+(?:\.\d+)*)(?:(a|b|rc)(\d+))?(?:\.post(\d+))?(?:\.dev(\d+))?$")
_PRE = {"a": 0, "b": 1, "rc": 2}


def parse(v: str):
    """A sort key for a version, or None if it isn't one Everyome publishes."""
    m = _V.match(v.strip().lower())
    if not m:
        return None
    rel = tuple(int(x) for x in m.group(1).split("."))
    rel += (0,) * (4 - len(rel))
    if m.group(5) is not None and m.group(2) is None:
        pre = (-1, int(m.group(5)))          # 1.0.0.dev1 comes before 1.0.0a1
    elif m.group(2):
        pre = (_PRE[m.group(2)], int(m.group(3)))
    else:
        pre = (3, 0)                         # a final release comes after its pre-releases
    post = int(m.group(4)) if m.group(4) else -1
    dev = int(m.group(5)) if m.group(5) is not None and m.group(2) else 1 << 30
    return rel, pre, post, dev


def is_pre(v: str) -> bool:
    k = parse(v)
    return bool(k) and k[1][0] < 3


def newest(releases: dict, current: str = __version__) -> str | None:
    """The newest version on PyPI with files that aren't all yanked. Pre-releases count only while Everyome is itself
    a pre-release (as now, in alpha), so people on a final release are never offered a test version."""
    best = None
    for v, files in releases.items():
        k = parse(v)
        if not k or not files or all(f.get("yanked") for f in files):
            continue
        if is_pre(v) and not is_pre(current):
            continue
        if best is None or k > best[0]:
            best = (k, v)
    return best[1] if best else None


def newer(latest: str | None, current: str = __version__) -> bool:
    a, b = parse(latest or ""), parse(current)
    return bool(a and b and a > b)


def kind() -> str:
    """How this Everyome was installed, which decides how it updates (see the module docstring)."""
    if os.environ.get("EVERYOME_APP") == "mac":
        return "mac-app"
    env = Path(sys.prefix)
    # Intent: Everyome-Setup.exe puts setup.cmd next to the env folder it makes (installers/windows/everyome.iss).
    if os.name == "nt" and env.name.lower() == "env" and (env.parent / "setup.cmd").is_file():
        return "windows-app"
    # Intent: an editable install from a git checkout runs the package straight from the checkout.
    if (Path(__file__).resolve().parents[2] / ".git").exists():
        return "source"
    return "pip"


def command() -> str:
    """The command that updates a pip, install.sh or conda install: the same Python Everyome runs in."""
    py = sys.executable
    if os.name == "nt":
        return f'"{py}" -m pip install --upgrade "everyome[all]"'
    return f"'{py}' -m pip install --upgrade 'everyome[all]'" if " " in py else f"{py} -m pip install --upgrade 'everyome[all]'"


def blocked_by_computer() -> bool:
    return os.environ.get("EVERYOME_NO_UPDATE_CHECK", "").strip() not in ("", "0")


def wanted() -> bool:
    """The user's choice on the Settings page (on unless they turned it off)."""
    try:
        return json.loads(PREFS.read_text()).get("check", True) is not False
    except (OSError, ValueError, AttributeError):
        return True


def set_wanted(on: bool):
    PREFS.parent.mkdir(parents=True, exist_ok=True)
    PREFS.write_text(json.dumps({"check": bool(on)}))


def enabled() -> bool:
    return wanted() and not blocked_by_computer()


def _read_cache() -> dict:
    try:
        return json.loads(CACHE.read_text())
    except (OSError, ValueError):
        return {}


def _write_cache(d: dict):
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(d))
    except OSError:
        pass


async def latest(force: bool = False) -> tuple[str | None, str | None]:
    """(newest version, problem). Uses the day's saved answer unless `force`; never raises (offline is normal)."""
    c = _read_cache()
    age = time.time() - c.get("checked", 0)
    if not force and c.get("current") == __version__ and age < (EVERY if c.get("latest") else FAILED_RETRY):
        return c.get("latest"), c.get("problem")
    try:
        async with httpx.AsyncClient(timeout=6, headers={"User-Agent": f"Everyome/{__version__}"}) as h:
            r = await h.get(os.environ.get("EVERYOME_UPDATE_INDEX") or PYPI)
            r.raise_for_status()
            v, problem = newest(r.json().get("releases", {})), None
    except (httpx.HTTPError, ValueError) as e:
        v, problem = None, f"Couldn't reach PyPI ({type(e).__name__})."
    _write_cache({"checked": time.time(), "current": __version__, "latest": v, "problem": problem})
    return v, problem


async def status(force: bool = False) -> dict:
    """What the page shows: whether there's a newer Everyome, and how this install updates."""
    k = kind()
    out = {"current": __version__, "kind": k, "enabled": enabled(), "wanted": wanted(),
           "blocked": blocked_by_computer(), "latest": None, "available": False, "problem": None,
           "command": command() if k == "pip" else None}
    if not out["enabled"] or (k == "source" and not force):
        return out
    out["latest"], out["problem"] = await latest(force)
    out["available"] = newer(out["latest"])
    return out


def start_windows_update():
    """Open "Update Everyome" (setup.cmd --update) in its own window. It asks this Everyome to quit, updates, and opens
    Everyome again, so it must not be a child that dies with this process."""
    here = Path(sys.prefix).parent
    flags = subprocess.CREATE_NEW_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    subprocess.Popen(["cmd.exe", "/c", str(here / "setup.cmd"), "--update"], cwd=str(here), creationflags=flags,
                     close_fds=True)
