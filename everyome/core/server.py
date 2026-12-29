"""The Everyome app server that runs on the user's computer.

Serves the interface, holds the connection, lists modules, creates runs from
their manifests, shows the exact job scripts before anything is submitted,
submits them when the user presses Run, starts interactive sessions and
forwards requests to them through the tunnel.
Nothing secret is stored: SSH keys stay with ssh, session tokens stay in memory.
"""
from __future__ import annotations

import importlib
import json
import os
import re
import shlex
import sys
import threading
import urllib.parse
from pathlib import Path

import httpx
from fastapi import Body, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from everyome import __version__

from . import benchling, community, demo, modules, notebook, pipelines, pocket, projects, records, runs, sessions, slurm, suites, updates
from .backends import LocalBackend, SSHBackend, describe_ssh_error, find_bash
from .session import TOKEN_HEADER, call_engine, load_engine, result_file

STATIC = Path(__file__).resolve().parents[1] / "static"
HOME = Path.home() / ".everyome"
SETTINGS_FILE = HOME / "settings.json"


class AppState:
    def __init__(self):
        self.backend = None
        self.conn = {}            # connection settings (no secrets)
        self.demo = False
        self.project = None       # mirrors everyome_project.json
        self.run = None           # mirrors the open run's run.json
        self.session = None       # {"url", "token", "node", "run"} for a cluster session
        self.local = None         # {"run": id, "engine": engine} for a module running here, in this app
        # "This computer": projects and example data live here (EVERYOME_LOCAL_ROOT moves it, for example for testing).
        self.local_root = Path(os.environ.get("EVERYOME_LOCAL_ROOT") or Path.home() / "Everyome")
        self.demo_root = HOME / "demo_cluster"
        self.modules, self.module_problems = modules.available()
        self.suites = suites.load()
        self.module_problems += suites.check(self.suites, self.modules)


S = AppState()
app = FastAPI(title="Everyome", version=__version__)


@app.middleware("http")
async def revalidate_static(request: Request, call_next):
    # Intent: after an update, browsers must fetch the new app files rather than reuse old copies.
    resp = await call_next(request)
    if not request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


def _need_backend():
    if not S.backend:
        raise HTTPException(400, "Not connected yet.")
    return S.backend


def _need_project():
    if not S.project:
        raise HTTPException(400, "Open or create a project first.")
    return S.project


def _need_run():
    if not S.run:
        raise HTTPException(400, "Start or open a run first.")
    return S.run


def _module(mid: str):
    if mid not in S.modules:
        raise HTTPException(404, f"No module called {mid}.")
    return S.modules[mid]


def _function(spec: str):
    mod, _, fn = spec.partition(":")
    return getattr(importlib.import_module(mod), fn)


