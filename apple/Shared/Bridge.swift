// Everyome Pocket: the bridge between pocket.js and the app (window.webkit.messageHandlers.everyome).
// pocket.js sends {kind: "request" | "info" | "scan" | "unpaired" | "print"} and notebook.js {kind: "run"} and awaits a reply. Sync requests are
// sent by PinnedClient, so the web page itself never makes network calls.
import Foundation
import WebKit

@MainActor
final class Bridge: NSObject, WKScriptMessageHandlerWithReply {
    static let name = "everyome"
    weak var webView: WKWebView?
    /// Called when the user taps "Scan the code" (the iPhone app opens the camera).
    var onScan: (() -> Void)?
    /// Called for window.print(); call the completion when the print sheet closes.
    var onPrint: ((@escaping () -> Void) -> Void)?
    /// A protocol run changed (notebook.js nbNative): the app updates its Live Activity, alarms and widgets.
    var onRun: (([String: Any]) async -> Void)?

    var link: MacLink? = MacLink.load() { didSet { client?.close(); client = link.map(PinnedClient.init) } }
    private lazy var client: PinnedClient? = link.map(PinnedClient.init)

    func attach(to config: WKWebViewConfiguration) {
        config.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: Bridge.name)
        // Intent: a web view has no print of its own; the app shows the system print sheet instead.
        let printHook = "window.print = () => window.webkit.messageHandlers.everyome.postMessage({ kind: 'print' });"
        config.userContentController.addUserScript(WKUserScript(source: printHook, injectionTime: .atDocumentStart,
                                                                forMainFrameOnly: true))
        #if DEBUG
        // Intent: in debug builds, page errors and console.error/warn go to the device log (prefix "page:").
        let hook = """
        (() => { const send = (lvl, a) => { try { window.webkit.messageHandlers.everyome.postMessage({ kind: "log",
            level: lvl, text: a.map(x => x && x.stack ? x.stack : typeof x === "object" ? JSON.stringify(x) : String(x)).join(" ") }); } catch {} };
          for (const l of ["error", "warn"]) { const o = console[l]; console[l] = (...a) => { send(l, a); o.apply(console, a); }; }
          addEventListener("error", e => send("error", [e.message, e.filename + ":" + e.lineno]));
          addEventListener("unhandledrejection", e => send("error", ["unhandled", e.reason])); })();
        """
        config.userContentController.addUserScript(WKUserScript(source: hook, injectionTime: .atDocumentStart,
                                                                forMainFrameOnly: true))
        #endif
    }

    func userContentController(_ ucc: WKUserContentController, didReceive msg: WKScriptMessage) async
        -> (Any?, String?) {
        guard let m = msg.body as? [String: Any], let kind = m["kind"] as? String else { return (nil, "Bad message.") }
        switch kind {
        case "request":
            guard let client else { return (["error": "Not paired with a computer yet."], nil) }
            let body = (m["b64"] as? String).flatMap { Data(base64Encoded: $0) }
            let reply = await client.send(path: m["path"] as? String ?? "", method: m["method"] as? String ?? "GET",
                                          headers: m["headers"] as? [String: String] ?? [:], body: body)
            return (reply, nil)
        case "info":
            return (["paired": link != nil, "host": link?.host ?? "", "ip": link?.ip ?? "",
                     "app": Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""], nil)
        case "scan":
            onScan?()
            return (["ok": true], nil)
        case "log":
            NSLog("page: %@ %@", m["level"] as? String ?? "", m["text"] as? String ?? "")
            return (nil, nil)
        case "print":
            guard let onPrint else { return (nil, "Printing isn't available here.") }
            onPrint { [weak self] in self?.webView?.evaluateJavaScript("dispatchEvent(new Event('afterprint'))") }
            return (["ok": true], nil)
        case "run":
            await onRun?(m)
            return (["ok": true], nil)
        case "unpaired":
            MacLink.forget()
            link = nil
            return (["ok": true], nil)
        default:
            return (nil, "Unknown message.")
        }
    }

    /// Handles an everyome://pair link (from the camera, the QR scanner, or another app):
    /// remembers the Mac, then asks the web app to pair with the one-time code.
    @discardableResult
    func open(_ url: URL, deviceName: String) -> Bool {
        guard let (mac, code) = MacLink.parse(url) else { return false }
        mac.save()
        link = mac
        let js = "window.EveryomePocket && EveryomePocket.pairFromApp(code, name)"
        webView?.callAsyncJavaScript(js, arguments: ["code": code, "name": deviceName], in: nil, in: .page) { _ in }
        return true
    }
}
