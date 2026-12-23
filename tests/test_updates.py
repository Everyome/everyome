"""The update check (core/updates.py): which version counts as newer, how each install updates, and the routes."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from everyome import __version__
from everyome.core import updates
from everyome.core.server import app


@pytest.fixture()
def home(tmp_path, monkeypatch):
    # Intent: the check's saved answer and the user's choice go in a throwaway folder, never the real ~/.everyome.
    monkeypatch.setattr(updates, "CACHE", tmp_path / "update-check.json")
    monkeypatch.setattr(updates, "PREFS", tmp_path / "updates.json")
    monkeypatch.delenv("EVERYOME_NO_UPDATE_CHECK", raising=False)
    monkeypatch.delenv("EVERYOME_APP", raising=False)
    # Intent: no test asks the real PyPI; tests that look at the requests set _Index's answers themselves.
    _Index.calls, _Index.fail, _Index.releases = 0, False, {__version__: [{}]}
    monkeypatch.setattr(updates.httpx, "AsyncClient", _Index)
    return tmp_path


def test_versions_sort_as_pep_440():
    order = ["0.1.0.dev1", "0.1.0a1", "0.1.0a2", "0.1.0a10", "0.1.0b1", "0.1.0rc1", "0.1.0", "0.1.0.post1", "0.1.1", "1.0"]
    keys = [updates.parse(v) for v in order]
    assert None not in keys and keys == sorted(keys)
    assert updates.parse("not a version") is None
    assert updates.newer("0.1.0a12", "0.1.0a9") and not updates.newer("0.1.0a9", "0.1.0a12")
    assert not updates.newer(None, "0.1.0a9") and not updates.newer("0.1.0a9", "0.1.0a9")


def test_newest_skips_yanked_and_empty_and_keeps_finals_off_prereleases():
    rel = {"0.1.0a11": [{"yanked": False}], "0.1.0a13": [{"yanked": True}], "0.1.0a14": [], "0.1.0a12": [{}]}
    assert updates.newest(rel, "0.1.0a9") == "0.1.0a12"
    # Intent: someone on a final release is never offered a test version.
    rel = {"1.0.0": [{}], "1.1.0a1": [{}]}
    assert updates.newest(rel, "1.0.0") == "1.0.0"
    assert updates.newest(rel, "1.0.0rc1") == "1.1.0a1"


def test_kind(monkeypatch):
    monkeypatch.delenv("EVERYOME_APP", raising=False)
    from_git = (updates.Path(updates.__file__).resolve().parents[2] / ".git").exists()
    assert updates.kind() == ("source" if from_git else "pip")   # a git checkout, or the installed package (release)
    monkeypatch.setenv("EVERYOME_APP", "mac")
    assert updates.kind() == "mac-app"


def test_off_means_no_request(home, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("asked PyPI although the check is off")
    monkeypatch.setattr(updates.httpx, "AsyncClient", boom)
    monkeypatch.setenv("EVERYOME_APP", "mac")
    updates.set_wanted(False)
    s = asyncio.run(updates.status())
    assert s["enabled"] is False and s["wanted"] is False and s["available"] is False
    updates.set_wanted(True)
    monkeypatch.setenv("EVERYOME_NO_UPDATE_CHECK", "1")
    s = asyncio.run(updates.status(force=True))
    assert s["blocked"] is True and s["latest"] is None


class _Index:
    """Stands in for httpx.AsyncClient against PyPI, counting the requests."""
    calls = 0
    releases = {}
    fail = False

    def __init__(self, **kw):
        assert kw["headers"]["User-Agent"] == f"Everyome/{__version__}"   # nothing about the user

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, url):
        type(self).calls += 1
        if self.fail:
            raise updates.httpx.ConnectError("offline")
        return updates.httpx.Response(200, json={"releases": self.releases}, request=updates.httpx.Request("GET", url))


def test_checks_once_a_day_and_retries_after_failing(home, monkeypatch):
    monkeypatch.setenv("EVERYOME_APP", "mac")
    _Index.releases = {__version__: [{}], "99.0.0a1": [{}]}
    s = asyncio.run(updates.status())
    assert s["available"] and s["latest"] == "99.0.0a1" and s["kind"] == "mac-app" and s["command"] is None
    asyncio.run(updates.status())
    assert _Index.calls == 1                      # the day's answer is reused
    asyncio.run(updates.status(force=True))
    assert _Index.calls == 2                      # Check now asks again
    _Index.fail = True
    s = asyncio.run(updates.status(force=True))
    assert s["problem"] and not s["available"]
    cache = json.loads((home / "update-check.json").read_text())
    cache["checked"] -= 2 * updates.FAILED_RETRY  # two hours later, offline answers are tried again
    (home / "update-check.json").write_text(json.dumps(cache))
    asyncio.run(updates.status())
    assert _Index.calls == 4


def test_pip_install_gets_its_own_command(home, monkeypatch):
    monkeypatch.setattr(updates, "kind", lambda: "pip")
    s = asyncio.run(updates.status())
    assert updates.sys.executable in s["command"] and "everyome[all]" in s["command"]


def test_routes(home):
    c = TestClient(app)
    r = c.get("/api/update")
    assert r.status_code == 200 and r.json()["current"] == __version__
    # Intent: as with Quit, only Everyome's own page (which sends the header) can change anything.
    assert c.post("/api/update/check", json={"on": False}).status_code == 403
    assert c.post("/api/update/check", json={"on": False}, headers={"x-everyome": "update"}).json()["wanted"] is False
    assert c.get("/api/update").json()["wanted"] is False
    assert c.post("/api/update/apply").status_code == 403
    r = c.post("/api/update/apply", headers={"x-everyome": "update"})
    assert r.status_code == 400   # only the Windows app updates from this route
