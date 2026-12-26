// Everyome for Mac: a protocol run outside the page. The page (notebook.js nbNative) sends the run's state through
// the everyomeRun message whenever it changes. This keeps the Mac's widgets in step (RunStore's file, then WidgetKit)
// and gives each timer a notification with a sound, so it is heard even when the window is closed or hidden.
// Created by Helen R Horkan PhD. GPL-3.0-or-later.
import Foundation
import UserNotifications
import WidgetKit

@MainActor
final class MacRunCenter: NSObject, UNUserNotificationCenterDelegate {
    static let shared = MacRunCenter()
    private var asked = false
    /// Notifications waiting: timer id → when it rings.
    private var scheduled: [String: (run: String, end: Date)] = [:]

    func start() { UNUserNotificationCenter.current().delegate = self }

    func handle(_ m: [String: Any]) {
        guard let run = m["run"] as? String else { return }
        var runs = RunStore.load().filter { $0.run != run }
        var timers: [RunTimer] = []
        if (m["action"] as? String) != "end", let snap = RunSnapshot(message: m) {
            runs.append(snap)
            timers = snap.timers
        }
        RunStore.save(runs)
        WidgetCenter.shared.reloadAllTimelines()
        sync(timers, of: run)
    }

    private func sync(_ timers: [RunTimer], of run: String) {
        let c = UNUserNotificationCenter.current()
        let want = Dictionary(uniqueKeysWithValues: timers.map { ($0.id, $0) })
        let gone = scheduled.filter { $0.value.run == run && want[$0.key]?.end != $0.value.end }.map(\.key)
        c.removePendingNotificationRequests(withIdentifiers: gone)
        gone.forEach { scheduled[$0] = nil }
        for t in timers where scheduled[t.id] == nil && t.end > Date() {
            scheduled[t.id] = (run, t.end)
            Task { await notify(t) }
        }
    }

    private func notify(_ t: RunTimer) async {
        let c = UNUserNotificationCenter.current()
        if !asked { asked = true; _ = try? await c.requestAuthorization(options: [.alert, .sound]) }
        let n = UNMutableNotificationContent()
        n.title = "Time's up: \(t.label)"
        n.body = "\(t.what) timer"
        n.sound = .default
        n.interruptionLevel = .timeSensitive
        let r = UNNotificationRequest(identifier: t.id, content: n,
                                      trigger: UNTimeIntervalNotificationTrigger(timeInterval: max(1, t.end.timeIntervalSinceNow), repeats: false))
        try? await c.add(r)
    }

    /// Shown even while Everyome is in front (the page chimes too).
    nonisolated func userNotificationCenter(_ c: UNUserNotificationCenter, willPresent n: UNNotification)
        async -> UNNotificationPresentationOptions { [.banner, .list, .sound] }

    /// Clicking the notification brings the run back.
    nonisolated func userNotificationCenter(_ c: UNUserNotificationCenter, didReceive r: UNNotificationResponse) async {
        await MainActor.run { RunOpener.run() }
    }
}

/// Opens the run in Everyome's window (set by the app delegate).
@MainActor
enum RunOpener {
    static var handler: ((String) -> Void)?
    static func run() { handler?("run") }
}
