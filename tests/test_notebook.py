"""Lab book: entries, protocols and daily logs as HTML files, version history, cleaning what goes in, safety of paths,
the app's routes, and the MCP server for AI assistants."""
import json
import os
import re
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

from everyome.core import notebook, richtext
from everyome.core.server import app

H = {"x-everyome": "notebook"}


@pytest.fixture
def nb(tmp_path, monkeypatch):
    monkeypatch.setenv("EVERYOME_NOTEBOOK", str(tmp_path / "lab book"))
    monkeypatch.setattr(notebook, "SETTINGS", tmp_path / "notebook.json")
    return tmp_path / "lab book"


def test_entries_are_html_files_with_history(nb):
    e = notebook.create("Nematostella genome/PCR", "Sex-candidate PCR", "- [ ] run founders", tags=["pcr"], day="2026-12-15")
    assert e["path"] == "Nematostella genome/PCR/2026-12-15_sex-candidate-pcr.html" and e["type"] == "entry"
    text = (nb / e["path"]).read_text()
    assert text.startswith("<!doctype html>") and '"title": "Sex-candidate PCR"' in text
    assert '<ul class="nb-check"><li data-checked="false">run founders</li></ul>' in text
    # Intent: the same title the same day makes a second file, never overwrites.
    assert notebook.create("Nematostella genome/PCR", "Sex-candidate PCR", "x", day="2026-12-15")["path"].endswith("-2.html")
    notebook.update(e["path"], html='<ul class="nb-check"><li data-checked="true">run founders</li></ul>')
    notebook.append(e["path"], "Bands as expected.", heading="Result")
    r = notebook.read(e["path"])
    assert "- [x] run founders" in r["markdown"] and "## Result" in r["markdown"] and r["version"] == 3
    versions = notebook.history(e["path"])
    assert len(versions) == 2 and 'data-checked="false"' in versions[-1]["html"]  # oldest last
    moved = notebook.move(e["path"], "Nematostella genome")
    assert len(notebook.history(moved["path"])) == 2  # Intent: history follows the entry's id, not its path.
    assert [x["name"] for x in notebook.tree()] == ["Nematostella genome"]
    assert {x["path"] for x in notebook.search("bands founders")} == {moved["path"]}
    assert notebook.search("nb-check") == []  # searches the text, not the markup


def test_what_goes_in_is_cleaned():
    dirty = ('<p onclick="x()" style="color: red; background: url(evil)">hi<script>alert(1)</script>'
             '<a href="javascript:alert(1)">l</a><img src="x.png" onerror="1"><font color="blue">f</font><!-- c --></p>'
             '<iframe><p>gone</p></iframe><span style="font-size: 18px; background-color: #FFF176">mark</span><b>open')
    clean = richtext.sanitize(dirty)
    assert clean == ('<p style="color: red">hi<a>l</a><img src="x.png"><span style="color: blue">f</span></p>'
                     '<span style="font-size: 18px; background-color: #FFF176">mark</span><b>open</b>')
    assert richtext.sanitize('<img src="data:image/png;base64,AAA">') == '<img src="data:image/png;base64,AAA">'
    assert richtext.sanitize('<img src="data:text/html;base64,AAA">') == "<img>"
    plate = '<figure class="nb-plate" data-plate="{&quot;format&quot;: 96}"><table><tr><td style="background-color: #9CC3E6">S1</td></tr></table></figure>'
    assert richtext.sanitize(plate) == plate


def test_markdown_round_trip():
    md = "## Plan\n\n- [ ] a\n- [x] b\n\n1. one\n2. two\n\n| x | y |\n|---|---|\n| 1 | 2 |\n\nSome **bold** and *it*."
    assert richtext.to_md(richtext.md_to_html(md)) == md


