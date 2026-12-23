// Everyome for Mac: first-launch setup. The downloaded app is small; the first time it opens, it uses the uv bundled
// inside it (installers/uv.json, checksum-pinned) to put a private Python and Everyome in
// ~/Library/Application Support/Everyome. Nothing goes outside that folder, nothing needs an administrator, and
// deleting the folder (or the app's Help → Reinstall) starts again. Created by Helen R Horkan PhD. GPL-3.0-or-later.
import SwiftUI
import AppKit

enum Setup {
    /// Everyome's own folder: env/ (the Python environment), python/ (uv's Python), cache/ (downloads).
    static let home = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/Everyome")
    static let python = home.appendingPathComponent("env/bin/python")
    static let log = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".everyome/logs/setup.log")
    /// Which app version last set up the environment; a newer app checks its version is there on first open.
    static let marker = home.appendingPathComponent("set-up-by")

    /// The uv inside the app (Contents/MacOS/uv). Missing only in builds made without installers/fetch_uv.py.
    static var uv: URL? {
        Bundle.main.url(forAuxiliaryExecutable: "uv").flatMap { FileManager.default.isExecutableFile(atPath: $0.path) ? $0 : nil }
    }

    /// The Everyome version this app was built for (Info.plist EveryomeVersion, set by installers/mac/build.sh).
    static var version: String { Bundle.main.object(forInfoDictionaryKey: "EveryomeVersion") as? String ?? "" }

    static var isSetUp: Bool { FileManager.default.isExecutableFile(atPath: python.path) }
    static var needsRefresh: Bool { isSetUp && (try? String(contentsOf: marker, encoding: .utf8)) != version }

    struct Step { let title: String; let args: [String] }

    /// The uv commands. `upgrade`: newest Everyome on PyPI; otherwise at least this app's version (never a downgrade).
    static func steps(upgrade: Bool) -> [Step] {
        // Intent: EVERYOME_SPEC (only for testing an unreleased Everyome, e.g. a wheel built from the branch) replaces it.
        let want = ProcessInfo.processInfo.environment["EVERYOME_SPEC"]
            ?? (version.isEmpty ? "everyome[all]" : "everyome[all]>=\(version)")
        let install = Step(title: upgrade ? "Updating Everyome" : "Installing Everyome and its analyses (a few minutes)",
                           args: ["pip", "install", "--python", python.path] + (upgrade ? ["--upgrade", "everyome[all]"] : [want]))
        if upgrade && isSetUp { return [install] }
        return [
            Step(title: "Getting Python", args: ["python", "install", "3.12"]),
            Step(title: "Making Everyome's own environment",
                 args: ["venv", "--allow-existing", "--python", "3.12", home.appendingPathComponent("env").path]),
            install,
        ]
    }

    /// uv's settings: everything inside `home`; ignore any uv or conda setup the user has for their own work.
    static var environment: [String: String] {
        var env = ProcessInfo.processInfo.environment
        for k in ["VIRTUAL_ENV", "CONDA_PREFIX", "PYTHONHOME", "PYTHONPATH", "UV_INDEX_URL", "PIP_INDEX_URL"] { env[k] = nil }
        env["UV_PYTHON_INSTALL_DIR"] = home.appendingPathComponent("python").path
        env["UV_CACHE_DIR"] = home.appendingPathComponent("cache").path
        env["UV_PYTHON_PREFERENCE"] = "only-managed"
        env["UV_PYTHON_INSTALL_BIN"] = "0"   // no python3.12 link in ~/.local/bin, outside Everyome's folder
        env["UV_NO_CONFIG"] = "1"
        // Intent: trust the certificates macOS trusts (Keychain), as Safari does; uv's own list fails on networks that
        // inspect HTTPS with an institute's own certificate.
        env["UV_TLS_CA_STORE"] = "system"
        env["NO_COLOR"] = "1"
        return env
    }

    /// Runs the steps in order; `onStep` gets the index starting, `onLine` each line uv prints. Throws on the first failure.
    static func run(_ steps: [Step], onStep: @escaping @Sendable (Int) -> Void,
                    onLine: @escaping @Sendable (String) -> Void) async throws {
        guard let uv else { throw SetupError("This copy of Everyome has no installer inside it. Download it again from everyome.app.") }
        try FileManager.default.createDirectory(at: home, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: log.deletingLastPathComponent(), withIntermediateDirectories: true)
        if !FileManager.default.fileExists(atPath: log.path) { FileManager.default.createFile(atPath: log.path, contents: nil) }
        let out = try FileHandle(forWritingTo: log)
        out.seekToEndOfFile()
        defer { try? out.close() }
        out.write("\n== Everyome setup \(Date()) (app for Everyome \(version)) ==\n".data(using: .utf8)!)
        for (i, step) in steps.enumerated() {
            onStep(i)
            out.write("$ uv \(step.args.joined(separator: " "))\n".data(using: .utf8)!)
            let code = try await runUV(uv, step.args, log: out, onLine: onLine)
            if code != 0 {
                throw SetupError("“\(step.title)” didn't finish (uv exit code \(code)). Check the internet connection and try again; "
                                 + "the details are in Help → Show Setup Log.")
            }
        }
        try version.write(to: marker, atomically: true, encoding: .utf8)
    }

    private static func runUV(_ uv: URL, _ args: [String], log: FileHandle,
                              onLine: @escaping @Sendable (String) -> Void) async throws -> Int32 {
        let p = Process()
        p.executableURL = uv
        p.arguments = args
        p.environment = environment
        let pipe = Pipe()
        p.standardOutput = pipe
        p.standardError = pipe
        pipe.fileHandleForReading.readabilityHandler = { h in
            let d = h.availableData
            guard !d.isEmpty else { return }
            log.write(d)
            String(decoding: d, as: UTF8.self).split(whereSeparator: \.isNewline).forEach { onLine(String($0)) }
        }
        return try await withCheckedThrowingContinuation { c in
            p.terminationHandler = { p in
                pipe.fileHandleForReading.readabilityHandler = nil
                c.resume(returning: p.terminationStatus)
            }
            do { try p.run() } catch { c.resume(throwing: error) }
        }
    }
}

