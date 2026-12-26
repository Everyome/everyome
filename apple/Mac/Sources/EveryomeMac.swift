// Everyome for Mac: a normal Mac app (Dock icon, its own window, menus) that sets up its own Python on first launch
// (Setup.swift), starts Everyome, shows it in its own window (WebWindow.swift), and lets paired phones and iPads sync
// through it (Relay.swift). Quitting here quits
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
                CommandGroup(after: .appInfo) {
                    Button("Update Everyome…") { runner.update() }
                }
                CommandGroup(replacing: .newItem) {
                    Button("Show Everyome Window") { runner.showWindow() }.keyboardShortcut("0")
                }
                CommandGroup(after: .toolbar) {
                    Button("Reload Page") { runner.windows?.reload() }.keyboardShortcut("r")
                }
                CommandGroup(replacing: .help) {
                    Button("Open Everyome in Browser") { NSWorkspace.shared.open(Runner.url) }
                    Button("Show Log") { NSWorkspace.shared.open(Runner.log) }
                    Button("Show Setup Log") { NSWorkspace.shared.open(Setup.log) }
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
    private var setupWindow: NSWindow?

    /// A Python the user chose (Help → Choose Python…), for people who installed Everyome themselves.
    var chosenPython: String? {
        get { UserDefaults.standard.string(forKey: "python") }
        set { UserDefaults.standard.set(newValue, forKey: "python") }
    }

    func applicationDidFinishLaunching(_ n: Notification) {
        // Intent: `Everyome --setup-only` does the first-launch setup with no window and exits (used by CI and
        // installers/mac/build.sh --test to check a built app end to end).
        if CommandLine.arguments.contains("--setup-only") {
            NSApp.setActivationPolicy(.prohibited)
            Task {
                do {
                    try await Setup.run(Setup.steps(upgrade: false), onStep: { print("step \($0 + 1)") }, onLine: { print($0) })
                    exit(0)
                } catch { print(error.localizedDescription); exit(1) }
            }
            return
        }
        NSApp.setActivationPolicy(.regular)   // Dock icon and menu bar, like any Mac app
        MacRunCenter.shared.start()
        RunOpener.handler = { [weak self] page in self?.open(page: page) }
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
        // Intent: the user's own Python if they chose one; otherwise Everyome's own, set up (or refreshed after the app
        // was updated) first.
        let pythonPath: String
        if let own = chosenPython, FileManager.default.isExecutableFile(atPath: own) {
            pythonPath = own
        } else if Setup.isSetUp && !Setup.needsRefresh {
            pythonPath = Setup.python.path
        } else {
            runSetup(upgrade: false)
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
        // Intent: tells the page this app updates Everyome (its Update button asks the app); not for a chosen Python,
        // which the user updates the way they installed it.
        if pythonPath == Setup.python.path { env["EVERYOME_APP"] = "mac" } else { env.removeValue(forKey: "EVERYOME_APP") }
        p.environment = env
        p.standardOutput = out
        p.standardError = out
        p.terminationHandler = { [weak self] ended in
            // Intent: Quit on the Everyome page stops Python; the app goes with it.
            Task { @MainActor in
                // Intent: only when the Python this app is using stops by itself (Quit on the page); not when Update
                // or Choose Python stopped it on purpose (they clear `python` first).
                guard let self, !self.quitting, self.python === ended else { return }
                self.quitting = true
                NSApp.terminate(nil)
            }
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
        if windows == nil {
            windows = WebWindows(home: Runner.url)
            windows?.onUpdate = { [weak self] in self?.update() }   // the page's Update button (a newer Everyome is out)
            windows?.onRun = { MacRunCenter.shared.handle($0) }     // timers and widgets of a protocol run
            if let p = pendingPage { pendingPage = nil; windows?.open(page: p) }
        }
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
        panel.message = "Choose a Python that has Everyome installed (for example ~/miniforge3/envs/everyome/bin/python)."
        panel.showsHiddenFiles = true
        panel.canChooseDirectories = false
        NSApp.activate(ignoringOtherApps: true)
        if panel.runModal() == .OK, let u = panel.url {
            chosenPython = u.path
            setupWindow?.close()
            setupWindow = nil
            Task { await restart() }
        }
    }

    // MARK: Setup and updates

    /// Shows the setup window and runs the steps; on success opens Everyome.
    func runSetup(upgrade: Bool) {
        let model = SetupModel()
        model.steps = Setup.steps(upgrade: upgrade)
        let go: () -> Void = { [weak self] in
            model.failure = nil
            model.current = 0
            Task { @MainActor in
                do {
                    try await Setup.run(model.steps,
                                        onStep: { i in Task { @MainActor in model.current = i } },
                                        onLine: { l in Task { @MainActor in model.lastLine = l } })
                    model.done = true
                    try? await Task.sleep(for: .milliseconds(600))
                    self?.setupWindow?.close()
                    self?.setupWindow = nil
                    await self?.start()
                } catch {
                    model.failure = error.localizedDescription
                }
            }
        }
        let view = SetupView(model: model, upgrade: upgrade, retry: go, chooseOwn: { [weak self] in self?.choosePython() })
        let w = NSWindow(contentViewController: NSHostingController(rootView: view))
        w.title = upgrade ? "Update Everyome" : "Set up Everyome"
        w.styleMask = [.titled, .closable, .miniaturizable]
        w.isReleasedWhenClosed = false
        w.center()
        setupWindow = w
        NSApp.activate(ignoringOtherApps: true)
        w.makeKeyAndOrderFront(nil)
        go()
    }

    /// Everyome → Update Everyome…: newest Everyome from PyPI into the app's own environment, then start again.
    func update() {
        let a = NSAlert()
        if chosenPython != nil {
            a.messageText = "Everyome runs from your own Python"
            a.informativeText = "Update it the way you installed it, for example: pip install -U \"everyome[all]\"."
            a.runModal()
            return
        }
        a.messageText = "Update Everyome?"
        a.informativeText = "Everyome closes, gets the newest version, and opens again. Your projects and lab book "
            + "stay as they are; jobs on the cluster keep running."
        a.addButton(withTitle: "Update")
        a.addButton(withTitle: "Cancel")
        guard a.runModal() == .alertFirstButtonReturn else { return }
        Task {
            await stopPython()
            runSetup(upgrade: true)
        }
    }

    /// Stops Everyome's Python (as Quit would) without closing the app, then starts it again.
    func restart() async {
        await stopPython()
        await start()
    }

    private func stopPython() async {
        guard let p = python else { return }
        python = nil
        relays.forEach { $0.stop() }
        relays = []
        var r = URLRequest(url: Runner.url.appendingPathComponent("api/quit"))
        r.httpMethod = "POST"
        r.setValue("quit", forHTTPHeaderField: "x-everyome")
        r.timeoutInterval = 3
        _ = try? await URLSession.shared.data(for: r)
        for _ in 0..<50 where p.isRunning { try? await Task.sleep(for: .milliseconds(100)) }
        if p.isRunning { p.terminate() }
    }

    // MARK: Widget links (everyome://open/notebook, /tools, /run)

    private var pendingPage: String?

    func application(_ app: NSApplication, open urls: [URL]) {
        guard let page = urls.compactMap(RunLink.page).first else { return }
        open(page: page)
    }

    func open(page: String) {
        if let windows { windows.open(page: page) } else { pendingPage = page }   // still starting: after the window opens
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
