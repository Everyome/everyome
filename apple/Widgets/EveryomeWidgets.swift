// Everyome's widgets (iPhone, iPad and Mac) and, on iPhone and iPad, the Live Activity of a protocol run
// (Lock Screen and Dynamic Island). They show what the app last wrote to RunStore: the run in progress, its step
// ("18. Wash") and the timer that rings next. With no run, the widget opens the lab book or Bench tools.
// Created by Helen R Horkan PhD. GPL-3.0-or-later.
import SwiftUI
import WidgetKit
#if canImport(ActivityKit) && os(iOS)
import ActivityKit
#endif

// The Everyome house colours: Creation's text pink and green (design/themes/house.py), legible on white.
extension Color {
    static let eyPink = Color(red: 0xB0 / 255, green: 0x56 / 255, blue: 0x6A / 255)    // primary #B0566A
    static let eyGreen = Color(red: 0x4A / 255, green: 0x7A / 255, blue: 0x30 / 255)   // accent #4A7A30
}

@main
struct EveryomeWidgets: WidgetBundle {
    var body: some Widget {
        RunWidget()
        #if canImport(ActivityKit) && os(iOS)
        RunLiveActivity()
        #endif
    }
}

// MARK: The widget

struct RunEntry: TimelineEntry {
    let date: Date
    let run: RunSnapshot?
}

struct RunProvider: TimelineProvider {
    static let sample = RunSnapshot(run: "demo", title: "Bead clean-up", step: "18. Wash", progress: "12 of 30",
                                    started: Date(), timers: [RunTimer(id: "t", label: "18. Wash", what: "5 min",
                                                                       start: Date(), end: Date().addingTimeInterval(272))])
    func placeholder(in context: Context) -> RunEntry { RunEntry(date: Date(), run: RunProvider.sample) }

    func getSnapshot(in context: Context, completion: @escaping (RunEntry) -> Void) {
        let now = Date()
        completion(RunEntry(date: now, run: context.isPreview ? RunProvider.sample : RunStore.current(RunStore.load(), at: now)))
    }

    /// Intent: one entry now, and one as each timer rings, so the widget moves on to the next timer by itself.
    func getTimeline(in context: Context, completion: @escaping (Timeline<RunEntry>) -> Void) {
        let now = Date(), runs = RunStore.load()
        let ends = Set(runs.flatMap { $0.timers.map(\.end) }.filter { $0 > now }).sorted().prefix(10)
        let entries = [RunEntry(date: now, run: RunStore.current(runs, at: now))]
            + ends.map { RunEntry(date: $0, run: RunStore.current(runs, at: $0.addingTimeInterval(1))) }
        completion(Timeline(entries: entries, policy: .never))   // the app reloads it when the run changes
    }
}

struct RunWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "EveryomeRun", provider: RunProvider()) { entry in
            RunWidgetView(entry: entry)
                .containerBackground(for: .widget) { Color(.sRGB, white: 1, opacity: 1) }
        }
        .configurationDisplayName("Everyome")
        .description("The protocol you're running, its step and timer; or a way into your lab book.")
        #if os(iOS)
        .supportedFamilies([.systemSmall, .systemMedium, .accessoryRectangular, .accessoryCircular, .accessoryInline])
        #else
        .supportedFamilies([.systemSmall, .systemMedium])
        #endif
    }
}

/// A timer still going at this entry's time (a timer that has rung shows as "Time's up").
private func liveTimer(_ run: RunSnapshot?, at date: Date) -> RunTimer? {
    run?.timers.filter { $0.end > date }.min { $0.end < $1.end }
}

struct RunWidgetView: View {
    let entry: RunEntry
    var size: WidgetFamily? = nil   // for previews and layout checks; the system's own size otherwise
    @Environment(\.widgetFamily) private var family

    var body: some View {
        switch size ?? family {
        #if os(iOS)
        case .accessoryInline: inline
        case .accessoryCircular: circular
        case .accessoryRectangular: rectangular
        #endif
        case .systemMedium: medium
        default: small
        }
    }

