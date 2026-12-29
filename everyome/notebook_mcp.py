"""The Everyome lab book as an MCP server, so AI assistants (Claude Code, Claude Desktop, and any other MCP client) can
read the lab book and add to it, for example an end-of-day summary of what was done and what is planned, added to
the project's daily log.

It works on the lab book's files directly (everyome.core.notebook), so Everyome itself need not be running.
Assistants write Markdown, which is turned into the lab book's rich text; they read entries back as Markdown. What
an assistant adds is marked with where they came from (source: "ai:<client name>") and keep full version history,
like every other entry. The server can't delete anything.

Run: everyome-notebook-mcp  (stdio). Add to Claude Code:
  claude mcp add everyome-notebook -- <path to Everyome's Python>/bin/everyome-notebook-mcp

The protocol is MCP over stdio (JSON-RPC 2.0, one message per line): https://modelcontextprotocol.io/specification
Kept to the standard library so it starts fast and has nothing extra to install.
"""
from __future__ import annotations

import json
import sys
import time
import traceback

from everyome import __version__
from everyome.core import notebook

PROTOCOL = "2025-06-18"

TOOLS = [
    {"name": "notebook_overview",
     "description": "Show the lab book's projects and folders (nested), with how many entries each holds, and where the lab book "
                    "is kept, plus any shared lab books (a lab drive everyone in the lab uses). Use this first to find the "
                    "right project or folder. Every other tool works on the person's own lab book unless 'book' names a "
                    "shared one.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "notebook_list_entries",
     "description": "List entries, protocols and daily logs in a folder, newest first (date, kind, title, path, tags, a short "
                    "preview). Leave folder empty for the whole lab book; set kind to 'protocol' to list protocols.",
     "inputSchema": {"type": "object", "properties": {
         "folder": {"type": "string", "description": "Folder path, e.g. 'Nematostella genome/PCR'. Empty = whole lab book."},
         "recursive": {"type": "boolean", "description": "Include entries in sub-folders (default true)."},
         "kind": {"type": "string", "enum": ["", "entry", "protocol", "log"], "description": "Only this kind (optional)."}}}},
    {"name": "notebook_read_entry",
     "description": "Read one entry, protocol or daily log in full (as Markdown, with its details) by its path.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "notebook_search",
     "description": "Find entries containing every word of the query (title, tags or text; case-insensitive).",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"},
                                                      "folder": {"type": "string", "description": "Only search here (optional)."}},
                     "required": ["query"]}},
    {"name": "notebook_add_to_daily_log",
     "description": "Add a note to a day's section of a project's daily log (one running log per project; each day gets a dated "
                    "section, newest at the top, and each note is stamped with the time and who added it). The day is today "
                    "unless 'date' files the note under an earlier day, e.g. when a summary is written the next morning. "
                    "Use this for end-of-day summaries of work done with the user. Write Markdown with sections such as "
                    "'Done', 'Decisions' and 'Next steps' ('- [ ]' tick boxes for plans). Don't include passwords, keys or "
                    "personal or patient data.",
     "inputSchema": {"type": "object", "properties": {
         "project": {"type": "string", "description": "The project (top-level folder), e.g. 'Nematostella genome'. Made if missing."},
         "text": {"type": "string", "description": "Markdown text of the note."},
         "date": {"type": "string", "description": "YYYY-MM-DD: the day the note is about; default today. Not in the future."}},
         "required": ["project", "text"]}},
    {"name": "notebook_create_entry",
     "description": "Add a new dated entry (or a protocol) to a project folder (folders are created if missing). Write the body "
                    "in Markdown: headings, lists, '- [ ]' tick boxes, tables. Protocols are reusable methods that entries "
                    "can link to. For a daily summary use notebook_add_to_daily_log instead. Don't include passwords, keys "
                    "or personal or patient data.",
     "inputSchema": {"type": "object", "properties": {
         "folder": {"type": "string", "description": "Project/folder path, e.g. 'Nematostella genome' or 'Nematostella genome/PCR'."},
         "title": {"type": "string"},
         "body": {"type": "string", "description": "Markdown text of the entry."},
         "tags": {"type": "array", "items": {"type": "string"}},
         "kind": {"type": "string", "enum": ["entry", "protocol"], "description": "Default entry."},
         "date": {"type": "string", "description": "YYYY-MM-DD; default today."}},
         "required": ["folder", "title", "body"]}},
    {"name": "notebook_append_to_entry",
     "description": "Add text to the end of an existing entry (the earlier version is kept), for example a later update on the same day.",
     "inputSchema": {"type": "object", "properties": {
         "path": {"type": "string"}, "text": {"type": "string", "description": "Markdown to add."},
         "heading": {"type": "string", "description": "Optional heading for the added part."}},
         "required": ["path", "text"]}},
]
# Intent: every tool but the overview can work on a shared lab book; the same rules apply as in the app (each person's
# folder under People/ is theirs; protocol runs are kept in the person's own lab book).
_BOOK_ARG = {"type": "string", "description": "A shared lab book's name or id from notebook_overview. Leave empty for the "
                                              "person's own lab book (the usual place for their work)."}
for _t in TOOLS:
    _t["inputSchema"]["properties"]["book"] = _BOOK_ARG


