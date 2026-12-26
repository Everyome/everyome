// Everyome's own window on the Mac: the same pages as in a browser, in a WKWebView, so Everyome is a normal Mac app
// (Dock icon, windows, menus) instead of a browser tab. This file gives the web view what a browser would:
// downloads (Save As), file pickers, print, confirm/alert dialogs, pop-up windows, and outside links in the browser.
// Created by Helen R Horkan PhD. GPL-3.0-or-later.
import AppKit
import WebKit

@MainActor
final class WebWindows: NSObject, WKUIDelegate, WKNavigationDelegate, WKDownloadDelegate, WKScriptMessageHandler {
    let home: URL
    private(set) var main: NSWindow?
    private var popups: [NSWindow] = []   // kept alive until closed
    /// The page's Update button, when a newer Everyome is out (app.js updateNow → everyomeUpdate).
    var onUpdate: (() -> Void)?
    /// A protocol run changed (notebook.js nbNative → everyomeRun): timers and widgets (MacRunCenter).
    var onRun: (([String: Any]) -> Void)?

    init(home: URL) { self.home = home }

    /// One configuration for the main window; pop-ups get a copy from WebKit, which keeps the print hook.
    private func configuration() -> WKWebViewConfiguration {
        let c = WKWebViewConfiguration()
        let ucc = WKUserContentController()
        // Intent: window.print() does nothing in a WKWebView on macOS; send it to the app, which shows the print sheet.
        ucc.addUserScript(WKUserScript(
            source: "window.print = () => window.webkit.messageHandlers.everyomePrint.postMessage(null);",
            injectionTime: .atDocumentStart, forMainFrameOnly: false))
        ucc.add(self, name: "everyomePrint")
        ucc.add(self, name: "everyomeUpdate")
        ucc.add(self, name: "everyomeRun")
        c.userContentController = ucc
        c.preferences.javaScriptCanOpenWindowsAutomatically = true   // the protocol's Print opens a window
        return c
    }

    private func makeView(_ c: WKWebViewConfiguration) -> WKWebView {
        let v = WKWebView(frame: .zero, configuration: c)
        v.uiDelegate = self
        v.navigationDelegate = self
        v.allowsBackForwardNavigationGestures = true
        #if DEBUG
        if #available(macOS 13.3, *) { v.isInspectable = true }   // Safari → Develop menu, for debugging only
        #endif
        return v
    }

