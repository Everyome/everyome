// Everyome for Mac: a normal Mac app (Dock icon, its own window, menus) that starts Everyome, shows it in its own
// window (WebWindow.swift), and lets paired phones and iPads sync through it (Relay.swift). Quitting here quits
// Everyome too; closing the window keeps it running so phones can still sync, and the Dock icon brings it back.
// Created by Helen R Horkan PhD. GPL-3.0-or-later.
import SwiftUI
import AppKit

@main
struct EveryomeMac: App {
    @NSApplicationDelegateAdaptor(Runner.self) private var runner

    var body: some Scene {
        // Intent: the window is made in AppKit (Runner.windows); this scene only carries the menus.
        Settings { EmptyView() }
            .commands {
                CommandGroup(replacing: .newItem) {
                    Button("Show Everyome Window") { runner.showWindow() }.keyboardShortcut("0")
                }
                CommandGroup(after: .toolbar) {
                    Button("Reload Page") { runner.windows?.reload() }.keyboardShortcut("r")
                }
                CommandGroup(replacing: .help) {
                    Button("Open Everyome in Browser") { NSWorkspace.shared.open(Runner.url) }
                    Button("Show Log") { NSWorkspace.shared.open(Runner.log) }
                    Button("Choose Python…") { runner.choosePython() }
                }
            }
    }
}

@MainActor
final class Runner: NSObject, NSApplicationDelegate, ObservableObject {
    static let port = 8777
    static let url = URL(string: "http://127.0.0.1:\(port)")!
    static let log = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".everyome/logs/app.log")
    @Published var status = "Starting…"
    private(set) var windows: WebWindows?
    private var python: Process?
    private var relays: [Relay] = []
    private var quitting = false

    /// The Python that has Everyome installed. Saved after the first choice; default is the usual venv.
    var pythonPath: String {
        get {
            UserDefaults.standard.string(forKey: "python")
                ?? FileManager.default.homeDirectoryForCurrentUser
                    .appendingPathComponent("Desktop/Everyome/everyome/.venv/bin/python").path
        }
        set { UserDefaults.standard.set(newValue, forKey: "python") }
    }

    func applicationDidFinishLaunching(_ n: Notification) {
        NSApp.setActivationPolicy(.regular)   // Dock icon and menu bar, like any Mac app
        Task { await start() }
    }

    func start() async {
        if await Runner.alive() {
            // Intent: an Everyome started some other way is already here; show it, but phones can't come through
            // this app because that Everyome holds the phone ports itself.
            status = "Everyome was already running outside this app, so phones sync only if the firewall allows Python."
            showWindow()
            warnAlreadyRunning()
            return
        }
        guard FileManager.default.isExecutableFile(atPath: pythonPath) else {
            status = "Can't find Python for Everyome."
            choosePython()
            return
        }
        try? FileManager.default.createDirectory(at: Runner.log.deletingLastPathComponent(), withIntermediateDirectories: true)
        if !FileManager.default.fileExists(atPath: Runner.log.path) { FileManager.default.createFile(atPath: Runner.log.path, contents: nil) }
        let out = try? FileHandle(forWritingTo: Runner.log)
        out?.seekToEndOfFile()

        let p = Process()
        p.executableURL = URL(fileURLWithPath: pythonPath)
        p.arguments = ["-m", "everyome", "--no-browser", "--port", "\(Runner.port)"]
        var env = ProcessInfo.processInfo.environment
        env["EVERYOME_POCKET_BEHIND_APP"] = "1"   // Python listens on 127.0.0.1 only; this app faces the network
        p.environment = env
        p.standardOutput = out
        p.standardError = out
        p.terminationHandler = { [weak self] _ in
            // Intent: Quit on the Everyome page stops Python; the app goes with it.
            Task { @MainActor in if !(self?.quitting ?? true) { self?.quitting = true; NSApp.terminate(nil) } }
        }
        do { try p.run() } catch {
            status = "Everyome didn't start: \(error.localizedDescription)"
            fail(status)
            return
        }
        python = p

        for (outer, inner) in [(8778, 18778), (8779, 18779)] {
            let r = Relay(outer: UInt16(outer), inner: UInt16(inner))
            r.onState = { [weak self] problem in Task { @MainActor in if let problem { self?.status = problem } } }
            r.start()
            relays.append(r)
        }
        for _ in 0..<80 where !(await Runner.alive()) { try? await Task.sleep(for: .milliseconds(250)) }
        if await Runner.alive() {
            status = "Running"
            showWindow()
        } else {
            status = "Everyome didn't start. See the log (Help → Show Log)."
            fail(status)
        }
    }

    static func alive() async -> Bool {
        var r = URLRequest(url: url.appendingPathComponent("api/health"))
        r.timeoutInterval = 1
        return ((try? await URLSession.shared.data(for: r))?.1 as? HTTPURLResponse)?.statusCode == 200
    }

    func showWindow() {
        if windows == nil { windows = WebWindows(home: Runner.url) }
        windows?.showMain()
    }

    private func fail(_ text: String) {
        let a = NSAlert()
        a.messageText = "Everyome didn't start"
        a.informativeText = text
        a.addButton(withTitle: "Show Log")
        a.addButton(withTitle: "OK")
        NSApp.activate(ignoringOtherApps: true)
        if a.runModal() == .alertFirstButtonReturn { NSWorkspace.shared.open(Runner.log) }
    }

    private func warnAlreadyRunning() {
        let a = NSAlert()
        a.messageText = "Everyome was already open"
        a.informativeText = "It was started outside this app, so phones and iPads can't sync through the app. "
            + "To fix this, choose Quit in Everyome, then open this app again."
        a.runModal()
    }

    func choosePython() {
        let panel = NSOpenPanel()
        panel.message = "Choose the Python that runs Everyome (usually everyome/.venv/bin/python)."
        panel.showsHiddenFiles = true
        panel.canChooseDirectories = false
        NSApp.activate(ignoringOtherApps: true)
        if panel.runModal() == .OK, let u = panel.url {
            pythonPath = u.path
            Task { await start() }
        }
    }

    // MARK: Window and quitting

    /// Clicking the Dock icon brings the window back after it was closed.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if python != nil || windows != nil { showWindow() }
        return true
    }

    /// Closing the window keeps Everyome running, so paired phones can still sync.
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }

    /// ⌘Q: ask Everyome to stop cleanly first (closes cluster tunnels; jobs on the cluster keep running).
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if quitting || python == nil { return .terminateNow }
        quitting = true
        relays.forEach { $0.stop() }
        var r = URLRequest(url: Runner.url.appendingPathComponent("api/quit"))
        r.httpMethod = "POST"
        r.setValue("quit", forHTTPHeaderField: "x-everyome")
        r.timeoutInterval = 3
        let p = python
        Task {
            _ = try? await URLSession.shared.data(for: r)
            for _ in 0..<30 where p?.isRunning == true { try? await Task.sleep(for: .milliseconds(100)) }
            if p?.isRunning == true { p?.terminate() }
            NSApp.reply(toApplicationShouldTerminate: true)
        }
        return .terminateLater
    }

    func applicationWillTerminate(_ n: Notification) {
        if python?.isRunning == true { python?.terminate() }
    }
}
