"""Everyome's own window (`everyome --window`, everyome/window.py): falling back to the browser when pywebview or the
system's web engine is missing, what the page may ask of the window, and the icon's launcher."""
import os
import socket
import subprocess
import sys
import time
import types
import urllib.request

import pytest

from everyome import window
from everyome.core import shortcut


def test_no_pywebview_says_how_to_install(monkeypatch):
    monkeypatch.setitem(sys.modules, "webview", None)  # Intent: `import webview` fails as if it weren't installed.
    assert not window.available()
    problem = window.run("http://127.0.0.1:1")
    assert problem and 'pip install "everyome[window]"' in problem


def test_no_web_engine_says_so(monkeypatch):
    # Intent: pywebview is installed but the system has no engine for it (no WebView2, no WebKitGTK or Qt).
    def start(*a, **k):
        raise RuntimeError("You must have either QT or GTK with Python extensions installed")
    fake = types.SimpleNamespace(settings={}, start=start,
                                 create_window=lambda *a, **k: types.SimpleNamespace(events=types.SimpleNamespace(loaded=FakeEvent())))
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setattr(window, "_mac_icon", lambda: None)
    problem = window.run("http://127.0.0.1:1")
    assert problem and "couldn't open" in problem and "GTK" in problem
    assert fake.settings["ALLOW_DOWNLOADS"] is True


class FakeEvent:
    def __iadd__(self, f):
        return self


def test_page_requests_stay_safe(monkeypatch):
    opened, popups = [], []
    monkeypatch.setattr(window.webbrowser, "open", opened.append)
    monkeypatch.setattr(window, "_popup", lambda **k: popups.append(k) or types.SimpleNamespace(events=types.SimpleNamespace(loaded=FakeEvent())))
    api = window.Api("http://127.0.0.1:65530")
    api._window = types.SimpleNamespace(get_current_url=lambda: "http://127.0.0.1:65530/#/run")
    api.open_external("https://doi.org/10.1038/x")
    api.open_external("javascript:alert(1)")  # Intent: only web and mail links leave the window.
    api.open_external("file:///etc/passwd")
    assert opened == ["https://doi.org/10.1038/x"]
    api.open_popup("/api/run/file?path=a")
    api.open_popup("https://example.org/")  # Intent: pop-ups are for Everyome's own pages; other sites go to the browser.
    api.show_html("<p>protocol</p>", True)
    assert popups == [{"url": "http://127.0.0.1:65530/api/run/file?path=a"}, {"html": "<p>protocol</p>"}]
    # Intent: another site shown in the window (Benchling sign-in) can't open Everyome windows.
    api._window = types.SimpleNamespace(get_current_url=lambda: "https://benchling.example/login")
    api.show_html("<p>x</p>")
    api.open_popup("/api/health")
    assert len(popups) == 2


def test_launcher_opens_the_window_when_asked():
    assert " -m everyome --window " in shortcut.launcher("/x/python", window=True)
    assert "--window" not in shortcut.launcher("/x/python")


def test_icon_uses_the_window_only_with_pywebview(tmp_path):
    (tmp_path / "Desktop").mkdir()
    launcher = tmp_path / ".everyome/everyome-launcher"
    lines = shortcut.create(home=tmp_path, system="Linux", python="/x/python", env={"PATH": ""}, window=True)
    assert "--window" in launcher.read_text() and "own window" in lines[-1]
    lines = shortcut.create(home=tmp_path, system="Linux", python="/x/python", env={"PATH": ""}, window=False)
    assert "--window" not in launcher.read_text() and "browser" in lines[-1]
    # Intent: a Python that can't import pywebview (here, one that doesn't exist) gets the browser.
    assert not shortcut.window_installed(str(tmp_path / "no-python"))


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in browser is a shell script")
def test_window_without_pywebview_opens_the_browser_instead(tmp_path):
    """`everyome --window` where pywebview isn't installed: a plain message, the browser opens, Quit still stops it."""
    port, home, fake = _free_port(), tmp_path / "home", tmp_path / "fake"
    home.mkdir()
    fake.mkdir()
    (fake / "webview.py").write_text("raise ImportError('pywebview is not installed here')\n")
    got = tmp_path / "browser-got"
    browser = tmp_path / "browser.sh"
    browser.write_text(f'#!/bin/sh\necho "$1" >> "{got}"\n')
    browser.chmod(0o755)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # Intent: HOME in tmp keeps the user's own settings (and phone sync) out; BROWSER stands in for the real browser.
    env = dict(os.environ, HOME=str(home), BROWSER=f"{browser} %s",
               PYTHONPATH=os.pathsep.join([str(fake), root, os.environ.get("PYTHONPATH", "")]))
    url = f"http://127.0.0.1:{port}"
    p = subprocess.Popen([sys.executable, "-m", "everyome", "--window", "--port", str(port)], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        for _ in range(120):
            if got.exists():
                break
            time.sleep(0.25)
        assert got.exists() and got.read_text().strip() == url
        req = urllib.request.Request(url + "/api/quit", data=b"", method="POST", headers={"x-everyome": "quit"})
        urllib.request.urlopen(req, timeout=5).close()
        out, _ = p.communicate(timeout=30)
        assert p.returncode == 0
        assert 'pip install "everyome[window]"' in out and "Opening Everyome in your browser instead" in out
    finally:
        if p.poll() is None:
            p.kill()
            p.communicate()
