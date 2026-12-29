"""Everyome Pocket: the lab book, manuals and analysis picker on a phone or iPad, kept in step with this Mac.

The phone runs a web app (added to its Home Screen) that keeps its own copy of the lab book and works offline. When it
is on the same Wi-Fi as this computer it syncs both ways, straight to this computer: nothing goes through anyone
else's servers. Analyses themselves stay on the computer.

Off unless the user turns it on in Settings. Then two small servers run beside the app:

  https://<this-mac>.local:8778   the web app and the sync API. The sync API needs a device token, which a phone gets
                                  once by typing a 6-digit code shown on the Mac (10 minutes, single use).
  http://<this-mac>.local:8779    setup only, while "Add a phone or iPad" is open on the Mac (15 minutes): the
                                  certificate the phone needs to trust, and what to do with it.

HTTPS is needed because phones only run offline web apps from secure pages. Everyome makes its own small certificate
authority with openssl, limited (nameConstraints) to .local names and private network addresses, so even if its key
leaked it could not vouch for any real website. Its files live in ~/.everyome/pocket (key readable by this user only).
Device tokens are stored as hashes; a phone can be removed at any time in Settings.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import plistlib
import re
import secrets
import socket
import ssl
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from . import notebook, qr, suites

HOME = Path(os.environ.get("EVERYOME_POCKET_DIR") or Path.home() / ".everyome" / "pocket")
PORT, SETUP_PORT = 8778, 8779
STATIC = Path(__file__).resolve().parents[1] / "static"
CODE_MINUTES, SETUP_MINUTES, MAX_TRIES = 15, 15, 5
# Intent: started by the signed Everyome Mac app (apple/Mac), which listens on PORT and SETUP_PORT itself and passes
# connections on; then these servers stay on 127.0.0.1, at the ports + 10000, out of the firewall's way.
BEHIND_APP = os.environ.get("EVERYOME_POCKET_BEHIND_APP") == "1"
INNER_OFFSET = 10000
CERT_SCHEME = 2  # Intent: bump to make every Mac remake its certificates (2: RSA keys, which every openssl writes alike).
SETTINGS = HOME / "settings.json"
DEVICES = HOME / "devices.json"


# ------------------------------------------------------------------ the catalogue the phone keeps
def catalogue(cat: dict, modules: dict) -> dict:
    """Everything the phone needs to show suites, the analysis picker, manuals, guides and playgrounds offline.
    Only modules shipped with Everyome: their manuals are part of the open-source app."""
    mods = {k: m for k, m in modules.items() if m.source == "everyome"}
    manuals, guides = {}, {}
    for m in mods.values():
        if m.learn.get("manual"):
            manuals[m.id] = (m.dir / m.learn["manual"]).read_text()
        if m.learn.get("guides"):
            guides[m.id] = {k: (m.dir / f).read_text() for k, f in m.learn["guides"].items()}
    # Intent: the picker's rules (which data types and aims fit which tools) go too, so suggestions work offline.
    rules = {k: [{"id": x["id"], "label": x["label"], "tools": list(x["tools"])} for x in cat[k]] for k in ("data_types", "aims")}
    return {"modules": [m.as_dict() for m in mods.values()], "suites": suites.public(cat, mods), "rules": rules,
            "manuals": manuals, "guides": guides}


def playground_script(modules: dict, mid: str, n: int) -> str:
    m = modules.get(mid)
    scripts = (m.learn.get("playground") or {}).get("scripts", []) if m and m.source == "everyome" else []
    if not 0 <= n < len(scripts):
        raise HTTPException(404, "No such playground script.")
    return (m.dir / scripts[n]).read_text()


# ------------------------------------------------------------------ settings and paired devices
def _read(p: Path, default):
    try:
        return json.loads(p.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _save(p: Path, data):
    HOME.mkdir(parents=True, exist_ok=True)
    os.chmod(HOME, 0o700)
    tmp = p.with_name(p.name + ".saving")
    tmp.write_text(json.dumps(data, indent=1))
    os.chmod(tmp, 0o600)
    tmp.replace(p)


def enabled() -> bool:
    return bool(_read(SETTINGS, {}).get("enabled"))


def _hash_token(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def devices() -> list[dict]:
    """Paired phones and iPads, without their token hashes."""
    return [{k: v for k, v in d.items() if k != "token"} for d in _read(DEVICES, [])]


def remove_device(dev_id: str):
    _save(DEVICES, [d for d in _read(DEVICES, []) if d["id"] != dev_id])


_LOCK = threading.Lock()
_CODE: dict = {}  # Intent: the one pairing code that is open now, kept in memory only.


def new_code() -> dict:
    with _LOCK:
        _CODE.clear()
        _CODE.update(code=f"{secrets.randbelow(10**6):06d}", until=time.time() + CODE_MINUTES * 60, tries=0)
        return {"code": _CODE["code"], "minutes": CODE_MINUTES}


def pair(code: str, name: str) -> dict:
    """Swap a pairing code for a device token (shown to the phone once; only its hash is kept)."""
    with _LOCK:
        if not _CODE or time.time() > _CODE["until"]:
            raise HTTPException(400, "No pairing code is open. On the Mac, choose Add a phone or iPad in Settings.")
        _CODE["tries"] += 1
        if not hmac.compare_digest(str(code).strip(), _CODE["code"]):
            if _CODE["tries"] >= MAX_TRIES:
                _CODE.clear()
                raise HTTPException(400, "Too many wrong codes. Make a new code on the Mac.")
            raise HTTPException(400, "That code isn't right. Check the code on the Mac.")
        _CODE.clear()
    token = secrets.token_urlsafe(32)
    dev = {"id": uuid.uuid4().hex[:12], "name": (str(name).strip() or "Phone")[:60], "paired": time.strftime("%Y-%m-%d %H:%M"),
           "last_seen": "", "token": _hash_token(token)}
    _save(DEVICES, _read(DEVICES, []) + [dev])
    return {"token": token, "device": {k: v for k, v in dev.items() if k != "token"}}


def _device(request: Request) -> dict:
    auth = request.headers.get("authorization", "")
    token = auth[7:] if auth.lower().startswith("bearer ") else ""
    if token:
        h = _hash_token(token)
        devs = _read(DEVICES, [])
        for d in devs:
            if hmac.compare_digest(d["token"], h):
                now = time.strftime("%Y-%m-%d %H:%M")
                if d.get("last_seen") != now:
                    d["last_seen"] = now
                    _save(DEVICES, devs)
                return d
    raise HTTPException(401, "This phone isn't paired with this Mac (or was removed). Pair it again in Settings.")


# ------------------------------------------------------------------ the certificate (own small CA, openssl)
def hostname() -> str:
    """This Mac's Bonjour name (Helens-MacBook.local): it stays the same when the network address changes."""
    try:
        n = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        n = ""
    n = n or socket.gethostname().split(".")[0]
    return f"{n}.local"


