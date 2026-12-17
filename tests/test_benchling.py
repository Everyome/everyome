"""Benchling: Markdown to Benchling parts, sign-in (Delegated Auth), and sending entries and primers.

Benchling itself is replaced by an httpx.MockTransport, and the keychain by memory, so nothing leaves this computer.
"""
import json
import urllib.parse

import httpx
import pytest
from fastapi.testclient import TestClient

from everyome.core import benchling
from everyome.core.server import app

H = {"x-everyome": "benchling"}


class MemoryStore(benchling.SecretStore):
    kind = "memory only (until Everyome quits)"

    def get(self, account):
        return self.memory.get(account)

    def set(self, account, value):
        self.memory[account] = value

    def delete(self, account):
        self.memory.pop(account, None)


class FakeBenchling:
    """Just enough of Benchling: the token endpoint, folders, oligos and v3 entries."""

    def __init__(self):
        self.calls, self.oligos, self.refresh_ok = [], {"EX_F": {"id": "seq_ex", "name": "EX_F", "bases": "ACGTACGTAC"}}, True
        self.issued = 0

    def __call__(self, req: httpx.Request):
        self.calls.append(req)
        path = req.url.path
        if path == "/oauth/token":
            form = dict(urllib.parse.parse_qsl(req.content.decode()))
            assert form["client_secret"] == "s3cret" and form["client_id"] == "cid"
            if form["grant_type"] == "refresh_token" and not self.refresh_ok:
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.issued += 1
            return httpx.Response(200, json={"access_token": f"at{self.issued}", "expires_in": 900,
                                             "refresh_token": f"rt{self.issued}", "token_type": "Bearer"})
        assert req.headers["authorization"].startswith("Bearer at")
        if path == "/api/v2/folders":
            return httpx.Response(200, json={"folders": [{"id": "lib_abc", "name": "Sexing primers"},
                                                         {"id": "lib_old", "name": "Old", "archiveRecord": {"reason": "x"}}]})
        if path == "/api/v2/dna-oligos" and req.method == "GET":
            names = req.url.params["names.anyOf.caseSensitive"].split(",")
            return httpx.Response(200, json={"dnaOligos": [o for n, o in self.oligos.items() if n in names]})
        if path == "/api/v2/dna-oligos" and req.method == "POST":
            b = json.loads(req.content)
            o = {"id": f"seq_{len(self.oligos)}", "name": b["name"], "bases": b["bases"], "webURL": "https://x/o"}
            self.oligos[b["name"]] = o
            return httpx.Response(201, json=o)
        if path == "/api/v3/entry":
            assert req.headers["early-access"] == "true"
            b = json.loads(req.content)
            return httpx.Response(201, json={"id": "etr_1", "name": b["name"], "webUrl": "https://lab.benchling.com/e/etr_1",
                                             "versionMetadata": {"versionId": "v1"}})
        return httpx.Response(404, json={"detail": "not here"})


@pytest.fixture
def bl(tmp_path, monkeypatch):
    fake = FakeBenchling()
    monkeypatch.setattr(benchling, "CONFIG_FILE", tmp_path / "benchling.json")
    monkeypatch.setattr(benchling, "STORE", MemoryStore())
    monkeypatch.setattr(benchling, "AUTH", benchling.Auth())
    monkeypatch.setattr(benchling, "TRANSPORT", httpx.MockTransport(fake))
    return fake


def _sign_in(client):
    r = client.post("/api/benchling/settings", headers=H, json={"tenant": "https://lab.benchling.com/", "client_id": "cid", "client_secret": "s3cret"})
    assert r.status_code == 200 and r.json()["configured"] and r.json()["tenant"] == "lab"
    r = client.get("/api/benchling/signin", follow_redirects=False)
    assert r.status_code == 303
    loc = urllib.parse.urlparse(r.headers["location"])
    q = dict(urllib.parse.parse_qsl(loc.query))
    assert loc.netloc == "lab.benchling.com" and loc.path == "/oauth/authorize"
    assert q["client_id"] == "cid" and q["response_type"] == "code" and q["redirect_uri"].startswith("http://localhost:")
    r = client.get(f"/api/benchling/callback?code=abc&state={q['state']}", follow_redirects=False)
    assert r.headers["location"].endswith("/?benchling=signed-in")
    return q


