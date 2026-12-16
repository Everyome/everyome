// Test only: runs the iPhone app's shared code (WebBundle, Bridge, PinnedClient) on macOS, against a real
// Everyome Pocket server, so it can be checked without Xcode or a phone. Run by tests/test_apple.py:
//   PocketHarness <web bundle folder> <everyome://pair link> <server's lab-book folder>
// Prints one line per check and exits non-zero on the first failure.
import AppKit
import WebKit

@MainActor
func check(_ ok: Bool, _ what: String) {
    print(ok ? "ok   \(what)" : "FAIL \(what)")
    if !ok { exit(1) }
}

@MainActor
final class Harness: NSObject, WKNavigationDelegate {
    let root: URL, link: URL, notebook: URL
    let web: WKWebView
    let bridge = Bridge()
    var loaded: CheckedContinuation<Void, Never>?

    init(root: URL, link: URL, notebook: URL) {
        self.root = root; self.link = link; self.notebook = notebook
        let config = WKWebViewConfiguration()
        config.setURLSchemeHandler(WebBundle(root: root), forURLScheme: WebBundle.scheme)
        config.websiteDataStore = .nonPersistent()   // a fresh "phone" every run
        bridge.attach(to: config)
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 390, height: 844), configuration: config)
        super.init()
        web.navigationDelegate = self
        bridge.webView = web
    }

    func webView(_ w: WKWebView, didFinish n: WKNavigation!) { loaded?.resume(); loaded = nil }

    func js(_ body: String) async -> Any? {
        do { return try await web.callAsyncJavaScript(body, arguments: [:], in: nil, contentWorld: .page) }
        catch { print("     js error: \(error)"); return nil }
    }

    func run() async {
        // 1. The bundled files, mapped as the Everyome server maps them.
        let wb = WebBundle(root: root)
        check(wb.file(for: "/")?.lastPathComponent == "pocket.html", "/ is the Pocket page")
        check(wb.file(for: "/api/pocket/catalogue")?.lastPathComponent == "catalogue.json", "catalogue is bundled")
        check(wb.file(for: "/../../etc/passwd") == nil && wb.file(for: "/%2e%2e/x") == nil, "nothing outside the bundle")

        // 2. Pairing links.
        check(MacLink.parse(URL(string: "everyome://pair?h=x.local&c=1&f=zz")!) == nil, "bad fingerprint refused")
        guard let (mac, _) = MacLink.parse(link) else { return check(false, "pairing link reads") }
        check(true, "pairing link reads (\(mac.host))")

        // 3. Pinning: only the Mac's own CA is accepted; only sync addresses are reachable.
        var wrong = mac; wrong.fingerprint = String(repeating: "0", count: 64)
        let bad = await PinnedClient(wrong).send(path: "/api/health", method: "GET", headers: [:], body: nil)
        check(bad["error"] != nil, "another certificate is refused")
        let good = await PinnedClient(mac).send(path: "/api/health", method: "GET", headers: [:], body: nil)
        check(good["status"] as? Int == 200, "the paired Mac is reached (fallback to its address)")
        let other = await PinnedClient(mac).send(path: "/api/notebook", method: "GET", headers: [:], body: nil)
        check(other["error"] != nil, "non-sync addresses are never requested")

        // 4. The web app, loaded from the app bundle, using the native bridge.
        MacLink.forget()
        await withCheckedContinuation { c in loaded = c; web.load(URLRequest(url: WebBundle.start)) }
        for _ in 0..<40 where (await js("return typeof EveryomePocket")) as? String != "object" {
            try? await Task.sleep(for: .milliseconds(100))
        }
        check((await js("return EveryomePocket.native")) as? Bool == true, "web app sees the app bridge")
        let mods = (await js("return (await EveryomePocket.api('/api/modules')).modules.length")) as? Int ?? 0
        check(mods > 0, "analysis picker catalogue works offline (\(mods) modules)")
        let pg = (await js("""
            const m = (await EveryomePocket.api('/api/modules')).modules.find(m => m.playground);
            if (!m) return -1;
            const r = await fetch(`/api/modules/${m.id}/playground/0`); return r.ok ? (await r.text()).length : 0
            """)) as? Int ?? 0
        check(pg != 0, "playground scripts are served from the bundle (\(pg))")

        // 5. Pair, write an entry on the "phone", sync, and find it on the Mac.
        check(bridge.open(link, deviceName: "Harness"), "pairing link opened")
        var paired = false
        for _ in 0..<50 where !paired {
            try? await Task.sleep(for: .milliseconds(200))
            paired = (await js("return !!(await new Promise(r => { const q = indexedDB.open('everyome-pocket'); q.onsuccess = () => { const g = q.result.transaction('kv').objectStore('kv').get('token'); g.onsuccess = () => r(g.result); g.onerror = () => r(null); }; q.onerror = () => r(null); }))")) as? Bool == true
        }
        check(paired, "paired with the Mac through the bridge")
        let path = (await js("""
            const f = await EveryomePocket.api('/api/notebook/folder', { method: 'POST', body: { parent: '', name: 'Harness project' } });
            const e = await EveryomePocket.api('/api/notebook/entry', { method: 'POST',
              body: { folder: f.path, title: 'From the iPhone app', html: '<p>Written in the app shell.</p>' } });
            await EveryomePocket.sync(); return e.path
            """)) as? String ?? ""
        let onMac = notebook.appendingPathComponent(path)
        let text = (try? String(contentsOf: onMac, encoding: .utf8)) ?? ""
        check(!path.isEmpty && text.contains("Written in the app shell."), "entry synced to the Mac (\(path))")

        // 6. Unpairing forgets the Mac.
        _ = await js("await window.webkit.messageHandlers.everyome.postMessage({ kind: 'unpaired' })")
        check(MacLink.load() == nil && bridge.link == nil, "unpairing forgets the Mac")
        MacLink.forget()
        print("all checks passed")
        exit(0)
    }
}

@main
enum Main {
    @MainActor static func main() {
        let args = CommandLine.arguments
        guard args.count == 4, let link = URL(string: args[2]) else {
            print("usage: PocketHarness <web folder> <everyome://pair link> <lab-book folder>"); exit(2)
        }
        _ = NSApplication.shared
        let h = Harness(root: URL(fileURLWithPath: args[1]), link: link, notebook: URL(fileURLWithPath: args[3]))
        Task { @MainActor in await h.run() }
        DispatchQueue.main.asyncAfter(deadline: .now() + 60) { print("FAIL timed out"); exit(1) }
        NSApp.run()
    }
}