def lan_ips() -> list[str]:
    """This Mac's private addresses on Wi-Fi or Ethernet (not a VPN's, which phones on the Wi-Fi can't reach)."""
    try:
        out = subprocess.run(["ifconfig"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    ips, iface = [], ""
    for line in out.splitlines():
        if line and not line[0].isspace():
            iface = line.split(":")[0]
        elif line.strip().startswith("inet ") and iface.startswith(("en", "bridge", "eth", "wlan")):
            ip = line.split()[1]
            if _private(ip) and not ip.startswith("127."):
                ips.append(ip)
    return ips


def lan_ip() -> str:
    """The address other devices on this network reach this Mac at ("" if not on a network)."""
    ips = lan_ips()
    if ips:
        return ips[0]
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # Intent: picks the outgoing interface; nothing is sent.
        return s.getsockname()[0]
    except OSError:
        return ""
    finally:
        s.close()


_LAN_NETS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")  # Intent: the same ranges the CA's nameConstraints allow.


def _private(ip: str) -> bool:
    """A home or lab network address the CA may vouch for (not link-local 169.254.x, VPN tunnels or loopback)."""
    import ipaddress
    try:
        a = ipaddress.ip_address(ip)
        return any(a in ipaddress.ip_network(n) for n in _LAN_NETS)
    except ValueError:
        return False


def firewall_blocks() -> bool:
    """True if the macOS firewall is set to block incoming connections to this Python (so phones can't reach it)."""
    fw = "/usr/libexec/ApplicationFirewall/socketfilterfw"
    if not Path(fw).exists():
        return False
    try:
        run = lambda *a: subprocess.run([fw, *a], capture_output=True, text=True, timeout=5).stdout  # noqa: E731
        if "enabled" not in run("--getglobalstate"):
            return False
        if "enabled" in run("--getblockall").lower():
            return True
        return "is blocked" in run("--getappblocked", os.path.realpath(sys.executable))
    except (OSError, subprocess.SubprocessError):
        return False


def _openssl(*args: str):
    # Intent: never wait for typed input (a bad argument would otherwise hang until the timeout), and stop Git for
    # Windows' openssl from rewriting arguments that start with "/" (the -subj names) as file paths.
    env = {**os.environ, "MSYS_NO_PATHCONV": "1", "MSYS2_ARG_CONV_EXCL": "*"}
    r = subprocess.run(["openssl", *args], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, env=env)
    if r.returncode:
        raise RuntimeError("openssl: " + (r.stderr.strip().splitlines() or ["failed"])[-1])


def _cn(text: str) -> str:
    """A certificate's common name, cut to the 64 characters X.509 allows. Only a label: phones check the name and
    addresses in subjectAltName, which have no such limit (a long Mac name broke openssl here)."""
    return text[:64]


def certs() -> dict:
    """The CA and this Mac's certificate, made the first time and renewed when the name or address changes."""
    HOME.mkdir(parents=True, exist_ok=True)
    os.chmod(HOME, 0o700)
    ca_key, ca, key, crt, info = HOME / "ca.key", HOME / "ca.pem", HOME / "server.key", HOME / "server.pem", HOME / "server.json"
    host, ip = hostname(), lan_ip()
    # Intent: macOS's own openssl (LibreSSL, used when Everyome starts from the Dock) wrote EC keys with explicit curve
    # parameters, which phones reject; certificates from before CERT_SCHEME 2 are made again.
    scheme = HOME / "ca.json"
    if _read(scheme, {}).get("scheme") != CERT_SCHEME:
        for f in (ca_key, ca, key, crt, info, HOME / "ca.srl"):
            f.unlink(missing_ok=True)
    if not (ca_key.exists() and ca.exists()):
        _openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(ca_key),
                 "-out", str(ca), "-days", "3650", "-subj", f"/CN={_cn('Everyome Pocket on ' + host)}/O=Everyome (this Mac only)",
                 "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
                 "-addext", "keyUsage=critical,keyCertSign,cRLSign",
                 # Intent: this CA can only vouch for .local names and private network addresses, never a real website.
                 "-addext", "nameConstraints=critical,permitted;DNS:local,permitted;IP:10.0.0.0/255.0.0.0,"
                            "permitted;IP:172.16.0.0/255.240.0.0,permitted;IP:192.168.0.0/255.255.0.0")
        os.chmod(ca_key, 0o600)
        _save(scheme, {"scheme": CERT_SCHEME})
    # Intent: only addresses the CA may vouch for (private ranges); phones use the .local name or one of these.
    names = {"host": host, "ips": sorted({*lan_ips(), *([ip] if _private(ip) and not ip.startswith("127.") else [])})}
    old = _read(info, {})
    fresh = crt.exists() and old.get("host") == host and set(names["ips"]) <= set(old.get("ips", [])) \
        and time.time() < old.get("until", 0) - 30 * 86400
    if not fresh:
        csr, ext = HOME / "server.csr", HOME / "server.ext"
        _openssl("req", "-new", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key),
                 "-out", str(csr), "-subj", f"/CN={_cn(host)}")
        san = ",".join([f"DNS:{host}", *[f"IP:{x}" for x in names["ips"]]])
        ext.write_text(f"subjectAltName={san}\nextendedKeyUsage=serverAuth\nkeyUsage=critical,digitalSignature\n"
                       "basicConstraints=critical,CA:FALSE\n")
        # Intent: under 398 days, the most phones accept for a server certificate.
        _openssl("x509", "-req", "-in", str(csr), "-CA", str(ca), "-CAkey", str(ca_key), "-CAcreateserial",
                 "-days", "397", "-sha256", "-out", str(crt), "-extfile", str(ext))
        os.chmod(key, 0o600)
        csr.unlink(missing_ok=True)
        _save(info, {**names, "until": time.time() + 397 * 86400})
    der = ssl.PEM_cert_to_DER_cert(ca.read_text())
    fp = hashlib.sha256(der).hexdigest().upper()
    # Intent: the server sends its certificate and the CA's, so the phone app can check the CA against the QR code.
    chain = HOME / "server-chain.pem"
    want = crt.read_text() + ca.read_text()
    if not chain.exists() or chain.read_text() != want:
        chain.write_text(want)
    return {"ca": ca, "key": key, "crt": crt, "chain": chain, "host": host, "ip": ip, "ca_der": der, "fp_hex": fp.lower(),
            "fingerprint": " ".join(fp[i:i + 2] for i in range(0, len(fp), 2))}