def test_older_markdown_entries_are_read_and_become_html_when_saved(nb):
    d = nb / "P"
    d.mkdir(parents=True)
    (d / "2026-12-01_old.md").write_text("---\nid: abc123\ntitle: Old one\n---\n\n# Gel\n\n![g](2026-12-01_old_files/g.png)\n")
    (d / "2026-12-01_old_files").mkdir()
    old = notebook.read("P/2026-12-01_old.md")
    assert old["title"] == "Old one" and '<img src="2026-12-01_old_files/g.png" alt="g">' in old["html"]
    new = notebook.update(old["path"], html=old["html"] + "<p>more</p>")
    assert new["path"] == "P/2026-12-01_old.html" and not (d / "2026-12-01_old.md").exists()
    assert len(notebook.history(new["path"])) == 1 and new["id"] == "abc123"


def test_protocols_link_and_snapshot(nb):
    p = notebook.create("P/Protocols", "PCR protocol", "1. mix\n2. cycle", kind="protocol", day="2026-12-14")
    block = notebook.protocol_block(p["path"])
    assert 'data-version="1"' in block["html"] and "<li>mix</li>" in block["html"]
    e = notebook.create("P", "Run 1", html="<p>Today:</p>" + block["html"], day="2026-12-15")
    assert e["protocols"] == [{"id": p["id"], "path": p["path"], "version": 1, "title": "PCR protocol"}]
    p2 = notebook.update(p["path"], body="1. mix\n2. cycle 35x")
    assert p2["version"] == 2 and [(u["path"], u["protocol_version"]) for u in p2["used_in"]] == [(e["path"], 1)]
    assert "35x" not in notebook.read(e["path"])["html"]  # the entry keeps the version it used
    assert [x["path"] for x in notebook.protocols()] == [p["path"]]
    # Intent: taking the copy out of the entry removes the link.
    assert notebook.update(e["path"], html="<p>Today:</p>")["protocols"] == []
    with pytest.raises(notebook.NotebookError):
        notebook.protocol_block(e["path"])


def test_daily_log_one_per_project_newest_day_first(nb):
    day1, day2 = time.strptime("2026-12-14 17:00", "%Y-%m-%d %H:%M"), time.strptime("2026-12-15 09:30", "%Y-%m-%d %H:%M")
    notebook.log_add("Nematostella genome", "Ran PCR.", when=day1)
    notebook.log_add("Nematostella genome", "## Next\n- [ ] gel", source="ai:claude-code", when=day1)
    log = notebook.log_add("Nematostella genome", "Gel looks good.", when=day2)
    assert log["path"] == "Nematostella genome/daily-log.html" and log["type"] == "log"
    h = log["html"]
    assert h.index('data-day="2026-12-15"') < h.index('data-day="2026-12-14"')
    assert h.index("Ran PCR.") < h.index("ai:claude-code") < h.index("gel</li>")
    assert h.count("<section") == 2 and len(notebook.history(log["path"])) == 2
    assert notebook.list_entries("Nematostella genome")[0]["type"] == "log"
    with pytest.raises(notebook.NotebookError):
        notebook.move(log["path"], "Nematostella genome")
    with pytest.raises(notebook.NotebookError):
        notebook.log_add("odd:name", "x")
    with pytest.raises(notebook.NotebookError):
        notebook.log_add("P", "   ")


def test_daily_log_backdated_note_lands_in_date_order(nb):
    # Intent: a summary written the next morning is filed under the day it covers, between its neighbours,
    # and still shows when it was really written.
    morning = time.strptime("2026-12-27 08:15", "%Y-%m-%d %H:%M")
    notebook.log_add("Fish", "Day 24.", day="2026-12-24", when=morning)
    notebook.log_add("Fish", "Day 27.", when=morning)
    log = notebook.log_add("Fish", "Day 25.", day="2026-12-25", when=morning)
    h = log["html"]
    assert h.index('data-day="2026-12-27"') < h.index('data-day="2026-12-25"') < h.index('data-day="2026-12-24"')
    assert "Friday 25 December 2026" in h and "08:15 on 2026-12-27" in h
    assert h.count("08:15 on 2026-12-27") == 2  # the 27th's own note carries no "on"
    again = notebook.log_add("Fish", "More on 25.", day="2026-12-25", when=morning)["html"]
    assert again.count('data-day="2026-12-25"') == 1 and again.index("Day 25.") < again.index("More on 25.")
    for bad in ("2026-12-28", "25/12/2026"):
        with pytest.raises(notebook.NotebookError):
            notebook.log_add("Fish", "x", day=bad, when=morning)


