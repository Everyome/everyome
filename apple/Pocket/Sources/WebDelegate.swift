// Everyome Pocket: what a browser does for a web page but a bare WKWebView doesn't —
// confirm()/alert()/prompt() dialogs, links to websites (opened in Safari), and printing.
import UIKit
import WebKit

@MainActor
final class WebDelegate: NSObject, WKUIDelegate, WKNavigationDelegate {
    /// Called each time the page has finished loading (a widget link that came in early is opened then).
    var onLoaded: (() -> Void)?
    private(set) var loaded = false

    func webView(_ w: WKWebView, didFinish n: WKNavigation!) { loaded = true; onLoaded?() }
    private func present(_ a: UIAlertController) {
        // Intent: show over whatever is on top (the scanner sheet, or the web view itself).
        var top = UIApplication.shared.connectedScenes.compactMap { ($0 as? UIWindowScene)?.keyWindow }.first?.rootViewController
        while let p = top?.presentedViewController { top = p }
        top?.present(a, animated: true)
    }

    // ---- dialogs (Unpair?, Leave without saving?, Remove this device?)
    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo) async {
        await withCheckedContinuation { (c: CheckedContinuation<Void, Never>) in
            let a = UIAlertController(title: nil, message: m, preferredStyle: .alert)
            a.addAction(UIAlertAction(title: "OK", style: .default) { _ in c.resume() })
            present(a)
        }
    }

    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo) async -> Bool {
        await withCheckedContinuation { c in
            let a = UIAlertController(title: nil, message: m, preferredStyle: .alert)
            a.addAction(UIAlertAction(title: "Cancel", style: .cancel) { _ in c.resume(returning: false) })
            a.addAction(UIAlertAction(title: "OK", style: .default) { _ in c.resume(returning: true) })
            present(a)
        }
    }

    func webView(_ w: WKWebView, runJavaScriptTextInputPanelWithPrompt p: String, defaultText d: String?,
                 initiatedByFrame f: WKFrameInfo) async -> String? {
        await withCheckedContinuation { c in
            let a = UIAlertController(title: nil, message: p, preferredStyle: .alert)
            a.addTextField { $0.text = d }
            a.addAction(UIAlertAction(title: "Cancel", style: .cancel) { _ in c.resume(returning: nil) })
            a.addAction(UIAlertAction(title: "OK", style: .default) { [weak a] _ in c.resume(returning: a?.textFields?.first?.text ?? "") })
            present(a)
        }
    }

    // ---- links: the app's own pages stay in the app; websites open in Safari (or their app), never inside Everyome.
    static func external(_ url: URL?) -> Bool {
        guard let s = url?.scheme?.lowercased() else { return false }
        return ["http", "https", "mailto", "tel"].contains(s)
    }

    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction) async -> WKNavigationActionPolicy {
        if WebDelegate.external(a.request.url), a.targetFrame?.isMainFrame != false {
            if let u = a.request.url { await UIApplication.shared.open(u) }
            return .cancel
        }
        return .allow
    }

    // target="_blank" links and window.open(): open websites outside; nothing else opens a new window.
    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction,
                 windowFeatures f: WKWindowFeatures) -> WKWebView? {
        if WebDelegate.external(a.request.url), let u = a.request.url { UIApplication.shared.open(u) }
        return nil
    }

    // ---- printing: window.print() in the page asks for this (Bridge); the system print sheet also offers Save to Files (PDF).
    func print(_ w: WKWebView, done: @escaping () -> Void) {
        let p = UIPrintInteractionController.shared
        let info = UIPrintInfo(dictionary: nil)
        info.outputType = .general
        info.jobName = w.title ?? "Everyome"
        p.printInfo = info
        p.printFormatter = w.viewPrintFormatter()
        p.present(animated: true) { _, _, _ in done() }
    }
}