def _load_settings():
    try:
        return json.loads(SETTINGS_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


@app.get("/api/health")
def health():
    # Intent: lets tests and the launcher check the server is up.
    return {"name": "Everyome", "version": __version__, "ok": True}


# Intent: set by `everyome` (__main__.py) to stop the server; stays None under a test client, so a test can't stop pytest.
QUIT = None


@app.post("/api/quit")
def quit_app(request: Request):
    """Stop Everyome from its own page: started from the icon, it has no terminal to press Ctrl+C in."""
    # Intent: another website can't send a custom header to this app without CORS permission, which it never grants,
    # so only Everyome's own page can stop it.
    if request.headers.get("x-everyome") != "quit":
        raise HTTPException(403, "Quit is only accepted from Everyome's own page.")
    if QUIT is None:
        raise HTTPException(409, "This copy of Everyome can't be stopped from the page.")
    if S.backend:
        try:
            S.backend.close()  # Intent: close SSH tunnels; jobs on the cluster keep running.
        except Exception:
            pass
    threading.Timer(0.3, QUIT).start()  # Intent: answer the page first, then stop.
    return {"ok": True}


# ------------------------------------------------------------------ updates
@app.get("/api/update")
async def update_status(force: bool = False):
    """Whether a newer Everyome is on PyPI (checked about once a day; core/updates.py), and how this copy updates."""
    return await updates.status(force)


def _update_guard(request: Request):
    # Intent: as for Quit, only Everyome's own page can send this header (no CORS), so other sites can't trigger it.
    if request.headers.get("x-everyome") != "update":
        raise HTTPException(403, "Only Everyome's own page can change updates.")


@app.post("/api/update/check")
def update_check_setting(request: Request, b: dict = Body(...)):
    """Settings → Updates: turn the daily check on or off."""
    _update_guard(request)
    updates.set_wanted(bool(b.get("on")))
    return {"wanted": updates.wanted(), "enabled": updates.enabled()}


@app.post("/api/update/apply")
def update_apply(request: Request):
    """The Windows app's Update button: opens Update Everyome, which quits this Everyome, updates it and opens it again.
    (The Mac app updates itself when the page asks it; other installs show the command to run.)"""
    _update_guard(request)
    if updates.kind() != "windows-app":
        raise HTTPException(400, "This copy of Everyome updates another way; see Settings → Updates.")
    try:
        updates.start_windows_update()
    except OSError as e:
        raise HTTPException(500, f"Couldn't start Update Everyome: {e}. Try Update Everyome in the Start menu.")
    return {"ok": True}


# ------------------------------------------------------------------ connection
@app.get("/api/state")
def state():
    return {"connected": bool(S.backend), "label": S.backend.label if S.backend else None, "demo": S.demo,
            "conn": S.conn, "saved": _load_settings(), "project": S.project, "run": S.run,
            "session": bool(S.session), "version": __version__}


def _site_prefix() -> str:
    """The job-name prefix saved for this computer (a site setting), or Everyome's default."""
    return _load_settings().get("job_prefix", slurm.JOB_PREFIX)


def _pipeline_key(m):
    return pipelines.key(m.nextflow["pipeline"], str(m.nextflow["revision"])) if m.nextflow else None


@app.post("/api/connect")
def connect(b: dict = Body(...)):
    if S.backend:
        S.backend.close()
    S.session, S.local, S.project, S.run = None, None, None, None
    if b.get("mode") == "demo" and os.name == "nt":
        # Intent: the demo cluster's pretend Slurm runs bash job scripts and Unix process groups.
        raise HTTPException(400, "The demo cluster runs on macOS and Linux. On Windows, try it in WSL (Windows Subsystem "
                                 "for Linux): https://github.com/Everyome/everyome/blob/main/docs/INSTALL.md#windows. "
                                 "This computer and your own cluster work here.")
    if b.get("mode") in ("local", "demo"):
        try:
            find_bash()
        except RuntimeError as e:
            raise HTTPException(400, str(e))
    if b.get("mode") == "local":
        # Intent: no cluster at all. Modules that run on this computer work; cluster modules say they need one.
        root = S.local_root
        (root / "projects").mkdir(parents=True, exist_ok=True)
        demo.example_data(root / "examples", {k: m for k, m in S.modules.items() if "local" in m.kind})
        S.backend, S.demo = LocalBackend(root, None, label="this computer"), False
        S.conn = {"mode": "local", "user": S.backend.user, "python": sys.executable,
                  "projects_root": f"{root}/projects", "data_root": f"{root}/examples", "partition": "", "bind": "127.0.0.1",
                  "pipelines_dir": f"{root}/pipelines", "job_prefix": _site_prefix()}
    elif b.get("mode") == "demo":
        bin_dir = demo.setup(S.demo_root, S.modules)
        S.backend, S.demo = LocalBackend(S.demo_root, bin_dir, label="demo cluster"), True
        root = str(S.demo_root)
        S.conn = {"mode": "demo", "user": S.backend.user, "python": sys.executable,
                  "projects_root": f"{root}/projects", "data_root": f"{root}/data", "partition": "", "bind": "127.0.0.1",
                  "pipelines_dir": f"{root}/pipelines", "job_prefix": _site_prefix()}
    else:
        need = ["host", "user", "python", "projects_root"]
        missing = [k for k in need if not b.get(k)]
        if missing:
            raise HTTPException(400, "Please fill in: " + ", ".join(missing))
        if not slurm.PREFIX_OK.fullmatch(b.get("job_prefix", slurm.JOB_PREFIX)):
            raise HTTPException(400, "The job-name prefix may use letters, digits, _ and - only (up to 32).")
        be = SSHBackend(b["host"], b["user"], int(b.get("port") or 22))
        rc, out, err = be.run("echo ok && hostname", timeout=30)
        if rc:
            raise HTTPException(400, describe_ssh_error(err))
        S.backend, S.demo = be, False
        S.conn = {k: b.get(k, "") for k in ["mode", "host", "user", "port", "python", "projects_root", "data_root", "partition", "pipelines_dir"]}
        S.conn["job_prefix"] = b.get("job_prefix", slurm.JOB_PREFIX)
        if not S.conn["pipelines_dir"]:
            # Intent: by default each person keeps pipelines in their own home folder; IT can set a shared folder instead.
            S.conn["pipelines_dir"] = be.run('printf %s "$HOME"', timeout=30)[1].strip() + "/.everyome/pipelines"
        S.conn["bind"] = "0.0.0.0"
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps({k: S.conn[k] for k in S.conn if k != "bind"}, indent=1))
    return {"label": S.backend.label, "checks": checks()}


@app.get("/api/checks")
def checks():
    """Plain-language readiness checks shown on the Connect screen."""
    be, c = _need_backend(), S.conn
    out = []

    def chk(name, cmd, bad_hint):
        rc, so, se = be.run(cmd, timeout=30)
        out.append({"name": name, "ok": rc == 0, "detail": (so.strip().splitlines() or [""])[-1][:120] if rc == 0 else bad_hint})
    chk("Logged in", "whoami", "Could not run commands.")
    if c.get("mode") != "local":
        chk("Scheduler available", "command -v sbatch && command -v squeue", "Slurm commands (sbatch, squeue) were not found.")
    chk("Everyome installed for that Python", f"{shlex.quote(c['python'])} -c 'import everyome; print(\"everyome\", everyome.__version__)'",
        "That Python cannot import Everyome. Ask IT for the shared install, or install it in your own environment.")
    chk("Projects folder writable", f"mkdir -p {shlex.quote(c['projects_root'])} && test -w {shlex.quote(c['projects_root'])} && echo {shlex.quote(c['projects_root'])}",
        "Cannot write to the projects folder.")
    return out


@app.post("/api/disconnect")
def disconnect():
    if S.backend:
        S.backend.close()
    S.backend, S.project, S.run, S.session, S.local, S.conn, S.demo = None, None, None, None, None, {}, False
    return {"ok": True}


