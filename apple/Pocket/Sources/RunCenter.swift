// Everyome Pocket: a protocol run outside the page. The page (notebook.js) sends the run's state through the bridge
// whenever it changes; this keeps three things in step with it:
//  - the Live Activity: the step ("18. Wash") and any timer, on the Lock Screen and in the Dynamic Island;
//  - the alarms: each timer rings at its end even when the phone is locked or silenced, as the Clock app's timers do
//    (AlarmKit, iOS 26 and later, once the user allows it); otherwise a notification with a sound;
//  - the widgets (RunStore's file, then WidgetKit reloads them);
//  - the Apple Watch app (WatchLink), which mirrors the runs and their timers.
// Created by Helen R Horkan PhD. GPL-3.0-or-later.
import Foundation
import ActivityKit
import UserNotifications
import WidgetKit
#if canImport(AlarmKit)
import AlarmKit
#endif

@MainActor
final class RunCenter: NSObject, UNUserNotificationCenterDelegate {
    static let shared = RunCenter()

    /// Timers handed to the system: timer id → when it rings (kept between launches, so nothing rings twice).
    private var scheduled: [String: Date] {
        get { (UserDefaults.standard.dictionary(forKey: "runTimers") as? [String: Date]) ?? [:] }
        set { UserDefaults.standard.set(newValue, forKey: "runTimers") }
    }
    private var askedForNotifications = false

    override init() {
        super.init()
        UNUserNotificationCenter.current().delegate = self
        WatchLink.shared.start()
        WatchLink.shared.send(RunStore.load())
    }

    /// A message from the page: {kind: "run", action: "update" | "end", run, ...}.
    func handle(_ m: [String: Any]) async {
        guard let run = m["run"] as? String else { return }
        var runs = RunStore.load().filter { $0.run != run }
        if (m["action"] as? String) == "end" {
            RunStore.save(runs)
            await endActivity(run)
            await sync(timers: [], of: run)
        } else if let snap = RunSnapshot(message: m) {
            runs.append(snap)
            RunStore.save(runs)
            await showActivity(snap)
            await sync(timers: snap.timers, of: run)
        }
        WidgetCenter.shared.reloadAllTimelines()
        WatchLink.shared.send(runs)
    }

    // MARK: Live Activity

    private func activity(_ run: String) -> Activity<RunAttributes>? {
        Activity<RunAttributes>.activities.first { $0.attributes.run == run }
    }

    private func showActivity(_ s: RunSnapshot) async {
        // Intent: when a timer has rung and none is left, the Lock Screen shows the step again.
        let content = ActivityContent(state: RunAttributes.ContentState(s), staleDate: s.next?.end)
        if let a = activity(s.run) {
            await a.update(content)
        } else if ActivityAuthorizationInfo().areActivitiesEnabled {
            _ = try? Activity.request(attributes: RunAttributes(run: s.run, title: s.title), content: content)
        }
    }

    private func endActivity(_ run: String) async {
        await activity(run)?.end(nil, dismissalPolicy: .immediate)
    }

    // MARK: Alarms

    /// Hands new or changed timers to the system and takes back ones that were stopped. Timer ids are UUIDs
    /// (notebook.js nbUid), so they serve as AlarmKit's ids too.
    private func sync(timers: [RunTimer], of run: String) async {
        var known = scheduled
        let mine = Set(known.keys.filter { $0.hasPrefix(run + "|") })
        let want = Dictionary(uniqueKeysWithValues: timers.map { (run + "|" + $0.id, $0) })
        for key in mine where want[key] == nil || want[key]!.end != known[key] {
            await cancel(String(key.dropFirst(run.count + 1)))
            known[key] = nil
        }
        for (key, t) in want where known[key] == nil && t.end > Date() {
            if await ring(t) { known[key] = t.end }
        }
        scheduled = known
    }

    private func ring(_ t: RunTimer) async -> Bool {
        #if canImport(AlarmKit)
        if #available(iOS 26.0, *), await RunAlarms.allowed(), let id = UUID(uuidString: t.id) {
            if (try? await RunAlarms.schedule(id: id, timer: t)) != nil { return true }
        }
        #endif
        return await notify(t)
    }

    private func cancel(_ id: String) async {
        #if canImport(AlarmKit)
        if #available(iOS 26.0, *), let u = UUID(uuidString: id) { RunAlarms.cancel(u) }
        #endif
        UNUserNotificationCenter.current().removePendingNotificationRequests(withIdentifiers: [id])
    }

    /// Before iOS 26, or if alarms aren't allowed: a notification with a sound when the timer ends.
    private func notify(_ t: RunTimer) async -> Bool {
        let c = UNUserNotificationCenter.current()
        if !askedForNotifications {
            askedForNotifications = true
            _ = try? await c.requestAuthorization(options: [.alert, .sound, .badge])
        }
        let n = UNMutableNotificationContent()
        n.title = "Time's up: \(t.label)"
        n.body = "\(t.what) timer"
        n.sound = .default
        n.interruptionLevel = .timeSensitive
        let secs = max(1, t.end.timeIntervalSinceNow)
        let r = UNNotificationRequest(identifier: t.id, content: n,
                                      trigger: UNTimeIntervalNotificationTrigger(timeInterval: secs, repeats: false))
        return (try? await c.add(r)) != nil
    }

    /// The page chimes itself while it is showing, so a notification then only shows a banner.
    nonisolated func userNotificationCenter(_ c: UNUserNotificationCenter, willPresent n: UNNotification)
        async -> UNNotificationPresentationOptions { [.banner, .list] }
}

#if canImport(AlarmKit)
/// What an Everyome alarm carries: the step it is for.
@available(iOS 26.0, *)
struct RunAlarmData: AlarmMetadata {
    var label: String
    var what: String
}

/// Everyome's timers as system alarms: they ring like the Clock app's, through silent mode and on the Lock Screen.
@available(iOS 26.0, *)
enum RunAlarms {
    static func allowed() async -> Bool {
        switch AlarmManager.shared.authorizationState {
        case .authorized: return true
        case .notDetermined: return (try? await AlarmManager.shared.requestAuthorization()) == .authorized
        default: return false
        }
    }

    static func schedule(id: UUID, timer t: RunTimer) async throws {
        let alert = AlarmPresentation.Alert(title: "\(t.label): time's up",
                                            stopButton: AlarmButton(text: "Done", textColor: .white, systemImageName: "checkmark"))
        let attrs = AlarmAttributes<RunAlarmData>(presentation: AlarmPresentation(alert: alert),
                                                  metadata: RunAlarmData(label: t.label, what: t.what), tintColor: .orange)
        let config = AlarmManager.AlarmConfiguration<RunAlarmData>(schedule: .fixed(t.end), attributes: attrs)
        _ = try await AlarmManager.shared.schedule(id: id, configuration: config)
    }

    static func cancel(_ id: UUID) { try? AlarmManager.shared.cancel(id: id) }
}
#endif