def mobileconfig(der: bytes, host: str) -> bytes:
    """An iPhone/iPad configuration profile that installs the CA (the phone still asks before trusting it)."""
    uid = str(uuid.uuid5(uuid.NAMESPACE_DNS, hashlib.sha256(der).hexdigest() + ".everyome"))
    cert = {"PayloadType": "com.apple.security.root", "PayloadVersion": 1, "PayloadIdentifier": f"org.everyome.pocket.ca.{uid}",
            "PayloadUUID": str(uuid.uuid5(uuid.NAMESPACE_URL, uid)), "PayloadDisplayName": "Everyome Pocket certificate",
            "PayloadContent": der}
    return plistlib.dumps({"PayloadType": "Configuration", "PayloadVersion": 1, "PayloadIdentifier": f"org.everyome.pocket.{uid}",
                           "PayloadUUID": uid, "PayloadDisplayName": f"Everyome Pocket ({host})",
                           "PayloadDescription": f"Lets this device open Everyome on {host} securely. It works only for "
                                                 ".local names and home or lab network addresses.",
                           "PayloadOrganization": "Everyome", "PayloadContent": [cert]})


# ------------------------------------------------------------------ the web app and sync API (HTTPS, 8778)
def _nb(fn, *a, **k):
    try:
        return fn(*a, **k)
    except notebook.NotebookError as e:
        raise HTTPException(400, str(e))