def test_paths_stay_inside_the_notebook(nb):
    notebook.create("P", "A", "x", day="2026-12-15")
    for bad in ("../outside", "P/../../x", ".history", "P/.hidden"):
        with pytest.raises(notebook.NotebookError):
            notebook.create(bad, "t", "b")
    with pytest.raises(notebook.NotebookError):
        notebook.read("../notebook.json")
    with pytest.raises(notebook.NotebookError):
        notebook.create("", "top level", "b")  # entries go in a project
    with pytest.raises(notebook.NotebookError):
        notebook.create("P/odd:name", "t", "b")
    with pytest.raises(notebook.NotebookError):
        notebook.create("P", "t", "b", kind="log")  # a project's log is made by adding to it


def test_attachments(nb):
    e = notebook.create("P", "Gel", "", day="2026-12-15")
    a = notebook.attach(e["path"], "../../gel image.png", b"\x89PNG")
    assert a["html"] == '<img src="2026-12-15_gel_files/gel_image.png" alt="gel_image.png">'
    assert notebook.attachment_file(e["path"], "gel_image.png").read_bytes() == b"\x89PNG"
    assert notebook.read(e["path"])["attachments"] == ["gel_image.png"]


def test_routes(nb):
    c = TestClient(app)
    assert c.post("/api/notebook/folder", json={"parent": "", "name": "Proj"}).status_code == 403  # needs the page's header
    assert c.post("/api/notebook/folder", headers=H, json={"parent": "", "name": "Proj"}).json()["path"] == "Proj"
    e = c.post("/api/notebook/entry", headers=H, json={"folder": "Proj", "title": "Day 1", "html": "<p>hello<script>x</script></p>", "tags": ["a"]}).json()
    assert e["html"] == "<p>hello</p>"
    assert c.get("/api/notebook/entries").json()["entries"][0]["title"] == "Day 1"
    assert c.get("/api/notebook/entries", params={"q": "hello"}).json()["entries"][0]["path"] == e["path"]
    c.post("/api/notebook/entry/update", headers=H, json={"path": e["path"], "html": "<p>hello again</p>"})
    assert len(c.get("/api/notebook/history", params={"path": e["path"]}).json()["versions"]) == 1
    r = c.post("/api/notebook/attach", headers=H, params={"path": e["path"]}, files={"file": ("gel.png", b"img")})
    assert r.json()["html"].startswith('<img src="')
    assert c.get("/api/notebook/file", params={"path": e["path"], "name": "gel.png"}).content == b"img"
    assert c.get("/api/notebook/entry", params={"path": "../x.md"}).status_code == 400
    p = c.post("/api/notebook/entry", headers=H, json={"folder": "Proj", "title": "Method", "type": "protocol", "html": "<p>x</p>"}).json()
    assert [x["path"] for x in c.get("/api/notebook/protocols").json()["protocols"]] == [p["path"]]
    assert [x["path"] for x in c.get("/api/notebook/entries", params={"kind": "protocol"}).json()["entries"]] == [p["path"]]
    assert "nb-protocol" in c.get("/api/notebook/protocol-block", params={"path": p["path"]}).json()["html"]
    assert c.post("/api/notebook/log", json={"project": "Proj", "html": "<p>n</p>"}).status_code == 403
    assert c.post("/api/notebook/log", headers=H, json={"project": "Proj", "html": "<p>note</p>"}).json()["path"] == "Proj/daily-log.html"


