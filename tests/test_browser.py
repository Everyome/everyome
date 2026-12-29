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


def _start_app(home, **extra_env):
    """The real app on a free port with its own home folder, as `everyome` starts it."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    env = dict(os.environ, HOME=str(home), **extra_env)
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


AREAS = {"Home": "home", "Lab book": "notebook", "Analysis": "analysis", "Bench tools": "tools", "Settings": "prefs"}


def area(pg, label):
    """Go to an area as a person does: the logo (top left) goes home, then one of the home page's big buttons."""
    pg.locator(".topbar .brand").click()
    pg.wait_for_selector("body[data-area=home] .areabox")
    if label != "Home":
        pg.locator(f".areabox[data-go='{AREAS[label]}']").click()
    pg.wait_for_selector(f"body[data-area={AREAS[label]}]")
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
    for label in ("Home", "Lab book", "Bench tools", "Settings", "Analysis"):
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


def test_update_notice(browser, tmp_path):
    """A newer Everyome on the package index shows a notice with Update; Later hides it; Settings shows the version."""
    import http.server
    import json
    import threading
    from everyome import __version__
    newer = "99.0.0a1"
    body = json.dumps({"releases": {__version__: [{"yanked": False}], newer: [{"yanked": False}]}}).encode()

    class Index(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Index)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    # Intent: EVERYOME_APP=mac makes a source checkout behave as an installed app, so the notice shows.
    p, url = _start_app(tmp_path, EVERYOME_NO_UPDATE_CHECK="", EVERYOME_APP="mac",
                        EVERYOME_UPDATE_INDEX=f"http://127.0.0.1:{srv.server_port}/pypi/everyome/json")
    try:
        ctx = browser.new_context(base_url=url)
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto("/")
        bar = pg.locator("#update-bar")
        bar.locator("text=Everyome 99.0.0a1 is available").wait_for()
        # Intent: outside the Mac app's window there is no app to ask, so Update shows the command instead.
        bar.locator("[data-update]").click()
        pg.wait_for_selector(".modal pre")
        pg.locator(".modal button", has_text="Close").click()
        assert dialogs(pg) == 0
        bar.locator("#update-later").click()
        assert bar.is_hidden()
        area(pg, "Settings")
        card = pg.locator("#updates")
        card.locator("text=99.0.0a1 is available").wait_for()
        card.locator("#upwant").uncheck()
        card.locator("text=Checking for updates is off").wait_for()
        assert ctx.request.get("/api/update").json()["wanted"] is False
        assert errors == []
        ctx.close()
    finally:
        srv.shutdown()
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
    page.evaluate("() => { window.Everyome.quit(); }")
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


def test_running_a_protocol(page):
    """Run this protocol: tick steps, fill in a blank and a table cell, add a note, leave and come back (the run is
    kept on the device), then save it as a dated entry linked to the protocol, which itself is unchanged."""
    proj = f"Run test {uuid.uuid4().hex[:6]}"
    hdr = {"x-everyome": "notebook"}
    assert page.request.post("/api/notebook/folder", data={"parent": "", "name": proj}, headers=hdr).ok
    body = ("<table><thead><tr><th>Reagent</th><th>Lot</th></tr></thead><tbody><tr><td>Master mix</td><td></td></tr></tbody></table>"
            "<ol><li>Template at ____ ng/µL</li><li>Cycle</li></ol><ul class=\"nb-check\"><li data-checked=\"false\">Gel booked</li></ul>")
    r = page.request.post("/api/notebook/entry", data={"folder": proj, "type": "protocol", "title": "Founders PCR", "html": body, "tags": []}, headers=hdr)
    assert r.ok, r.text()
    proto = r.json()["path"]
    area(page, "Lab book")
    page.locator("#side [data-folder]", has_text=proj).click()
    page.locator("[data-entry]", has_text="Founders PCR").click()
    page.locator("#nbrun").click()
    page.wait_for_selector("#runsheet li.nb-step")
    page.locator("#runsheet li.nb-step").first.click(position={"x": 8, "y": 10})
    page.locator("#runsheet ul.nb-check li").click(position={"x": 8, "y": 10})
    page.locator("#runsheet input.nbblank").fill("42")
    page.locator("#runsheet td[contenteditable]").nth(1).fill("L2026-11")
    page.locator("#runnotes").fill("Annealed at 60.")
    assert page.locator("#runprog").inner_text() == "2 of 3 steps ticked"
    page.locator("#runleave").click()
    page.locator("#nbrun", has_text="Carry on with the run").click()
    page.wait_for_selector("#runsheet")
    assert page.locator("#runsheet input.nbblank").input_value() == "42"
    page.locator("#runsave").click()
    page.wait_for_function("() => document.querySelector('#page h1')?.textContent === 'Founders PCR (run)'")
    text = page.locator("#nbsheet").inner_text()
    assert "Steps ticked: 2 of 3" in text and "Step 2: Cycle" in text and "Annealed at 60." in text and "L2026-11" in text
    assert page.locator("#nbsheet .nb-filled", has_text="42").count() == 1
    assert page.locator("button.tag", has_text="Protocol: Founders PCR").count() == 1
    original = page.request.get("/api/notebook/entry", params={"path": proto}).json()
    assert original["version"] == 1 and "____" in original["html"] and [u["title"] for u in original["used_in"]] == ["Founders PCR (run)"]
    assert page.errors == []


