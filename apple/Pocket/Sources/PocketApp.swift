// Everyome Pocket for iPhone and iPad: the lab book, manuals and analysis picker, offline,
// synced with the user's own Mac over the local network. No analyses run here.
// Created by Helen R Horkan PhD. GPL-3.0-or-later.
import SwiftUI
import WebKit

@main
struct PocketApp: App {
    @StateObject private var model = PocketModel()

    var body: some Scene {
        WindowGroup {
            PocketView(model: model)
                .ignoresSafeArea(.container, edges: .bottom)
                // Intent: the phone's Camera app (or our scanner) hands everyome://pair links to us.
                .onOpenURL { model.open($0) }
                .sheet(isPresented: $model.scanning) {
                    QRScanner { text in
                        model.scanning = false
                        if let url = URL(string: text) { model.open(url) }
                    }
                    .ignoresSafeArea()
                }
        }
    }
}

@MainActor
final class PocketModel: ObservableObject {
    @Published var scanning = false
    let bridge = Bridge()
    let delegate = WebDelegate()
    let web: WKWebView

    init() {
        let config = WKWebViewConfiguration()
        // Intent: the web app is inside the app; nothing is loaded from the internet.
        let root = Bundle.main.url(forResource: "Web", withExtension: nil)!
        config.setURLSchemeHandler(WebBundle(root: root), forURLScheme: WebBundle.scheme)
        config.websiteDataStore = .default()   // keeps the lab book (IndexedDB) between launches
        bridge.attach(to: config)
        web = WKWebView(frame: .zero, configuration: config)
        web.allowsBackForwardNavigationGestures = false
        #if DEBUG
        web.isInspectable = true   // Safari's Develop menu can inspect debug builds only
        #endif
        web.uiDelegate = delegate
        web.navigationDelegate = delegate
        bridge.webView = web
        bridge.onScan = { [weak self] in self?.scanning = true }
        bridge.onPrint = { [weak self] done in guard let self else { return done() }; self.delegate.print(self.web, done: done) }
        bridge.onRun = { m in await RunCenter.shared.handle(m) }
        _ = RunCenter.shared   // Intent: the watch gets the runs as soon as the app starts
        delegate.onLoaded = { [weak self] in
            guard let self, let p = self.pendingPage else { return }
            self.pendingPage = nil
            self.show(page: p)
        }
        web.load(URLRequest(url: WebBundle.start))
    }

    private var pendingPage: String?

    private func show(page: String) {
        web.callAsyncJavaScript("window.Everyome && Everyome.openFromApp && Everyome.openFromApp(page)",
                                arguments: ["page": page], in: nil, in: .page) { _ in }
    }

    func open(_ url: URL) {
        // Intent: widget and Live Activity taps (everyome://open/notebook, /tools, /run) open that page.
        if let page = RunLink.page(url) {
            if delegate.loaded { show(page: page) } else { pendingPage = page }   // cold start: once the page has loaded
            return
        }
        let name = UIDevice.current.userInterfaceIdiom == .pad ? "iPad" : "iPhone"
        if !bridge.open(url, deviceName: name) {
            web.evaluateJavaScript("window.toast && toast('That code isn\\'t an Everyome pairing code.')")
        }
    }
}

struct PocketView: UIViewRepresentable {
    let model: PocketModel
    func makeUIView(context: Context) -> WKWebView { model.web }
    func updateUIView(_ v: WKWebView, context: Context) {}
}
