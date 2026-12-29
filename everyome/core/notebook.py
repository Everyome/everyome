"""The Everyome lab notebook: entries, protocols and a daily log in projects and folders, kept as plain HTML files.

Files first, so the notebook stays readable (and backed up) without Everyome; each file opens in any browser:

<root>/                                    chosen by the user (default ~/Everyome/notebook); can be a synced or lab share
  <project>/                               the first level are the notebook's projects
    daily-log.html                         the project's running log: one dated section per day, newest at the top
    <folder>/.../                          any depth
      2026-12-15_sex-candidate-pcr.html    an entry or a protocol (details in a JSON block in the file's head)
      2026-12-15_sex-candidate-pcr_files/  its attachments (gel images, PDFs)
  .history/<id>/<time>.html                every earlier version of every file (nothing is lost)
  .bin/<key>/                              something deleted (a file and its attachments, or a whole folder), with
                                           deleted.json, until it is restored or deleted for good

Details: id, type (entry, protocol, log), title, created, modified, author, tags, links (Everyome runs), source
(everyome, a module, ai:claude-code, ...), version (counts saves; protocols show it), protocols (the protocols an
entry used: id, path, version; the entry also keeps a copy of each as it was). Files are addressed by their path
relative to the root; the id keeps the history together if a file is moved. Entries written before the rich editor
are Markdown (.md, YAML front matter); they are read as they are and become .html the first time they are saved.

Used by the app (server.py routes) and by the notebook MCP server (everyome.notebook_mcp), so AI assistants such as
Claude can read the notebook and add entries the same way the app does.
"""
from __future__ import annotations

import contextlib
import contextvars
import getpass
import json
import os
import re
import secrets
import shutil
import time
from html import escape as html_escape, unescape as html_unescape
from pathlib import Path

import yaml

from . import richtext

SETTINGS = Path.home() / ".everyome" / "notebook.json"
DEFAULT_ROOT = Path(os.environ.get("EVERYOME_LOCAL_ROOT") or Path.home() / "Everyome") / "notebook"
HISTORY = ".history"
BIN = ".bin"
ENTRY_RE = re.compile(r"^(?:\d{4}-\d{2}-\d{2}_[A-Za-z0-9._-]+|daily-log)\.(?:md|html)$")
KINDS = ("entry", "protocol", "log")
LOG_NAME = "daily-log.html"
MAX_ATTACHMENT = 50 * 1024 * 1024


class NotebookError(ValueError):
    """A problem to show the user as it is."""


class NotebookConflict(NotebookError):
    """Someone else saved the file after it was opened here (likely on a shared lab drive)."""


# ------------------------------------------------------------------ where the notebook lives
# Intent: a person has one lab book of their own (the "primary" book, id "") and may add shared lab books, such as a
# folder on the lab's drive. Every function below works on the book chosen with using(); the app's routes choose it
# from the request, so the same code reads and writes either one.
_BOOK: contextvars.ContextVar[str] = contextvars.ContextVar("everyome_book", default="")
PEOPLE = "People"


def _settings() -> dict:
    try:
        s = json.loads(SETTINGS.read_text())
        return s if isinstance(s, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_settings(s: dict):
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps(s, indent=2))


def _primary() -> Path:
    if os.environ.get("EVERYOME_NOTEBOOK"):
        r = Path(os.environ["EVERYOME_NOTEBOOK"])
    else:
        r = Path(_settings().get("root") or DEFAULT_ROOT)
    r = r.expanduser()
    r.mkdir(parents=True, exist_ok=True)
    return r


def _shared_list() -> list[dict]:
    return [b for b in _settings().get("shared") or [] if isinstance(b, dict) and b.get("id") and b.get("path")]


def _reachable(p: Path) -> bool:
    try:
        return p.is_dir() and os.access(p, os.R_OK)
    except OSError:
        return False


def books() -> list[dict]:
    """The person's own lab book, then each shared lab book, with whether it can be reached now (a lab drive that isn't
    connected can't)."""
    out = [{"id": "", "name": "My lab book", "path": str(_primary()), "shared": False, "ok": True}]
    for b in _shared_list():
        p = Path(b["path"]).expanduser()
        out.append({"id": b["id"], "name": b.get("name") or b["id"], "path": str(p), "shared": True, "ok": _reachable(p)})
    return out


def book() -> str:
    return _BOOK.get()


def shared() -> bool:
    return bool(_BOOK.get())


def book_name(book_id: str | None = None) -> str:
    b = book() if book_id is None else book_id
    return next((x["name"] for x in books() if x["id"] == b), b or "My lab book")


@contextlib.contextmanager
def using(book_id: str = ""):
    """Work on one lab book: "" is the person's own, otherwise a shared lab book's id."""
    book_id = (book_id or "").strip()
    if book_id and not any(b["id"] == book_id for b in _shared_list()):
        raise NotebookError("That shared lab book isn't set up on this computer.")
    token = _BOOK.set(book_id)
    try:
        yield
    finally:
        _BOOK.reset(token)


def root() -> Path:
    """The open lab book's folder: for your own, EVERYOME_NOTEBOOK (tests, scripts), the saved choice, or the default;
    for a shared lab book, its folder on the lab drive, which Everyome never makes (a missing drive is reported)."""
    b = _BOOK.get()
    if not b:
        return _primary()
    entry = next((x for x in _shared_list() if x["id"] == b), None)
    if entry is None:
        raise NotebookError("That shared lab book isn't set up on this computer.")
    r = Path(entry["path"]).expanduser()
    if not _reachable(r):
        raise NotebookError(f"Can't reach {entry.get('name') or b} at {r}. Is the lab drive connected (and the VPN on, "
                            "if you're away from the lab)?")
    return r