def test_run_timers(page):
    """Steps that give a time get a timer button; the timer counts down, rings, and its times are written into the step
    and kept in the saved run. Times in the text are read sensibly (ranges, '1 h 30 min', not '70S' or '1 H2O')."""
    proj = f"Timer test {uuid.uuid4().hex[:6]}"
    hdr = {"x-everyome": "notebook"}
    assert page.request.post("/api/notebook/folder", data={"parent": "", "name": proj}, headers=hdr).ok
    body = "<ol><li>Mix</li><li><b>Incubate</b> 2 s at room temperature</li></ol><p>Spin 10 min at 4 °C.</p>"
    assert page.request.post("/api/notebook/entry", data={"folder": proj, "type": "protocol", "title": "Quick spin", "html": body, "tags": []}, headers=hdr).ok
    area(page, "Lab book")
    got = page.evaluate("""() => [nbDurations('Incubate 30 min at 37 °C'), nbDurations('Spin 1 h 30 min, then 5–10 min on ice'),
        nbDurations('70S ribosomes in 1 H2O, 5 samples'), nbDurations('Wait 90 s'), nbDurText(5400)]""")
    assert got == [[1800], [5400, 300], [], [90], "1 h 30 min"]
    assert page.evaluate("() => { const li = document.createElement('li'); li.dataset.n = '18'; li.innerHTML = '<b>Wash</b> twice in PBS, 5 min each'; return nbStepLabel(li); }") == "18. Wash"
    page.locator("#side [data-folder]", has_text=proj).click()
    page.locator("[data-entry]", has_text="Quick spin").click()
    page.locator("#nbrun").click()
    page.wait_for_selector("#runsheet li.nb-step")
    assert page.locator("#runsheet .nbtimer-go button").count() == 2   # the step, and the paragraph
    page.locator("#runsheet .nbtimer-go button", has_text="2 s").click()
    page.wait_for_selector(".runtimer b:text('2. Incubate')")
    page.wait_for_selector(".runtimer.rang", timeout=6000)
    assert "2 s, " in page.locator("#runsheet .nb-timer").inner_text()
    page.locator(".runtimer [data-tact=seen]").click()
    assert page.locator(".runtimer").count() == 0
    page.locator("#runsave").click()
    page.wait_for_function("() => document.querySelector('#page h1')?.textContent === 'Quick spin (run)'")
    assert page.locator("#nbsheet .nb-timer", has_text="2 s,").count() == 1
    assert page.locator("#nbsheet .nbtimer-go").count() == 0
    assert page.errors == []

def test_bench_tools(page):
    """Each calculator and the recipes open and give the expected answer for their starting values."""
    area(page, "Bench tools")
    expect = {"Molarity": "5.844 g", "Dilution": "100 µL", "Serial dilution": "11.11 µL", "Buffer from stocks": "47.9 mL",
              "DNA and RNA": "64.72 nM", "Percent solutions": "1 g"}
    for title, want in expect.items():
        page.locator("#side button", has_text=title).first.click()
        page.wait_for_function("t => document.querySelector('#page h1')?.textContent === t", arg=title)
        assert want in page.locator("#calcout").inner_text(), title
    page.locator("#side button", has_text="Buffer recipes").click()
    page.locator("[data-r=tbe]").click()
    page.locator("#rstr").select_option("1")
    assert "10.8 g" in page.locator("#ritems").inner_text()  # 1 L of 1X TBE: a tenth of the 10X Tris
    assert page.errors == []