def test_bin_delete_restore_and_delete_for_good(nb):
    # Intent: Delete moves a file and its attachments to the Bin; it disappears from lists, search and protocols' Used in.
    e = notebook.create("Fish/Gels", "Gel day", "bands", day="2026-12-15")
    notebook.attach(e["path"], "gel.png", b"img")
    notebook.update(e["path"], html='<p>bands</p><img src="2026-12-15_gel-day_files/gel.png">')
    note = notebook.delete(e["path"], author="helen")
    assert note["title"] == "Gel day" and note["deleted_by"] == "helen" and not (nb / e["path"]).exists()
    assert notebook.list_entries("", recursive=True) == [] and notebook.search("bands") == []
    assert [x["key"] for x in notebook.bin_list()] == [note["key"]] and notebook.bin_list()[0]["files"] == 1
    assert ".bin" not in json.dumps(notebook.tree()) and notebook.sync_manifest()["docs"] == []
    # Restored where it was, with its attachments and its history.
    r = notebook.restore(note["key"])
    assert r["path"] == e["path"] and r["attachments"] == ["gel.png"] and len(notebook.history(r["path"])) == 1
    assert notebook.bin_list() == []
    # A name taken meanwhile gets -2, and its attachment links follow.
    note = notebook.delete(e["path"])
    notebook.create("Fish/Gels", "Gel day", "a new one", day="2026-12-15")
    r = notebook.restore(note["key"])
    assert r["path"].endswith("_gel-day-2.html") and "gel-day-2_files/gel.png" in r["html"] and r["attachments"] == ["gel.png"]
    # Its folder gone: the folder is made again.
    note = notebook.delete(r["path"])
    notebook.delete("Fish/Gels/2026-12-15_gel-day.html")
    import shutil
    shutil.rmtree(nb / "Fish")
    assert notebook.restore(note["key"])["path"].startswith("Fish/Gels/")
    # Delete for good: gone, with its earlier versions; emptying the Bin clears the rest.
    notebook.purge()
    doc = notebook.update(notebook.create("Fish", "Edited", "v1")["path"], html="<p>v2</p>")
    hist = nb / ".history" / doc["id"]
    assert hist.is_dir()
    k = notebook.delete(doc["path"])["key"]
    assert notebook.purge(k) == 1 and not hist.exists() and notebook.bin_list() == []
    notebook.delete(notebook.create("Fish", "One", "x")["path"]); notebook.delete(notebook.create("Fish", "Two", "y")["path"])
    assert notebook.purge() == 2 and notebook.bin_list() == []
    # Bad keys are refused.
    for bad in ("", "../x", "zzzzzzzzzzzz"):
        with pytest.raises(notebook.NotebookError):
            notebook.restore(bad)


def test_daily_log_delete_and_restore_merges_with_a_new_log(nb, monkeypatch):
    t = lambda d: time.strptime(d + " 10:00", "%Y-%m-%d %H:%M")
    notebook.log_add("Fish", "old Monday note", when=t("2026-12-21"))
    notebook.log_add("Fish", "old Tuesday note", when=t("2026-12-22"))
    old = notebook.read("Fish/daily-log.html")
    notebook.update(old["path"], html=old["html"])  # an earlier version, kept in its history
    k = notebook.delete("Fish/daily-log.html")["key"]
    assert notebook.bin_list()[0]["type"] == "log" and not (nb / "Fish" / "daily-log.html").exists()
    # A new log is started, with a note on one of the same days.
    notebook.log_add("Fish", "new Tuesday note", when=t("2026-12-22"))
    notebook.log_add("Fish", "new Wednesday note", when=t("2026-12-23"))
    r = notebook.restore(k)
    days = re.findall(r'data-day="([0-9-]+)"', r["html"])
    assert r["path"] == "Fish/daily-log.html" and days == ["2026-12-23", "2026-12-22", "2026-12-21"]  # each day once, newest first
    tue = r["html"].split('data-day="2026-12-22"')[1].split("</section>")[0]
    assert "new Tuesday note" in tue and "old Tuesday note" in tue and tue.count("<h2>") == 1
    assert any("old" not in v["html"] for v in notebook.history(r["path"]))  # the new log before the merge is kept
    assert len(notebook.history(r["path"])) >= 3  # and the old log's own history came with it
    # With no new log, it simply comes back.
    k = notebook.delete(r["path"])["key"]
    assert "old Monday note" in notebook.restore(k)["html"]