@app.get("/api/ls")
def ls(path: str):
    try:
        entries = _need_backend().listdir(path)
    except FileNotFoundError as e:
        raise HTTPException(400, str(e))
    return {"path": path.rstrip("/") or "/", "parent": str(Path(path).parent),
            "entries": [{"name": e.name, "dir": e.is_dir, "size": e.size} for e in entries if not e.name.startswith(".")]}


# ------------------------------------------------------------------ suites and suggestions (no connection needed)
@app.get("/api/suites")
def suite_list():
    return suites.public(S.suites, S.modules)


@app.post("/api/suggest")
def suggest(b: dict = Body(default={})):
    # Intent: answers are used for this reply only; nothing is stored or sent elsewhere.
    return {"suggestions": suites.suggest(S.suites, S.modules, b.get("data") or [], b.get("aims") or [])}


# ------------------------------------------------------------------ modules
@app.get("/api/modules")
def module_list():
    return {"modules": [m.as_dict() for m in S.modules.values()], "problems": S.module_problems,
            "community": community.enabled()}


@app.get("/api/modules/{mid}")
def module_detail(mid: str):
    return _module(mid).as_dict()


@app.get("/api/modules/{mid}/manual")
def module_manual(mid: str):
    m = _module(mid)
    if not m.learn.get("manual"):
        raise HTTPException(404, "This module has no manual yet.")
    return {"markdown": (m.dir / m.learn["manual"]).read_text()}


@app.get("/api/modules/{mid}/guides")
def module_guides(mid: str):
    """The module's "how to read this" guides, by name, as Markdown."""
    m = _module(mid)
    return {k: (m.dir / f).read_text() for k, f in (m.learn.get("guides") or {}).items()}


@app.get("/api/modules/{mid}/playground/{n}")
def module_playground_script(mid: str, n: int):
    # Intent: serve only the scripts the manifest lists for the playground, by position.
    m = _module(mid)
    scripts = m.learn.get("playground", {}).get("scripts", [])
    if not 0 <= n < len(scripts):
        raise HTTPException(404, "No such playground script.")
    return Response((m.dir / scripts[n]).read_text(), media_type="text/javascript")


@app.get("/api/modules/{mid}/ui.js")
def module_ui(mid: str):
    # Intent: serve only the file the manifest names, from inside that module's folder.
    m = _module(mid)
    if not m.ui:
        raise HTTPException(404, "This module has no views of its own.")
    # Intent: a module may list shared views first (for example, the single-cell steps), then its own.
    return Response("\n;\n".join((m.dir / f).read_text() for f in m.ui), media_type="text/javascript")


def _demo_data(m):
    """On the demo cluster, make sure this module's example data is there (built the first time it is used)."""
    if S.demo:
        demo.ensure(S.demo_root / "data", m)


@app.get("/api/modules/{mid}/example")
def module_example(mid: str):
    """Start building this module's demo data in the background (the inputs page asks, so Browse can show it soon)."""
    if S.demo:
        demo.prefetch(S.demo_root / "data", _module(mid))
    return {"ok": True}


@app.post("/api/modules/{mid}/helpers/{name}")
def module_helper(mid: str, name: str, b: dict = Body(default={})):
    """Run a helper a module declares (for example, scanning a folder to fill a table)."""
    m, be = _module(mid), _need_backend()
    if name not in m.helpers:
        raise HTTPException(404, f"{m.name} has no helper called {name}.")
    _demo_data(m)
    try:
        return _function(m.helpers[name])(be, **b)
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(400, str(e))


@app.get("/api/modules/{mid}/check")
def module_check(mid: str):
    """Can the cluster's Python import what this module needs?"""
    m, be = _module(mid), _need_backend()
    missing = []
    # Intent: a pipeline module also needs Nextflow on the cluster (not on the demo, which stands in for it).
    if m.nextflow and not S.demo:
        for cmd in ("nextflow", "java"):
            if be.run(f"command -v {cmd}", timeout=60)[0]:
                missing.append(f"{cmd} (command)")
        if m.nextflow.get("profile") == "apptainer" and be.run("command -v apptainer || command -v singularity", timeout=60)[0]:
            missing.append("apptainer (command)")
    # Intent: a module whose stages run in pinned containers needs Apptainer (or Singularity) on the cluster.
    if m.containers and not S.demo and be.run("command -v apptainer || command -v singularity", timeout=60)[0]:
        missing.append("apptainer (command)")
    for pkg in m.requires:
        rc, _, _ = be.run(f"{shlex.quote(S.conn['python'])} -c {shlex.quote('import ' + pkg)}", timeout=120)
        if rc:
            missing.append(pkg)
    return {"requires": m.requires, "missing": missing}


# ------------------------------------------------------------------ projects
@app.get("/api/projects")
def project_list():
    return projects.listing(_need_backend(), S.conn["projects_root"])


