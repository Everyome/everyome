// The iPhone and Apple Watch halves of the run mirror: the iPhone sends the runs in progress (RunStore's list) as
// WatchConnectivity's application context, which the system delivers to the watch whenever it can, keeping only the
// latest; the watch shows them (Watch/Sources) and keeps them in the app group for the watch-face complications
// (Watch/Complications). When the timers change and Everyome is on the watch face, the runs also go as a
// complication update, which the system delivers straight away and which wakes the watch app in the background.
// Nothing goes anywhere but the user's own paired watch.
// Created by Helen R Horkan PhD. GPL-3.0-or-later.
#if canImport(WatchConnectivity) && (os(iOS) || os(watchOS))
import Foundation
import WatchConnectivity
#if os(watchOS)
import WidgetKit
#endif

final class WatchLink: NSObject, WCSessionDelegate, @unchecked Sendable {
    static let shared = WatchLink()
    /// On the watch: called on the main queue with the runs each time the iPhone sends them.
    var onRuns: (([RunSnapshot]) -> Void)?
    private var pending: [RunSnapshot]?
    #if os(iOS)
    private var lastTimers = ""
    #endif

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
        // Intent: a timer started, stopped or changed reaches the watch face at once, even with the watch app closed.
        // These transfers are rationed (about 50 a day), so only timer changes use them; ticks go as context only.
        let timers = runs.flatMap { r in r.timers.map { "\(r.run)|\($0.id)|\($0.end.timeIntervalSince1970)" } }.sorted().joined(separator: ",")
        if timers != lastTimers, s.isComplicationEnabled, s.remainingComplicationUserInfoTransfers > 0 {
            lastTimers = timers
            s.transferCurrentComplicationUserInfo(["runs": d, "sent": Date().timeIntervalSince1970])
        }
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
    func session(_ session: WCSession, didReceiveUserInfo userInfo: [String: Any] = [:]) {
        if let runs = WatchLink.decode(userInfo) { deliver(runs) }
    }
    /// Keeps the runs for the complications and redraws them, then tells the app (if it is open).
    private func deliver(_ runs: [RunSnapshot]) {
        RunStore.save(runs)
        WidgetCenter.shared.reloadAllTimelines()
        DispatchQueue.main.async { self.onRuns?(runs) }
    }

    /// For the app's background wake-up: stays awake until the iPhone's queued updates have been delivered.
    func drain() async {
        start()
        for _ in 0..<40 where WCSession.default.activationState != .activated || WCSession.default.hasContentPending {
            try? await Task.sleep(nanoseconds: 250_000_000)
        }
    }
    #endif
}
#endif
