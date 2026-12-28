// Everyome on the Apple Watch face: the protocol being run on the iPhone, as complications. They show the step
// ("18. Wash") and the timer that rings next, counting down on the face without the app open. They read the runs the
// watch app keeps in the app group (RunStore), which it updates whenever the iPhone sends them (Run/WatchLink.swift).
// Created by Helen R Horkan PhD. GPL-3.0-or-later.
import SwiftUI
import WidgetKit

// Creation's pink and green, lightened for the watch's black background (as in the watch app).
private let pink = Color(red: 0xE8 / 255, green: 0x8C / 255, blue: 0xA0 / 255)
private let green = Color(red: 0x9C / 255, green: 0xCC / 255, blue: 0x7A / 255)

@main
struct EveryomeComplications: WidgetBundle {
    var body: some Widget { RunComplication() }
}

struct RunFaceEntry: TimelineEntry {
    let date: Date
    let run: RunSnapshot?
}

struct RunFaceProvider: TimelineProvider {
    static let sample = RunSnapshot(run: "demo", title: "Bead clean-up", step: "18. Wash", progress: "12 of 30",
                                    started: Date(), timers: [RunTimer(id: "t", label: "18. Wash", what: "5 min",
                                                                       start: Date(), end: Date().addingTimeInterval(272))])
    func placeholder(in context: Context) -> RunFaceEntry { RunFaceEntry(date: Date(), run: RunFaceProvider.sample) }

    func getSnapshot(in context: Context, completion: @escaping (RunFaceEntry) -> Void) {
        let now = Date()
        completion(RunFaceEntry(date: now, run: context.isPreview ? RunFaceProvider.sample : RunStore.current(RunStore.load(), at: now)))
    }

    /// Intent: one entry now and one as each timer rings, so the face moves on to the next timer by itself.
    /// The watch app reloads the timeline whenever the iPhone sends a change.
    func getTimeline(in context: Context, completion: @escaping (Timeline<RunFaceEntry>) -> Void) {
        let now = Date(), runs = RunStore.load()
        let ends = Set(runs.flatMap { $0.timers.map(\.end) }.filter { $0 > now }).sorted().prefix(10)
        let entries = [RunFaceEntry(date: now, run: RunStore.current(runs, at: now))]
            + ends.map { RunFaceEntry(date: $0, run: RunStore.current(runs, at: $0.addingTimeInterval(1))) }
        completion(Timeline(entries: entries, policy: .never))
    }
}

struct RunComplication: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "EveryomeRunFace", provider: RunFaceProvider()) { entry in
            RunFaceView(entry: entry).containerBackground(for: .widget) { Color.clear }
        }
        .configurationDisplayName("Everyome run")
        .description("The step and timer of the protocol you're running on your iPhone.")
        .supportedFamilies([.accessoryCircular, .accessoryCorner, .accessoryRectangular, .accessoryInline])
    }
}

struct RunFaceView: View {
    let entry: RunFaceEntry
    @Environment(\.widgetFamily) private var family

    /// The timer still going at this entry's time, if any.
    private var timer: RunTimer? { entry.run?.timers.filter { $0.end > entry.date }.min { $0.end < $1.end } }

    var body: some View {
        switch family {
        case .accessoryCorner: corner
        case .accessoryRectangular: rectangular
        case .accessoryInline: inline
        default: circular
        }
    }

    private func countdown(_ t: RunTimer) -> Text { Text(timerInterval: Date()...t.end, countsDown: true) }

    private func ring(_ t: RunTimer) -> some View {
        ProgressView(timerInterval: t.start...t.end, countsDown: true) { EmptyView() } currentValueLabel: { EmptyView() }
            .progressViewStyle(.circular).tint(green)
    }

    private var circular: some View {
        ZStack {
            AccessoryWidgetBackground()
            if let t = timer {
                ring(t).widgetAccentable()
                countdown(t).font(.system(size: 12, weight: .semibold, design: .rounded).monospacedDigit())
                    .multilineTextAlignment(.center).minimumScaleFactor(0.6).padding(.horizontal, 6)
            } else {
                Image(systemName: entry.run == nil ? "book.closed" : "checklist").font(.title3).foregroundStyle(pink)
                    .widgetAccentable()
            }
        }
    }

    private var corner: some View {
        Group {
            if let t = timer {
                Image(systemName: "timer").font(.title3).foregroundStyle(green).widgetAccentable()
                    .widgetLabel { countdown(t).monospacedDigit() }
            } else {
                Image(systemName: entry.run == nil ? "book.closed" : "checklist").font(.title3).foregroundStyle(pink)
                    .widgetAccentable()
                    .widgetLabel { Text(entry.run?.step ?? "Everyome") }
            }
        }
    }

    private var rectangular: some View {
        VStack(alignment: .leading, spacing: 1) {
            if let run = entry.run {
                Text(run.title.uppercased()).font(.caption2.weight(.semibold)).foregroundStyle(pink).lineLimit(1)
                    .widgetAccentable()
                Text(timer?.label ?? run.step).font(.headline).lineLimit(1)
                if let t = timer {
                    countdown(t).font(.system(.title3, design: .rounded).monospacedDigit().weight(.semibold))
                        .foregroundStyle(green)
                } else {
                    Text(run.progress.isEmpty ? "No timer running" : "\(run.progress) steps ticked")
                        .font(.caption).foregroundStyle(.secondary)
                }
            } else {
                Text("EVERYOME").font(.caption2.weight(.semibold)).foregroundStyle(pink).widgetAccentable()
                Text("No protocol running").font(.headline).lineLimit(1)
                Text("Run one on your iPhone").font(.caption).foregroundStyle(.secondary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var inline: some View {
        Group {
            if let t = timer { Text("\(t.label) · ") + countdown(t) }
            else if let run = entry.run { Text(run.step) }
            else { Text("Everyome") }
        }
    }
}
