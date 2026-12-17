"""Everyome in its own window (`everyome --window`) instead of a browser tab, for Linux, Windows, and Macs without the
Everyome Mac app. It uses pywebview (`pip install "everyome[window]"`), which shows the page in the system's own web
engine: WebKit on macOS, WebView2 on Windows, WebKitGTK (or Qt WebEngine) on Linux.

The window gives the page what a browser would, following the Mac app (apple/Mac/Sources/WebWindow.swift):
downloads with Save As, file pickers, print, confirm dialogs, pop-up windows (the protocol's Print), and links to
other sites in the system browser. pywebview does the first four itself (ALLOW_DOWNLOADS); SHIM below does the rest.
Created by Helen R Horkan PhD. GPL-3.0-or-later.
"""
from __future__ import annotations

import os
import platform
import sys
import webbrowser
from importlib.resources import files
from urllib.parse import urljoin, urlsplit

INSTALL_HINT = 'pip install "everyome[window]"'

# Intent: runs in every page the main window loads (after pywebview's own script). It sends clicks on links to other
# sites to the system browser, opens same-site links meant for a new tab in an Everyome pop-up window, and stands in
# for window.open, which pywebview doesn't support: the protocol's Print writes into a blank window and prints it.
SHIM = r"""
(function () {
  if (window.__everyomeWindow) return;
  window.__everyomeWindow = true;
  const api = () => window.pywebview && window.pywebview.api;
  const here = location.origin;
  const outside = u => /^(https?|mailto):/i.test(u.href) && u.origin !== here;
  document.addEventListener("click", e => {
    if (e.defaultPrevented || e.button > 1) return;
    const a = e.target.closest && e.target.closest("a[href]");
    if (!a || a.hasAttribute("download")) return;   // downloads: pywebview asks where to save
    const u = new URL(a.href, location.href);
    if (outside(u)) { e.preventDefault(); api().open_external(u.href); }
    else if (a.target === "_blank" && u.origin === here) { e.preventDefault(); api().open_popup(u.href); }
  });
  window.open = function (url) {
    const u = url ? new URL(url, location.href) : null;
    if (u && u.href !== "about:blank") {
      if (outside(u)) api().open_external(u.href); else api().open_popup(u.href);
      return null;
    }
    // Intent: a blank window the page writes into; shown (or printed) as its own Everyome window.
    let html = "", shown = false;
    const show = print => { if (!shown) { shown = true; api().show_html(html, !!print); } };
    return {
      document: { write: s => { html += s; }, writeln: s => { html += s + "\n"; }, open: () => { html = ""; },
                  close: () => setTimeout(() => show(false), 0) },
      focus() {}, blur() {}, close() { shown = true; },
      print() { show(true); },
      get closed() { return shown; },
    };
  };
})();
"""


def available() -> bool:
    """True if pywebview is installed (whether the system's web engine works shows only when the window opens)."""
    try:
        import webview  # noqa: F401
        return True
    except ImportError:
        return False


def _gui() -> str | None:
    # Intent: on Windows only WebView2 runs Everyome's page; without this pywebview could fall back to Internet Explorer.
    return "edgechromium" if platform.system() == "Windows" else None


class Api:
    """Called from SHIM in the page (pywebview runs these on its own thread)."""

    def __init__(self, home: str):
        self._home = home
        self._window = None   # the main window, set by run()

    def _from_everyome(self) -> bool:
        # Intent: only Everyome's own pages may use these, not another site shown in the window (Benchling sign-in).
        try:
            here = urlsplit(self._window.get_current_url() or "")
        except Exception:
            return False
        return (here.scheme, here.netloc) == tuple(urlsplit(self._home)[:2])

    def open_external(self, url: str):
        if urlsplit(url).scheme in ("http", "https", "mailto"):
            webbrowser.open(url)

    def open_popup(self, url: str):
        url = urljoin(self._home, url)
        if self._from_everyome() and urlsplit(url)[:2] == urlsplit(self._home)[:2]:
            _popup(url=url)

    def show_html(self, html: str, print_it: bool = False):
        if not self._from_everyome():
            return
        w = _popup(html=html)
        if print_it:
            # Intent: print once the page is in; pywebview makes window.print show the system's print dialog.
            w.events.loaded += lambda: w.evaluate_js("window.print()")


def _popup(url: str | None = None, html: str | None = None):
    import webview
    return webview.create_window("Everyome", url=url, html=html, width=900, height=760, text_select=True, zoomable=True)


def _mac_icon():
    # Intent: show Everyome's icon in the Dock instead of Python's rocket (macOS only; pywebview needs PyObjC there).
    try:
        import AppKit
        img = AppKit.NSImage.alloc().initWithContentsOfFile_(str(files("everyome") / "static" / "icon-512.png"))
        if img:
            AppKit.NSApplication.sharedApplication().setApplicationIconImage_(img)
    except Exception:
        pass


def _close_when(gone, windows):
    """Runs beside the window: when Everyome stops (Quit in the app), close its windows, as the Mac app does."""
    import time
    while not gone() and windows:  # Intent: stop watching once the user has closed every window.
        time.sleep(0.5)
    for w in list(windows):
        try:
            w.destroy()
        except Exception:
            pass


def run(url: str, gone=None) -> str | None:
    """Show Everyome at url in its own window until the window is closed, or until gone() is true (the server has
    stopped). Returns None when it was shown, or a plain sentence saying why it couldn't be (then the caller opens the
    browser instead)."""
    try:
        import webview
    except ImportError:
        return f"Everyome's own window needs pywebview ({INSTALL_HINT})."
    webview.settings["ALLOW_DOWNLOADS"] = True                   # Save As for exports and run files
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True    # target=_blank links to other sites
    api = Api(url)
    try:
        api._window = webview.create_window("Everyome", url=url, js_api=api, width=1280, height=860,
                                           min_size=(640, 480), text_select=True, zoomable=True)
        api._window.events.loaded += lambda: api._window.evaluate_js(SHIM)
        if sys.platform == "darwin":
            _mac_icon()
        # Intent: keep the page's saved settings (theme, last view) between windows, as a browser does.
        webview.start(_close_when if gone else None, (gone, webview.windows) if gone else None, gui=_gui(), private_mode=False, storage_path=os.path.expanduser("~/.everyome/window"),
                      icon=str(files("everyome") / "static" / "icon-512.png"))
    except Exception as e:  # Intent: no web engine (no WebView2, no WebKitGTK); pywebview raises various types.
        return f"Everyome's own window couldn't open ({e or type(e).__name__}). {engine_hint()}"
    return None


def engine_hint() -> str:
    """What to install for the window's web engine on this system."""
    s = platform.system()
    if s == "Windows":
        return "It needs Microsoft Edge WebView2 (https://developer.microsoft.com/microsoft-edge/webview2/)."
    if s == "Linux":
        return ('In Everyome\'s Python environment, run: pip install "pywebview[qt]" (Qt WebEngine, no administrator '
                "rights needed). See docs/INSTALL.md for the WebKitGTK alternative.")
    return ""
