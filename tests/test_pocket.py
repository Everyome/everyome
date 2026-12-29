"""Everyome Pocket (phones and iPads): the catalogue it keeps, the phone server exposing nothing but the web app and the
sync API, pairing with a one-time code, device tokens, syncing lab book files both ways (moves, conflicts, attachments,
daily log notes), the certificate's limits, and the computer's Settings routes."""
import os
import plistlib
import shutil
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from everyome.core import notebook, pocket
from everyome.core import server


@pytest.fixture
def nb(tmp_path, monkeypatch):
    monkeypatch.setenv("EVERYOME_NOTEBOOK", str(tmp_path / "lab book"))
    monkeypatch.setattr(notebook, "SETTINGS", tmp_path / "notebook.json")
    home = tmp_path / "pocket"
    for k, v in (("HOME", home), ("SETTINGS", home / "settings.json"), ("DEVICES", home / "devices.json")):
        monkeypatch.setattr(pocket, k, v)
    pocket._CODE.clear()
    return tmp_path / "lab book"


@pytest.fixture
def phone(nb):
    return TestClient(pocket.make_app(server.S))


def _pair(phone, name="Lab iPad"):
    code = pocket.new_code()["code"]
    r = phone.post("/api/sync/pair", json={"code": code, "name": name})
    assert r.status_code == 200, r.text
    return {"authorization": f"Bearer {r.json()['token']}"}


def test_catalogue_has_what_the_phone_shows_offline(phone):
    c = phone.get("/api/pocket/catalogue").json()
    assert c["modules"] and all(m["source"] == "everyome" for m in c["modules"])
    assert set(c["manuals"]) == {m["id"] for m in c["modules"] if m["has_manual"]}
    assert c["suites"]["suites"] and c["rules"]["data_types"] and all("tools" in x for x in c["rules"]["aims"])
    pg = next(m for m in c["modules"] if m["playground"])
    assert phone.get(f"/api/modules/{pg['id']}/playground/0").status_code == 200
    assert phone.get("/").status_code == 200 and "pocket.js" in phone.get("/").text
    assert "everyome-pocket" in phone.get("/sw.js").text


def test_phone_server_has_no_analysis_or_notebook_api(phone):
    # Intent: other devices on the network reach only the web app, the catalogue and the token-protected sync API.
    for path in ("/api/notebook", "/api/notebook/entries", "/api/state", "/api/run/status", "/api/ls?path=/", "/api/modules"):
        assert phone.get(path).status_code in (404, 405), path
    assert phone.post("/api/quit", headers={"x-everyome": "quit"}).status_code in (404, 405)
    for path in ("/api/sync/manifest", "/api/sync/doc?id=x", "/api/sync/hello"):
        assert phone.get(path).status_code == 401
        assert phone.get(path, headers={"authorization": "Bearer nonsense"}).status_code == 401


def test_pairing_code_is_single_use_and_limited(phone):
    assert phone.post("/api/sync/pair", json={"code": "123456"}).status_code == 400  # no code open
    code = pocket.new_code()["code"]
    wrong = f"{(int(code) + 1) % 10**6:06d}"
    for _ in range(pocket.MAX_TRIES - 1):
        assert phone.post("/api/sync/pair", json={"code": wrong}).status_code == 400
    assert "Too many" in phone.post("/api/sync/pair", json={"code": wrong}).json()["detail"]
    assert phone.post("/api/sync/pair", json={"code": code}).status_code == 400  # closed after too many tries
    h = _pair(phone)
    assert phone.get("/api/sync/hello", headers=h).json()["device"] == "Lab iPad"
    stored = pocket.DEVICES.read_text()
    assert h["authorization"][7:] not in stored  # only the token's hash is kept
    # Intent: owner-only file modes on macOS and Linux; on Windows the user's own profile folder keeps them private.
    assert os.name == "nt" or oct(pocket.DEVICES.stat().st_mode)[-3:] == "600"
    code = pocket.new_code()["code"]
    phone.post("/api/sync/pair", json={"code": code, "name": "x"})
    assert phone.post("/api/sync/pair", json={"code": code, "name": "y"}).status_code == 400  # used once
    pocket._CODE["until"] = 0
    # Removing a device stops it syncing.
    dev = pocket.devices()[0]
    pocket.remove_device(dev["id"])
    assert phone.get("/api/sync/hello", headers=h).status_code == 401