def _shared_get(book: str, doc_id: str) -> dict:
    with notebook.using(book):
        return notebook.sync_get(doc_id)


def make_app(state) -> FastAPI:
    """The server phones talk to. Only the pocket web app, the catalogue and the sync API: none of the analysis API."""
    app = FastAPI(title="Everyome Pocket", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def no_store(request: Request, call_next):
        resp = await call_next(request)
        resp.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
        return resp

    @app.get("/api/health")
    def health():
        return {"name": "Everyome Pocket", "ok": True, "host": hostname()}

    @app.get("/api/pocket/catalogue")
    def cat():
        return catalogue(state.suites, state.modules)

    @app.get("/api/modules/{mid}/playground/{n}")
    def pg(mid: str, n: int):
        return Response(playground_script(state.modules, mid, n), media_type="text/javascript")

    @app.post("/api/sync/pair")
    def sync_pair(b: dict = Body(...)):
        return pair(str(b.get("code", "")), str(b.get("name", "")))

    @app.get("/api/sync/hello")
    def hello(request: Request):
        d = _device(request)
        return {"device": d["name"], "host": hostname()}

    @app.get("/api/sync/manifest")
    def manifest(request: Request):
        _device(request)
        # Intent: shared lab books come along to be read on the phone (view only); see notebook.sync_shared.
        return {**_nb(notebook.sync_manifest), "shared": _nb(notebook.sync_shared)}

    @app.get("/api/sync/doc")
    def get_doc(request: Request, id: str, book: str = ""):
        _device(request)
        if book:
            # Intent: only reading goes to a shared lab book; every route that writes works on the phone's own lab book.
            return _nb(_shared_get, book, id)
        return _nb(notebook.sync_get, id)

    @app.post("/api/sync/doc")
    def put_doc(request: Request, b: dict = Body(...)):
        d = _device(request)
        return _nb(notebook.sync_put, str(b.get("id", "")), str(b.get("path", "")), b.get("meta") or {},
                   str(b.get("html", "")), str(b.get("base") or ""), author=f"{notebook._user()} ({d['name']})")

    @app.post("/api/sync/delete")
    def delete_doc(request: Request, b: dict = Body(...)):
        d = _device(request)
        return _nb(notebook.sync_delete, str(b.get("id", "")), author=f"{notebook._user()} ({d['name']})")

    @app.post("/api/sync/delete-folder")
    def delete_folder(request: Request, b: dict = Body(...)):
        d = _device(request)
        return _nb(notebook.sync_delete_folder, str(b.get("path", "")), author=f"{notebook._user()} ({d['name']})")

    @app.post("/api/sync/log")
    def log(request: Request, b: dict = Body(...)):
        d = _device(request)
        when = b.get("when")
        return _nb(notebook.log_add, str(b.get("project", "")), html=str(b.get("html", "")),
                   author=f"{notebook._user()} ({d['name']})", when=time.localtime(float(when)) if when else None)

    @app.post("/api/sync/folder")
    def folder(request: Request, b: dict = Body(...)):
        _device(request)
        return {"path": _nb(notebook.sync_folder, str(b.get("path", "")))}

    @app.post("/api/sync/file")
    async def put_file(request: Request, id: str, name: str):
        _device(request)
        return _nb(notebook.sync_file_put, id, name, await request.body())

    @app.get("/api/sync/file")
    def get_file(request: Request, id: str, name: str):
        _device(request)
        return FileResponse(_nb(notebook.sync_file, id, name))

    @app.get("/")
    def home():
        return FileResponse(STATIC / "pocket.html")

    @app.get("/pocket.webmanifest")
    def manifest(pair: str = ""):
        # Intent: added to the Home Screen from a page opened by the QR code, the app starts with the pairing code.
        m = json.loads((STATIC / "pocket.webmanifest").read_text())
        if re.fullmatch(r"\d{6}", pair):
            m["start_url"] = f"/?pair={pair}"
        return Response(json.dumps(m), media_type="application/manifest+json")

    @app.get("/sw.js")
    def sw():
        # Intent: the service worker controls the whole site, so it is served from the top.
        return FileResponse(STATIC / "pocket-sw.js", media_type="text/javascript")

    app.mount("/", StaticFiles(directory=STATIC), name="static")
    return app


# ------------------------------------------------------------------ the setup page (plain HTTP, 8779, 15 minutes)
def setup_page(c: dict, code: str = "") -> str:
    code = code if re.fullmatch(r"\d{6}", code or "") else ""
    url = f"https://{c['host']}:{PORT}/" + (f"?pair={code}" if code else "")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Set up Everyome Pocket</title><style>body{{font:17px/1.5 -apple-system,Georgia,serif;max-width:640px;margin:1.5em auto;padding:0 1em;color:#1c1620;background:#fbf7ef}}
h1{{font-size:1.45em}}h2{{font-size:1.15em;margin-top:1.4em}}a.btn{{display:inline-block;background:#6e1b2b;color:#fff;padding:.65em 1.1em;border-radius:10px;text-decoration:none;margin:.3em 0;font-weight:600}}
code{{word-break:break-all;font-size:.8em}}li{{margin:.45em 0}}.small{{font-size:.85em;color:#5a5260}}</style></head><body>
<h1>Put Everyome on this phone or iPad</h1>
<p>Your lab book, manuals and the analysis picker, kept in step with Everyome on your computer, straight between the two.</p>
<h2>1. Trust your computer <span class="small">(once)</span></h2>
<p><b>iPhone or iPad:</b></p>
<ol><li><a class="btn" href="/everyome.mobileconfig">Download the certificate</a> and tap <b>Allow</b>.</li>
<li>Open <b>Settings</b>, tap <b>Profile Downloaded</b> near the top, then <b>Install</b>.</li>
<li>In <b>Settings → General → About → Certificate Trust Settings</b>, switch on <b>Everyome Pocket</b>.</li></ol>
<p><b>Android:</b> <a class="btn" href="/everyome-ca.crt">Download the certificate</a>, then <b>Settings → Security → Encryption &amp; credentials →
Install a certificate → CA certificate</b>.</p>
<h2>2. Open Everyome and add it to your Home Screen</h2>
<p><a class="btn" href="{url}">Open Everyome</a></p>
<p>Then tap <b>Share → Add to Home Screen</b> (Android: menu → <b>Install app</b>) and open Everyome from your Home Screen.
{"It pairs itself with your computer." if code else "Then type the 6-digit code shown on your computer."}</p>
<p class="small">If it says the connection isn't private, step 1 isn't finished. The certificate can only vouch for <code>.local</code> names and
home or lab network addresses, never for a real website. To check it's yours, compare its SHA-256 fingerprint (iPhone: tap the profile, then
More Details) with the one in Everyome's Settings on the computer:<br><code>{c['fingerprint']}</code></p>
<p class="small">Everyome was created by Helen R Horkan PhD. Please cite it when you use it.</p>
</body></html>"""


def make_setup_app() -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/", response_class=HTMLResponse)
    def index(c: str = ""):
        return setup_page(certs(), c)

    @app.get("/everyome.mobileconfig")
    def profile():
        c = certs()
        return Response(mobileconfig(c["ca_der"], c["host"]), media_type="application/x-apple-aspen-config",
                        headers={"Content-Disposition": 'attachment; filename="everyome.mobileconfig"'})

    @app.get("/everyome-ca.crt")
    def crt():
        return Response(certs()["ca_der"], media_type="application/x-x509-ca-cert",
                        headers={"Content-Disposition": 'attachment; filename="everyome-ca.crt"'})

    return app


# ------------------------------------------------------------------ running the two servers
class _Runner:
    """A uvicorn server in a background thread that can be started and stopped from the app."""

    def __init__(self):
        self.server, self.thread, self.error = None, None, ""

    @property
    def running(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def start(self, app, port: int, **ssl_files):
        import uvicorn
        if self.running:
            return
        # Intent: other devices on the network can reach these two servers (directly, or through the Mac app's relay);
        # the main app stays on localhost.
        host, port = ("127.0.0.1", port + INNER_OFFSET) if BEHIND_APP else ("0.0.0.0", port)
        self.server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="warning", **ssl_files))
        self.error = ""

        def run():
            try:
                self.server.run()
            except SystemExit:  # Intent: uvicorn exits when it can't listen, almost always because the port is taken.
                self.error = f"Port {port} is already in use, perhaps by another copy of Everyome. Quit it, then try again."
            except OSError as e:
                self.error = f"Could not listen on port {port}: {e.strerror or e}"
        self.thread = threading.Thread(target=run, name=f"everyome-pocket-{port}", daemon=True)
        self.thread.start()
        time.sleep(0.3)

    def stop(self):
        if self.server:
            self.server.should_exit = True
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(timeout=5)  # Intent: Settings shows the true state straight after switching off.
        self.server = None


SYNC, SETUP = _Runner(), _Runner()
_SETUP_TIMER: list = []


def start(state):
    """Start the HTTPS server for phones (if Pocket is on)."""
    c = certs()
    SYNC.start(make_app(state), PORT, ssl_keyfile=str(c["key"]), ssl_certfile=str(c["chain"]))


def set_enabled(state, on: bool) -> dict:
    _save(SETTINGS, {**_read(SETTINGS, {}), "enabled": bool(on)})
    if on:
        start(state)
    else:
        SYNC.stop()
        SETUP.stop()
    return status()


def open_setup() -> dict:
    """Open the setup page for 15 minutes and make a pairing code."""
    SETUP.start(make_setup_app(), SETUP_PORT)
    for t in _SETUP_TIMER:
        t.cancel()
    _SETUP_TIMER[:] = [threading.Timer(SETUP_MINUTES * 60, SETUP.stop)]
    _SETUP_TIMER[0].daemon = True
    _SETUP_TIMER[0].start()
    code = new_code()
    # Intent: the phone's camera opens the setup page from the QR code; the code rides along, so nothing is typed.
    # The numbered address is used for this first visit (it works even where .local names don't); the app itself
    # uses the .local name, which stays the same when the address changes.
    ip = lan_ip()
    link = f"http://{ip or hostname()}:{SETUP_PORT}/?c={code['code']}"
    app_link = app_pair_link(code["code"])
    return {**status(), **code, "setup_url": f"http://{hostname()}:{SETUP_PORT}", "qr_url": link, "qr": qr.svg(link, scale=5),
            "app_link": app_link, "app_qr": qr.svg(app_link, scale=5)}


def app_pair_link(code: str) -> str:
    """The link the Everyome Pocket app opens (QR code or Camera): where this Mac is, the pairing code, and the
    fingerprint of its CA, which the app pins instead of asking the user to trust a certificate."""
    from urllib.parse import urlencode
    c = certs()
    return "everyome://pair?" + urlencode({"h": c["host"], "i": c["ip"], "p": PORT, "c": code, "f": c["fp_hex"]})


def status() -> dict:
    on = enabled()
    out = {"enabled": on, "running": SYNC.running, "error": SYNC.error, "devices": devices(), "setup_open": SETUP.running,
           "firewall_blocks": on and not BEHIND_APP and firewall_blocks(), "python": os.path.realpath(sys.executable),
           "behind_app": BEHIND_APP}
    if on:
        c = certs()
        out.update(host=c["host"], ip=c["ip"], url=f"https://{c['host']}:{PORT}", ip_url=f"https://{c['ip']}:{PORT}" if c["ip"] else "",
                   fingerprint=c["fingerprint"])
    return out
