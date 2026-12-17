"""Benchling: sign in with Benchling, then send protocols and primers to the user's own notebook.

Sign-in is Benchling's Delegated Auth (OAuth 2.0 authorization code flow), so everything Everyome creates is
attributed to the person who signed in and limited to what their own Benchling permissions allow. Each lab (or
tenant) makes its own private Benchling App once; nothing Benchling-specific is built into Everyome, because Everyome
is open source and an app secret can't be shared in public code.

What is kept where:
- `~/.everyome/benchling.json`: tenant, client ID, chosen folder (no secrets).
- The app's client secret and the user's refresh token: the system keychain (macOS Keychain via `security`, Linux
  Secret Service via `secret-tool`). Where neither exists they stay in memory until Everyome quits.
- Access tokens (15 minutes): memory only.

Benchling's docs (read 2026-12-14):
- Delegated Auth: https://docs.benchling.com/docs/authentication
- Entries with content (Documents API, beta, `EARLY-ACCESS: true`): https://docs.benchling.com/docs/working-with-entries
- DNA oligos: https://docs.benchling.com/docs/api/v2/benchling-api/dna-oligos/create-dna-oligo.md
"""
from __future__ import annotations

import json
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from datetime import date
from pathlib import Path

import httpx

CONFIG_FILE = Path.home() / ".everyome" / "benchling.json"
KEYCHAIN_SERVICE = "everyome-benchling"
CALLBACK_PATH = "/api/benchling/callback"
TENANT_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
# Intent: tests swap in an httpx.MockTransport; normal use goes to the network.
TRANSPORT = None


class BenchlingError(RuntimeError):
    """A problem worth showing the user as it is (no secrets in the text)."""


