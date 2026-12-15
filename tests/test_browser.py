"""The app's screens in a real (headless) browser: every page opens without errors, and dialogs open once and close.

Runs the real app on a free port with its own home folder, connects to the demo cluster and clicks through as a
person would. Needs Playwright and its Chromium (`pip install -e ".[browser]"`, then `playwright install chromium`);
skipped without them.
"""
import os
import socket
import subprocess
import sys
import time
import urllib.request
import uuid

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

SETTINGS = "Inputs and settings"


def _start_app(home):
    """The real app on a free port with its own home folder, as `everyome` starts it."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    env = dict(os.environ, HOME=str(home))
    p = subprocess.Popen([sys.executable, "-m", "everyome", "--no-browser", "--port", str(port)], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    url = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            urllib.request.urlopen(url, timeout=1); break
        except OSError:
            time.sleep(0.5)
    else:
        p.kill(); raise AssertionError("the app did not start:\n" + p.stdout.read())
    return p, url


def _stop_app(p):
    p.terminate()
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:  # Intent: a demo job or session may still be winding down; don't hang the suite.
        p.kill(); p.wait(10)


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    p, url = _start_app(tmp_path_factory.mktemp("home"))
    yield url
    _stop_app(p)


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except Exception as e:  # Intent: Playwright installed but its browser not downloaded yet.
            pytest.skip(f"Chromium for Playwright is not installed ({e.__class__.__name__}); run: playwright install chromium")
        yield b
        b.close()


@pytest.fixture()
def page(app, browser):
    """A fresh tab on the app, connected to the demo cluster with a project; collects any JavaScript errors."""
    ctx = browser.new_context(base_url=app)
    pg = ctx.new_page()
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(f"page error: {e}"))
    pg.on("console", lambda m: pg.errors.append(f"console: {m.text}") if m.type == "error" else None)
    # Intent: a project of its own per test; connecting again closes the open project.
    for url, body in (("/api/connect", {"mode": "demo"}), ("/api/project/create", {"name": f"browser {uuid.uuid4().hex[:8]}"})):
        r = ctx.request.post(url, data=body)
        assert r.ok, r.text()
    pg.goto("/")
    pg.wait_for_selector("#page h1")
    yield pg
    ctx.close()


def title(pg):
    return pg.locator("#page h1").inner_text()


def area(pg, label):
    """Switch area with the top bar (Home, Lab book, Analysis, Settings) and wait for its page."""
    pg.locator("#areas button").filter(has_text=label).click()
    pg.locator("#areas button[aria-current=page]").filter(has_text=label).wait_for()
    pg.wait_for_selector("#page h1")


def side(pg, label):
    """Click a step in the left-hand list, as a person would, and wait for its page to be drawn."""
    if pg.locator("body[data-area=analysis]").count() == 0:
        area(pg, "Analysis")  # Intent: analysis steps live in the Analysis area's sidebar.
    pg.locator("#side button").filter(has_text=label).first.click()
    pg.locator("#side button[aria-current=page]").filter(has_text=label).wait_for()
    pg.wait_for_selector("#page h1")


def start_run(pg, module_id):
    side(pg, "Choose an analysis")
    pg.locator(f"[data-pick='{module_id}']").click()
    pg.wait_for_function("t => document.querySelector('#page h1')?.textContent === t", arg=SETTINGS)


def dialogs(pg):
    return pg.locator(".modal").count()


def test_every_module_page_opens_without_errors(page):
    modules = page.request.get("/api/modules").json()["modules"]
    assert len(modules) >= 10
    for m in modules:
        start_run(page, m["id"])
        side(page, "Choose an analysis")
        page.locator(f"[data-man='{m['id']}']").click()
        page.wait_for_selector("#page h1")
        if m.get("playground"):
            side(page, "Choose an analysis")
            page.locator(f"[data-go='playground:{m['id']}']").click()
            page.wait_for_selector("#page h1")
            page.wait_for_timeout(300)  # Intent: let the playground's first toy analysis run.
    for label in ("Overview", "Connect", "Project", SETTINGS):
        side(page, label)
    for label in ("Home", "Lab book", "Settings", "Analysis"):
        area(page, label)
    page.wait_for_timeout(300)
    assert page.errors == []


def test_browse_dialog_opens_once_and_closes(page):
    """The bug in 0.1.0a2: after N visits to the settings page, one Browse click opened N dialogs."""
    start_run(page, "tutorial.sequence_summary")
    for _ in range(3):  # Intent: leave and come back, as people do.
        side(page, "Choose an analysis")
        side(page, SETTINGS)
    field = page.locator("[name=fasta]")
    browse = page.locator("[data-browse=fasta]")

    browse.click(); page.wait_for_selector("#blist li")
    assert dialogs(page) == 1
    page.locator("#bcancel").click()
    assert dialogs(page) == 0

    browse.click(); page.wait_for_selector("#blist li")
    folder = page.locator("#bpath").input_value()
    page.locator("#bpath").fill(folder.rsplit("/", 1)[0])
    page.locator("#bgo").click()
    page.wait_for_selector("#blist li[data-name='tutorial.sequence_summary']")
    assert dialogs(page) == 1                                     # Go moves within the same dialog
    page.locator("#blist li[data-name='tutorial.sequence_summary']").click()
    page.locator("#blist li[data-name='sequences.fasta']").click()
    page.locator("#bok").click()
    assert dialogs(page) == 0
    assert field.input_value().endswith("tutorial.sequence_summary/sequences.fasta")

    browse.click(); page.wait_for_selector("#blist li")
    page.keyboard.press("Escape")
    assert dialogs(page) == 0
    assert page.errors == []


def test_submit_dialog_cancel_submits_nothing(page):
    """Jobs run only when the person confirms; Cancel must close the dialog and submit nothing."""
    start_run(page, "tutorial.sequence_summary")
    with page.expect_response("**/api/run/create") as created:
        page.locator("#save").click()
    assert created.value.ok
    side(page, "Run on the cluster")
    page.locator("#runall").click()
    page.wait_for_selector(".modal")
    assert dialogs(page) == 1
    page.locator(".modal button", has_text="Cancel").click()
    assert dialogs(page) == 0
    assert page.request.get("/api/state").json()["run"]["jobs"] == {}
    assert page.errors == []


def test_quit_asks_first_and_cancel_keeps_it_running(page):
    page.locator("#quit").click()
    page.wait_for_selector(".modal")
    page.locator(".modal button", has_text="Cancel").click()
    assert dialogs(page) == 0
    assert page.request.get("/api/health").ok
    assert page.errors == []


def test_quit_stops_the_app(browser, tmp_path):
    """Started from the icon there is no terminal; Quit in the app is how people stop it."""
    p, url = _start_app(tmp_path)
    try:
        ctx = browser.new_context(base_url=url)
        pg = ctx.new_page()
        pg.goto("/")
        pg.wait_for_selector("#page h1")
        pg.locator("#quit").click()
        pg.locator(".modal button", has_text="Quit Everyome").click()
        pg.wait_for_selector("text=Everyome has stopped")
        assert p.wait(15) == 0
        ctx.close()
    finally:
        if p.poll() is None:
            _stop_app(p)


def test_lab_book_project_entry_and_history(page):
    """Make a project, write an entry in the word-processor editor (bold, checklist, table, plate map), edit it, open
    its earlier versions, add to the daily log, and use a protocol in an entry, with no page errors."""
    area(page, "Lab book")
    page.locator("#nbproj, #nbnewproj").first.click()
    page.locator("#nbfname").fill(f"Browser test {uuid.uuid4().hex[:6]}")
    page.locator(".modal [data-v='1']").click()
    page.locator("[data-new='entry']").click()
    page.locator("#nbtitle").fill("First entry")
    ed = page.locator("#nbpage")
    ed.click()
    page.keyboard.type("Plan ")
    page.locator("[data-cmd='bold']").click()
    page.keyboard.type("bold words")
    page.locator("[data-cmd='bold']").click()
    page.keyboard.press("Enter")
    page.locator("[data-cmd='checklist']").click()
    page.keyboard.type("run founders")
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.locator("[data-cmd='table']").click()
    page.locator(".modal [data-v='1']").click()
    assert ed.locator("table").count() == 1
    ed.locator("table td").first.click()
    page.wait_for_selector("#nbtablebar:not([hidden])")
    page.locator("[data-tb='colRight']").click()
    assert ed.locator("table tr").first.locator("th,td").count() == 4
    page.locator("[data-cmd='plate']").click()
    page.locator("#pltitle").fill("PCR plate")
    page.locator("#pllabel").fill("Male")
    page.locator(".nbplate [data-well='A1']").click()
    page.locator(".nbplate [data-well='A2']").click()
    page.locator(".modal button", has_text="Add plate").click()
    assert ed.locator("figure.nb-plate td", has_text="Male 2").count() == 1
    page.locator("#nbsave").click()
    page.wait_for_function("() => document.querySelector('#page h1')?.textContent === 'First entry'")
    doc = page.locator("#nbsheet .nbdoc")
    assert doc.locator("b", has_text="bold words").count() == 1 and doc.locator("ul.nb-check li").count() >= 1
    assert doc.locator("figure.nb-plate").count() == 1 and doc.locator("table").count() == 2
    page.locator("#nbedit").click()
    ed.locator("p").first.click()  # Intent: not the middle of the page, where the plate map (its own dialog) is.
    page.keyboard.press("End")
    page.keyboard.type(" more")
    # Quit with unsaved changes warns and offers to save first (Cancel here keeps the app running for the test).
    page.locator("#quit").click()
    page.wait_for_selector(".modal button:has-text('Save and quit')")
    assert "changes that aren't saved" in page.locator(".modal").inner_text()
    page.locator(".modal button", has_text="Cancel").click()
    assert page.evaluate("async () => { await window.Everyome.unsaved().save(); return window.Everyome.unsaved(); }") is None
    page.locator("#nbsave").click()
    page.wait_for_selector("#nbhist")
    page.locator("#nbhist").click()
    page.wait_for_selector(".modal details")
    assert page.locator(".modal details").count() == 2  # the save offered by Quit, then Save
    page.locator(".modal [data-v]").first.click()
    # Printing shows just the document: no top bar, sidebar or buttons, and a printed-from line.
    assert page.locator("#nbprint").is_visible()
    page.emulate_media(media="print")
    assert not page.locator(".topbar").is_visible() and not page.locator("#nbedit").is_visible()
    assert page.locator(".nbprintonly").is_visible() and page.locator("#nbsheet figure.nb-plate").is_visible()
    page.emulate_media(media="screen")
    # The project's daily log: one section for today.
    page.locator("#nbback").click()
    page.locator("#nblogadd").click()
    page.locator("#nbpage").click()
    page.keyboard.type("Ran the founders PCR.")
    page.locator("#nbsave").click()  # opens the log
    page.wait_for_selector("#nbsheet section.nb-day")
    assert "Ran the founders PCR." in page.locator("#nbsheet").inner_text()
    # A protocol, then an entry that uses it (link + copy).
    page.locator("#nbback").click()
    page.locator("[data-new='protocol']").click()
    page.locator("#nbtitle").fill("PCR protocol")
    page.locator("#nbpage").click()
    page.keyboard.type("Mix and cycle.")
    page.locator("#nbsave").click()
    page.wait_for_selector("#nbuse")
    page.locator("#nbuse").click()
    page.locator("#nbtitle").fill("Used the protocol")
    page.locator("#nbsave").click()
    page.wait_for_selector("#nbsheet details.nb-protocol")
    page.locator("button.tag", has_text="Protocol: PCR protocol").click()
    page.wait_for_selector("text=used version 1")
    assert dialogs(page) == 0
    area(page, "Home")
    page.locator("[data-nbopen]").first.click()
    page.wait_for_selector("#nbedit")
    assert page.errors == []
