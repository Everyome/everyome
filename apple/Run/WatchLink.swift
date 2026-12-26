// The iPhone and Apple Watch halves of the run mirror: the iPhone sends the runs in progress (RunStore's list) as
// WatchConnectivity's application context, which the system delivers to the watch whenever it can, keeping only the
// latest; the watch shows them (Watch/Sources). Nothing goes anywhere but the user's own paired watch.
// Created by Helen R Horkan PhD. GPL-3.0-or-later.
#if canImport(WatchConnectivity) && (os(iOS) || os(watchOS))
import Foundation
import WatchConnectivity

final class WatchLink: NSObject, WCSessionDelegate, @unchecked Sendable {
    static let shared = WatchLink()
    /// On the watch: called on the main queue with the runs each time the iPhone sends them.
    var onRuns: (([RunSnapshot]) -> Void)?
    private var pending: [RunSnapshot]?

    func start() {
        guard WCSession.isSupported() else { return }
        WCSession.default.delegate = self
        WCSession.default.activate()
    }

    static func encode(_ runs: [RunSnapshot]) -> Data? {
        let enc = JSONEncoder(); enc.dateEncodingStrategy = .secondsSince1970
        return try? enc.encode(runs)
    }

    static func decode(_ context: [String: Any]) -> [RunSnapshot]? {
        guard let d = context["runs"] as? Data else { return nil }
        let dec = JSONDecoder(); dec.dateDecodingStrategy = .secondsSince1970
        return try? dec.decode([RunSnapshot].self, from: d)
    }

    #if os(iOS)
    /// Sends the runs in progress to the watch (only if one is paired and has Everyome).
    func send(_ runs: [RunSnapshot]) {
        guard WCSession.isSupported() else { return }
        let s = WCSession.default
        guard s.activationState == .activated else { pending = runs; return }
        guard s.isPaired, s.isWatchAppInstalled, let d = WatchLink.encode(runs) else { return }
        try? s.updateApplicationContext(["runs": d, "sent": Date().timeIntervalSince1970])
    }
    func sessionDidBecomeInactive(_ session: WCSession) {}
    func sessionDidDeactivate(_ session: WCSession) { WCSession.default.activate() }
    #endif

    func session(_ session: WCSession, activationDidCompleteWith state: WCSessionActivationState, error: Error?) {
        #if os(iOS)
        if state == .activated, let p = pending { pending = nil; send(p) }
        #else
        if let runs = WatchLink.decode(session.receivedApplicationContext) { deliver(runs) }
        #endif
    }

    #if os(watchOS)
    func session(_ session: WCSession, didReceiveApplicationContext context: [String: Any]) {
        if let runs = WatchLink.decode(context) { deliver(runs) }
    }
    private func deliver(_ runs: [RunSnapshot]) {
        DispatchQueue.main.async { self.onRuns?(runs) }
    }
    #endif
}
#endif