def _tree_text(nodes, depth=0) -> list[str]:
    out = []
    for n in nodes:
        out.append(f"{'  ' * depth}- {n['path']} ({n['entries']} entries)")
        out += _tree_text(n["children"], depth + 1)
    return out


def _entries_text(entries) -> str:
    if not entries:
        return "No entries."
    return "\n".join(f"- {e['date']} | {e['type']}{' v' + str(e['version']) if e['type'] == 'protocol' else ''} | {e['title']} | {e['path']}" + (f" | tags: {', '.join(e['tags'])}" if e['tags'] else "")
                     + (f"\n  {e['preview']}" if e['preview'] else "") for e in entries)


class Server:
    def __init__(self):
        self.client = "assistant"

    def call(self, name: str, a: dict) -> str:
        want = str(a.get("book") or "").strip()
        bid = next((b["id"] for b in notebook.books() if want and want in (b["id"], b["name"])), None)
        if want and bid is None:
            raise notebook.NotebookError(f"No shared lab book called '{want}'. notebook_overview lists them.")
        with notebook.using(bid or ""):
            return self._call(name, a)

    def _call(self, name: str, a: dict) -> str:
        if name == "notebook_overview":
            tree = notebook.tree()
            which = f"Shared lab book '{notebook.book_name()}'" if notebook.shared() else "Lab book"
            out = f"{which} folder: {notebook.root()}\n" + ("\n".join(_tree_text(tree)) if tree else "No projects yet.")
            if not notebook.shared():
                others = [b for b in notebook.books() if b["shared"]]
                if others:
                    out += "\n\nShared lab books (pass 'book' to use one): " + "; ".join(
                        f"{b['name']} (id {b['id']}{'' if b['ok'] else ', not connected now'})" for b in others)
            elif notebook.own_area():
                out += f"\n\nThe person's own folder here: {notebook.own_area()}"
            return out
        if name == "notebook_list_entries":
            folder = a.get("folder", "") or ""
            return _entries_text(notebook.list_entries(folder, recursive=a.get("recursive", True), kind=a.get("kind") or ""))
        if name == "notebook_read_entry":
            e = notebook.read(a["path"])
            head = f"# {e['title']}\nKind: {e['type']} | Date: {e['date']} | Author: {e['author']} | Path: {e['path']}"
            if e["type"] == "protocol":
                head += f" | Version: {e['version']} | Used in {len(e['used_in'])} entries"
            if e["protocols"]:
                head += " | Protocols used: " + ", ".join(f"{p['title']} v{p['version']} ({p['path']})" for p in e["protocols"])
            if e["tags"]:
                head += f" | Tags: {', '.join(e['tags'])}"
            return f"{head}\n\n{e['markdown']}"
        if name == "notebook_search":
            return _entries_text(notebook.search(a["query"], a.get("folder", "") or ""))
        if name == "notebook_create_entry":
            e = notebook.create(a["folder"], a["title"], a["body"], kind=a.get("kind") or "entry", tags=a.get("tags") or [],
                                day=a.get("date") or None, source=f"ai:{self.client}")
            return f"Created {e['path']} in {notebook.root()}."
        if name == "notebook_add_to_daily_log":
            day = (a.get("date") or "").strip() or None
            e = notebook.log_add(a["project"], a["text"], source=f"ai:{self.client}", day=day)
            which = f"the {day} section" if day and day != time.strftime("%Y-%m-%d") else "today's section"
            return f"Added to {which} of {e['path']} (earlier version kept)."
        if name == "notebook_append_to_entry":
            e = notebook.append(a["path"], a["text"], heading=a.get("heading", ""))
            return f"Added to {e['path']} (earlier version kept)."
        raise KeyError(name)

    def handle(self, msg: dict):
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if method == "initialize":
            self.client = (params.get("clientInfo") or {}).get("name") or "assistant"
            return {"protocolVersion": params.get("protocolVersion") or PROTOCOL, "capabilities": {"tools": {}},
                    "serverInfo": {"name": "everyome-notebook", "version": __version__},
                    "instructions": "The user's Everyome lab book. Look at notebook_overview before adding anything, use the "
                                    "matching project, and ask the user if the right project isn't clear. End-of-day "
                                    "summaries go in the project's daily log (notebook_add_to_daily_log)."}
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            if name not in {t["name"] for t in TOOLS}:
                raise LookupError(f"Unknown tool {name}")
            try:
                return {"content": [{"type": "text", "text": self.call(name, args)}]}
            except (notebook.NotebookError, KeyError) as e:
                return {"content": [{"type": "text", "text": f"Couldn't do that: {e}"}], "isError": True}
        if mid is None:
            return None  # Intent: notifications (e.g. notifications/initialized) get no reply.
        raise LookupError(f"Method not found: {method}")


def main():
    srv = Server()
    # Intent: MCP messages are UTF-8 JSON lines; Windows would otherwise use cp1252 and "\r\n".
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            out = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            try:
                res = srv.handle(msg)
                if msg.get("id") is None:
                    continue
                out = {"jsonrpc": "2.0", "id": msg["id"], "result": res}
            except LookupError as e:
                out = {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32601, "message": str(e)}}
            except Exception as e:  # Intent: never die mid-conversation; report and keep serving.
                traceback.print_exc(file=sys.stderr)
                out = {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32603, "message": f"Internal error: {e}"}}
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