    private var timer: RunTimer? { liveTimer(entry.run, at: entry.date) }
    private var runLink: URL { RunLink.url(entry.run == nil ? "notebook" : "run") }

    private var mark: some View {
        HStack(spacing: 4) {
            Image(systemName: "book.closed").foregroundStyle(Color.eyPink)
            Text("EVERYOME").font(.caption2.weight(.semibold)).tracking(1.5).foregroundStyle(.secondary)
        }
    }

    @ViewBuilder private func countdown(_ t: RunTimer, size: Font) -> some View {
        Text(timerInterval: Date()...t.end, countsDown: true)
            .font(size.monospacedDigit().weight(.semibold))
            .foregroundStyle(Color.eyGreen)
    }

    private var small: some View {
        VStack(alignment: .leading, spacing: 4) {
            mark
            Spacer(minLength: 0)
            if let run = entry.run {
                Text(timer?.label ?? run.step).font(.headline).lineLimit(2)
                if let t = timer { countdown(t, size: .title2) } else { Text(run.progress.isEmpty ? run.title : "\(run.progress) ticked").font(.caption).foregroundStyle(.secondary) }
                Text(run.title).font(.caption2).foregroundStyle(.secondary).lineLimit(1)
            } else {
                Text("Lab book").font(.headline)
                Text("No protocol running").font(.caption).foregroundStyle(.secondary)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
        .widgetURL(runLink)
    }

    private var medium: some View {
        HStack(alignment: .top, spacing: 14) {
            VStack(alignment: .leading, spacing: 4) {
                mark
                Spacer(minLength: 0)
                if let run = entry.run {
                    Text(run.title).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                    Text(timer?.label ?? run.step).font(.headline).lineLimit(2)
                    if let t = timer {
                        countdown(t, size: .title)
                        Text("\(t.what) timer").font(.caption2).foregroundStyle(.secondary)
                    } else if !run.progress.isEmpty {
                        Text("\(run.progress) steps ticked").font(.caption).foregroundStyle(.secondary)
                    }
                } else {
                    Text("Nothing running").font(.headline)
                    Text("Open a protocol and choose Run this protocol.").font(.caption).foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            VStack(spacing: 8) {
                Link(destination: RunLink.url("notebook")) { button("Lab book", "book.closed") }
                Link(destination: RunLink.url("tools")) { button("Bench tools", "flask") }
                if entry.run != nil { Link(destination: RunLink.url("run")) { button("The run", "checklist") } }
            }
            .frame(width: 118)
        }
    }

    private func button(_ title: String, _ icon: String) -> some View {
        Label(title, systemImage: icon)
            .font(.caption.weight(.medium))
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, 6).padding(.horizontal, 8)
            .overlay(Rectangle().stroke(Color.secondary.opacity(0.35), lineWidth: 1))
    }

    #if os(iOS)
    private var inline: some View {
        Group {
            if let t = timer { Text("\(t.label) · ") + Text(timerInterval: Date()...t.end, countsDown: true) }
            else if let run = entry.run { Text(run.step) }
            else { Text("Everyome lab book") }
        }
        .widgetURL(runLink)
    }

    private var circular: some View {
        Group {
            if let t = timer {
                ProgressView(timerInterval: t.start...t.end, countsDown: true) { Text("") } currentValueLabel: {
                    Text(timerInterval: Date()...t.end, countsDown: true).font(.caption2.monospacedDigit()).multilineTextAlignment(.center)
                }
                .progressViewStyle(.circular)
            } else {
                ZStack { AccessoryWidgetBackground(); Image(systemName: entry.run == nil ? "book.closed" : "checklist") }
            }
        }
        .widgetURL(runLink)
    }

    private var rectangular: some View {
        VStack(alignment: .leading, spacing: 1) {
            if let run = entry.run {
                Text(timer?.label ?? run.step).font(.headline).lineLimit(1)
                if let t = timer { Text(timerInterval: Date()...t.end, countsDown: true).font(.body.monospacedDigit()) }
                else { Text(run.progress.isEmpty ? run.title : "\(run.progress) ticked").font(.caption) }
                Text(run.title).font(.caption2).foregroundStyle(.secondary).lineLimit(1)
            } else {
                Text("Everyome").font(.headline)
                Text("Lab book").font(.caption)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .widgetURL(runLink)
    }
    #endif
}

// MARK: The Live Activity (iPhone and iPad)

#if canImport(ActivityKit) && os(iOS)
extension Color {
    static let eyInk = Color(red: 0x1E / 255, green: 0x14 / 255, blue: 0x18 / 255)     // ink #1E1418
    static let eyMuted = Color(white: 0.36)                                              // legible grey on white
}

struct RunLiveActivity: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: RunAttributes.self) { context in
            RunActivityView(context: context)
                .widgetURL(RunLink.url("run"))
        } dynamicIsland: { context in
            let s = context.state, t = s.shown(stale: context.isStale), rang = s.rang(stale: context.isStale)
            return DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    Image(systemName: t == nil ? (rang ? "bell.fill" : "checklist") : "timer")
                        .font(.title2).foregroundStyle(Color.eyPink).padding(.leading, 4)
                }
                DynamicIslandExpandedRegion(.trailing) {
                    Group {
                        if let t {
                            Text(timerInterval: Date()...t.end, countsDown: true)
                                .font(.title2.monospacedDigit().weight(.semibold)).foregroundStyle(Color.eyGreen)
                        } else if rang { Text("Time's up").font(.headline).foregroundStyle(Color.eyPink) }
                        else if !s.progress.isEmpty { Text(s.progress).font(.headline.monospacedDigit()) }
                    }
                    .frame(width: 110, alignment: .trailing).padding(.trailing, 4)
                }
                DynamicIslandExpandedRegion(.bottom) {
                    // Intent: the step's name gets the whole width, under the island.
                    VStack(alignment: .leading, spacing: 6) {
                        Text(t?.label ?? s.step).font(.headline).lineLimit(2)
                        if let t {
                            ProgressView(timerInterval: t.start...t.end, countsDown: false) { EmptyView() } currentValueLabel: { EmptyView() }
                                .tint(Color.eyGreen)
                        }
                        HStack {
                            Text(context.attributes.title).lineLimit(1)
                            Spacer()
                            if t != nil, !s.progress.isEmpty { Text("\(s.progress) ticked") }
                        }
                        .font(.caption).foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            } compactLeading: {
                Image(systemName: t == nil ? "checklist" : "timer").foregroundStyle(Color.eyPink)
            } compactTrailing: {
                if let t {
                    Text(timerInterval: Date()...t.end, countsDown: true)
                        .monospacedDigit().foregroundStyle(Color.eyGreen).frame(maxWidth: 56)
                } else if rang { Image(systemName: "bell.fill").foregroundStyle(Color.eyPink) }
                else { Text(s.step.components(separatedBy: ".").first ?? "").monospacedDigit() }
            } minimal: {
                if let t {
                    Text(timerInterval: Date()...t.end, countsDown: true).monospacedDigit().font(.caption2).foregroundStyle(Color.eyGreen)
                } else { Image(systemName: rang ? "bell.fill" : "checklist").foregroundStyle(Color.eyPink) }
            }
            .widgetURL(RunLink.url("run"))
            .keylineTint(Color.eyPink)
        }
        // Intent: the run's Live Activity also shows in the Apple Watch Smart Stack (and CarPlay), in its small size.
        .supplementalActivityFamilies([.small])
    }
}

/// The Lock Screen card, or on Apple Watch (the small family) the step and its countdown.
struct RunActivityView: View {
    let context: ActivityViewContext<RunAttributes>
    @Environment(\.activityFamily) private var family

    var body: some View {
        if family == .small {
            RunWatchActivity(context: context).padding(10)
        } else {
            RunLockScreen(context: context)
                .padding(16)
                .activityBackgroundTint(Color.white)
                .activitySystemActionForegroundColor(Color.eyPink)
        }
    }
}

/// The Smart Stack on Apple Watch: dark ground, the step, then the timer large.
struct RunWatchActivity: View {
    let context: ActivityViewContext<RunAttributes>

    var body: some View {
        let s = context.state, t = s.shown(stale: context.isStale), rang = s.rang(stale: context.isStale)
        VStack(alignment: .leading, spacing: 2) {
            HStack(spacing: 4) {
                Image(systemName: t == nil ? "checklist" : "timer")
                Text(context.attributes.title).lineLimit(1)
            }
            .font(.caption2.weight(.semibold)).foregroundStyle(Color(red: 0.91, green: 0.55, blue: 0.63))
            Text(t?.label ?? s.step).font(.headline).lineLimit(1)
            if let t {
                Text(timerInterval: Date()...t.end, countsDown: true)
                    .font(.title2.monospacedDigit().weight(.semibold)).foregroundStyle(Color(red: 0.61, green: 0.8, blue: 0.48))
            } else if rang {
                Text("Time's up").font(.title3.weight(.semibold)).foregroundStyle(Color(red: 0.91, green: 0.55, blue: 0.63))
            } else if !s.progress.isEmpty {
                Text("\(s.progress) ticked").font(.footnote).foregroundStyle(.secondary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// The Lock Screen: the step ("18. Wash") large, the timer beside it, the protocol and progress beneath.
struct RunLockScreen: View {
    let context: ActivityViewContext<RunAttributes>

    var body: some View {
        let s = context.state, t = s.shown(stale: context.isStale), rang = s.rang(stale: context.isStale)
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 5) {
                Image(systemName: "book.closed").foregroundStyle(Color.eyPink)
                Text("EVERYOME").font(.caption2.weight(.semibold)).tracking(1.5).foregroundStyle(Color.eyPink)
                Text(context.attributes.title).font(.caption.weight(.medium)).foregroundStyle(Color.eyMuted).lineLimit(1)
            }
            HStack(alignment: .center, spacing: 12) {
                Text(t?.label ?? s.step).font(.title3.weight(.semibold)).foregroundStyle(Color.eyInk)
                    .lineLimit(2).minimumScaleFactor(0.85)
                Spacer(minLength: 0)
                if let t {
                    Text(timerInterval: Date()...t.end, countsDown: true)
                        .font(.title.monospacedDigit().weight(.semibold)).foregroundStyle(Color.eyGreen)
                        .multilineTextAlignment(.trailing).frame(width: 120, alignment: .trailing)
                } else if rang { Text("Time's up").font(.title3.weight(.semibold)).foregroundStyle(Color.eyPink) }
            }
            if let t {
                ProgressView(timerInterval: t.start...t.end, countsDown: false) { EmptyView() } currentValueLabel: { EmptyView() }
                    .tint(Color.eyGreen)
            }
            // Intent: the other timers each count down on their own line, so nothing waits on the app to move on.
            ForEach(s.timers.filter { $0.id != t?.id && !(context.isStale && $0.id == s.timers.first?.id) }, id: \.id) { o in
                HStack {
                    Text(o.label).lineLimit(1)
                    Spacer()
                    Text(timerInterval: Date()...o.end, countsDown: true).monospacedDigit()
                        .multilineTextAlignment(.trailing).frame(width: 80, alignment: .trailing)
                }
                .font(.subheadline.weight(.medium)).foregroundStyle(Color.eyInk)
            }
            HStack {
                if let t { Text("\(t.what) timer") }
                Spacer()
                if !s.progress.isEmpty { Text("\(s.progress) steps ticked") }
            }
            .font(.caption).foregroundStyle(Color.eyMuted)
        }
    }
}
#endif