# ------------------------------------------------------------------ settings (no secrets)
def load_config() -> dict:
    try:
        return json.loads(CONFIG_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_config(cfg: dict):
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    keep = {k: cfg[k] for k in ("tenant", "client_id", "folder_id", "folder_name") if cfg.get(k)}
    CONFIG_FILE.write_text(json.dumps(keep, indent=2))


def clean_tenant(value: str) -> str:
    """Accept 'mylab', 'mylab.benchling.com' or a full URL; return 'mylab'."""
    v = (value or "").strip().lower()
    v = re.sub(r"^https?://", "", v).split("/")[0]
    v = v.removesuffix(".benchling.com")
    if not TENANT_RE.match(v):
        raise BenchlingError("The Benchling address should look like yourlab.benchling.com.")
    return v


# ------------------------------------------------------------------ secrets (keychain, else memory)
class SecretStore:
    """Small wrapper over the system keychain. Values never go on a command line (other users could see them there)."""

    def __init__(self):
        self.memory: dict[str, str] = {}

    @property
    def kind(self) -> str:
        if sys.platform == "darwin" and shutil.which("security"):
            return "macOS Keychain"
        if shutil.which("secret-tool"):
            return "the system keyring"
        return "memory only (until Everyome quits)"

    def get(self, account: str) -> str | None:
        if account in self.memory:
            return self.memory[account]
        try:
            if self.kind == "macOS Keychain":
                r = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", account, "-w"],
                                   capture_output=True, text=True, timeout=20)
            elif self.kind == "the system keyring":
                r = subprocess.run(["secret-tool", "lookup", "service", KEYCHAIN_SERVICE, "account", account],
                                   capture_output=True, text=True, timeout=20)
            else:
                return None
        except (OSError, subprocess.TimeoutExpired):
            return None
        value = r.stdout.strip() if r.returncode == 0 else ""
        if value:
            self.memory[account] = value
        return value or None

    def set(self, account: str, value: str):
        self.memory[account] = value
        try:
            if self.kind == "macOS Keychain":
                # Intent: `security -i` reads the command from stdin, so the value is never in the process list.
                q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
                cmd = f"add-generic-password -U -s {q(KEYCHAIN_SERVICE)} -a {q(account)} -w {q(value)}\n"
                subprocess.run(["security", "-i"], input=cmd, capture_output=True, text=True, timeout=20)
            elif self.kind == "the system keyring":
                subprocess.run(["secret-tool", "store", f"--label=Everyome Benchling {account}", "service", KEYCHAIN_SERVICE,
                                "account", account], input=value, capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            pass  # Intent: the value is still in memory, so this run of Everyome keeps working.

    def delete(self, account: str):
        self.memory.pop(account, None)
        try:
            if self.kind == "macOS Keychain":
                subprocess.run(["security", "delete-generic-password", "-s", KEYCHAIN_SERVICE, "-a", account],
                               capture_output=True, timeout=20)
            elif self.kind == "the system keyring":
                subprocess.run(["secret-tool", "clear", "service", KEYCHAIN_SERVICE, "account", account],
                               capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            pass


STORE = SecretStore()


# ------------------------------------------------------------------ sign-in (Delegated Auth)
class Auth:
    """Holds the sign-in for this computer's user. Refresh tokens are single-use, so refreshing is serialised."""

    def __init__(self):
        self.lock = threading.Lock()
        self.access: str | None = None
        self.expires = 0.0
        self.pending: dict[str, float] = {}   # state -> time issued (CSRF check on the callback)

    @staticmethod
    def _accounts(tenant: str):
        return f"{tenant}:client_secret", f"{tenant}:refresh_token"

    def configured(self, cfg: dict) -> bool:
        return bool(cfg.get("tenant") and cfg.get("client_id") and STORE.get(self._accounts(cfg["tenant"])[0]))

    def signed_in(self, cfg: dict) -> bool:
        return bool(cfg.get("tenant") and STORE.get(self._accounts(cfg["tenant"])[1]))

    def set_secret(self, tenant: str, secret: str):
        STORE.set(self._accounts(tenant)[0], secret.strip())

    def authorize_url(self, cfg: dict, redirect_uri: str) -> str:
        if not self.configured(cfg):
            raise BenchlingError("Set up Benchling first: its address, the app's client ID and client secret.")
        state = secrets.token_urlsafe(24)
        now = time.time()
        self.pending = {s: t for s, t in self.pending.items() if now - t < 600}
        self.pending[state] = now
        q = urllib.parse.urlencode({"client_id": cfg["client_id"], "redirect_uri": redirect_uri,
                                    "response_type": "code", "state": state})
        return f"https://{cfg['tenant']}.benchling.com/oauth/authorize?{q}"

    def _token(self, cfg: dict, form: dict) -> dict:
        secret_acct, _ = self._accounts(cfg["tenant"])
        body = {**form, "client_id": cfg["client_id"], "client_secret": STORE.get(secret_acct) or ""}
        with httpx.Client(transport=TRANSPORT, timeout=30) as c:
            r = c.post(f"https://{cfg['tenant']}.benchling.com/oauth/token", data=body,
                       headers={"accept": "application/json"})
        if r.status_code >= 400:
            try:
                err = r.json().get("error_description") or r.json().get("error") or r.text[:200]
            except ValueError:
                err = r.text[:200]
            raise BenchlingError(f"Benchling refused the sign-in ({r.status_code}): {err}")
        return r.json()

    def _keep(self, cfg: dict, tok: dict):
        self.access = tok["access_token"]
        self.expires = time.time() + int(tok.get("expires_in", 900)) - 60  # Intent: refresh a minute early.
        if tok.get("refresh_token"):
            STORE.set(self._accounts(cfg["tenant"])[1], tok["refresh_token"])

    def finish(self, cfg: dict, code: str, state: str, redirect_uri: str):
        if not state or self.pending.pop(state, None) is None:
            raise BenchlingError("This sign-in link has expired or was not started here. Start again from Everyome.")
        with self.lock:
            self._keep(cfg, self._token(cfg, {"grant_type": "authorization_code", "code": code,
                                               "redirect_uri": redirect_uri}))

    def token(self, cfg: dict) -> str:
        with self.lock:
            if self.access and time.time() < self.expires:
                return self.access
            refresh = STORE.get(self._accounts(cfg["tenant"])[1]) if cfg.get("tenant") else None
            if not refresh:
                raise BenchlingError("Sign in with Benchling first.")
            try:
                self._keep(cfg, self._token(cfg, {"grant_type": "refresh_token", "refresh_token": refresh}))
            except BenchlingError:
                # Intent: an expired or already-used refresh token can't be retried; ask the user to sign in again.
                STORE.delete(self._accounts(cfg["tenant"])[1])
                self.access = None
                raise BenchlingError("Your Benchling sign-in has expired. Sign in again.")
            return self.access

    def sign_out(self, cfg: dict):
        self.access, self.expires = None, 0.0
        if cfg.get("tenant"):
            STORE.delete(self._accounts(cfg["tenant"])[1])

    def forget(self, cfg: dict):
        """Remove everything for this tenant: sign-in and the app's client secret."""
        self.sign_out(cfg)
        if cfg.get("tenant"):
            STORE.delete(self._accounts(cfg["tenant"])[0])


AUTH = Auth()


# ------------------------------------------------------------------ API calls (as the signed-in user)
def _api(cfg: dict, method: str, path: str, *, json_body=None, params=None, v3=False):
    headers = {"authorization": f"Bearer {AUTH.token(cfg)}", "accept": "application/json"}
    if v3:
        headers["EARLY-ACCESS"] = "true"  # Intent: the Documents API is beta; this header is Benchling's opt-in.
    url = f"https://{cfg['tenant']}.benchling.com/api{path}"
    with httpx.Client(transport=TRANSPORT, timeout=60) as c:
        for attempt in range(5):
            r = c.request(method, url, json=json_body, params=params, headers=headers)
            if r.status_code == 429 and attempt < 4:  # Intent: rate limited; wait and try again.
                time.sleep(float(r.headers.get("retry-after") or 2 ** attempt))
                continue
            break
    if r.status_code >= 400:
        try:
            d = r.json()
            msg = d.get("detail") or d.get("error", {}).get("message") or d.get("title") or r.text[:300]
        except ValueError:
            msg = r.text[:300]
        hint = {401: " Sign in again.", 403: " Your Benchling account can't write there; pick a folder you can add to.",
                404: " Check the folder still exists."}.get(r.status_code, "")
        raise BenchlingError(f"Benchling said {r.status_code}: {msg}.{hint}")
    return r.json() if r.content else {}


def folders(cfg: dict, contains: str) -> list[dict]:
    params = {"pageSize": 50, "sort": "name"}
    if contains.strip():
        params["nameIncludes"] = contains.strip()
    res = _api(cfg, "GET", "/v2/folders", params=params)
    return [{"id": f["id"], "name": f["name"]} for f in res.get("folders", []) if not f.get("archiveRecord")]


def _need_folder(cfg: dict) -> str:
    if not cfg.get("folder_id"):
        raise BenchlingError("Choose a Benchling folder first.")
    return cfg["folder_id"]


def push_entry(cfg: dict, markdown: str, name: str | None = None, link_items: list[str] | None = None) -> dict:
    """Create a notebook entry from Markdown in the chosen folder. Returns {id, name, url}."""
    folder = _need_folder(cfg)
    title, parts = md_to_parts(markdown, date.today().isoformat())
    if link_items:
        parts += [{"contentType": "header", "headerType": "HEADER_2", "text": "Linked in Benchling"}] + \
                 [{"contentType": "benchling_item", "itemId": i} for i in link_items]
    body = {"name": (name or title or "Everyome protocol")[:200], "folderId": folder, "parts": parts}
    res = _api(cfg, "POST", "/v3/entry", json_body=body, v3=True)
    return {"id": res.get("id"), "name": res.get("name", body["name"]), "url": res.get("webUrl") or res.get("webURL")}


def push_oligos(cfg: dict, rows: list[dict]) -> list[dict]:
    """Create DNA oligos from rows with name and sequence; reuse ones that already exist with the same sequence."""
    folder = _need_folder(cfg)
    clean = []
    for r in rows:
        name, seq = str(r.get("name", "")).strip(), re.sub(r"\s", "", str(r.get("sequence", ""))).upper()
        if not name or not seq:
            continue
        if not re.fullmatch(r"[ACGTRYSWKMBDHVN]+", seq):
            raise BenchlingError(f"{name} has letters that aren't DNA: {seq}")
        clean.append((name, seq))
    if not clean:
        raise BenchlingError("No primers to send.")
    have = {}
    names = [n for n, _ in clean]
    for k in range(0, len(names), 100):
        res = _api(cfg, "GET", "/v2/dna-oligos",
                   params={"names.anyOf.caseSensitive": ",".join(names[k:k + 100]), "pageSize": 100})
        for o in res.get("dnaOligos", []):
            if not o.get("archiveRecord"):
                have.setdefault(o["name"], o)
    out = []
    for name, seq in clean:
        o = have.get(name)
        if o:
            same = (o.get("bases") or "").upper() == seq
            out.append({"name": name, "id": o["id"], "url": o.get("webURL"),
                        "status": "already there" if same else "already there with a DIFFERENT sequence (left unchanged)"})
            continue
        res = _api(cfg, "POST", "/v2/dna-oligos", json_body={"name": name, "bases": seq, "folderId": folder})
        out.append({"name": name, "id": res["id"], "url": res.get("webURL"), "status": "created"})
    return out


# ------------------------------------------------------------------ Markdown -> Benchling document parts
_INLINE = re.compile(
    r"(?P<link>\[(?P<ltext>[^\]]+)\]\((?P<lurl>[^)\s]+)\))"
    r"|(?P<bold>\*\*(?P<btext>.+?)\*\*)"
    r"|(?P<code>`(?P<ctext>[^`]+)`)"
    r"|(?P<ital>(?<![\w*])\*(?P<itext>[^*\s][^*]*?)\*(?![\w*]))"
    r"|(?P<url>https?://[^\s)>\]|]+)")
_LIST = re.compile(r"^(?P<indent>\s*)(?P<marker>[-*+]|\d+[.)])\s+(?P<box>\[[ xX]\]\s+)?(?P<text>.*)$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def inline(md: str) -> dict:
    """Plain text plus Benchling bold/italic/monospace formats and links. Offsets count characters (all BMP here)."""
    md = re.sub(r"\\([\\`*_{}\[\]()#+\-.!|>~])", r"\1", md)
    out, formats, links, cur, pos = [], [], [], 0, 0

    def emit(s):
        nonlocal cur
        out.append(s)
        cur += len(s)

    def shift(items, by):
        return [{**x, "start": x["start"] + by, "end": x["end"] + by} for x in items]

    for m in _INLINE.finditer(md):
        emit(md[pos:m.start()])
        start = cur
        if m.group("link") or m.group("bold"):
            inner = inline(m.group("ltext") or m.group("btext"))
            emit(inner["text"])
            formats += shift(inner.get("formats", []), start)
            links += shift(inner.get("links", []), start)
            if m.group("bold"):
                formats.append({"start": start, "end": cur, "properties": ["BOLD"]})
            elif m.group("lurl").startswith(("http://", "https://")):
                links.append({"start": start, "end": cur, "url": m.group("lurl")})
        elif m.group("code"):
            emit(m.group("ctext"))
            formats.append({"start": start, "end": cur, "properties": ["MONOSPACE"]})
        elif m.group("ital"):
            emit(m.group("itext"))
            formats.append({"start": start, "end": cur, "properties": ["ITALIC"]})
        else:
            emit(m.group("url"))
            links.append({"start": start, "end": cur, "url": m.group("url")})
        pos = m.end()
    emit(md[pos:])
    res = {"text": "".join(out)}
    if formats := [f for f in formats if f["end"] > f["start"]]:
        res["formats"] = formats
    if links := [x for x in links if x["end"] > x["start"]]:
        res["links"] = links
    return res


def _row(line: str) -> list[str]:
    s = line.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") and not s.endswith("\\|") else s
    cells, buf, esc = [], "", False
    for ch in s:  # Intent: split on pipes, but not escaped ones (\|).
        if esc:
            buf, esc = buf + ch, False
        elif ch == "\\":
            buf, esc = buf + ch, True
        elif ch == "|":
            cells.append(buf.strip()); buf = ""
        else:
            buf += ch
    return cells + [buf.strip()]


def md_to_parts(md: str, day: str | None = None) -> tuple[str | None, list[dict]]:
    """Markdown -> (first # heading, Benchling parts). Benchling needs the first part to be a section."""
    lines, parts, para = md.splitlines(), [], []
    title = label = None
    tables = 0

    def flush():
        nonlocal para, label
        if para:
            txt = " ".join(s.strip() for s in para)
            parts.append({"contentType": "text", **inline(txt)})
            if re.fullmatch(r"\*\*.+\*\*", txt.strip()):
                label = inline(txt)["text"]
            para = []

    i = 0
    while i < len(lines):
        line, s = lines[i], lines[i].strip()
        if not s:
            flush(); i += 1; continue
        if s.startswith("```"):
            flush()
            j, buf = i + 1, []
            while j < len(lines) and not lines[j].strip().startswith("```"):
                buf.append(lines[j]); j += 1
            parts.append({"contentType": "code_block", "text": "\n".join(buf)})
            i = j + 1; continue
        if re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", s):  # Intent: Benchling has no divider; a rule is dropped.
            flush(); i += 1; continue
        if m := re.match(r"^(#{1,6})\s+(.*)$", s):
            flush()
            level, text = len(m.group(1)), m.group(2).strip()
            t = inline(text)
            if level == 1 and title is None:
                title = t["text"]
            parts.append({"contentType": "header", "headerType": {1: "HEADER_1", 2: "HEADER_2"}.get(level, "SUBHEADER_1"), **t})
            label = t["text"]
            i += 1; continue
        if s.startswith("|") and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]):
            flush()
            head, rows, j = _row(s), [], i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                rows.append(_row(lines[j])); j += 1
            n = len(head)
            tables += 1
            cols = [{"name": inline(h)["text"] or f"Column {k + 1}"} for k, h in enumerate(head)]
            body = [{"cells": [{"inputValue": {"type": "text_value", "value": inline(c)["text"]}} for c in (r + [""] * n)[:n]]}
                    for r in rows] or [{"cells": [{"inputValue": {"type": "text_value", "value": ""}} for _ in range(n)]}]
            parts.append({"contentType": "unstructured_table", "name": f"{(label or 'Table')[:90]} ({tables})",
                          "columnDefinitions": cols, "rows": body})
            i = j; continue
        if s.startswith(">"):
            flush()
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip().lstrip(">").strip()); i += 1
            parts.append({"contentType": "text", "indentation": 1, **inline(" ".join(buf))})
            continue
        if m := _LIST.match(line):
            flush()
            box = m.group("box")
            kind = ("CHECKBOX_CHECKED" if box.strip()[1] in "xX" else "CHECKBOX_UNCHECKED") if box else \
                   "NUMBER" if m.group("marker")[0].isdigit() else "BULLET"
            text, j = m.group("text"), i + 1
            while (j < len(lines) and lines[j].strip() and lines[j].startswith((" ", "\t"))
                   and not _LIST.match(lines[j]) and not lines[j].strip().startswith("|")):
                text += " " + lines[j].strip(); j += 1
            depth = len(m.group("indent").replace("\t", "    ")) // 2 + 1
            parts.append({"contentType": "list_item", "listType": kind, "indentation": min(depth, 5), **inline(text)})
            i = j; continue
        para.append(line); i += 1
    flush()
    section = {"contentType": "section"}
    if day:
        section["date"] = day
    return title, [section] + parts
