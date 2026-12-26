"""The Apple apps' Swift code (apple/), checked on this Mac without Xcode or a phone: the iPhone/iPad app's shared code
(bundled web app, bridge, pinned connection, pairing, sync) in a WKWebView, and the Mac app's relay. Both run against
a real Everyome Pocket server over HTTPS, on 127.0.0.1 only. Skipped where swiftc isn't available (not macOS)."""
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APPLE = ROOT / "apple"
pytestmark = pytest.mark.skipif(platform.system() != "Darwin" or not shutil.which("swiftc"),
                                reason="needs macOS with swiftc (Xcode or its Command Line Tools)")


def _port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _swift(out: Path, *files: str) -> Path:
    r = subprocess.run(["swiftc", "-swift-version", "5", "-parse-as-library", "-target", f"{platform.machine()}-apple-macos14",
                        *[str(APPLE / f) for f in files], "-o", str(out)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-3000:]
    return out


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """A Pocket server with its own certificates and lab book, on 127.0.0.1; yields (pairing link, port, lab book)."""
    tmp = tmp_path_factory.mktemp("apple")
    port, nb, out = _port(), tmp / "lab book", tmp / "link.txt"
    env = {**os.environ, "EVERYOME_POCKET_DIR": str(tmp / "pocket"), "EVERYOME_NOTEBOOK": str(nb)}
    code = f"""
import sys, uvicorn
from everyome.core import server, pocket
c = pocket.certs()
open({str(out)!r}, "w").write(pocket.app_pair_link(pocket.new_code()["code"]))
uvicorn.run(pocket.make_app(server.S), host="127.0.0.1", port={port}, log_level="warning",
            ssl_certfile=c["chain"], ssl_keyfile=c["key"])
"""
    p = subprocess.Popen([sys.executable, "-c", code], env=env, cwd=ROOT)
    try:
        for _ in range(100):
            if out.exists() and out.read_text():
                with socket.socket() as s:
                    if s.connect_ex(("127.0.0.1", port)) == 0:
                        break
            time.sleep(0.1)
        else:
            pytest.fail("the test Pocket server didn't start")
        # Intent: a real phone dials the Mac's name or Wi-Fi address; here the address is 127.0.0.1 (no network ports).
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(out.read_text()).query))
        yield q, port, nb, tmp
    finally:
        p.terminate()
        p.wait(10)


def _link(q, **over):
    return "everyome://pair?" + urllib.parse.urlencode({**q, **over})


def test_phone_app_shared_code_pairs_and_syncs(server):
    q, port, nb, tmp = server
    web = tmp / "web"
    subprocess.run([sys.executable, str(APPLE / "build_web.py"), str(web)], check=True, capture_output=True)
    exe = _swift(tmp / "PocketHarness", "Shared/WebBundle.swift", "Shared/Bridge.swift", "Shared/PinnedClient.swift",
                 "test/PocketHarness.swift")
    r = subprocess.run([str(exe), str(web), _link(q, i="127.0.0.1", p=port), str(nb)], capture_output=True, text=True,
                       timeout=120)
    assert r.returncode == 0 and "all checks passed" in r.stdout, r.stdout + r.stderr
    assert any(nb.rglob("*from-the-iphone-app.html"))


def test_mac_app_relay_carries_pinned_sync(server):
    q, port, nb, tmp = server
    exe = _swift(tmp / "RelayCheck", "Shared/PinnedClient.swift", "Mac/Sources/Relay.swift", "test/RelayCheck.swift")
    r = subprocess.run([str(exe), _link(q, i="127.0.0.1", p=_port()), str(port)], capture_output=True, text=True,
                       timeout=120)
    assert r.returncode == 0 and "all checks passed" in r.stdout, r.stdout + r.stderr


def test_mac_app_compiles():
    # Intent: the Mac app (window, menus, relay) builds; it is run by hand (it starts Everyome and listens on the network).
    out = Path(os.environ.get("TMPDIR", "/tmp")) / f"everyome-mac-{os.getpid()}"
    try:
        _swift(out, "Mac/Sources/EveryomeMac.swift", "Mac/Sources/WebWindow.swift", "Mac/Sources/Relay.swift", "Mac/Sources/Setup.swift",
               "Mac/Sources/MacRunCenter.swift", "Run/RunShared.swift")
    finally:
        out.unlink(missing_ok=True)