@app.post("/api/project/create")
def project_create(b: dict = Body(...)):
    try:
        S.project = projects.create(_need_backend(), S.conn["projects_root"], b.get("name", ""), S.conn["user"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    S.run, S.session = None, None
    return S.project


@app.post("/api/project/open")
def project_open(b: dict = Body(...)):
    try:
        S.project = projects.load(_need_backend(), b["dir"])
    except FileNotFoundError:
        raise HTTPException(404, "That project could not be found.")
    S.run, S.session = None, None
    return S.project


# ------------------------------------------------------------------ runs
@app.post("/api/run/create")
def run_create(b: dict = Body(...)):
    p, be, m = _need_project(), _need_backend(), _module(b.get("module", ""))
    if S.conn.get("mode") == "local" and "local" not in m.kind:
        raise HTTPException(400, f"{m.name} runs on a computing cluster. Connect to your cluster, or try it on the demo cluster.")
    if "local" in m.kind and not isinstance(be, LocalBackend):
        raise HTTPException(400, f"{m.name} runs on this computer. Choose 'This computer' (or the demo cluster) on the Connect page to use it.")
    res = {**(b.get("resources") or {}), "partition": (b.get("resources") or {}).get("partition") or S.conn.get("partition", "")}
    _demo_data(m)
    try:
        S.run = runs.create(be, p, m, b.get("values") or {}, res, demo=S.demo,
                            site={k: S.conn.get(k, "") for k in ("job_prefix", "pipelines_dir")})
    except ValueError as e:
        raise HTTPException(400, str(e))
    S.session = None
    return S.run


@app.post("/api/run/open")
def run_open(b: dict = Body(...)):
    try:
        S.run = runs.load(_need_backend(), _need_project(), b["id"])
    except FileNotFoundError:
        raise HTTPException(404, "That run could not be found.")
    S.session = None
    return S.run


@app.get("/api/run/report")
def run_report():
    """The module's summary of finished batch stages (for example, read QC)."""
    r = _need_run()
    m = _module(r["module"])
    if not m.report:
        raise HTTPException(404, "This analysis has no batch report.")
    return _function(m.report)(_need_backend(), r)


@app.post("/api/run/upload")
async def run_upload(file: UploadFile = File(...)):
    """Save a small file (for example, a barcode sheet) into the run folder."""
    r = _need_run()
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", file.filename or "upload")
    path = f"{r['dir']}/uploads/{name}"
    S.backend.write_bytes(path, await file.read())
    return {"path": path, "name": name}


# ------------------------------------------------------------------ record and write-ups
RECORD_FILES = ("record.json", "protocol.md", "methods.md", "methods_edited.md", "references.txt", "references.bib")


def _record_text(name):
    try:
        return S.backend.read_text(f"{S.run['dir']}/record/{name}")
    except FileNotFoundError:
        return None


@app.post("/api/run/record")
def record_build():
    """Gather the run's record (inputs, settings, jobs, versions, session steps) and write the write-ups."""
    r, be = _need_run(), _need_backend()
    rec = records.build(be, S.conn, _need_project(), r, _module(r["module"]))
    out = records.write(be, rec, _module(r["module"]), r)
    return {**out, **record_get()}


@app.get("/api/run/record")
def record_get():
    r = _need_run()
    rec = _record_text("record.json")
    edited = _record_text("methods_edited.md")
    return {"exists": rec is not None, "created": json.loads(rec)["created"] if rec else None, "dir": f"{r['dir']}/record",
            "protocol": _record_text("protocol.md"), "methods": edited or _record_text("methods.md"), "methods_edited": edited is not None,
            "references": _record_text("references.txt")}


@app.post("/api/run/methods")
def methods_save(b: dict = Body(...)):
    """Save the user's edited methods text next to the generated draft (which is kept)."""
    r = _need_run()
    S.backend.write_text(f"{r['dir']}/record/methods_edited.md", str(b.get("text", "")))
    return {"ok": True}


@app.post("/api/run/methods/reset")
def methods_reset():
    r = _need_run()
    S.backend.run(f"rm -f {shlex.quote(r['dir'] + '/record/methods_edited.md')}")
    return record_get()


@app.get("/api/run/record/file")
def record_file(name: str):
    if name not in RECORD_FILES:
        raise HTTPException(404, "No such record file.")
    _need_run()
    text = _record_text(name)
    if text is None:
        raise HTTPException(404, "Build the record first.")
    kind = "application/json" if name.endswith(".json") else "text/plain; charset=utf-8"
    return Response(text, media_type=kind, headers={"content-disposition": f'attachment; filename="{S.run["id"]}_{name}"'})


@app.post("/api/run/close")
def run_close():
    """Leave the open run (it stays in the project); used before starting a new one."""
    S.run, S.session, S.local = None, None, None
    return {"ok": True}


@app.post("/api/run/preview")
def run_preview(b: dict = Body(default={})):
    r = _need_run()
    try:
        m = _module(r["module"])
        return {"scripts": runs.preview(r, m, S.conn["python"], b.get("start_at")), "pipeline": _pipeline_status(r, m)}
    except ValueError as e:
        raise HTTPException(400, str(e))


def _pipeline_status(r, m) -> dict | None:
    """For the Run page: which pipeline, where it goes on the cluster, and whether it is already there."""
    if not m.nextflow:
        return None
    k = _pipeline_key(m)
    e = pipelines.lock()[k]
    out = {"key": k, "dir": pipelines.remote_dir(r.get("pipelines_dir", ""), k), "bytes": e["bytes"], "demo": bool(r.get("demo")),
           "containers": len(e["containers"]), "installed": False, "here": True, "problem": ""}
    if r.get("demo"):
        return out
    out["installed"] = pipelines.installed(_need_backend(), r["pipelines_dir"], k)
    if not out["installed"]:
        try:
            pipelines.find(k)
        except (FileNotFoundError, ValueError, LookupError) as err:
            out["here"], out["problem"] = False, str(err)
    return out


@app.post("/api/run/submit")
def run_submit(b: dict = Body(default={})):
    r, be = _need_run(), _need_backend()
    m = _module(r["module"])
    try:
        if m.nextflow and not r.get("demo"):
            # Intent: pressing Run first installs the shipped, checked copy of the pipeline (once per cluster folder).
            pipelines.install(be, r["pipelines_dir"], _pipeline_key(m), S.conn["python"])
        jobs = runs.submit(be, r, _module(r["module"]), S.conn["python"], b.get("start_at"))
    except (RuntimeError, ValueError, LookupError, FileNotFoundError, OSError) as e:
        raise HTTPException(400, str(e))
    return {"jobs": jobs}


@app.get("/api/run/status")
def run_status():
    r = _need_run()
    st = runs.status(_need_backend(), r, _module(r["module"]))
    if st["done"] != r.get("done"):
        r["done"] = st["done"]
        runs.save(S.backend, r)
    return st


@app.get("/api/run/progress")
def run_progress():
    """For Nextflow modules: how many of the pipeline's tasks have finished."""
    return runs.trace_summary(_need_backend(), _need_run())


@app.get("/api/run/file")
def run_file(path: str):
    """A file from inside the run folder (for example, the MultiQC report)."""
    r = _need_run()
    if not path or path.startswith("/") or ".." in path.split("/"):
        raise HTTPException(400, "Give a path inside the run folder.")
    try:
        data = S.backend.read_bytes(f"{r['dir']}/{path}")
    except FileNotFoundError:
        raise HTTPException(404, "That file is not there (yet).")
    name = path.split("/")[-1]
    if name.endswith(".html"):
        # Intent: reports run their own scripts; sandbox them so they cannot reach the app or its API.
        return Response(data, media_type="text/html", headers={"Content-Security-Policy": "sandbox allow-scripts allow-popups"})
    return Response(data, media_type="application/octet-stream", headers={"content-disposition": f'attachment; filename="{name}"'})


@app.post("/api/run/cancel")
def run_cancel():
    runs.cancel(_need_backend(), _need_run())
    return {"ok": True}


@app.get("/api/run/log")
def run_log(stage: str):
    r = _need_run()
    try:
        return {"log": runs.log_tail(_need_backend(), r, _module(r["module"]), stage)}
    except ValueError as e:
        raise HTTPException(400, str(e))


# ------------------------------------------------------------------ interactive session
@app.post("/api/session/start")
def session_start():
    r, be = _need_run(), _need_backend()
    m = _module(r["module"])
    if "local" in m.kind:
        # Intent: a local module's engine runs inside this app; no job, no tunnel.
        if not S.local or S.local["run"] != r["id"]:
            try:
                S.local = {"run": r["id"], "engine": load_engine(m.engine, r["dir"])}
            except (FileNotFoundError, ValueError) as e:
                raise HTTPException(400, str(e))
        return {"local": True}
    if "interactive" not in m.kind:
        raise HTTPException(400, "This module has no interactive steps.")
    if "batch" in m.kind and not r.get("done"):
        raise HTTPException(400, "The cluster stages have not finished yet.")
    try:
        r["session_job"] = sessions.start(be, r, m, S.conn)
    except RuntimeError as e:
        raise HTTPException(400, f"Could not start the session: {e}")
    S.session = None
    runs.save(be, r)
    return {"job": r["session_job"]}


@app.get("/api/session/status")
def session_status():
    r, be = _need_run(), _need_backend()
    if S.local and S.local["run"] == r["id"]:
        return {"state": "READY", "node": "this computer", "engine": S.local["engine"].status()}
    if "local" in _module(r["module"]).kind:
        return {"state": "NONE"}
    if not r.get("session_job"):
        return {"state": "NONE"}
    st = slurm.states(be, {"s": r["session_job"]}).get("s", {}).get("state", "UNKNOWN")
    if st != "RUNNING":
        S.session = None
        return {"state": st}
    if not S.session or S.session.get("run") != r["id"]:
        S.session = sessions.connect(be, r)
        if not S.session:
            return {"state": "STARTING"}
    info = sessions.ping(S.session)
    if info is None:
        return {"state": "STARTING"}
    return {"state": "READY", "node": S.session["node"], "engine": info}


@app.post("/api/session/stop")
def session_stop():
    if S.local:
        S.local = None
        return {"ok": True}
    sessions.stop(_need_backend(), _need_run(), S.session)
    S.session = None
    return {"ok": True}


@app.api_route("/api/s/{path:path}", methods=["GET", "POST"])
async def session_proxy(path: str, request: Request):
    """Forward GUI requests to the interactive session, adding its token (or run them here, for local modules)."""
    if S.local and S.run and S.local["run"] == S.run["id"]:
        eng = S.local["engine"]
        if path == "status":
            return eng.status()
        if path.startswith("call/") and request.method == "POST":
            body = await request.body()
            try:
                return call_engine(eng, path[5:], json.loads(body) if body else {})
            except (KeyError, ValueError, RuntimeError, FileNotFoundError) as e:
                raise HTTPException(400, str(e))
        if path == "download":
            f = result_file(S.run["dir"], request.query_params.get("name", ""))
            return FileResponse(f, filename=f.name)
        raise HTTPException(404)
    if not S.session:
        raise HTTPException(409, "The session is not running. Start it first.")
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.request(request.method, f"{S.session['url']}/{path}", params=request.query_params,
                                 content=await request.body(),
                                 headers={TOKEN_HEADER: S.session["token"], "content-type": request.headers.get("content-type", "application/json")})
    return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"),
                    headers={k: v for k, v in r.headers.items() if k.lower() == "content-disposition"})


# ------------------------------------------------------------------ Benchling (sign in, send protocols and primers)
# Intent: every route that changes something needs the x-everyome header. Another website can't add that header to a
# request to this app (it would need CORS permission, which is never granted), so only Everyome's own page can send
# things to Benchling or change the sign-in.
_BL_PENDING: dict[str, str] = {}  # sign-in state -> the address Everyome was opened at, to come back to it


def _bl_guard(request: Request):
    if request.headers.get("x-everyome") != "benchling":
        raise HTTPException(403, "Only Everyome's own page can do this.")


def _bl_call(fn, *a, **k):
    try:
        return fn(*a, **k)
    except benchling.BenchlingError as e:
        raise HTTPException(400, str(e))
    except httpx.HTTPError:
        raise HTTPException(502, "Could not reach Benchling. Check your internet connection.")


def _bl_redirect_uri(request: Request) -> str:
    # Intent: Benchling allows http://localhost:<port> for local tools (not 127.0.0.1), so the callback always uses it.
    return f"http://localhost:{request.url.port or 8777}{benchling.CALLBACK_PATH}"


@app.get("/api/benchling/status")
def benchling_status(request: Request):
    cfg = benchling.load_config()
    return {"tenant": cfg.get("tenant"), "client_id": cfg.get("client_id"), "folder_id": cfg.get("folder_id"),
            "folder_name": cfg.get("folder_name"), "configured": benchling.AUTH.configured(cfg),
            "signed_in": benchling.AUTH.signed_in(cfg), "store": benchling.STORE.kind,
            "redirect_uri": _bl_redirect_uri(request)}


@app.post("/api/benchling/settings")
def benchling_settings(request: Request, b: dict = Body(...)):
    """Save the lab's Benchling App details. The client secret goes to the keychain, never to a file."""
    _bl_guard(request)
    cfg = benchling.load_config()
    if b.get("forget"):
        benchling.AUTH.forget(cfg)
        benchling.save_config({})
        return benchling_status(request)
    tenant = _bl_call(benchling.clean_tenant, b.get("tenant", ""))
    if cfg.get("tenant") and cfg["tenant"] != tenant:
        benchling.AUTH.forget(cfg)  # Intent: a different Benchling means a different app and sign-in.
        cfg = {}
    client_id = str(b.get("client_id", "")).strip()
    if not client_id:
        raise HTTPException(400, "Paste the app's client ID.")
    if b.get("client_secret"):
        benchling.AUTH.set_secret(tenant, str(b["client_secret"]))
    benchling.save_config({**cfg, "tenant": tenant, "client_id": client_id})
    return benchling_status(request)


@app.get("/api/benchling/signin")
def benchling_signin(request: Request):
    """Where the browser goes to sign in with Benchling (Benchling's own sign-in page)."""
    cfg = benchling.load_config()
    url = _bl_call(benchling.AUTH.authorize_url, cfg, _bl_redirect_uri(request))
    state = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["state"][0]
    # Intent: come back only to this computer's own address, whatever Host header arrived.
    host = request.url.hostname if request.url.hostname in ("127.0.0.1", "localhost") else "127.0.0.1"
    _BL_PENDING[state] = f"http://{host}:{request.url.port or 8777}"
    return RedirectResponse(url, status_code=303)


@app.get(benchling.CALLBACK_PATH)
def benchling_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    """Benchling sends the browser back here after sign-in; swap the one-time code for tokens."""
    back = _BL_PENDING.pop(state, None) or f"http://127.0.0.1:{request.url.port or 8777}"
    note = "signed-in"
    if error:
        note = error
    else:
        try:
            benchling.AUTH.finish(benchling.load_config(), code, state, _bl_redirect_uri(request))
        except benchling.BenchlingError as e:
            note = str(e)
        except httpx.HTTPError:
            note = "Could not reach Benchling."
    return RedirectResponse(f"{back}/?benchling=" + urllib.parse.quote(note), status_code=303)


@app.post("/api/benchling/signout")
def benchling_signout(request: Request):
    _bl_guard(request)
    benchling.AUTH.sign_out(benchling.load_config())
    return benchling_status(request)


@app.get("/api/benchling/folders")
def benchling_folders(q: str = ""):
    return {"folders": _bl_call(benchling.folders, benchling.load_config(), q)}


@app.post("/api/benchling/folder")
def benchling_folder(request: Request, b: dict = Body(...)):
    _bl_guard(request)
    fid = str(b.get("id", "")).strip()
    if not re.fullmatch(r"lib_[A-Za-z0-9]+", fid):
        raise HTTPException(400, "Choose a folder from the list.")
    benchling.save_config({**benchling.load_config(), "folder_id": fid, "folder_name": str(b.get("name", ""))[:200]})
    return benchling_status(request)


@app.post("/api/benchling/push/record")
def benchling_push_record(request: Request):
    """Send the open run's lab-book protocol to Benchling as a new notebook entry."""
    _bl_guard(request)
    _need_run()
    text = _record_text("protocol.md")
    if text is None:
        raise HTTPException(400, "Build the record first.")
    return _bl_call(benchling.push_entry, benchling.load_config(), text)


@app.post("/api/benchling/push/markdown")
def benchling_push_markdown(request: Request, b: dict = Body(...)):
    """Send any Markdown protocol (for example one written outside Everyome) as a new notebook entry."""
    _bl_guard(request)
    text = str(b.get("text", ""))
    if not text.strip():
        raise HTTPException(400, "The file is empty.")
    return _bl_call(benchling.push_entry, benchling.load_config(), text, b.get("name") or None)


@app.post("/api/benchling/push/oligos")
def benchling_push_oligos(request: Request, b: dict = Body(...)):
    """Register primers (name and sequence) as DNA oligos in the chosen folder; existing ones are reused."""
    _bl_guard(request)
    rows = b.get("rows") or []
    if not isinstance(rows, list):
        raise HTTPException(400, "Send a list of primers.")
    return {"oligos": _bl_call(benchling.push_oligos, benchling.load_config(), rows)}


# ------------------------------------------------------------------ lab notebook (plain HTML files; see core/notebook.py)
# Intent: as for Benchling, routes that change the notebook need a header only Everyome's own page can send.
def _nb_guard(request: Request):
    if request.headers.get("x-everyome") != "notebook":
        raise HTTPException(403, "Only Everyome's own page can change the notebook.")


def _nb(fn, *a, _book: str = "", **k):
    # Intent: _book chooses the lab book: "" is the person's own, otherwise a shared lab book (core/notebook.py).
    try:
        with notebook.using(_book):
            return fn(*a, **k)
    except notebook.NotebookConflict as e:
        raise HTTPException(409, str(e))
    except notebook.NotebookError as e:
        raise HTTPException(400, str(e))
    except OSError as e:
        raise HTTPException(500, f"Could not use the notebook folder: {e.strerror or e}")


@app.get("/api/notebook")
def notebook_tree(book: str = ""):
    """The open lab book's folders, and every lab book (your own and the shared ones) for the switcher."""
    out = {"books": _nb(notebook.books), "book": book, "root": "", "tree": [], "mine": ""}
    try:
        out.update(root=str(_nb(notebook.root, _book=book)), tree=_nb(notebook.tree, _book=book),
                   mine=_nb(notebook.own_area, _book=book))
    except HTTPException as e:
        if not book:
            raise
        out["error"] = e.detail  # Intent: a lab drive that isn't connected is shown as such, not as an empty book.
    return out


@app.post("/api/notebook/root")
def notebook_root(request: Request, b: dict = Body(...)):
    _nb_guard(request)
    _nb(notebook.set_root, str(b.get("path", "")))
    return notebook_tree()


@app.post("/api/notebook/books/add")
def notebook_book_add(request: Request, b: dict = Body(...)):
    _nb_guard(request)
    return {"book": _nb(notebook.add_shared, str(b.get("name", "")), str(b.get("path", ""))), "books": _nb(notebook.books)}


@app.post("/api/notebook/books/remove")
def notebook_book_remove(request: Request, b: dict = Body(...)):
    _nb_guard(request)
    return {"books": _nb(notebook.remove_shared, str(b.get("id", "")))}


@app.post("/api/notebook/folder")
def notebook_folder(request: Request, b: dict = Body(...), book: str = ""):
    _nb_guard(request)
    return {"path": _nb(notebook.make_folder, str(b.get("parent", "")), str(b.get("name", "")), _book=book), **notebook_tree(book)}


@app.get("/api/notebook/entries")
def notebook_entries(folder: str = "", q: str = "", kind: str = "", book: str = ""):
    if q.strip():
        return {"entries": _nb(notebook.search, q, folder, _book=book)}
    # Intent: a folder lists what it holds; the whole lab book (or one kind, such as protocols) lists everything.
    return {"entries": _nb(notebook.list_entries, folder, not folder, kind if kind in notebook.KINDS else "", _book=book)}


@app.get("/api/notebook/entry")
def notebook_entry(path: str, book: str = ""):
    return _nb(notebook.read, path, _book=book)


@app.post("/api/notebook/entry")
def notebook_create(request: Request, b: dict = Body(...), book: str = ""):
    _nb_guard(request)
    html = b.get("html")
    return _nb(notebook.create, str(b.get("folder", "")), str(b.get("title", "")), str(b.get("body", "")),
               html=None if html is None else str(html), kind=str(b.get("type") or "entry"), tags=b.get("tags") or [],
               source="everyome", _book=book)


@app.post("/api/notebook/entry/update")
def notebook_update(request: Request, b: dict = Body(...), book: str = ""):
    _nb_guard(request)
    html, body, base = b.get("html"), b.get("body"), b.get("base_version")
    return _nb(notebook.update, str(b.get("path", "")), html=None if html is None else str(html),
               body=None if body is None else str(body), title=b.get("title"), tags=b.get("tags"),
               base_version=int(base) if isinstance(base, int) or str(base or "").isdigit() else None, _book=book)


@app.post("/api/notebook/entry/move")
def notebook_move(request: Request, b: dict = Body(...), book: str = ""):
    _nb_guard(request)
    return _nb(notebook.move, str(b.get("path", "")), str(b.get("folder", "")), _book=book)


@app.post("/api/notebook/entry/copy")
def notebook_copy(request: Request, b: dict = Body(...), book: str = ""):
    """Copy an entry or protocol into a folder of any lab book (Copy to…)."""
    _nb_guard(request)
    return _nb(notebook.copy_to, str(b.get("path", "")), str(b.get("to_book") or ""), str(b.get("folder", "")), _book=book)


@app.post("/api/notebook/entry/delete")
def notebook_delete(request: Request, b: dict = Body(...), book: str = ""):
    _nb_guard(request)
    return _nb(notebook.delete, str(b.get("path", "")), _book=book)


@app.post("/api/notebook/folder/delete")
def notebook_delete_folder(request: Request, b: dict = Body(...), book: str = ""):
    _nb_guard(request)
    return _nb(notebook.delete_folder, str(b.get("path", "")), _book=book)


# Intent: deleted files wait in the Bin (core/notebook.py) until they are restored or deleted for good.
@app.get("/api/notebook/bin")
def notebook_bin(book: str = ""):
    return {"items": _nb(notebook.bin_list, _book=book)}


@app.post("/api/notebook/bin/restore")
def notebook_restore(request: Request, b: dict = Body(...), book: str = ""):
    _nb_guard(request)
    return _nb(notebook.restore, str(b.get("key", "")), _book=book)


@app.post("/api/notebook/bin/purge")
def notebook_purge(request: Request, b: dict = Body(...), book: str = ""):
    _nb_guard(request)
    # Intent: emptying the whole Bin must be asked for in so many words, never by a missing key.
    if not b.get("key") and b.get("all") is not True:
        raise HTTPException(400, "Say which file to delete for good, or ask to empty the Bin.")
    return {"deleted": _nb(notebook.purge, str(b.get("key") or ""), _book=book), "items": _nb(notebook.bin_list, _book=book)}


@app.get("/api/notebook/history")
def notebook_history(path: str, book: str = ""):
    return {"versions": _nb(notebook.history, path, _book=book)}


@app.post("/api/notebook/attach")
async def notebook_attach(request: Request, path: str, file: UploadFile = File(...), book: str = ""):
    _nb_guard(request)
    return _nb(notebook.attach, path, file.filename or "file", await file.read(), _book=book)


@app.get("/api/notebook/file")
def notebook_file(path: str, name: str, book: str = ""):
    return FileResponse(_nb(notebook.attachment_file, path, name, _book=book))


@app.get("/api/notebook/protocols")
def notebook_protocols(book: str = ""):
    return {"protocols": _nb(notebook.protocols, _book=book)}


@app.get("/api/notebook/protocol-block")
def notebook_protocol_block(path: str, book: str = ""):
    """A protocol as it is now, ready to go into an entry (a link plus a copy of the version used)."""
    return _nb(notebook.protocol_block, path, _book=book)


@app.post("/api/notebook/log")
def notebook_log(request: Request, b: dict = Body(...), book: str = ""):
    """Add a note to today's section of a project's daily log."""
    _nb_guard(request)
    html = b.get("html")
    return _nb(notebook.log_add, str(b.get("project", "")), str(b.get("text", "")),
               html=None if html is None else str(html), source="everyome", _book=book)


@app.post("/api/notebook/from-run")
def notebook_from_run(request: Request, b: dict = Body(...)):
    """File the open run's lab-book protocol (and methods draft) as a notebook entry, linked to the run."""
    _nb_guard(request)
    r = _need_run()
    proto = _record_text("protocol.md")
    if proto is None:
        raise HTTPException(400, "Build the record first.")
    methods = _record_text("methods_edited.md") or _record_text("methods.md")
    lines = proto.splitlines()
    title = str(b.get("title") or "").strip() or (lines[0].lstrip("# ").strip() if lines and lines[0].startswith("#") else r["id"])
    body = "\n".join(lines[1:] if lines and lines[0].startswith("#") else lines).strip()
    if methods and b.get("methods", True):
        body += "\n\n## Methods (draft)\n\n" + methods.strip()
    link = {"type": "run", "run": r["id"], "module": r.get("module"), "project": (S.project or {}).get("name"),
            "dir": r.get("dir"), "where": S.backend.label if S.backend else None}
    return _nb(notebook.create, str(b.get("folder", "")), title, body, tags=[r.get("module", "")], links=[link],
               source=f"everyome:{r.get('module', '')}")


# ------------------------------------------------------------------ Everyome Pocket (phones and iPads)
@app.get("/api/pocket/catalogue")
def pocket_catalogue():
    """What the phone app keeps for offline use: suites, picker rules, manuals, guides (also served by the Pocket server)."""
    return pocket.catalogue(S.suites, S.modules)


@app.get("/pocket")
def pocket_page():
    # Intent: the phone app, opened on this computer for a look (it keeps its own copy, in this browser).
    return FileResponse(STATIC / "pocket.html")


def _pocket_guard(request: Request):
    if request.headers.get("x-everyome") != "pocket":
        raise HTTPException(403, "Only Everyome's own page can change phone settings.")


def _pocket(fn, *a):
    try:
        return fn(*a)
    except (RuntimeError, OSError) as e:
        raise HTTPException(500, f"Could not set up the phone connection: {e}")


@app.get("/api/pocket/status")
def pocket_status():
    return _pocket(pocket.status)


@app.post("/api/pocket/enable")
def pocket_enable(request: Request, b: dict = Body(...)):
    _pocket_guard(request)
    return _pocket(pocket.set_enabled, S, bool(b.get("on")))


@app.post("/api/pocket/setup")
def pocket_setup(request: Request):
    _pocket_guard(request)
    if not pocket.enabled():
        raise HTTPException(400, "Turn on Phone and iPad first.")
    return _pocket(pocket.open_setup)


@app.post("/api/pocket/remove")
def pocket_remove(request: Request, b: dict = Body(...)):
    _pocket_guard(request)
    pocket.remove_device(str(b.get("id", "")))
    return pocket.status()


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