def test_sync_both_ways(phone, nb):
    h = _pair(phone)
    # A new entry from the phone, with an attachment, and a folder made there.
    assert phone.post("/api/sync/folder", headers=h, json={"path": "Fish/Gels"}).json()["path"] == "Fish/Gels"
    meta = {"id": "abc123abc123", "type": "entry", "title": "From the phone", "author": "iPhone", "created": "2026-12-15 09:00"}
    r = phone.post("/api/sync/doc", headers=h, json={"id": "abc123abc123", "path": "Fish/2026-12-15_from-the-phone.html", "meta": meta,
                   "html": '<p>Hi<script>x()</script></p><img src="2026-12-15_from-the-phone_files/gel.png">'}).json()
    assert r["path"] == "Fish/2026-12-15_from-the-phone.html" and "<script" not in r["html"] and not r["conflict"]
    assert r["meta"]["author"].endswith("(Lab iPad)") and r["meta"]["created"] == "2026-12-15 09:00"
    assert phone.post("/api/sync/file?id=abc123abc123&name=gel.png", headers=h, content=b"\x89PNG data").status_code == 200
    assert (nb / "Fish" / "2026-12-15_from-the-phone_files" / "gel.png").read_bytes() == b"\x89PNG data"
    assert phone.get("/api/sync/file?id=abc123abc123&name=gel.png", headers=h).content == b"\x89PNG data"
    # The manifest lists it, with a hash the phone keeps.
    man = phone.get("/api/sync/manifest", headers=h).json()
    doc = next(d for d in man["docs"] if d["id"] == "abc123abc123")
    assert doc["hash"] == r["hash"] and doc["files"] == [{"name": "gel.png", "size": 9}] and "Fish/Gels" in man["folders"]
    # In step: no conflict. Moved on the phone: moved here too, with its attachments.
    r2 = phone.post("/api/sync/doc", headers=h, json={"id": "abc123abc123", "path": "Fish/Gels/2026-12-15_from-the-phone.html",
                    "meta": meta, "html": "<p>Second</p>", "base": r["hash"]}).json()
    assert not r2["conflict"] and r2["path"] == "Fish/Gels/2026-12-15_from-the-phone.html" and r2["meta"]["version"] == 2
    assert (nb / "Fish" / "Gels" / "2026-12-15_from-the-phone_files" / "gel.png").exists()
    assert not (nb / "Fish" / "2026-12-15_from-the-phone.html").exists()
    # Changed on the computer too: the phone's version is kept and the computer's goes to the history.
    notebook.update(r2["path"], html="<p>Computer edit</p>")
    r3 = phone.post("/api/sync/doc", headers=h, json={"id": "abc123abc123", "path": r2["path"], "meta": meta,
                    "html": "<p>Phone edit</p>", "base": r2["hash"]}).json()
    assert r3["conflict"] and "Phone edit" in r3["html"]
    assert any("Computer edit" in v["html"] for v in notebook.history(r3["path"]))
    # The computer's changes come back to the phone.
    notebook.update(r3["path"], html="<p>Later on the computer</p>")
    got = phone.get("/api/sync/doc?id=abc123abc123", headers=h).json()
    assert "Later on the computer" in got["html"] and got["hash"] != r3["hash"]