struct SetupError: LocalizedError {
    let text: String
    init(_ text: String) { self.text = text }
    var errorDescription: String? { text }
}

/// What the setup window shows.
@MainActor
final class SetupModel: ObservableObject {
    @Published var steps: [Setup.Step] = []
    @Published var current = 0
    @Published var lastLine = ""
    @Published var failure: String?
    @Published var done = false
}

struct SetupView: View {
    @ObservedObject var model: SetupModel
    let upgrade: Bool
    let retry: () -> Void
    let chooseOwn: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 12) {
                Image(nsImage: NSApp.applicationIconImage).resizable().frame(width: 56, height: 56)
                VStack(alignment: .leading, spacing: 4) {
                    Text(upgrade ? "Updating Everyome" : "Setting up Everyome").font(.title2.weight(.semibold))
                    Text(upgrade ? "Getting the newest Everyome. Your projects and lab book aren't touched."
                                 : "This happens once. Everyome downloads its own copy of Python and its analyses "
                                   + "(about 1.5 GB) into your Library folder. No administrator password is needed.")
                        .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
            }
            VStack(alignment: .leading, spacing: 8) {
                ForEach(Array(model.steps.enumerated()), id: \.offset) { i, step in
                    HStack(spacing: 8) {
                        Group {
                            if i < model.current || model.done { Image(systemName: "checkmark.circle.fill").foregroundStyle(.green) }
                            else if i == model.current && model.failure != nil { Image(systemName: "xmark.circle.fill").foregroundStyle(.red) }
                            else if i == model.current { ProgressView().controlSize(.small) }
                            else { Image(systemName: "circle").foregroundStyle(.tertiary) }
                        }.frame(width: 18)
                        Text(step.title)
                    }
                }
            }
            if let failure = model.failure {
                Text(failure).foregroundStyle(.red).fixedSize(horizontal: false, vertical: true)
            } else {
                Text(model.lastLine).font(.system(.caption, design: .monospaced)).foregroundStyle(.secondary)
                    .lineLimit(1).truncationMode(.middle)
            }
            HStack {
                if !upgrade { Button("Use a Python I already have…", action: chooseOwn) }
                Button("Show Setup Log") { NSWorkspace.shared.open(Setup.log) }
                Spacer()
                if model.failure != nil { Button("Try Again", action: retry).keyboardShortcut(.defaultAction) }
            }
        }
        .padding(22)
        .frame(width: 520)
    }
}