def test_folders_and_projects_go_to_the_bin_whole(nb):
    a = notebook.create("Fish/Gels/Week 1", "Gel A", "a", day="2026-12-15")
    notebook.attach(a["path"], "gel.png", b"img")
    b = notebook.create("Fish/Gels", "Gel B", "b", day="2026-12-16")
    keep = notebook.create("Fish", "Elsewhere", "stays")
    notebook.log_add("Fish", "log note")
    # A folder: everything in it goes, as one item; the rest of the project stays.
    n = notebook.delete_folder("Fish/Gels", author="helen")
    assert n["type"] == "folder" and n["entries"] == 2 and not n["project"] and set(n["ids"]) == {a["id"], b["id"]}
    assert not (nb / "Fish" / "Gels").exists() and notebook.read(keep["path"])
    assert [x["path"] for x in notebook.tree()[0]["children"]] == [] and notebook.search("Gel") == []
    item = notebook.bin_list()[0]
    assert item["type"] == "folder" and item["title"] == "Gels" and "2 files" in item["preview"]
    r = notebook.restore(item["key"])
    assert r == {"type": "folder", "path": "Fish/Gels"} and notebook.read(a["path"])["attachments"] == ["gel.png"]
    # Restored into a folder made again since (as a phone would): the contents join it; a taken name gets -2.
    k = notebook.delete_folder("Fish/Gels")["key"]
    notebook.make_folder("Fish", "Gels")
    other = notebook.create("Fish/Gels", "Gel B", "a different one", day="2026-12-16")
    notebook.restore(k)
    names = sorted(x["title"] for x in notebook.list_entries("Fish/Gels"))
    assert names == ["Gel B", "Gel B"] and notebook.read(other["path"])["markdown"].strip() == "a different one"
    assert notebook.read("Fish/Gels/Week 1/2026-12-15_gel-a.html")["attachments"] == ["gel.png"]
    # A whole project, daily log and all; delete for good takes the histories of everything in it.
    notebook.update(keep["path"], html="<p>edited</p>")
    hist = nb / ".history" / keep["id"]
    assert hist.is_dir()
    n = notebook.delete_folder("Fish")
    assert n["project"] and n["entries"] == 5 and notebook.tree() == []
    assert notebook.purge(n["key"]) == 1 and not hist.exists() and notebook.bin_list() == []
    for bad in ("", "..", "Nope"):
        with pytest.raises(notebook.NotebookError):
            notebook.delete_folder(bad)


def test_bin_routes(nb):
    c = TestClient(app)
    e = c.post("/api/notebook/entry", headers=H, json={"folder": "Proj", "title": "Day 1", "html": "<p>x</p>"}).json()
    assert c.post("/api/notebook/entry/delete", json={"path": e["path"]}).status_code == 403  # needs the page's header
    key = c.post("/api/notebook/entry/delete", headers=H, json={"path": e["path"]}).json()["key"]
    assert [x["title"] for x in c.get("/api/notebook/bin").json()["items"]] == ["Day 1"]
    assert c.post("/api/notebook/bin/restore", headers=H, json={"key": key}).json()["path"] == e["path"]
    key = c.post("/api/notebook/entry/delete", headers=H, json={"path": e["path"]}).json()["key"]
    # Intent: emptying the whole Bin is only done when asked for in so many words.
    assert c.post("/api/notebook/bin/purge", headers=H, json={}).status_code == 400
    assert c.post("/api/notebook/bin/purge", headers=H, json={"all": "yes"}).status_code == 400
    assert c.post("/api/notebook/bin/purge", headers=H, json={"key": key}).json() == {"deleted": 1, "items": []}
    c.post("/api/notebook/entry", headers=H, json={"folder": "Proj/Sub", "title": "In sub", "html": "<p>x</p>"})
    assert c.post("/api/notebook/folder/delete", json={"path": "Proj/Sub"}).status_code == 403
    assert c.post("/api/notebook/folder/delete", headers=H, json={"path": "Proj/Sub"}).json()["entries"] == 1
    key = c.get("/api/notebook/bin").json()["items"][0]["key"]
    assert c.post("/api/notebook/bin/restore", headers=H, json={"key": key}).json() == {"type": "folder", "path": "Proj/Sub"}