def test_deleting_syncs_both_ways(phone, nb):
    h = _pair(phone)
    e = notebook.create("Fish", "Gel day", "bands")
    doc = next(d for d in phone.get("/api/sync/manifest", headers=h).json()["docs"] if d["path"] == e["path"])
    # Deleted on the phone: it goes to the computer's Bin, credited to the phone, and leaves the manifest.
    r = phone.post("/api/sync/delete", headers=h, json={"id": doc["id"]}).json()
    assert r["deleted"] and r["deleted_by"].endswith("(Lab iPad)") and not (nb / e["path"]).exists()
    assert phone.get("/api/sync/manifest", headers=h).json()["docs"] == [] and len(notebook.bin_list()) == 1
    assert phone.post("/api/sync/delete", headers=h, json={"id": doc["id"]}).json() == {"deleted": False}  # already gone
    # Restored (or changed) on the phone: it comes out of the computer's Bin with the phone's version.
    r = phone.post("/api/sync/doc", headers=h, json={"id": doc["id"], "path": e["path"], "meta": {"title": "Gel day"},
                   "html": "<p>restored on the iPad</p>", "base": doc["hash"]}).json()
    assert r["path"] == e["path"] and "restored on the iPad" in r["html"] and notebook.bin_list() == []
    assert len(notebook.history(e["path"])) >= 1
    # Daily logs can be deleted from the phone too; not without pairing.
    log = notebook.log_add("Fish", "note")
    lid = next(d["id"] for d in phone.get("/api/sync/manifest", headers=h).json()["docs"] if d["path"] == log["path"])
    assert phone.post("/api/sync/delete", headers=h, json={"id": lid}).json()["type"] == "log"
    assert phone.post("/api/sync/delete", json={"id": doc["id"]}).status_code == 401
    # A log restored on the phone into a project that has started a new one here: both kept, day by day.
    notebook.log_add("Fish", "new log here")
    phone.post("/api/sync/doc", headers=h, json={"id": lid, "path": log["path"], "meta": {"type": "log"}, "html": log["html"]})
    merged = notebook.read(log["path"])["html"]
    assert "new log here" in merged and "note" in merged.replace("new log here", "")


def test_deleting_a_folder_syncs_both_ways(phone, nb):
    h = _pair(phone)
    e = notebook.create("Fish/Gels", "Gel day", "bands")
    eid = next(d["id"] for d in phone.get("/api/sync/manifest", headers=h).json()["docs"] if d["path"] == e["path"])
    r = phone.post("/api/sync/delete-folder", headers=h, json={"path": "Fish/Gels"}).json()
    assert r["deleted"] and r["deleted_by"].endswith("(Lab iPad)") and r["ids"] == [eid]
    man = phone.get("/api/sync/manifest", headers=h).json()
    assert "Fish/Gels" not in man["folders"] and man["docs"] == []
    assert phone.post("/api/sync/delete-folder", headers=h, json={"path": "Fish/Gels"}).json() == {"deleted": False}
    # Restored on the phone: it sends the folder, then the file; the computer brings the whole folder back.
    phone.post("/api/sync/folder", headers=h, json={"path": "Fish/Gels"})
    back = phone.post("/api/sync/doc", headers=h, json={"id": eid, "path": e["path"], "meta": {"title": "Gel day"}, "html": "<p>bands</p>"}).json()
    assert back["path"] == e["path"] and notebook.bin_list() == []
    assert phone.post("/api/sync/delete-folder", headers=h, json={"path": "../x"}).status_code == 400


def test_new_file_name_taken_gets_a_number(phone, nb):
    h = _pair(phone)
    mine = notebook.create("Fish", "Same title", "here")
    stem = mine["path"].split("/")[-1][:-5]
    r = phone.post("/api/sync/doc", headers=h, json={"id": "phone0000001", "path": mine["path"], "meta": {"title": "Same title"},
                   "html": f'<p>phone</p><img src="{stem}_files/gel.png">'}).json()
    assert r["path"] != mine["path"] and r["path"].endswith("-2.html") and "here" in notebook.read(mine["path"])["markdown"]
    assert f'src="{stem}-2_files/gel.png"' in r["html"]  # its attachment links follow the new name


def test_log_notes_from_the_phone_join_the_days_log(phone, nb):
    h = _pair(phone)
    notebook.log_add("Fish", "Note on the computer")
    when = time.mktime(time.localtime())
    assert phone.post("/api/sync/log", headers=h, json={"project": "Fish", "html": "<p>Note on the phone</p>", "when": when}).status_code == 200
    log = notebook.read("Fish/daily-log.html")
    assert log["html"].count('class="nb-day"') == 1 and "Note on the computer" in log["html"] and "Note on the phone" in log["html"]
    assert "(Lab iPad)" in log["html"]


def test_bad_paths_and_names_are_refused(phone, nb):
    h = _pair(phone)
    for path in ("../out/2026-12-15_x.html", "Fish/notes.txt", "2026-12-15_top.html", "Fish/.hidden/2026-12-15_x.html"):
        r = phone.post("/api/sync/doc", headers=h, json={"id": "x1", "path": path, "meta": {"title": "x"}, "html": "x"})
        assert r.status_code == 400, path
    assert phone.post("/api/sync/folder", headers=h, json={"path": "Fish/a*b"}).status_code == 400
    assert phone.post("/api/sync/folder", headers=h, json={"path": "../x"}).status_code == 400
    assert phone.post("/api/sync/file?id=nope&name=a.png", headers=h, content=b"x").status_code == 400
    assert not (nb.parent / "out").exists()


@pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl")
def test_certificate_is_limited_to_local_names_and_private_addresses(nb):
    c = pocket.certs()
    ca = subprocess.run(["openssl", "x509", "-in", str(c["ca"]), "-noout", "-text"], capture_output=True, text=True).stdout
    assert "Name Constraints: critical" in ca and "DNS:local" in ca and "IP:192.168.0.0/255.255.0.0" in ca
    v = subprocess.run(["openssl", "verify", "-CAfile", str(c["ca"]), str(c["crt"])], capture_output=True, text=True)
    assert v.returncode == 0, v.stdout + v.stderr
    srv = subprocess.run(["openssl", "x509", "-in", str(c["crt"]), "-noout", "-text"], capture_output=True, text=True).stdout
    assert f"DNS:{c['host']}" in srv and "127.0.0.1" not in srv
    for k in ("ca.key", "server.key"):
        assert os.name == "nt" or oct((pocket.HOME / k).stat().st_mode)[-3:] == "600"
    assert os.name == "nt" or oct(pocket.HOME.stat().st_mode)[-3:] == "700"
    assert "rsaEncryption" in ca and "rsaEncryption" in srv  # never EC keys with explicit parameters (LibreSSL), which phones reject
    again = pocket.certs()
    assert again["fingerprint"] == c["fingerprint"]  # made once, then reused
    (pocket.HOME / "ca.json").unlink()  # certificates from an older scheme are made again
    assert pocket.certs()["fingerprint"] != c["fingerprint"]
    prof = plistlib.loads(pocket.mobileconfig(c["ca_der"], c["host"]))
    assert prof["PayloadContent"][0]["PayloadType"] == "com.apple.security.root" and prof["PayloadContent"][0]["PayloadContent"] == c["ca_der"]


def test_certificates_work_with_a_long_computer_name(nb, monkeypatch):
    # Intent: a Mac name near macOS's 63-character limit (GitHub's macOS machines have one) must not break
    # openssl, whose common name can be at most 64 characters; phones check the full name in subjectAltName.
    long_host = "a" * 60 + ".local"
    monkeypatch.setattr(pocket, "hostname", lambda: long_host)
    c = pocket.certs()
    srv = subprocess.run(["openssl", "x509", "-in", str(c["crt"]), "-noout", "-text"], capture_output=True, text=True).stdout
    assert f"DNS:{long_host}" in srv
    v = subprocess.run(["openssl", "verify", "-CAfile", str(c["ca"]), str(c["crt"])], capture_output=True, text=True)
    assert v.returncode == 0, v.stdout + v.stderr


def test_computer_settings_routes(nb, monkeypatch):
    started = []
    monkeypatch.setattr(pocket, "start", lambda state: started.append(1))
    monkeypatch.setattr(pocket, "certs", lambda: {"host": "mac.local", "ip": "192.168.1.5", "fingerprint": "AA", "fp_hex": "aa"})
    c = TestClient(server.app)
    assert c.post("/api/pocket/enable", json={"on": True}).status_code == 403  # only Everyome's own page
    H = {"x-everyome": "pocket"}
    assert c.post("/api/pocket/setup", headers=H).status_code == 400  # not on yet
    st = c.post("/api/pocket/enable", json={"on": True}, headers=H).json()
    assert st["enabled"] and started and st["url"] == "https://mac.local:8778"
    monkeypatch.setattr(pocket.SETUP, "start", lambda *a, **k: None)
    r = c.post("/api/pocket/setup", headers=H).json()
    assert len(r["code"]) == 6 and r["setup_url"].endswith(":8779")
    for t in pocket._SETUP_TIMER:
        t.cancel()
    assert not c.post("/api/pocket/enable", json={"on": False}, headers=H).json()["enabled"]
    assert c.get("/pocket").status_code == 200 and "/pocket.js" in c.get("/pocket").text
    assert c.get("/api/pocket/catalogue").json()["modules"]