def test_pocket_on_a_phone(app, browser, tmp_path):
    """Everyome Pocket at phone size: the lab book kept in the browser (project, entry with a photo, daily log), the
    analysis picker and a manual, no way to start a run, and the Sync page, with no page errors."""
    ctx = browser.new_context(base_url=app, viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    page = ctx.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(f"page error: {e}"))
    page.on("console", lambda m: page.errors.append(f"console: {m.text}") if m.type == "error" else None)
    page.goto("/pocket")
    page.wait_for_selector("#page h1")
    assert page.locator("#quit").is_hidden() and page.locator("#pill-conn").is_hidden()
    area(page, "Lab book")
    page.locator("#page #nbproj").click()  # Intent: on a phone the sidebar's button is in the closed drawer.
    page.locator("#nbfname").fill("Pocket project")
    page.locator(".modal [data-v='1']").click()
    page.locator("[data-new='entry']").click()
    page.locator("#nbtitle").fill("On the bench")
    page.locator("#nbpage").click()
    page.keyboard.type("Gel photo below.")
    photo = tmp_path / "image.png"
    photo.write_bytes(bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                                    "1f15c4890000000d49444154789c6360000002000005000154a24f5d0000000049454e44ae426082"))
    page.locator("#nbfile").set_input_files(str(photo))
    page.wait_for_selector("#nbpage img")
    page.locator("#nbsave").click()
    page.wait_for_function("() => document.querySelector('#page h1')?.textContent === 'On the bench'")
    # Intent: the photo is shown from the phone's own storage (a blob), and the file keeps its relative link.
    page.wait_for_function("() => document.querySelector('#nbsheet img')?.src.startsWith('blob:')")
    assert page.locator("#nbsheet img").get_attribute("data-src").startswith("2")
    page.locator("#nbback").click()
    page.locator("#nblogadd").click()
    page.locator("#nbpage").click()
    page.keyboard.type("Started on the phone.")
    page.locator("#nbsave").click()
    page.wait_for_selector("#nbsheet section.nb-day")
    # Kept after a reload: it's in the browser's storage, not the computer's lab book.
    page.reload()
    page.wait_for_selector("#page h1")
    titles = page.evaluate("async () => (await EveryomePocket.api('/api/notebook/entries')).entries.map(e => e.title)")
    assert "On the bench" in titles and "Pocket project: daily log" in titles
    # Analysis: the picker and manuals, no runs.
    area(page, "Analysis")
    page.locator("#page .chip").first.click()
    page.locator("#suggest").click()
    page.wait_for_selector("#sugg li, #sugg p")
    page.locator("#page [data-suite]").first.click()
    page.wait_for_selector("#page h1")
    assert page.locator("[data-pick]").count() == 0
    if page.locator("[data-man]").count():
        page.locator("[data-man]").first.click()
        page.wait_for_selector(".card.manual h1, .card.manual h2")
    area(page, "Settings")
    page.wait_for_selector("#pkcode")
    page.locator("#pkcode").fill("000000")
    page.locator("#pkpair").click()
    page.wait_for_selector("#toast:has-text('computer itself')")
    page.errors = [e for e in page.errors if "405" not in e and "404" not in e]  # Intent: the refused pairing above is expected.
    assert page.errors == []
    ctx.close()