def _mcp(nb, messages):
    env = {"EVERYOME_NOTEBOOK": str(nb), "PATH": "/usr/bin:/bin", "HOME": str(nb.parent),
           # Intent: Windows can't start Python without SYSTEMROOT; USERPROFILE is its HOME.
           **{k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}, "USERPROFILE": str(nb.parent)}
    p = subprocess.run([sys.executable, "-m", "everyome.notebook_mcp"], input="\n".join(json.dumps(m) for m in messages) + "\n",
                       capture_output=True, text=True, env=env, timeout=60)
    return [json.loads(x) for x in p.stdout.splitlines() if x.strip()]


def test_mcp_server_for_ai_assistants(nb):
    out = _mcp(nb, [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "clientInfo": {"name": "claude-code"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "notebook_create_entry", "arguments": {
            "folder": "Nematostella genome", "title": "Summary: Benchling and lab book", "body": "## Done\n- built it\n\n## Next steps\n- [ ] test", "date": "2026-12-15"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "notebook_overview", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "notebook_create_entry", "arguments": {
            "folder": "../escape", "title": "x", "body": "y"}}},
        {"jsonrpc": "2.0", "id": 6, "method": "nope"},
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "notebook_add_to_daily_log", "arguments": {
            "project": "Nematostella genome", "text": "## Done\n- lab book editor\n\n## Next steps\n- [ ] try plate maps"}}},
        {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "notebook_add_to_daily_log", "arguments": {
            "project": "Nematostella genome", "text": "Written late.", "date": "2026-12-01"}}},
        {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "notebook_read_entry", "arguments": {
            "path": "Nematostella genome/daily-log.html"}}},
    ])
    by = {m["id"]: m for m in out}
    assert by[1]["result"]["serverInfo"]["name"] == "everyome-notebook" and 2 in by and len(out) == 9  # no reply to the notification
    assert {t["name"] for t in by[2]["result"]["tools"]} >= {"notebook_create_entry", "notebook_search", "notebook_append_to_entry",
                                                             "notebook_add_to_daily_log"}
    assert "Created Nematostella genome/2026-12-15_summary-benchling-and-lab-book.html" in by[3]["result"]["content"][0]["text"]
    assert "Nematostella genome (1 entries)" in by[4]["result"]["content"][0]["text"]
    assert by[5]["result"]["isError"] is True
    assert by[6]["error"]["code"] == -32601
    assert "Added to today's section of Nematostella genome/daily-log.html" in by[7]["result"]["content"][0]["text"]
    assert "Added to the 2026-12-01 section of Nematostella genome/daily-log.html" in by[9]["result"]["content"][0]["text"]
    log = by[8]["result"]["content"][0]["text"]
    assert "Written late." in log and "Tuesday 01 December 2026" in log
    assert "Kind: log" in log and "ai:claude-code" in log and "- [ ] try plate maps" in log
    entry = (nb / "Nematostella genome/2026-12-15_summary-benchling-and-lab-book.html").read_text()
    assert '"source": "ai:claude-code"' in entry


# ------------------------------------------------------------------ shared lab books (a lab drive)
@pytest.fixture
def lab(nb, tmp_path, monkeypatch):
    """A shared lab book on a pretend lab drive, as the person running the tests."""
    (tmp_path / "drive").mkdir()
    b = notebook.add_shared("Gibson Lab", str(tmp_path / "drive" / "Everyome"))
    return b