def set_root(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        raise NotebookError("Give the full path of the notebook folder.")
    p.mkdir(parents=True, exist_ok=True)
    if not os.access(p, os.W_OK):
        raise NotebookError(f"Everyome can't write to {p}.")
    _save_settings({**_settings(), "root": str(p)})
    return p


def add_shared(name: str, path: str) -> dict:
    """Add a shared lab book: a folder on the lab's drive (one everyone in the lab can reach). The folder itself must
    exist, or its parent (the drive), so a typo doesn't quietly make a folder on this computer."""
    name = (name or "").strip()
    if not name:
        raise NotebookError("Give the shared lab book a name, for example the lab's name.")
    p = Path((path or "").strip()).expanduser()
    if not p.is_absolute():
        raise NotebookError("Give the full path of the folder on the lab drive.")
    if not p.exists():
        if not _reachable(p.parent):
            raise NotebookError(f"Can't find {p.parent}. Is the lab drive connected?")
        p.mkdir()
    if not _reachable(p) or not os.access(p, os.W_OK):
        raise NotebookError(f"Everyome can't write to {p}. Ask whoever looks after the lab drive for access.")
    if p.resolve() == _primary().resolve():
        raise NotebookError("That's your own lab book's folder.")
    s = _settings()
    lst = [b for b in s.get("shared") or [] if isinstance(b, dict)]
    if any(Path(b.get("path", "")).expanduser().resolve() == p.resolve() for b in lst):
        raise NotebookError("That folder is already one of your shared lab books.")
    base = _slug(name)
    bid, n = base, 2
    while any(b.get("id") == bid for b in lst):
        bid, n = f"{base}-{n}", n + 1
    lst.append({"id": bid, "name": name[:60], "path": str(p)})
    _save_settings({**s, "shared": lst})
    with using(bid):
        own_area()
    return next(b for b in books() if b["id"] == bid)


def remove_shared(book_id: str) -> list[dict]:
    """Stop showing a shared lab book here. Nothing on the lab drive is touched."""
    s = _settings()
    s["shared"] = [b for b in s.get("shared") or [] if isinstance(b, dict) and b.get("id") != book_id]
    _save_settings(s)
    return books()


def own_area() -> str:
    """In a shared lab book, your own folder (People/<your username>), made the first time; "" in your own lab book."""
    if not shared():
        return ""
    me = clean_part(_user())
    (root() / PEOPLE / me).mkdir(parents=True, exist_ok=True)
    return f"{PEOPLE}/{me}"


def _owner(rel: str) -> str:
    """Whose area a path is in, in a shared lab book: the username under People/, or "" for the lab's shared folders."""
    parts = [x for x in (rel or "").strip("/").split("/") if x]
    return parts[1] if shared() and len(parts) >= 2 and parts[0] == PEOPLE else ""


def readonly_reason(rel: str) -> str:
    """Why this path can't be changed from here, or "" if it can. In a shared lab book everyone can read everything,
    and change the lab's shared folders, but each person's folder under People/ is changed only by them."""
    if not shared():
        return ""
    parts = [x for x in (rel or "").strip("/").split("/") if x]
    owner = _owner(rel)
    if owner and owner != clean_part(_user()):
        return f"This is in {owner}'s folder. Copy it to your own area to change it."
    if parts == [PEOPLE]:
        return "The People folder holds everyone's own folders; it can't be changed as a whole."
    return ""


def _may_change(rel: str):
    if (why := readonly_reason(rel)):
        raise NotebookError(why)


# ------------------------------------------------------------------ paths (never outside the notebook)
def clean_part(name: str) -> str:
    """A folder or project name that is safe on every system: letters, numbers, spaces, and - _ . ( )."""
    n = re.sub(r"[^A-Za-z0-9 _.()-]+", "-", (name or "").strip()).strip(" .-")
    if not n or n.startswith("."):
        raise NotebookError("Give a name with letters or numbers.")
    return n[:80]


def _inside(rel: str) -> Path:
    """Resolve a notebook-relative path, refusing anything that would leave the notebook or touch its history."""
    rel = (rel or "").strip().strip("/")
    parts = [p for p in rel.split("/") if p]
    if any(p in (".", "..") or p.startswith(".") for p in parts):
        raise NotebookError("That path isn't in the notebook.")
    r = root()
    p = (r / Path(*parts)) if parts else r
    if r.resolve() not in (p.resolve(), *p.resolve().parents):
        raise NotebookError("That path isn't in the notebook.")
    return p


def _rel(p: Path) -> str:
    return p.relative_to(root()).as_posix()


def _slug(title: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", title.lower()).strip("-")
    return (s or "entry")[:60]




# ------------------------------------------------------------------ the files
# Intent: enough style that a file opened outside Everyome (any browser) still reads like the entry.
FILE_CSS = ("body{font:16px/1.5 Georgia,serif;max-width:860px;margin:2em auto;padding:0 1em;color:#222}"
            "table{border-collapse:collapse}td,th{border:1px solid #bbb;padding:4px 8px;vertical-align:top}"
            "ul.nb-check{list-style:none}ul.nb-check li::before{content:'\\2610  '}"
            "ul.nb-check li[data-checked=true]::before{content:'\\2611  '}"
            ".nb-plate-grid td,.nb-plate-grid th{width:2.4em;height:2.4em;text-align:center;font-size:11px;padding:1px}"
            "details.nb-protocol{border:1px solid #bbb;padding:6px 10px;margin:10px 0}")
_META_RE = re.compile(r'<script type="application/json" id="everyome-meta">(.*?)</script>', re.S)
_BODY_RE = re.compile(r"<!-- everyome:body -->(.*)<!-- /everyome:body -->", re.S)


def _split(text: str) -> tuple[dict, str]:
    """Front matter and Markdown of an entry written before the rich editor."""
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            try:
                meta = yaml.safe_load(text[4:end]) or {}
            except yaml.YAMLError:
                meta = {}
            return (meta if isinstance(meta, dict) else {}), text[end + 4:].lstrip("\n")
    return {}, text


def _load(p: Path) -> tuple[dict, str]:
    """(details, body HTML) of a file, whichever format it is in. The body is always cleaned, even if the file was
    changed outside Everyome."""
    text = p.read_text(encoding="utf-8", errors="replace")
    if p.suffix == ".md":
        meta, md = _split(text)
        return meta, richtext.md_to_html(md)
    m = _META_RE.search(text)
    try:
        meta = json.loads(m[1]) if m else {}
    except json.JSONDecodeError:
        meta = {}
    b = _BODY_RE.search(text) or re.search(r"<body[^>]*>(.*)</body>", text, re.S | re.I)
    return (meta if isinstance(meta, dict) else {}), richtext.sanitize(b[1] if b else text)


def _render(meta: dict, body: str) -> str:
    # Intent: "<" written as \\u003c so no text in the details can close the script block.
    js = json.dumps(meta, ensure_ascii=False, indent=1).replace("<", "\\u003c")
    title = html_escape(str(meta.get("title") or ""))
    return (f'<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<title>{title}</title>\n'
            f'<script type="application/json" id="everyome-meta">\n{js}\n</script>\n<style>{FILE_CSS}</style>\n</head>\n'
            f"<body>\n<h1>{title}</h1>\n<!-- everyome:body -->\n{body}\n<!-- /everyome:body -->\n</body>\n</html>\n")


def _write(p: Path, meta: dict, body: str):
    tmp = p.with_name(f".{p.name}.saving")
    tmp.write_text(_render(meta, body), encoding="utf-8")
    tmp.replace(p)  # Intent: a crash mid-save never leaves half a file.


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


def _user() -> str:
    # Intent: the account's own name; environment variables such as LOGNAME can be wrong when launched by another app.
    try:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_name
    except (ImportError, KeyError, AttributeError):
        try:
            return getpass.getuser()
        except Exception:
            return "unknown"


def _entry_file(rel: str) -> Path:
    p = _inside(rel)
    if not ENTRY_RE.match(p.name) or not p.is_file():
        raise NotebookError(f"No entry at {rel}.")
    return p


def _kind(meta: dict, p: Path) -> str:
    k = str(meta.get("type") or "")
    return k if k in KINDS else ("log" if p.stem == "daily-log" else "entry")


def _summary(p: Path, meta: dict, body: str) -> dict:
    kind = _kind(meta, p)
    date = p.name[:10] if kind != "log" else str(meta.get("modified") or meta.get("created") or "")[:10]
    return {"path": _rel(p), "type": kind, "title": str(meta.get("title") or p.stem[11:]), "date": date,
            "modified": str(meta.get("modified") or ""), "author": str(meta.get("author") or ""),
            "tags": [str(t) for t in meta.get("tags") or []], "source": str(meta.get("source") or ""),
            "version": int(meta.get("version") or 1),
            "preview": re.sub(r"\s+", " ", richtext.to_text(body))[:160].strip()}


def _docs(d: Path, recursive: bool):
    files = d.rglob("*") if recursive else d.glob("*")
    for f in files:
        rel = f.relative_to(d).parts
        if ENTRY_RE.match(f.name) and f.is_file() and not any(x.startswith(".") or x.endswith("_files") for x in rel[:-1]):
            yield f


def tree() -> list[dict]:
    """Every project and folder, nested, with how many entries each holds directly."""
    def walk(d: Path) -> list[dict]:
        out = []
        for c in sorted(d.iterdir(), key=lambda x: x.name.lower()):
            if c.is_dir() and not c.name.startswith(".") and not c.name.endswith("_files"):
                out.append({"name": c.name, "path": _rel(c), "entries": sum(1 for _ in _docs(c, False)), "children": walk(c)})
        return out
    return walk(root())


def make_folder(parent: str, name: str) -> str:
    d = _inside(parent) / clean_part(name)
    _may_change(_rel(d))
    if d.exists():
        raise NotebookError(f"{_rel(d)} already exists.")
    d.mkdir(parents=True)
    return _rel(d)


def list_entries(folder: str = "", recursive: bool = False, kind: str = "") -> list[dict]:
    d = _inside(folder)
    if not d.is_dir():
        raise NotebookError(f"No folder at {folder}.")
    out = [_summary(f, *_load(f)) for f in _docs(d, recursive)]
    if kind:
        out = [e for e in out if e["type"] == kind]
    return sorted(out, key=lambda e: (e["date"], e["modified"], e["path"]), reverse=True)


def read(rel: str) -> dict:
    p = _entry_file(rel)
    meta, body = _load(p)
    att = p.with_name(p.stem + "_files")
    e = {**_summary(p, meta, body), "meta": meta, "html": body, "markdown": richtext.to_md(body), "id": meta.get("id"),
         "created": str(meta.get("created") or ""), "links": meta.get("links") or [], "protocols": meta.get("protocols") or [],
         "attachments": sorted(f.name for f in att.iterdir() if f.is_file()) if att.is_dir() else []}
    if e["type"] == "protocol":
        e["used_in"] = used_in(str(meta.get("id") or ""))
    # Intent: the page shows what it may do here: a shared lab book's protocols are run from a copy in your own lab
    # book, and other people's folders are read-only.
    e.update(book=book(), shared=shared(), readonly=readonly_reason(e["path"]), copied_from=meta.get("copied_from") or None)
    return e


def copy_to(rel: str, to_book: str, folder: str, author: str = "") -> dict:
    """Copy an entry or protocol (and its attachments) into a folder of any lab book, this one included. The copy is a
    file of its own (new id, its own history, version 1) that remembers where it came from."""
    src_book = book()
    p = _entry_file(rel)
    meta, body = _load(p)
    if _kind(meta, p) == "log":
        raise NotebookError("A daily log belongs to its project. Copy the entries you want to share instead.")
    att = p.with_name(p.stem + "_files")
    origin = {"book": src_book, "book_name": book_name(src_book), "path": _rel(p), "id": meta.get("id"),
              "version": int(meta.get("version") or 1), "author": str(meta.get("author") or ""), "copied": _now()}
    with using(to_book):
        _may_change(f"{(folder or '').strip().strip('/')}/{p.with_suffix('.html').name}")
        d = _folder_ok(folder)
        name = _free_name(d, p.with_suffix(".html").name)
        q = d / name
        if q.stem != p.stem:
            # Intent: the copy's links to its own attachments follow its name, as in sync_put.
            body = body.replace(f"{p.stem}_files/", f"{q.stem}_files/")
        new = {**meta, "id": secrets.token_hex(6), "created": _now(), "modified": _now(), "author": author or _user(),
               "version": 1, "copied_from": origin, "protocols": _protocol_refs(body)}
        new.pop("modified_by", None)
        _write(q, new, body)
        if att.is_dir():
            shutil.copytree(att, q.with_name(q.stem + "_files"))
        return read(_rel(q))


def _folder_ok(folder: str) -> Path:
    d = _inside(folder)
    if d == root():
        raise NotebookError("Put entries in a project or folder, not at the top of the notebook.")
    for part in d.relative_to(root()).parts:
        if clean_part(part) != part:  # Intent: refuse odd folder names an AI or script might send.
            raise NotebookError(f"Folder names can use letters, numbers, spaces and - _ . ( ); not '{part}'.")
    d.mkdir(parents=True, exist_ok=True)
    return d


# Intent: an entry records which protocols it used from the copies inside it, so deleting the copy removes the link.
_PROTO_RE = re.compile(r"<details\b[^>]*\bclass=\"[^\"]*\bnb-protocol\b[^>]*>", re.S)


def _protocol_refs(body: str) -> list[dict]:
    refs = []
    for tag in _PROTO_RE.findall(body):
        a = dict(re.findall(r'(data-[a-z-]+)="([^"]*)"', tag))
        if a.get("data-protocol-id") and a["data-protocol-id"] not in {r["id"] for r in refs}:
            refs.append({"id": a["data-protocol-id"], "path": html_unescape(a.get("data-protocol", "")),
                         "version": int(a.get("data-version") or 0) if (a.get("data-version") or "").isdigit() else 0,
                         "title": html_unescape(a.get("data-title", ""))})
    return refs


def create(folder: str, title: str, body: str = "", *, html: str | None = None, kind: str = "entry", tags=None,
           links=None, source: str = "", author: str = "", day: str | None = None) -> dict:
    """A new entry or protocol dated today (or `day`) in `folder` (made if missing). `body` is Markdown (AI assistants,
    analysis records); `html` is what the editor sends."""
    title = (title or "").strip()
    if not title:
        raise NotebookError("Give the entry a title.")
    if kind not in ("entry", "protocol"):
        raise NotebookError("New files are entries or protocols; each project has one daily log.")
    if shared() and "protocol run" in [str(t) for t in (tags or [])]:
        # Intent: protocols are run from your own lab book (which your phone also has); send a copy here afterwards.
        raise NotebookError("Protocol runs are saved in your own lab book. Copy the run here afterwards to share it.")
    _may_change(f"{(folder or '').strip().strip('/')}/new")
    d = _folder_ok(folder)
    day = day or time.strftime("%Y-%m-%d")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise NotebookError("The date should look like 2026-12-15.")
    stem, n = f"{day}_{_slug(title)}", 1
    p = d / f"{stem}.html"
    while p.exists() or p.with_suffix(".md").exists():
        n += 1
        p = d / f"{stem}-{n}.html"
    content = richtext.sanitize(html) if html is not None else richtext.md_to_html(body or "")
    meta = {"id": secrets.token_hex(6), "type": kind, "title": title, "created": _now(), "modified": _now(),
            "author": author or _user(), "tags": [str(t) for t in (tags or [])], "links": list(links or []),
            "source": source or "everyome", "version": 1, "protocols": _protocol_refs(content)}
    _write(p, meta, content)
    return read(_rel(p))


def _keep_version(p: Path, meta: dict):
    h = root() / HISTORY / str(meta.get("id") or p.stem)
    h.mkdir(parents=True, exist_ok=True)
    # Intent: names sort in save order, even for several saves in one second.
    shutil.copy2(p, h / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**9:09d}{p.suffix}")


def update(rel: str, *, html: str | None = None, body: str | None = None, title: str | None = None, tags=None,
           author: str = "", base_version: int | None = None) -> dict:
    """Change an entry (HTML from the editor, or Markdown); the previous version goes to the history first. An older
    Markdown entry becomes an .html file with the same name; its attachments stay where they are. With base_version
    (the version the editor opened), a file someone else saved in the meantime is not overwritten: NotebookConflict."""
    p = _entry_file(rel)
    _may_change(rel)
    meta, old = _load(p)
    if base_version is not None and int(meta.get("version") or 1) != int(base_version):
        who = str(meta.get("modified_by") or meta.get("author") or "someone")
        raise NotebookConflict(f"{who} saved a newer version (version {int(meta.get('version') or 1)}, "
                               f"{meta.get('modified') or 'just now'}) while you were editing.")
    _keep_version(p, meta)
    meta.setdefault("id", secrets.token_hex(6))
    meta["type"] = _kind(meta, p)
    if title is not None and title.strip():
        meta["title"] = title.strip()
    if tags is not None:
        meta["tags"] = [str(t) for t in tags]
    new = richtext.sanitize(html) if html is not None else richtext.md_to_html(body) if body is not None else old
    meta.update(modified=_now(), modified_by=author or _user(), version=int(meta.get("version") or 1) + 1,
                protocols=_protocol_refs(new))
    q = p.with_suffix(".html")
    _write(q, meta, new)
    if q != p:
        p.unlink()
    return read(_rel(q))


def append(rel: str, text: str, *, heading: str = "", author: str = "") -> dict:
    """Add Markdown to the end of an entry (for example a later note on the same day); keeps the earlier version."""
    _may_change(rel)
    e = read(rel)
    add = (f"<h2>{html_escape(heading.strip())}</h2>\n" if heading.strip() else "") + richtext.md_to_html(text)
    return update(rel, html=e["html"] + "\n" + add, author=author)


def add_link(rel: str, link: dict) -> dict:
    p = _entry_file(rel)
    _may_change(rel)
    meta, body = _load(p)
    links = meta.get("links") or []
    if link not in links:
        _keep_version(p, meta)
        meta["links"] = links + [link]
        meta["modified"] = _now()
        q = p.with_suffix(".html")
        _write(q, meta, body)
        if q != p:
            p.unlink()
        rel = _rel(q)
    return read(rel)


def history(rel: str) -> list[dict]:
    e = read(rel)
    h = root() / HISTORY / str(e["id"] or Path(rel).stem)
    if not h.is_dir():
        return []
    out = []
    for f in sorted((x for x in h.iterdir() if x.suffix in (".md", ".html")), key=lambda x: x.stem, reverse=True):
        meta, body = _load(f)
        out.append({"version": f.name, "modified": str(meta.get("modified") or ""), "title": str(meta.get("title") or ""),
                    "number": int(meta.get("version") or 1), "html": body})
    return out


def move(rel: str, folder: str) -> dict:
    """Move an entry (and its attachments) to another folder; its id, and so its history, go with it."""
    p = _entry_file(rel)
    if p.stem == "daily-log":
        raise NotebookError("A daily log belongs to its project and can't be moved.")
    _may_change(rel)
    d = _inside(folder)
    if d != root():
        _may_change(_rel(d) + "/" + p.name)
    if d == root() or not d.is_dir():
        raise NotebookError("Choose a project or folder to move it to.")
    q = d / p.name
    if q.exists():
        raise NotebookError(f"{_rel(q)} already exists.")
    att = p.with_name(p.stem + "_files")
    p.rename(q)
    if att.is_dir():
        att.rename(q.with_name(q.stem + "_files"))
    return read(_rel(q))


# ------------------------------------------------------------------ the Bin
# Intent: deleting is undoable. A deleted file (with its attachments), or a whole folder or project (with everything
# in it), moves to <root>/.bin/<key>/ with a note of where it was; earlier versions stay in .history until it is
# deleted for good. Restoring a daily log into a project that has started a new one merges the two, day by day.
_BIN_NOTE = "deleted.json"


def _bin_dirs():
    b = root() / BIN
    return sorted((d for d in b.iterdir() if d.is_dir() and (d / _BIN_NOTE).is_file()), key=lambda d: d.name) if b.is_dir() else []


def _bin_note(d: Path) -> dict:
    try:
        n = json.loads((d / _BIN_NOTE).read_text(encoding="utf-8"))
        return n if isinstance(n, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _bin_file(d: Path) -> Path | None:
    return next((f for f in sorted(d.iterdir()) if f.is_file() and ENTRY_RE.match(f.name)), None)


def _bin_folder(d: Path) -> Path | None:
    return next((f for f in sorted(d.iterdir()) if f.is_dir()), None) if _bin_note(d).get("type") == "folder" else None


def _bin_dir(key: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{12}", key or "") or not (root() / BIN / key / _BIN_NOTE).is_file():
        raise NotebookError("That isn't in the Bin any more.")
    return root() / BIN / key


def _new_bin(note: dict) -> Path:
    key = secrets.token_hex(6)
    d = root() / BIN / key
    d.mkdir(parents=True)
    note = {"key": key, **note, "deleted": _now(), "deleted_by": note.get("deleted_by") or _user()}
    (d / _BIN_NOTE).write_text(json.dumps(note, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


def delete(rel: str, author: str = "") -> dict:
    """Move an entry, protocol or daily log (and its attachments) to the Bin. Returns what went in."""
    p = _entry_file(rel)
    _may_change(rel)
    meta, _ = _load(p)
    d = _new_bin({"id": _doc_id(meta, p), "path": _rel(p), "title": str(meta.get("title") or p.stem[11:]),
                  "type": _kind(meta, p), "deleted_by": author})
    att = p.with_name(p.stem + "_files")
    p.rename(d / p.name)
    if att.is_dir():
        att.rename(d / att.name)
    return _bin_note(d)


def delete_folder(rel: str, author: str = "") -> dict:
    """Move a folder or a whole project, with everything in it, to the Bin as one item."""
    src = _inside(rel)
    if src == root() or not src.is_dir() or src.name.endswith("_files"):
        raise NotebookError(f"No folder at {rel}.")
    _may_change(_rel(src))
    docs = list(_docs(src, True))
    ids = [_doc_id(_load(f)[0], f) for f in docs]
    d = _new_bin({"type": "folder", "path": _rel(src), "title": src.name, "ids": ids, "entries": len(docs),
                  "project": "/" not in _rel(src), "deleted_by": author})
    src.rename(d / src.name)
    return _bin_note(d)


def bin_list() -> list[dict]:
    """What is in the Bin, most recently deleted first."""
    out = []
    for d in _bin_dirs():
        note = _bin_note(d)
        if (folder := _bin_folder(d)) is not None:
            out.append({**note, "key": d.name, "date": str(note.get("deleted", ""))[:10], "files": 0,
                        "preview": f"{note.get('entries', 0)} file{'' if note.get('entries') == 1 else 's'} inside"})
            continue
        f = _bin_file(d)
        if f is None:
            continue
        meta, body = _load(f)
        out.append({**note, "key": d.name, "date": f.name[:10] if f.stem != "daily-log" else str(note.get("deleted", ""))[:10],
                    "files": len(_files_of(f)), "preview": re.sub(r"\s+", " ", richtext.to_text(body))[:160].strip()})
    return sorted(out, key=lambda e: e.get("deleted", ""), reverse=True)


def _free_name(d: Path, name: str) -> str:
    if not (d / name).exists():
        return name
    stem, suf, n = Path(name).stem, Path(name).suffix, 2
    while (d / f"{stem}-{n}{suf}").exists():
        n += 1
    return f"{stem}-{n}{suf}"


_DAY_RE = re.compile(r'(<section\b[^>]*data-day="(\d{4}-\d{2}-\d{2})"[^>]*>)(.*?)</section>', re.S)


def merge_logs(a: str, b: str) -> str:
    """Two daily logs' HTML as one: each day once, newest first, a day's notes from `a` then from `b`."""
    days: dict[str, list] = {}
    rest = []
    for body in (a, b):
        for m in _DAY_RE.finditer(body):
            inner = m.group(3)
            if m.group(2) in days:
                inner = re.sub(r"^\s*<h2>.*?</h2>", "", inner, count=1, flags=re.S)
                days[m.group(2)][1].append(inner)
            else:
                days[m.group(2)] = [m.group(1), [inner]]
        left = _DAY_RE.sub("", body).strip()
        if left:
            rest.append(left)
    out = "".join(f"{days[k][0]}{''.join(days[k][1])}</section>\n" for k in sorted(days, reverse=True))
    return richtext.sanitize(out + "\n".join(rest))


def _put_back(f: Path, d: Path) -> Path:
    """Move a file (and its attachments) from the Bin into folder d; a daily log joins one already there."""
    att = f.with_name(f.stem + "_files")
    if f.name == LOG_NAME and (d / LOG_NAME).exists():
        cur = d / LOG_NAME
        meta, body = _load(cur)
        _keep_version(cur, meta)
        old_meta, old = _load(f)
        meta.update(modified=_now(), version=int(meta.get("version") or 0) + 1)
        _write(cur, meta, merge_logs(body, old))
        f.unlink()
        if att.is_dir():
            # Intent: the old log's attachments join the current log's, renamed if a name is taken; none are dropped.
            into = cur.with_name(cur.stem + "_files")
            into.mkdir(exist_ok=True)
            for x in sorted(att.iterdir()):
                x.rename(into / _free_name(into, x.name))
            att.rmdir()
        # Intent: the old log's id goes to its history, so its earlier versions aren't lost with it.
        h_old = root() / HISTORY / str(old_meta.get("id") or "")
        if old_meta.get("id") and h_old.is_dir() and h_old != root() / HISTORY / str(meta.get("id")):
            (root() / HISTORY / str(meta.get("id"))).mkdir(parents=True, exist_ok=True)
            for x in h_old.iterdir():
                x.rename(root() / HISTORY / str(meta.get("id")) / x.name)
            h_old.rmdir()
        return cur
    name = _free_name(d, f.name)
    q = d / name
    if name != f.name:
        # Intent: the entry's links to its own attachments follow its new name, as in sync_put.
        meta, body = _load(f)
        _write(f, meta, body.replace(f"{f.stem}_files/", f"{q.stem}_files/"))
    f.rename(q)
    if att.is_dir():
        att.rename(q.with_name(q.stem + "_files"))
    return q


def _merge_dir(src: Path, dst: Path):
    dst.mkdir(parents=True, exist_ok=True)
    for c in sorted(src.iterdir()):
        if c.is_file() and ENTRY_RE.match(c.name):
            _put_back(c, dst)
    for c in sorted(src.iterdir()):
        if c.is_dir() and not c.name.endswith("_files"):
            if (dst / c.name).exists():
                _merge_dir(c, dst / c.name)
            else:
                c.rename(dst / c.name)
        elif c.exists():
            # Intent: anything else (attachments whose entry was handled above, stray files) is kept, never dropped.
            c.rename(dst / _free_name(dst, c.name))
    shutil.rmtree(src, ignore_errors=True)


def restore(key: str) -> dict:
    """Put something from the Bin back where it was (its folder is made again if it has gone; a name now taken gets
    -2; a daily log joins the project's new log). Returns the entry, or {"type": "folder", "path"} for a folder."""
    b = _bin_dir(key)
    note = _bin_note(b)
    if (folder := _bin_folder(b)) is not None:
        rel = str(note.get("path") or folder.name)
        try:
            dst = _inside(rel)
            assert dst != root() and all(clean_part(x) == x for x in dst.relative_to(root()).parts)
        except (NotebookError, AssertionError):
            dst = root() / "Restored" / folder.name
        if dst.exists():
            _merge_dir(folder, dst)  # Intent: a folder made again since (on a phone, say) takes the old one's contents.
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            folder.rename(dst)
        shutil.rmtree(b)
        return {"type": "folder", "path": _rel(dst)}
    f = _bin_file(b)
    if f is None:
        raise NotebookError("That isn't in the Bin any more.")
    folder_rel = str(note.get("path") or "").rpartition("/")[0]
    if f.name == LOG_NAME:
        folder_rel = folder_rel.split("/")[0]
    try:
        d = _folder_ok(folder_rel)
    except NotebookError:
        d = _folder_ok("Restored")  # Intent: a path that no longer makes sense still comes back somewhere visible.
    q = _put_back(f, d)
    shutil.rmtree(b)
    return read(_rel(q))


def _deleted_by_me(d: Path) -> bool:
    who = str(_bin_note(d).get("deleted_by") or "")
    return who == _user() or who.startswith(_user() + " (")


def purge(key: str = "") -> int:
    """Delete one thing in the Bin for good (or, with no key, everything in the Bin), with its earlier versions. In a
    shared lab book only what you deleted yourself can be deleted for good; emptying the Bin leaves the rest."""
    dirs = [_bin_dir(key)] if key else _bin_dirs()
    if shared():
        if key and not _deleted_by_me(dirs[0]):
            raise NotebookError(f"Only {_bin_note(dirs[0]).get('deleted_by') or 'the person who deleted it'} can delete "
                                "this for good. Anyone in the lab can restore it.")
        dirs = [b for b in dirs if _deleted_by_me(b)]
    for b in dirs:
        note = _bin_note(b)
        for doc in [str(note.get("id") or "")] + [str(x) for x in note.get("ids") or []]:
            if doc and not doc.startswith("path:") and re.fullmatch(r"[A-Za-z0-9_-]+", doc) and _by_id(doc) is None:
                shutil.rmtree(root() / HISTORY / doc, ignore_errors=True)
        shutil.rmtree(b)
    return len(dirs)


def _bin_key_of(doc_id: str) -> str:
    for d in _bin_dirs():
        n = _bin_note(d)
        if str(n.get("id") or "") == doc_id or doc_id in [str(x) for x in n.get("ids") or []]:
            return d.name
    return ""


def search(query: str, folder: str = "", limit: int = 50) -> list[dict]:
    """Entries whose title, tags or text contain every word of the query (case-insensitive)."""
    words = [w.lower() for w in query.split() if w.strip()]
    if not words:
        return []
    hits = []
    for f in _docs(_inside(folder), True):
        meta, body = _load(f)
        text = " ".join([str(meta.get("title") or ""), " ".join(map(str, meta.get("tags") or [])), richtext.to_text(body)]).lower()
        if all(w in text for w in words):
            hits.append(_summary(f, meta, body))
    hits.sort(key=lambda e: (e["date"], e["modified"], e["path"]), reverse=True)
    return hits[:limit]


def attach(rel: str, name: str, data: bytes) -> dict:
    """Save a file (gel image, PDF) next to an entry; returns its name and the HTML that shows or links it."""
    p = _entry_file(rel)
    _may_change(rel)
    if len(data) > MAX_ATTACHMENT:
        raise NotebookError("Attachments can be up to 50 MB.")
    clean = re.sub(r"[^A-Za-z0-9_.-]+", "_", Path(name or "file").name).strip("._") or "file"
    d = p.with_name(p.stem + "_files")
    d.mkdir(exist_ok=True)
    f = d / clean
    stem, n = f.stem, 1
    while f.exists():
        n += 1
        f = d / f"{stem}-{n}{f.suffix}"
    f.write_bytes(data)
    link = html_escape(f"{d.name}/{f.name}")
    is_image = f.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")
    return {"name": f.name, "src": f"{d.name}/{f.name}",
            "html": f'<img src="{link}" alt="{html_escape(f.name)}">' if is_image else f'<a href="{link}">{html_escape(f.name)}</a>'}


def attachment_file(rel: str, name: str) -> Path:
    p = _entry_file(rel)
    f = p.with_name(p.stem + "_files") / Path(name).name
    if not f.is_file():
        raise NotebookError("No such attachment.")
    return f


# ------------------------------------------------------------------ protocols: link + the copy that was used
def protocols() -> list[dict]:
    return list_entries("", recursive=True, kind="protocol")


def used_in(protocol_id: str) -> list[dict]:
    """Entries that used a protocol (newest first), with the version each used."""
    if not protocol_id:
        return []
    out = []
    for f in _docs(root(), True):
        meta, body = _load(f)
        for r in meta.get("protocols") or []:
            if isinstance(r, dict) and r.get("id") == protocol_id:
                out.append({**_summary(f, meta, body), "protocol_version": r.get("version")})
    return sorted(out, key=lambda e: (e["date"], e["modified"]), reverse=True)


def protocol_block(rel: str) -> dict:
    """The protocol as it is now, wrapped to go into an entry: a link (id, path, version) and a copy of the text."""
    e = read(rel)
    if e["type"] != "protocol":
        raise NotebookError("That file isn't a protocol.")
    # Intent: a protocol's own copies of other protocols aren't copied again.
    inner = re.sub(r"<details\b[^>]*\bnb-protocol\b.*?</details>", "", e["html"], flags=re.S)
    a = lambda s: html_escape(str(s), quote=True)  # noqa: E731
    block = (f'<details class="nb-protocol" data-protocol-id="{a(e["id"])}" data-protocol="{a(e["path"])}" '
             f'data-version="{e["version"]}" data-title="{a(e["title"])}">'
             f'<summary>Protocol: {html_escape(e["title"])} · version {e["version"]} ({html_escape(e["modified"][:10] or e["date"])})</summary>'
             f'<div class="nb-snap">{inner}</div></details><p></p>')
    return {"id": e["id"], "path": e["path"], "title": e["title"], "version": e["version"], "html": richtext.sanitize(block)}


# ------------------------------------------------------------------ the daily log: one per project
def log_path(project: str) -> str:
    proj = clean_part((project or "").strip().strip("/").split("/")[0])
    return f"{proj}/{LOG_NAME}"


def log_add(project: str, text: str = "", *, html: str | None = None, author: str = "", source: str = "",
            when: time.struct_time | None = None, day: str | None = None) -> dict:
    """Add a note to a day's section of the project's daily log (made if missing). The day is today unless `day`
    (YYYY-MM-DD, not in the future) files it under an earlier one; sections stay newest first."""
    rel = log_path(project)
    proj = rel.split("/")[0]
    if (_inside(proj) == root()) or proj != (project or "").strip().strip("/").split("/")[0]:
        raise NotebookError(f"Project names can use letters, numbers, spaces and - _ . ( ); not '{project}'.")
    _may_change(rel)
    d = _folder_ok(proj)
    when = when or time.localtime()
    clock, written = time.strftime("%H:%M", when), time.strftime("%Y-%m-%d", when)
    shown = clock
    if day:
        # Intent: a backdated note keeps the real time it was written, so the record shows it was added later.
        try:
            target = time.strptime(day.strip(), "%Y-%m-%d")
        except ValueError:
            raise NotebookError(f"Dates are written YYYY-MM-DD, e.g. 2026-12-25; not '{day}'.") from None
        day = time.strftime("%Y-%m-%d", target)
        if day > written:
            raise NotebookError(f"The log can't hold notes for a future day ({day}).")
        if day != written:
            shown = f"{clock} on {written}"
        when = target
    else:
        day = written
    note_html = richtext.sanitize(html) if html is not None else richtext.md_to_html(text)
    if not richtext.to_text(note_html).strip() and "<img" not in note_html:
        raise NotebookError("Write something to add to the log.")
    who = source if source and source != "everyome" else (author or _user())
    note = (f'<div class="nb-note" data-time="{clock}" data-source="{html_escape(who, quote=True)}">'
            f'<p class="nb-by"><small>{shown} · {html_escape(who)}</small></p>{note_html}</div>')
    p = d / LOG_NAME
    if p.exists():
        meta, body = _load(p)
        _keep_version(p, meta)
    else:
        meta = {"id": secrets.token_hex(6), "type": "log", "title": f"{proj}: daily log", "created": _now(),
                "author": author or _user(), "tags": [], "links": [], "source": "everyome", "version": 0}
        body = ""
    start = re.search(rf'<section\b[^>]*data-day="{day}"[^>]*>', body)
    if start:
        end = body.find("</section>", start.end())
        end = end if end != -1 else len(body)
        body = body[:end] + note + body[end:]
    else:
        heading = time.strftime("%A %d %B %Y", when)
        section = f'<section class="nb-day" data-day="{day}"><h2>{heading}</h2>{note}</section>\n'
        # Intent: put the new day before the first older day, so a backdated section lands in date order.
        older = next((m for m in re.finditer(r'<section\b[^>]*data-day="(\d{4}-\d{2}-\d{2})"[^>]*>', body)
                      if m.group(1) < day), None)
        at = older.start() if older else len(body)
        body = body[:at] + section + body[at:]
    meta.update(modified=_now(), version=int(meta.get("version") or 0) + 1)
    _write(p, meta, richtext.sanitize(body))
    return read(rel)


# ------------------------------------------------------------------ sync with Everyome Pocket (phones and iPads)
# Intent: the phone keeps its own copy and sends whole files back. Files are matched by id, so a move on either side
# is followed; each side remembers the hash it last saw, so a file changed on both sides is noticed. Nothing is lost:
# the Mac's version always goes to the history before the phone's version is written.
import hashlib  # noqa: E402


def _hash(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:20]


def _doc_id(meta: dict, p: Path) -> str:
    # Intent: entries written by hand outside Everyome may have no id; their path stands in until they are saved.
    return str(meta.get("id") or "path:" + _rel(p))


def _files_of(p: Path) -> list[dict]:
    d = p.with_name(p.stem + "_files")
    return [{"name": f.name, "size": f.stat().st_size} for f in sorted(d.iterdir()) if f.is_file()] if d.is_dir() else []


def sync_manifest() -> dict:
    """Every file the phone should have: id, path, hash and attachments; and every folder."""
    docs = []
    for f in _docs(root(), True):
        meta, _ = _load(f)
        docs.append({"id": _doc_id(meta, f), "path": _rel(f), "hash": _hash(f), "files": _files_of(f)})
    folders = []
    def walk(nodes):
        for n in nodes:
            folders.append(n["path"])
            walk(n["children"])
    walk(tree())
    return {"docs": docs, "folders": folders}


def sync_shared() -> list[dict]:
    """The shared lab books a phone keeps a view-only copy of: each reachable one's files (id, path, hash) and folders.
    Phones never write to a shared lab book; to change something there, they copy it to their own lab book first."""
    out = []
    for b in books()[1:]:
        # Intent: a drive that isn't connected (or drops out mid-sync) is listed as such, so the phone keeps the copy it
        # last had rather than forgetting the book.
        gone = {"book": b["id"], "name": b["name"], "unreachable": True}
        if not b["ok"]:
            out.append(gone)
            continue
        try:
            with using(b["id"]):
                m = sync_manifest()
        except (NotebookError, OSError):
            out.append(gone)
            continue
        out.append({"book": b["id"], "name": b["name"], "folders": m["folders"],
                    "docs": [{"id": d["id"], "path": d["path"], "hash": d["hash"]} for d in m["docs"]]})
    return out


def _by_id(doc_id: str) -> Path | None:
    if doc_id.startswith("path:"):
        p = _inside(doc_id[5:])
        return p if p.is_file() and ENTRY_RE.match(p.name) else None
    for f in _docs(root(), True):
        if _doc_id(_load(f)[0], f) == doc_id:
            return f
    return None


def sync_get(doc_id: str) -> dict:
    p = _by_id(doc_id)
    if not p:
        raise NotebookError("That file is no longer in the lab book.")
    meta, body = _load(p)
    return {"id": _doc_id(meta, p), "path": _rel(p), "hash": _hash(p), "meta": meta, "html": body, "files": _files_of(p)}


def sync_put(doc_id: str, path: str, meta_in: dict, html: str, base: str = "", author: str = "") -> dict:
    """Save a file sent by a phone. Returns it as saved, and conflict=True if it had also changed here since the phone
    last saw it (the version from here is then in the history)."""
    path = (path or "").strip().strip("/")
    folder, _, name = path.rpartition("/")
    if not ENTRY_RE.match(name) or not name.endswith(".html"):
        raise NotebookError(f"{path} isn't a lab book file name.")
    d = _folder_ok(folder)
    kind = str(meta_in.get("type") or ("log" if name == LOG_NAME else "entry"))
    if kind not in KINDS:
        raise NotebookError("Unknown kind of file.")
    p, conflict = _by_id(doc_id), False
    if p is None and not doc_id.startswith("path:") and (key := _bin_key_of(doc_id)):
        # Intent: a file (or the folder holding it) deleted here but changed or restored on a phone comes back
        # rather than being lost.
        restore(key)
        p = _by_id(doc_id)
    if p is None and (d / name).exists():
        q = d / name
        if kind == "log":
            p = q  # Intent: one daily log per project; the phone's copy and this one are the same log.
        else:
            stem, n = name[:-5], 2
            while (d / f"{stem}-{n}.html").exists():
                n += 1
            name = f"{stem}-{n}.html"
            # Intent: the entry's links to its own attachments follow its new name.
            html = (html or "").replace(f"{stem}_files/", f"{stem}-{n}_files/")
    if p is not None:
        conflict = not base or _hash(p) != base
        meta, here = _load(p)
        _keep_version(p, meta)
        if kind == "log" and str(meta.get("id") or "") != doc_id:
            # Intent: a log restored on a phone into a project that has a log here: both are kept, day by day.
            html, conflict = merge_logs(here, richtext.sanitize(html or "")), False
        if p.parent != d and kind != "log":
            target = d / p.name
            if target.exists():
                raise NotebookError(f"{_rel(target)} already exists.")
            att = p.with_name(p.stem + "_files")
            p.rename(target)
            if att.is_dir():
                att.rename(target.with_name(target.stem + "_files"))
            p = target
        q = p.with_suffix(".html")
    else:
        meta = {"id": doc_id if not doc_id.startswith("path:") else secrets.token_hex(6), "created": _now(),
                "author": author or _user(), "links": [], "version": 0}
        # Intent: credited to the person the phone is paired to; the phone only knows its own name.
        for k in ("created", "links"):
            if meta_in.get(k):
                meta[k] = meta_in[k]
        q = d / name
    body = richtext.sanitize(html or "")
    meta.update(type=kind, title=str(meta_in.get("title") or meta.get("title") or q.stem[11:]).strip(),
                tags=[str(t) for t in meta_in.get("tags") or meta.get("tags") or []],
                source=str(meta.get("source") or meta_in.get("source") or "everyome"),
                modified=str(meta_in.get("modified") or _now()), modified_by=author or _user(),
                version=max(int(meta.get("version") or 0) + 1, int(meta_in.get("version") or 1)),
                protocols=_protocol_refs(body))
    meta.setdefault("id", secrets.token_hex(6))
    _write(q, meta, body)
    if p is not None and q != p and p.exists():
        p.unlink()
    return {**sync_get(str(meta["id"])), "conflict": conflict}


def sync_delete(doc_id: str, author: str = "") -> dict:
    """A phone deleted a file: it goes to the Bin here too (already gone here is fine)."""
    p = _by_id(doc_id)
    if p is None:
        return {"deleted": False}
    return {"deleted": True, **delete(_rel(p), author)}


def sync_delete_folder(path: str, author: str = "") -> dict:
    """A phone deleted a folder or project: it goes to the Bin here too, with everything in it."""
    d = _inside((path or "").strip("/"))
    if d == root() or not d.is_dir():
        return {"deleted": False}
    return {"deleted": True, **delete_folder(_rel(d), author)}


def sync_file_put(doc_id: str, name: str, data: bytes) -> dict:
    """An attachment sent by a phone, saved under the name its entry already uses."""
    p = _by_id(doc_id)
    if not p:
        raise NotebookError("Send the entry before its attachments.")
    if len(data) > MAX_ATTACHMENT:
        raise NotebookError("Attachments can be up to 50 MB.")
    clean = re.sub(r"[^A-Za-z0-9_.-]+", "_", Path(name or "file").name).strip("._") or "file"
    d = p.with_name(p.stem + "_files")
    d.mkdir(exist_ok=True)
    (d / clean).write_bytes(data)
    return {"name": clean}


def sync_file(doc_id: str, name: str) -> Path:
    p = _by_id(doc_id)
    if not p:
        raise NotebookError("That file is no longer in the lab book.")
    return attachment_file(_rel(p), name)


def sync_folder(path: str) -> str:
    """Make a folder a phone made (and its parents), if it isn't here yet."""
    parts = [x for x in (path or "").strip("/").split("/") if x]
    if not parts or any(clean_part(x) != x for x in parts):
        raise NotebookError(f"Folder names can use letters, numbers, spaces and - _ . ( ); not '{path}'.")
    d = _inside("/".join(parts))
    d.mkdir(parents=True, exist_ok=True)
    return _rel(d)