def test_qr_codes():
    from everyome.core import qr
    assert len(qr.matrix("hi")) == 21  # version 1
    assert len(qr.matrix("http://192.168.1.129:8779/?c=123456")) == 29  # version 3
    assert len(qr.matrix("x" * 213)) == 57  # version 10, the largest made here
    with pytest.raises(ValueError):
        qr.matrix("x" * 300)
    svg = qr.svg("http://mac.local:8779/?c=123456")
    assert svg.startswith("<svg") and 'role="img"' in svg


def test_qr_link_carries_the_code_to_the_phone(nb, monkeypatch, phone):
    monkeypatch.setattr(pocket.SETUP, "start", lambda *a, **k: None)
    monkeypatch.setattr(pocket, "lan_ip", lambda: "192.168.1.5")
    monkeypatch.setattr(pocket, "certs", lambda: {"host": "mac.local", "ip": "192.168.1.5", "fingerprint": "AA", "fp_hex": "aa"})
    pocket._save(pocket.SETTINGS, {"enabled": True})
    r = pocket.open_setup()
    for t in pocket._SETUP_TIMER:
        t.cancel()
    assert r["qr_url"] == f"http://192.168.1.5:8779/?c={r['code']}" and r["qr"].startswith("<svg")
    # The Everyome Pocket app's link: where the Mac is, the code, and the CA fingerprint the app pins.
    assert r["app_link"] == f"everyome://pair?h=mac.local&i=192.168.1.5&p=8778&c={r['code']}&f=aa" and r["app_qr"].startswith("<svg")
    setup = TestClient(pocket.make_setup_app())
    page = setup.get(f"/?c={r['code']}").text
    assert f"https://mac.local:8778/?pair={r['code']}" in page and "pairs itself" in page
    assert "?pair=" not in setup.get("/?c=<script>").text  # only six digits are carried
    m = phone.get(f"/pocket.webmanifest?pair={r['code']}").json()
    assert m["start_url"] == f"/?pair={r['code']}" and phone.get("/pocket.webmanifest?pair=x").json()["start_url"] == "/"


def test_firewall_check(monkeypatch, nb):
    outs = {"--getglobalstate": "Firewall is enabled. (State = 1)", "--getblockall": "Firewall has block all state set to disabled.",
            "--getappblocked": "Incoming connection to /x/python3.12 is blocked."}
    monkeypatch.setattr(pocket.subprocess, "run", lambda args, **k: subprocess.CompletedProcess(args, 0, outs[args[1]], ""))
    monkeypatch.setattr(pocket.Path, "exists", lambda self: True)
    assert pocket.firewall_blocks()
    outs["--getappblocked"] = "Incoming connection to /x/python3.12 is permitted."
    assert not pocket.firewall_blocks()
    outs["--getglobalstate"] = "Firewall is disabled. (State = 0)"
    assert not pocket.firewall_blocks()


def test_shared_lab_books_reach_the_phone_view_only(phone, nb, tmp_path):
    h = _pair(phone)
    (tmp_path / "drive").mkdir()
    notebook.add_shared("Gibson Lab", str(tmp_path / "drive" / "Everyome"))
    with notebook.using("gibson-lab"):
        p = notebook.create("Protocols", "Miniprep", "1. Spin", kind="protocol")
    man = phone.get("/api/sync/manifest", headers=h).json()
    assert man["docs"] == [] and [s["name"] for s in man["shared"]] == ["Gibson Lab"]
    doc = next(d for d in man["shared"][0]["docs"] if d["path"] == p["path"])
    got = phone.get(f"/api/sync/doc?id={doc['id']}&book=gibson-lab", headers=h).json()
    assert got["hash"] == doc["hash"] and "Spin" in got["html"]
    # Intent: writes from a phone only ever go to its own lab book, even when they name a shared file's id.
    phone.post("/api/sync/doc", headers=h, json={"id": doc["id"], "path": "Lab/2026-12-29_miniprep.html", "meta": {"title": "Miniprep"}, "html": "<p>mine</p>"})
    with notebook.using("gibson-lab"):
        assert "Spin" in notebook.read(p["path"])["html"]
    assert notebook.read("Lab/2026-12-29_miniprep.html")["html"] == "<p>mine</p>"
    # A lab drive that isn't connected is listed as such, so the phone keeps the copy it has.
    (tmp_path / "drive" / "Everyome").rename(tmp_path / "drive" / "away")
    assert phone.get("/api/sync/manifest", headers=h).json()["shared"] == [{"book": "gibson-lab", "name": "Gibson Lab", "unreachable": True}]
