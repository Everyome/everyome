// A protocol being run at the bench, as the apps, widgets and Live Activity see it. The page (notebook.js
// nbRunState) sends it through the app bridge; the app keeps the latest of each run in a small JSON file in the
// app group's folder, which the widgets read. Compiled into the iPhone/iPad app, the Mac app and both widget extensions.
// Created by Helen R Horkan PhD. GPL-3.0-or-later.
import Foundation
#if canImport(ActivityKit) && os(iOS)
import ActivityKit
#endif

/// One timer: its step ("18. Wash"), how long it was ("5 min") and when it rings.
struct RunTimer: Codable, Hashable, Sendable {
    var id: String
    var label: String
    var what: String
    var start: Date
    var end: Date
}

/// A run in progress: the protocol, the step being worked on, ticked steps ("12 of 30") and timers still to go.
struct RunSnapshot: Codable, Hashable, Sendable {
    var run: String          // the protocol's path in the lab book (the run's key)
    var title: String
    var step: String
    var progress: String
    var started: Date
    var timers: [RunTimer]
    var updated: Date = Date()

    /// The timer that rings first, if any.
    var next: RunTimer? { timers.min { $0.end < $1.end } }

    /// From the page's message: {run, title, step, progress, started (ms), timers: [{id, label, what, end (ms)}]}.
    init?(message m: [String: Any]) {
        guard let run = m["run"] as? String, !run.isEmpty else { return nil }
        let ms = { (x: Any?) -> Date? in (x as? NSNumber).map { Date(timeIntervalSince1970: $0.doubleValue / 1000) } }
        self.run = run
        title = m["title"] as? String ?? ""
        step = m["step"] as? String ?? ""
        progress = m["progress"] as? String ?? ""
        started = ms(m["started"]) ?? Date()
        timers = (m["timers"] as? [[String: Any]] ?? []).compactMap { t in
            guard let id = t["id"] as? String, let end = ms(t["end"]) else { return nil }
            return RunTimer(id: id, label: t["label"] as? String ?? "Timer", what: t["what"] as? String ?? "",
                            start: ms(t["start"]) ?? Date(), end: end)
        }
    }

    init(run: String, title: String, step: String, progress: String, started: Date, timers: [RunTimer]) {
        (self.run, self.title, self.step, self.progress, self.started, self.timers) = (run, title, step, progress, started, timers)
    }
}

/// The runs in progress, kept where the widgets can read them (the app group's folder).
enum RunStore {
    /// The app group, from the target's Info.plist (EveryomeAppGroup): group.app.everyome on iPhone and iPad,
    /// <team ID>.app.everyome on the Mac.
    static var group: String { Bundle.main.object(forInfoDictionaryKey: "EveryomeAppGroup") as? String ?? "group.app.everyome" }

    static var file: URL? {
        if let c = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group) {
            return c.appendingPathComponent("runs.json")
        }
        #if os(macOS)
        // Intent: the Mac app isn't sandboxed and has no app-group entitlement of its own (it is often ad-hoc signed),
        // so it writes straight into the folder the sandboxed widget reads.
        let home = FileManager.default.homeDirectoryForCurrentUser
        return home.appendingPathComponent("Library/Group Containers/\(group)/runs.json")
        #else
        return nil
        #endif
    }

    static func load() -> [RunSnapshot] {
        guard let f = file, let d = try? Data(contentsOf: f) else { return [] }
        let dec = JSONDecoder(); dec.dateDecodingStrategy = .secondsSince1970
        return (try? dec.decode([RunSnapshot].self, from: d)) ?? []
    }

    static func save(_ runs: [RunSnapshot]) {
        guard let f = file else { return }
        let enc = JSONEncoder(); enc.dateEncodingStrategy = .secondsSince1970
        try? FileManager.default.createDirectory(at: f.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? enc.encode(runs).write(to: f, options: .atomic)
    }

    /// The run a widget shows: the one with the soonest timer, else the one changed last.
    static func current(_ runs: [RunSnapshot], at now: Date = Date()) -> RunSnapshot? {
        runs.filter { $0.next.map { $0.end > now } ?? false }.min { $0.next!.end < $1.next!.end }
            ?? runs.max { $0.updated < $1.updated }
    }
}

/// Where widget and Live Activity taps go: everyome://open/<page> (notebook, tools, run).
enum RunLink {
    static func url(_ page: String) -> URL { URL(string: "everyome://open/\(page)")! }
    /// The page an everyome://open/... link asks for, or nil for other links (pairing).
    static func page(_ url: URL) -> String? {
        guard url.scheme == "everyome", url.host == "open" else { return nil }
        let p = url.path.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        return ["notebook", "tools", "run"].contains(p) ? p : "notebook"
    }
}

#if canImport(ActivityKit) && os(iOS)
/// The Live Activity of a run: on the Lock Screen and in the Dynamic Island while a protocol is being run.
struct RunAttributes: ActivityAttributes {
    struct ContentState: Codable, Hashable {
        var step: String
        var progress: String
        /// Timers still to go, soonest first (at most 3). The app can't update the activity while it is in the
        /// background, so the activity goes stale when the first rings and then shows the next one by itself.
        var timers: [RunTimer]
    }
    var run: String
    var title: String
}

extension RunAttributes.ContentState {
    init(_ s: RunSnapshot) {
        step = s.step
        progress = s.progress
        timers = Array(s.timers.sorted { $0.end < $1.end }.prefix(3))
    }

    /// The timer to show: the first, or once it has rung (the activity is stale), the next.
    func shown(stale: Bool) -> RunTimer? { stale ? (timers.count > 1 ? timers[1] : nil) : timers.first }
    /// The last timer has rung and nothing else is counting.
    func rang(stale: Bool) -> Bool { stale && timers.count == 1 }
}
#endif
