// Everyome on Apple Watch: the protocol being run on the iPhone, mirrored. It shows the step ("18. Wash") and each
// timer counting down, and taps the wrist when one is up while the app is open. When the app isn't open, the
// iPhone's alarm or notification reaches the watch as usual, the run's Live Activity shows in the Smart Stack, and the
// Everyome complication (Watch/Complications) shows the step and countdown on the watch face.
// Created by Helen R Horkan PhD. GPL-3.0-or-later.
import SwiftUI
import WatchKit

extension Color {
    // Creation's pink and green, lightened for the watch's black background.
    static let eyPinkW = Color(red: 0xE8 / 255, green: 0x8C / 255, blue: 0xA0 / 255)
    static let eyGreenW = Color(red: 0x9C / 255, green: 0xCC / 255, blue: 0x7A / 255)
}

@main
struct EveryomeWatchApp: App {
    @StateObject private var model = WatchRuns()
    var body: some Scene {
        WindowGroup { RunsView().environmentObject(model) }
            // Intent: when the iPhone sends a change while the app is closed, take it so the watch face stays current.
            .backgroundTask(.watchConnectivity) { await WatchLink.shared.drain() }
    }
}

/// The runs the iPhone last sent, kept on the watch so the app opens on them straight away.
@MainActor
final class WatchRuns: ObservableObject {
    @Published var runs: [RunSnapshot] = []
    private var buzzed = Set<String>()
    private var ticker: Timer?

    init() {
        runs = RunStore.load()   // kept by WatchLink in the app group, where the complications read it too
        WatchLink.shared.onRuns = { [weak self] r in self?.runs = r }
        WatchLink.shared.start()
        // Intent: a tap on the wrist when a timer is up while Everyome is on screen (the system handles the rest).
        ticker = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.check() }
        }
    }

    private func check() {
        let now = Date()
        for r in runs { for t in r.timers where t.end <= now && t.end > now.addingTimeInterval(-5) && !buzzed.contains(t.id) {
            buzzed.insert(t.id)
            WKInterfaceDevice.current().play(.notification)
        } }
    }
}

struct RunsView: View {
    @EnvironmentObject var model: WatchRuns

    var body: some View {
        NavigationStack {
            Group {
                if model.runs.isEmpty {
                    VStack(spacing: 8) {
                        Image(systemName: "checklist").font(.title2).foregroundStyle(Color.eyPinkW)
                        Text("No protocol running").font(.headline)
                        Text("Run a protocol in Everyome on your iPhone and its steps and timers show here.")
                            .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
                    }
                } else {
                    TabView {
                        ForEach(model.runs.sorted { ($0.next?.end ?? .distantFuture) < ($1.next?.end ?? .distantFuture) },
                                id: \.run) { RunCard(run: $0) }
                    }
                    .tabViewStyle(.verticalPage)
                }
            }
            .navigationTitle("Everyome")
        }
    }
}

/// One run: the protocol, the step, every timer counting down, and how many steps are ticked.
struct RunCard: View {
    let run: RunSnapshot

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 8) {
                Text(run.title.uppercased()).font(.caption2.weight(.semibold)).foregroundStyle(Color.eyPinkW).lineLimit(1)
                Text(run.timers.isEmpty ? run.step : (run.next?.label ?? run.step)).font(.headline).lineLimit(3)
                TimelineView(.periodic(from: .now, by: 1)) { ctx in
                    VStack(alignment: .leading, spacing: 10) {
                        ForEach(run.timers.sorted { $0.end < $1.end }, id: \.id) { t in TimerRow(t: t, now: ctx.date) }
                    }
                }
                if !run.progress.isEmpty {
                    Text("\(run.progress) steps ticked").font(.footnote).foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

struct TimerRow: View {
    let t: RunTimer
    let now: Date

    var body: some View {
        let up = t.end <= now
        VStack(alignment: .leading, spacing: 3) {
            HStack(alignment: .firstTextBaseline) {
                Text(t.label).font(.footnote).lineLimit(1)
                Spacer(minLength: 4)
                Text(t.what).font(.caption2).foregroundStyle(.secondary)
            }
            if up {
                Text("Time's up").font(.title3.weight(.semibold)).foregroundStyle(Color.eyPinkW)
            } else {
                Text(timerInterval: now...t.end, countsDown: true)
                    .font(.system(.title, design: .rounded).monospacedDigit().weight(.semibold))
                    .foregroundStyle(Color.eyGreenW)
                ProgressView(timerInterval: t.start...t.end, countsDown: false) { EmptyView() } currentValueLabel: { EmptyView() }
                    .tint(Color.eyGreenW)
            }
        }
    }
}
