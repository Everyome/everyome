"""Start Everyome: `everyome` (or `python -m everyome`) opens the app in your browser; `everyome --window` opens it in
its own window (everyome/window.py, needs the `window` extra)."""
import argparse
import json
import os
import sys
import threading
import time
import urllib.request
import webbrowser

import uvicorn


def already_running(url: str) -> bool:
    """True if Everyome already answers at this address."""
    try:
        with urllib.request.urlopen(f"{url}/api/health", timeout=1) as r:
            return json.load(r).get("name") == "Everyome"
    except (OSError, ValueError):
        return False


def ask_quit(url: str) -> None:
    """Stop Everyome as Quit in the app does (closes cluster tunnels first; jobs on the cluster keep running)."""
    req = urllib.request.Request(f"{url}/api/quit", data=b"", method="POST", headers={"x-everyome": "quit"})
    try:
        urllib.request.urlopen(req, timeout=3).close()
    except OSError:
        pass


def wait_until_up(url: str, thread: threading.Thread, seconds: float = 30) -> bool:
    """Wait for the server started in `thread` to answer (False if it stopped or never answered)."""
    end = time.monotonic() + seconds
    while time.monotonic() < end and thread.is_alive():
        if already_running(url):
            return True
        time.sleep(0.2)
    return False


def show_window(url: str, server: threading.Thread | None = None) -> bool:
    """Open Everyome's own window and wait until it is closed (or the server in `server` stops). False (with a
    message) if it couldn't open."""
    from everyome import window
    problem = window.run(url, (lambda: not server.is_alive()) if server else None)
    if problem:
        print(problem + " Opening Everyome in your browser instead.")
    return problem is None


def _log_when_windowless() -> None:
    """Started with no console (Windows pythonw.exe, as the Start menu icon does): send messages to the same log file
    the Mac app uses, ~/.everyome/logs/app.log, instead of nowhere (and so uvicorn doesn't fail on a missing stream)."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    from pathlib import Path
    log = Path.home() / ".everyome" / "logs" / "app.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    f = open(log, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or f
    sys.stderr = sys.stderr or f


def _utf8_on_windows() -> None:
    """Windows reads and writes text as cp1252 unless Python runs in UTF-8 mode, which breaks manuals, guides and lab
    book entries with characters outside it. Start again in UTF-8 mode (and pass it on to anything Everyome starts)."""
    if os.name != "nt" or sys.flags.utf8_mode:
        return
    import subprocess
    os.environ["PYTHONUTF8"] = "1"
    raise SystemExit(subprocess.call([sys.executable, "-X", "utf8", "-m", "everyome", *sys.argv[1:]]))


def main():
    _utf8_on_windows()
    ap = argparse.ArgumentParser(description="Everyome: every -ome, for everyone")
    ap.add_argument("--port", type=int, default=8777)
    ap.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    ap.add_argument("--window", action="store_true",
                    help='open Everyome in its own window instead of the browser (needs: pip install "everyome[window]")')
    ap.add_argument("--shortcut", action="store_true",
                    help="add an Everyome icon (Applications on macOS; the app menu and desktop on Linux), then stop")
    ap.add_argument("--remove-shortcut", action="store_true", help="remove the icon --shortcut added, then stop")
    a = ap.parse_args()
    _log_when_windowless()
    if a.shortcut or a.remove_shortcut:
        from everyome.core import shortcut
        for line in (shortcut.create() if a.shortcut else shortcut.remove()):
            print(line)
        return
    url = f"http://127.0.0.1:{a.port}"
    if already_running(url):
        # Intent: a second click on the icon just brings Everyome back up in the browser.
        print(f"Everyome is already running at {url}")
        # Intent: a window onto an Everyome started elsewhere only closes; it doesn't stop that Everyome.
        if not a.no_browser and not (a.window and show_window(url)):
            webbrowser.open(url)
        return
    try:
        import setproctitle
        from everyome.core.slurm import proc_name
        # Intent: the app's process name says who started it, with the same prefix as job names (core/slurm.py).
        setproctitle.setproctitle(proc_name(os.environ.get("USER") or os.environ.get("USERNAME") or "user", "everyome_app"))
    except ImportError:
        pass
    if not a.no_browser and not a.window:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    print(f"Everyome is running at {url}  (press Ctrl+C, or Quit in the app, to stop it)")
    from everyome.core import server
    # Intent: listen on localhost only; the app is for this computer's user. Quit in the app stops this server.
    srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=a.port, log_level="warning",
                                        timeout_graceful_shutdown=5))
    from everyome.core import pocket

    def stop():
        pocket.SYNC.stop()
        pocket.SETUP.stop()
        srv.should_exit = True
    server.QUIT = stop
    if pocket.enabled():
        # Intent: phones and iPads paired with this computer can sync whenever Everyome is open.
        try:
            pocket.start(server.S)
            print(f"Phones and iPads can sync at https://{pocket.hostname()}:{pocket.PORT}")
        except (RuntimeError, OSError) as e:
            print(f"Phones and iPads can't sync: {e}")
    if not a.window or a.no_browser:
        srv.run()
        return
    # Intent: the window must own the main thread (macOS requires it), so the server runs beside it.
    t = threading.Thread(target=srv.run, name="everyome-server", daemon=True)
    t.start()
    try:
        if not wait_until_up(url, t):
            print("Everyome didn't start; see the messages above.")
            return
        if show_window(url, t):
            if pocket.enabled():
                # Intent: as in the Mac app, closing the window keeps Everyome running so paired phones can sync.
                print("The window is closed; Everyome keeps running so phones and iPads can sync. "
                      f"Open it again with `everyome --window` (or at {url}); Quit in the app stops it.")
            else:
                ask_quit(url)
                t.join(10)
                if t.is_alive():
                    stop()  # Intent: Quit didn't get through; stop the server directly.
        else:
            webbrowser.open(url)
        while t.is_alive():
            t.join(0.5)
    except KeyboardInterrupt:
        stop()
        t.join(10)


if __name__ == "__main__":
    main()
