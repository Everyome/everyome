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
        web.load(URLRequest(url: WebBundle.start))
    }

    func open(_ url: URL) {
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