def test_markdown_becomes_benchling_parts():
    md = """# Protocol: *N. vectensis* PCR

Intro with **bold**, `code` and a [link](https://example.org).

## Steps
- [ ] Thaw the mix
- [x] Label tubes
  - nested note
1. First

| | |
|---|---|
| a \\| b | c |

> quoted

---
"""
    title, parts = benchling.md_to_parts(md, "2026-12-14")
    assert title == "Protocol: N. vectensis PCR"
    assert parts[0] == {"contentType": "section", "date": "2026-12-14"}
    kinds = [(p["contentType"], p.get("listType")) for p in parts]
    assert ("list_item", "CHECKBOX_UNCHECKED") in kinds and ("list_item", "CHECKBOX_CHECKED") in kinds and ("list_item", "NUMBER") in kinds
    nested = next(p for p in parts if p.get("text") == "nested note")
    assert nested["indentation"] == 2
    intro = next(p for p in parts if p["contentType"] == "text" and p["text"].startswith("Intro"))
    assert intro["text"] == "Intro with bold, code and a link."
    t = intro["text"]
    spans = {t[f["start"]:f["end"]]: f["properties"] for f in intro["formats"]}
    assert spans == {"bold": ["BOLD"], "code": ["MONOSPACE"]}
    assert t[intro["links"][0]["start"]:intro["links"][0]["end"]] == "link"
    table = next(p for p in parts if p["contentType"] == "unstructured_table")
    assert [c["name"] for c in table["columnDefinitions"]] == ["Column 1", "Column 2"]  # Intent: blank headers aren't allowed
    assert [c["inputValue"]["value"] for c in table["rows"][0]["cells"]] == ["a | b", "c"]
    assert any(p.get("indentation") == 1 and p["text"] == "quoted" for p in parts)
    for p in parts:  # Intent: every format and link lies inside its text.
        for f in p.get("formats", []) + p.get("links", []):
            assert 0 <= f["start"] < f["end"] <= len(p["text"])


def test_changes_need_everyomes_own_page(bl):
    c = TestClient(app)
    for path in ("/api/benchling/settings", "/api/benchling/signout", "/api/benchling/folder", "/api/benchling/push/markdown",
                 "/api/benchling/push/oligos", "/api/benchling/push/record"):
        assert c.post(path, json={}).status_code == 403, path


def test_secret_never_in_the_settings_file(bl):
    c = TestClient(app)
    _sign_in(c)
    text = benchling.CONFIG_FILE.read_text()
    assert "s3cret" not in text and "rt1" not in text and "at1" not in text
    st = c.get("/api/benchling/status").json()
    assert st["signed_in"] and "s3cret" not in json.dumps(st)


def test_sign_in_rejects_unknown_state(bl):
    c = TestClient(app)
    c.post("/api/benchling/settings", headers=H, json={"tenant": "lab", "client_id": "cid", "client_secret": "s3cret"})
    r = c.get("/api/benchling/callback?code=abc&state=forged", follow_redirects=False)
    assert "benchling=This%20sign-in%20link" in r.headers["location"]
    assert not c.get("/api/benchling/status").json()["signed_in"]


def test_folder_entry_and_oligos(bl):
    c = TestClient(app)
    _sign_in(c)
    assert c.get("/api/benchling/folders?q=Sex").json()["folders"] == [{"id": "lib_abc", "name": "Sexing primers"}]
    assert c.post("/api/benchling/push/markdown", headers=H, json={"text": "# P"}).status_code == 400  # no folder yet
    assert c.post("/api/benchling/folder", headers=H, json={"id": "not-a-folder"}).status_code == 400
    c.post("/api/benchling/folder", headers=H, json={"id": "lib_abc", "name": "Sexing primers"})
    r = c.post("/api/benchling/push/markdown", headers=H, json={"text": "# My protocol\n\n- [ ] step"})
    assert r.status_code == 200 and r.json() == {"id": "etr_1", "name": "My protocol", "url": "https://lab.benchling.com/e/etr_1"}
    sent = json.loads(next(x for x in bl.calls if x.url.path == "/api/v3/entry").content)
    assert sent["folderId"] == "lib_abc" and sent["parts"][0]["contentType"] == "section"
    r = c.post("/api/benchling/push/oligos", headers=H, json={"rows": [
        {"name": "NEW_F", "sequence": "acgt acgt"}, {"name": "EX_F", "sequence": "ACGTACGTAC"}, {"name": "EX_F2", "sequence": "AAAA"}]})
    got = {o["name"]: o["status"] for o in r.json()["oligos"]}
    assert got == {"NEW_F": "created", "EX_F": "already there", "EX_F2": "created"}
    assert bl.oligos["NEW_F"]["bases"] == "ACGTACGT"
    bl.oligos["EX_F2"]["bases"] = "TTTT"
    r = c.post("/api/benchling/push/oligos", headers=H, json={"rows": [{"name": "EX_F2", "sequence": "AAAA"}]})
    assert "DIFFERENT" in r.json()["oligos"][0]["status"]
    assert c.post("/api/benchling/push/oligos", headers=H, json={"rows": [{"name": "X", "sequence": "ACGZ"}]}).status_code == 400


def test_refresh_rotates_and_expiry_asks_to_sign_in_again(bl):
    c = TestClient(app)
    _sign_in(c)
    benchling.AUTH.expires = 0  # Intent: pretend the 15-minute access token ran out.
    c.get("/api/benchling/folders")
    assert benchling.STORE.get("lab:refresh_token") == "rt2"  # the single-use refresh token was replaced
    benchling.AUTH.expires, bl.refresh_ok = 0, False
    r = c.get("/api/benchling/folders")
    assert r.status_code == 400 and "Sign in again" in r.json()["detail"]
    assert not c.get("/api/benchling/status").json()["signed_in"]


def test_forget_removes_everything(bl):
    c = TestClient(app)
    _sign_in(c)
    c.post("/api/benchling/settings", headers=H, json={"forget": True})
    st = c.get("/api/benchling/status").json()
    assert not st["configured"] and not st["signed_in"] and benchling.STORE.memory == {}