    private func makeWindow(_ view: WKWebView, title: String, size: NSSize) -> NSWindow {
        let w = NSWindow(contentRect: NSRect(origin: .zero, size: size),
                         styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        w.title = title
        w.contentView = view
        w.isReleasedWhenClosed = false
        w.center()
        return w
    }

    /// Shows the main window, making it the first time (after Everyome answers on 127.0.0.1).
    func showMain() {
        if main == nil {
            let v = makeView(configuration())
            let w = makeWindow(v, title: "Everyome", size: NSSize(width: 1280, height: 860))
            w.setFrameAutosaveName("EveryomeMain")   // remembers where the user left it
            w.tabbingMode = .disallowed
            v.load(URLRequest(url: home))
            main = w
        }
        main?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func reload() { (main?.contentView as? WKWebView)?.reload() }

    /// A widget or notification asked for a page (everyome://open/notebook, /tools, /run).
    private var pendingPage: String?
    func open(page: String) {
        let loaded = (main?.contentView as? WKWebView).map { !$0.isLoading } ?? false
        showMain()
        guard loaded else { pendingPage = page; return }   // opened when the page has loaded (didFinish)
        (main?.contentView as? WKWebView)?.callAsyncJavaScript(
            "window.Everyome && Everyome.openFromApp && Everyome.openFromApp(page)",
            arguments: ["page": page], in: nil, in: .page) { _ in }
    }

    // MARK: Where links go

    private func isEveryome(_ u: URL?) -> Bool {
        guard let u else { return true }               // about:blank and the like
        if u.scheme == "about" || u.scheme == "blob" || u.scheme == "data" { return true }
        return u.host == home.host && u.port == home.port
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
        if action.shouldPerformDownload { decisionHandler(.download); return }
        // Intent: clicked links to other sites (manuals' references, Benchling entries) open in the user's browser.
        // Navigations the page makes itself (Benchling sign-in, which comes back to Everyome) stay in the window.
        if action.navigationType == .linkActivated, !isEveryome(action.request.url), let u = action.request.url {
            NSWorkspace.shared.open(u)
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping @MainActor (WKNavigationResponsePolicy) -> Void) {
        // Intent: exports and run files the server sends as attachments are saved, as a browser would.
        let disposition = (response.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition") ?? ""
        if !response.canShowMIMEType || disposition.lowercased().hasPrefix("attachment") {
            decisionHandler(.download)
        } else {
            decisionHandler(.allow)
        }
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        download.delegate = self
    }

    // MARK: Downloads

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String,
                  completionHandler: @escaping @MainActor (URL?) -> Void) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = suggestedFilename
        panel.directoryURL = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
        let done: (NSApplication.ModalResponse) -> Void = { r in
            guard r == .OK, let u = panel.url else { completionHandler(nil); return }
            try? FileManager.default.removeItem(at: u)   // the user chose Replace in the panel
            completionHandler(u)
        }
        if let w = download.webView?.window { panel.beginSheetModal(for: w, completionHandler: done) }
        else { done(panel.runModal()) }
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        let a = NSAlert(error: error)
        a.messageText = "The download didn't finish."
        a.runModal()
    }

    // MARK: Pop-up windows (the protocol's Print, links that open in a new tab)

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let u = action.request.url, !isEveryome(u) {
            NSWorkspace.shared.open(u)   // another site: the user's browser
            return nil
        }
        let v = makeView(configuration)   // must use WebKit's configuration so the page can write into it
        let w = makeWindow(v, title: "Everyome", size: NSSize(width: 900, height: 760))
        popups.append(w)
        NotificationCenter.default.addObserver(forName: NSWindow.willCloseNotification, object: w, queue: .main) { [weak self] n in
            MainActor.assumeIsolated { self?.popups.removeAll { $0 === n.object as? NSWindow } }
        }
        w.makeKeyAndOrderFront(nil)
        return v
    }

    func webViewDidClose(_ webView: WKWebView) {
        if webView.window !== main { webView.window?.close() }   // window.close() from a pop-up
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if webView.window === main, let p = pendingPage { pendingPage = nil; open(page: p) }
        if let t = webView.title, !t.isEmpty, webView.window !== main { webView.window?.title = t }
    }

    // MARK: Dialogs and file pickers

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor () -> Void) {
        let a = NSAlert()
        a.messageText = message
        a.addButton(withTitle: "OK")
        a.runModal()
        completionHandler()
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor (Bool) -> Void) {
        let a = NSAlert()
        a.messageText = message
        a.addButton(withTitle: "OK")
        a.addButton(withTitle: "Cancel")
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor (String?) -> Void) {
        let a = NSAlert()
        a.messageText = prompt
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 300, height: 24))
        field.stringValue = defaultText ?? ""
        a.accessoryView = field
        a.addButton(withTitle: "OK")
        a.addButton(withTitle: "Cancel")
        completionHandler(a.runModal() == .alertFirstButtonReturn ? field.stringValue : nil)
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.canChooseFiles = true
        let done: (NSApplication.ModalResponse) -> Void = { r in completionHandler(r == .OK ? panel.urls : nil) }
        if let w = webView.window { panel.beginSheetModal(for: w, completionHandler: done) } else { done(panel.runModal()) }
    }

    // MARK: Print and Update

    nonisolated func userContentController(_ ucc: WKUserContentController, didReceive message: WKScriptMessage) {
        MainActor.assumeIsolated {
            // Intent: only Everyome's own page (127.0.0.1) can ask the app to update.
            if message.name == "everyomeUpdate" {
                if message.frameInfo.isMainFrame, isEveryome(message.frameInfo.request.url) { onUpdate?() }
                return
            }
            if message.name == "everyomeRun" {
                if message.frameInfo.isMainFrame, isEveryome(message.frameInfo.request.url),
                   let m = message.body as? [String: Any] { onRun?(m) }
                return
            }
            guard message.name == "everyomePrint", let v = message.webView, let w = v.window else { return }
            let info = NSPrintInfo.shared.copy() as! NSPrintInfo
            info.horizontalPagination = .fit
            info.verticalPagination = .automatic
            info.isHorizontallyCentered = false
            info.isVerticallyCentered = false
            let op = v.printOperation(with: info)
            op.view?.frame = v.bounds   // without a frame WebKit prints blank pages
            op.showsPrintPanel = true
            op.showsProgressPanel = true
            op.runModal(for: w, delegate: nil, didRun: nil, contextInfo: nil)
        }
    }
}
