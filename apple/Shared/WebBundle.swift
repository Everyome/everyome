// Everyome Pocket: serves the web app bundled with the app (made by apple/build_web.py) at everyome-app://localhost/,
// so it opens with no network. Two paths are mapped as the Everyome server has them, so pocket.js and app.js run
// unchanged: the catalogue (manuals, picker rules) and the playground scripts.
import Foundation
import WebKit

final class WebBundle: NSObject, WKURLSchemeHandler {
    static let scheme = "everyome-app"
    static let start = URL(string: "everyome-app://localhost/")!
    let root: URL

    init(root: URL) { self.root = root }

    /// The file a request path is served from, or nil (outside the bundle, or not there).
    func file(for path: String) -> URL? {
        var p = path.removingPercentEncoding ?? path
        if p == "/" || p.isEmpty { p = "/pocket.html" }
        if p == "/api/pocket/catalogue" { p = "/catalogue.json" }
        let parts = p.split(separator: "/").map(String.init)
        // Intent: /api/modules/<module>/playground/<n> -> playground/<module>/<n>.js
        if parts.count == 5, parts[0] == "api", parts[1] == "modules", parts[3] == "playground" {
            p = "/playground/\(parts[2])/\(parts[4]).js"
        }
        // Intent: never serve anything outside the bundled folder.
        guard !p.split(separator: "/").contains(where: { $0 == ".." || $0.hasPrefix(".") }) else { return nil }
        let url = root.appendingPathComponent(String(p.dropFirst())).standardizedFileURL
        guard url.path.hasPrefix(root.standardizedFileURL.path + "/"),
              FileManager.default.fileExists(atPath: url.path) else { return nil }
        return url
    }

    static func mime(_ url: URL) -> String {
        switch url.pathExtension.lowercased() {
        case "html": return "text/html"
        case "js": return "text/javascript"
        case "css": return "text/css"
        case "json", "webmanifest": return "application/json"
        case "svg": return "image/svg+xml"
        case "png": return "image/png"
        case "woff2": return "font/woff2"
        case "woff": return "font/woff"
        default: return "application/octet-stream"
        }
    }

    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        guard let url = task.request.url, let f = file(for: url.path), let data = try? Data(contentsOf: f) else {
            let r = HTTPURLResponse(url: task.request.url ?? WebBundle.start, statusCode: 404, httpVersion: "HTTP/1.1",
                                    headerFields: ["Content-Type": "text/plain"])!
            task.didReceive(r)
            task.didReceive(Data("Not in the app.".utf8))
            task.didFinish()
            return
        }
        let r = HTTPURLResponse(url: url, statusCode: 200, httpVersion: "HTTP/1.1",
                                headerFields: ["Content-Type": WebBundle.mime(f), "Content-Length": "\(data.count)",
                                               "Cache-Control": "no-cache"])!
        task.didReceive(r)
        task.didReceive(data)
        task.didFinish()
    }

    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}
}