def test_shared_lab_book_is_a_second_place_with_your_own_folder(lab, tmp_path):
    assert lab["id"] == "gibson-lab" and lab["ok"] and [b["id"] for b in notebook.books()] == ["", "gibson-lab"]
    me = notebook.clean_part(notebook._user())
    with notebook.using("gibson-lab"):
        assert notebook.own_area() == f"People/{me}" and (tmp_path / "drive" / "Everyome" / "People" / me).is_dir()
        e = notebook.create("Protocols", "Miniprep", "1. Spin 5 min", kind="protocol")
        assert e["book"] == "gibson-lab" and e["shared"] and not e["readonly"]
    assert (tmp_path / "drive" / "Everyome" / e["path"]).is_file()
    assert notebook.list_entries("", True) == []  # Intent: your own lab book is untouched.
    # Intent: the same folder can't be added twice, and a drive that isn't there isn't made on this computer.
    with pytest.raises(notebook.NotebookError):
        notebook.add_shared("Again", str(tmp_path / "drive" / "Everyome"))
    with pytest.raises(notebook.NotebookError, match="lab drive connected"):
        notebook.add_shared("Nope", str(tmp_path / "no drive" / "Everyome"))
    with pytest.raises(notebook.NotebookError, match="isn't set up"):
        with notebook.using("someone-else"):
            pass


def test_shared_rules_other_peoples_folders_runs_and_the_bin(lab, tmp_path):
    drive = tmp_path / "drive" / "Everyome"
    (drive / "People" / "colleague").mkdir(parents=True)
    with notebook.using("gibson-lab"):
        mine = notebook.own_area()
        theirs = notebook.create("Protocols", "Gel", "Run at 100 V")
        # Someone else's file, written as them.
        (drive / "People" / "colleague" / "2026-12-01_their-notes.html").write_text(
            (drive / theirs["path"]).read_text().replace(theirs["id"], "abc123abc123"))
        other = "People/colleague/2026-12-01_their-notes.html"
        assert notebook.read(other)["readonly"].startswith("This is in colleague's folder")
        for bad in (lambda: notebook.update(other, body="mine now"), lambda: notebook.delete(other),
                    lambda: notebook.create("People/colleague", "x", "y"), lambda: notebook.move(theirs["path"], "People/colleague"),
                    lambda: notebook.make_folder("People/colleague", "sub"), lambda: notebook.delete_folder("People")):
            with pytest.raises(notebook.NotebookError):
                bad()
        assert not (drive / "People" / "colleague" / "sub").exists()
        notebook.create(mine, "My notes", "ok")  # Intent: your own folder and the lab's folders are yours to change.
        # Protocols aren't run here: a run is saved in your own lab book and copied here afterwards.
        with pytest.raises(notebook.NotebookError, match="own lab book"):
            notebook.create(mine, "Gel (run)", "done", tags=["protocol run"])
        # The Bin: anyone can restore, only the person who deleted something can delete it for good.
        notebook.delete(theirs["path"])
        key = notebook.bin_list()[0]["key"]
        note = drive / ".bin" / key / "deleted.json"
        note.write_text(note.read_text().replace(f'"deleted_by": "{notebook._user()}"', '"deleted_by": "colleague"'))
        with pytest.raises(notebook.NotebookError, match="Only colleague"):
            notebook.purge(key)
        assert notebook.purge() == 0 and len(notebook.bin_list()) == 1
        notebook.restore(key)
    # In your own lab book nothing changes: a run is fine, and People is just a folder name.
    assert notebook.create("People/colleague", "Run", "x", tags=["protocol run"])["readonly"] == ""