def test_pocket_pairing_link_on_an_iphone(app, browser):
    """Opened from the QR code's link in Safari on an iPhone, Pocket asks to be added to the Home Screen first (that app
    keeps its own storage), and its manifest carries the code so the Home Screen app pairs itself."""
    ctx = browser.new_context(base_url=app, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                              user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
                                         "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto("/pocket?pair=123456")
    page.wait_for_selector("#pkhome")
    assert "add everyome to your home screen" in page.locator("#pkhome").inner_text().lower()
    assert page.locator('link[rel="manifest"]').get_attribute("href") == "/pocket.webmanifest?pair=123456"
    # On the computer's own copy there is nothing to pair with, so choosing Safari explains that and clears the code.
    page.locator("#pksafari").click()
    page.wait_for_selector("#toast:has-text('computer itself')")
    assert "pair=" not in page.url and errors == []
    ctx.close()


def test_shared_lab_book_switching_the_run_rule_and_copy_to(page, tmp_path):
    """A shared lab book on a (pretend) lab drive: it appears in the sidebar, has your own folder, its protocols are run
    from a copy in your own lab book, and Copy to… sends a file back to the lab drive, with no page errors."""
    H = {"x-everyome": "notebook"}
    (tmp_path / "drive").mkdir()
    r = page.request.post("/api/notebook/books/add", data={"name": "Test Lab", "path": str(tmp_path / "drive" / "Everyome")}, headers=H)
    assert r.ok, r.text()
    try:
        r = page.request.post("/api/notebook/entry?book=test-lab", headers=H, data={
            "folder": "Protocols", "title": "Shared miniprep", "type": "protocol", "html": "<ol><li>Spin 5 min</li><li>Add buffer</li></ol>"})
        assert r.ok, r.text()
        area(page, "Lab book")
        page.locator("#side [data-book='test-lab']").click()
        page.wait_for_function("() => document.querySelector('#page .kicker .label')?.textContent.includes('Test Lab')")
        assert page.locator("#side button", has_text="My folder").count() == 1
        page.locator("[data-entry]", has_text="Shared miniprep").click()
        # Run from a shared lab book: no Run button, only a copy to your own lab book.
        page.wait_for_selector("#nbrunmine")
        assert page.locator("#nbrun").count() == 0
        page.locator("#nbrunmine").click()
        page.wait_for_selector("#nbcfolder option[value=':new']", state="attached")
        page.locator("#nbcfolder").select_option(":new")
        page.locator("#nbcnew").fill(f"Methods {uuid.uuid4().hex[:6]}")
        page.locator(".modal [data-v='1']").click()
        page.wait_for_selector("#runsheet li.nb-step")
        assert page.locator("#side [data-book=''][aria-current=page]").count() == 1
        page.locator("#runleave").click()
        # The copy remembers where it came from; Copy to… sends it back to your folder on the lab drive.
        page.wait_for_selector("#nbcopyto")
        assert "Copied" in page.locator("#page").inner_text() and "Test Lab" in page.locator("#page").inner_text()
        page.locator("#nbcopyto").click()
        page.wait_for_selector("#nbcbook")
        page.locator("#nbcbook").select_option("test-lab")
        page.wait_for_function("() => [...document.querySelectorAll('#nbcfolder option')].some(o => o.value.startsWith('People/'))")
        page.locator(".modal [data-v='1']").click()
        page.wait_for_function("() => document.querySelector('.kicker .label')?.textContent.includes('Test Lab')")
        assert page.locator("#nbedit").count() == 1  # your own folder there is yours to change
        assert list((tmp_path / "drive" / "Everyome" / "People").glob("*/*_shared-miniprep.html"))
    finally:
        page.request.post("/api/notebook/books/remove", data={"id": "test-lab"}, headers=H)
    assert page.errors == []


def test_pocket_shows_a_shared_lab_book_view_only(app, browser):
    """On a phone, a shared lab book (as the last sync left it) can be read and copied into the phone's own lab book,
    where its protocol can be run, but not changed, with no page errors."""
    ctx = browser.new_context(base_url=app, viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    page = ctx.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(f"page error: {e}"))
    page.on("console", lambda m: page.errors.append(f"console: {m.text}") if m.type == "error" else None)
    page.goto("/pocket")
    page.wait_for_selector("#page h1")
    # Intent: what a sync leaves on the phone (core/pocket.py can't be reached from this test): one shared protocol.
    page.evaluate("""async () => new Promise((ok, bad) => {
      const r = indexedDB.open("everyome-pocket", 3);
      r.onsuccess = () => {
        const t = r.result.transaction(["shared", "kv"], "readwrite");
        t.objectStore("shared").put({ key: "lab/p1", book: "lab", id: "p1", path: "Protocols/2026-12-01_gel.html", base: "h", files: [],
          html: "<ol><li>Pour the gel</li><li>Run at 100 V</li></ol>",
          meta: { id: "p1", type: "protocol", title: "Agarose gel", author: "colleague", version: 3, tags: [] } });
        t.objectStore("kv").put({ k: "sharedBooks", v: [{ id: "lab", name: "Test Lab", synced: "2026-12-29 09:00", folders: ["Protocols"] }] });
        t.oncomplete = () => { r.result.close(); ok(); }; t.onerror = () => bad(t.error);
      };
      r.onerror = () => bad(r.error);
    })""")
    page.reload()
    page.wait_for_selector("#page h1")
    area(page, "Lab book")
    page.evaluate("() => nbSwitch('lab')")
    page.wait_for_function("() => document.querySelector('#page .kicker .label')?.textContent.includes('Test Lab')")
    assert "view-only copy" in page.locator("#page").inner_text() and page.locator("#nbproj").count() == 0
    page.locator("[data-entry]", has_text="Agarose gel").click()
    page.wait_for_selector("#nbrunmine")
    assert page.locator("#nbedit, #nbdel, #nbmove, #nbrun").count() == 0 and "View only" in page.locator("#page").inner_text()
    page.locator("#nbrunmine").click()
    page.wait_for_selector("#nbcfolder option[value=':new']", state="attached")
    page.locator("#nbcfolder").select_option(":new")
    page.locator("#nbcnew").fill("From the lab")
    page.locator(".modal [data-v='1']").click()
    page.wait_for_selector("#runsheet li.nb-step")
    page.locator("#runleave").click()
    page.wait_for_selector("#nbedit")  # the copy in the phone's own lab book can be changed
    assert "Copied" in page.locator("#page").inner_text() and "Test Lab" in page.locator("#page").inner_text()
    assert page.errors == []
    ctx.close()
