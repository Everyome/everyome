// Everyome Pocket: talks to the paired Mac over HTTPS, trusting only the Mac's own certificate authority.
// The authority's SHA-256 fingerprint comes from the pairing QR code, so nothing has to be installed in
// the phone's Settings and no other certificate (even a valid public one) is accepted.
import Foundation
import Security
import CryptoKit

/// Where the paired Mac is. Saved on the device; the sync token itself stays with the web app.
struct MacLink: Codable, Equatable, Sendable {
    var host: String        // e.g. "helens-mac.local"
    var ip: String          // fallback when .local names don't resolve
    var port: Int
    var fingerprint: String // sha256 hex of the CA certificate (DER)

    /// Reads everyome://pair?h=&i=&p=&c=&f= ; returns the link and the one-time code.
    static func parse(_ url: URL) -> (MacLink, String)? {
        guard url.scheme == "everyome", url.host == "pair",
              let q = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems else { return nil }
        func v(_ k: String) -> String? { q.first { $0.name == k }?.value }
        guard let h = v("h"), let c = v("c"), let f = v("f")?.lowercased(),
              f.count == 64, f.allSatisfy({ $0.isHexDigit }), c.allSatisfy({ $0.isNumber }) else { return nil }
        return (MacLink(host: h, ip: v("i") ?? "", port: Int(v("p") ?? "") ?? 8778, fingerprint: f), c)
    }

    private static let key = "everyome.mac"
    static func load() -> MacLink? {
        UserDefaults.standard.data(forKey: key).flatMap { try? JSONDecoder().decode(MacLink.self, from: $0) }
    }
    func save() { UserDefaults.standard.set(try? JSONEncoder().encode(self), forKey: MacLink.key) }
    static func forget() { UserDefaults.standard.removeObject(forKey: key) }
}

final class PinnedClient: NSObject, URLSessionDelegate, @unchecked Sendable {
    let link: MacLink
    private var session: URLSession!   // set once in init; the session keeps its delegate (self) alive

    init(_ link: MacLink) {
        self.link = link
        super.init()
        let c = URLSessionConfiguration.ephemeral
        c.timeoutIntervalForRequest = 20
        c.waitsForConnectivity = false
        session = URLSession(configuration: c, delegate: self, delegateQueue: nil)
    }

    /// Call when this Mac is forgotten or replaced: the session holds this client, so it never frees itself.
    func close() { session.finishTasksAndInvalidate() }

    /// One request from the web app. Tries the .local name first, then the IP address.
    /// Returns what pocket.js expects: {status, type, b64} or {error}.
    func send(path: String, method: String, headers: [String: String], body: Data?) async -> [String: Any] {
        guard path.hasPrefix("/api/sync/") || path == "/api/health" else { return ["error": "Not a sync address."] }
        var lastError = "Can't reach your computer."
        for host in [link.host, link.ip] where !host.isEmpty {
            guard let url = URL(string: "https://\(host):\(link.port)\(path)") else { continue }
            var r = URLRequest(url: url)
            r.httpMethod = method
            r.httpBody = body
            headers.forEach { r.setValue($1, forHTTPHeaderField: $0) }
            do {
                let (data, resp) = try await session.data(for: r)
                let h = resp as? HTTPURLResponse
                return ["status": h?.statusCode ?? 0,
                        "type": h?.value(forHTTPHeaderField: "Content-Type") ?? "",
                        "b64": data.base64EncodedString()]
            } catch {
                lastError = (error as NSError).localizedDescription
            }
        }
        return ["error": lastError]
    }

    // Intent: accept the server only if its chain contains our pinned CA, and the server
    // certificate is valid for the name or address we asked for, signed by that CA.
    func urlSession(_ s: URLSession, didReceive ch: URLAuthenticationChallenge,
                    completionHandler done: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        guard ch.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              let trust = ch.protectionSpace.serverTrust,
              let chain = SecTrustCopyCertificateChain(trust) as? [SecCertificate],
              let ca = chain.first(where: { PinnedClient.sha256(SecCertificateCopyData($0) as Data) == link.fingerprint })
        else { return done(.cancelAuthenticationChallenge, nil) }
        // Intent: check the name from the pairing link, whichever address we dialled (the .local name or the
        // IP fallback). The pinned CA signs only this Mac's certificate, so this is as strict and survives IP changes.
        SecTrustSetPolicies(trust, SecPolicyCreateSSL(true, link.host as CFString))
        SecTrustSetAnchorCertificates(trust, [ca] as CFArray)
        SecTrustSetAnchorCertificatesOnly(trust, true)
        var err: CFError?
        guard SecTrustEvaluateWithError(trust, &err) else { return done(.cancelAuthenticationChallenge, nil) }
        done(.useCredential, URLCredential(trust: trust))
    }

    static func sha256(_ d: Data) -> String { SHA256.hash(data: d).map { String(format: "%02x", $0) }.joined() }
}