def test_copy_to_any_lab_book_and_saving_over_someone_elses_changes(lab, nb):
    with notebook.using("gibson-lab"):
        p = notebook.create("Protocols", "Miniprep", "1. Spin", kind="protocol")
        notebook.attach(p["path"], "gel.png", b"png")
        notebook.update(p["path"], html=notebook.read(p["path"])["html"] + '<p><img src="2026-12-29_miniprep_files/gel.png"></p>'.replace("2026-12-29", p["path"].split("/")[-1][:10]))
        c = notebook.copy_to(p["path"], "", "Methods")
    # The copy: in your own lab book, a file of its own, attachments along, and where it came from.
    assert c["book"] == "" and c["path"].startswith("Methods/") and c["version"] == 1 and c["id"] != p["id"]
    assert c["type"] == "protocol" and c["attachments"] == ["gel.png"]
    assert c["copied_from"]["book_name"] == "Gibson Lab" and c["copied_from"]["path"] == p["path"] and c["copied_from"]["version"] == 2
    # Copy to within one lab book: the name gets -2 and the attachment links follow it.
    d = notebook.copy_to(c["path"], "", "Methods")
    assert d["path"].endswith("-2.html") and f"{d['path'].split('/')[-1][:-5]}_files/gel.png" in d["html"]
    # And back to the lab drive, into your own folder there.
    with notebook.using("gibson-lab"):
        mine = notebook.own_area()
    back = notebook.copy_to(c["path"], "gibson-lab", mine)
    assert back["book"] == "gibson-lab" and back["copied_from"]["book"] == ""
    with pytest.raises(notebook.NotebookError):
        notebook.copy_to(c["path"], "gibson-lab", "People/colleague")
    # Saving over a newer version is refused (the editor then offers to save a copy).
    notebook.update(c["path"], body="theirs")
    with pytest.raises(notebook.NotebookConflict, match="newer version"):
        notebook.update(c["path"], body="mine", base_version=1)
    assert notebook.update(c["path"], body="mine", base_version=2)["version"] == 3


def test_shared_routes(lab, tmp_path):
    c = TestClient(app)
    t = c.get("/api/notebook?book=gibson-lab").json()
    assert t["mine"].startswith("People/") and [b["name"] for b in t["books"]] == ["My lab book", "Gibson Lab"]
    e = c.post("/api/notebook/entry?book=gibson-lab", json={"folder": "Protocols", "title": "PCR", "html": "<p>x</p>", "type": "protocol"}, headers=H).json()
    assert c.get(f"/api/notebook/entry?book=gibson-lab&path={e['path']}").json()["shared"] is True
    assert c.get(f"/api/notebook/entry?path={e['path']}").status_code == 400  # not in your own lab book
    r = c.post("/api/notebook/entry/update?book=gibson-lab", json={"path": e["path"], "html": "<p>y</p>", "base_version": 0}, headers=H)
    assert r.status_code == 409
    cp = c.post("/api/notebook/entry/copy?book=gibson-lab", json={"path": e["path"], "to_book": "", "folder": "Lab"}, headers=H).json()
    assert cp["book"] == "" and cp["copied_from"]["book"] == "gibson-lab"
    assert c.post("/api/notebook/entry/copy?book=gibson-lab", json={"path": e["path"], "to_book": "", "folder": "Lab"}).status_code == 403
    # A lab drive that isn't connected is reported, and your own lab book still works.
    (tmp_path / "drive" / "Everyome").rename(tmp_path / "drive" / "away")
    t = c.get("/api/notebook?book=gibson-lab").json()
    assert "Can't reach Gibson Lab" in t["error"] and t["books"][1]["ok"] is False
    assert c.get("/api/notebook").status_code == 200
    assert c.post("/api/notebook/books/remove", json={"id": "gibson-lab"}, headers=H).json()["books"][1:] == []


def test_mcp_can_use_a_shared_lab_book(lab, nb):
    # Intent: the MCP server runs as its own process with HOME here, so it reads the same settings file.
    (nb.parent / ".everyome").mkdir(exist_ok=True)
    (nb.parent / ".everyome" / "notebook.json").write_text(notebook.SETTINGS.read_text())
    out = _mcp(nb, [{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "notebook_overview", "arguments": {}}},
                    {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "notebook_create_entry", "arguments": {
                        "book": "Gibson Lab", "folder": "Protocols", "title": "Buffer", "body": "TAE", "kind": "protocol"}}},
                    {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "notebook_list_entries", "arguments": {"book": "nope"}}}])
    assert "Gibson Lab (id gibson-lab)" in out[0]["result"]["content"][0]["text"]
    assert "Created Protocols/" in out[1]["result"]["content"][0]["text"]
    assert out[2]["result"]["isError"]
