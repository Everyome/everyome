// Test only: the Mac app's relay (Mac/Sources/Relay.swift) carrying the pinned TLS connection to a real
// Everyome Pocket server, including a large upload. Listens on 127.0.0.1 only. Run by tests/test_apple.py:
//   RelayCheck <everyome://pair link with p=<relay port>> <server port>
import Foundation

@main
enum Main {
    static func main() async {
        let a = CommandLine.arguments
        guard a.count == 3, let link = URL(string: a[1]), let (mac, _) = MacLink.parse(link),
              let inner = UInt16(a[2]) else { print("usage: RelayCheck <link> <server port>"); exit(2) }
        let relay = Relay(outer: UInt16(mac.port), inner: inner, loopbackOnly: true)
        var problem: String? = "not started"
        relay.onState = { problem = $0 }
        relay.start()
        for _ in 0..<50 where problem != nil { try? await Task.sleep(for: .milliseconds(100)) }
        guard problem == nil else { print("FAIL relay: \(problem!)"); exit(1) }
        let c = PinnedClient(mac)
        for i in 1...20 {   // Intent: many short connections, as a sync makes, each closed cleanly
            let r = await c.send(path: "/api/health", method: "GET", headers: ["Connection": "close"], body: nil)
            guard r["status"] as? Int == 200 else { print("FAIL health \(i): \(r)"); exit(1) }
        }
        print("ok   20 requests through the relay")
        // Intent: a 3 MB body (like a photo) arrives whole: the pairing call rejects it, but only after reading it.
        let big = Data(repeating: 0x41, count: 3 << 20)
        let r = await c.send(path: "/api/sync/file?id=x&name=photo.jpg", method: "POST", headers: ["Authorization": "Bearer nope"], body: big)
        guard let s = r["status"] as? Int, s == 401 else { print("FAIL big body: \(r)"); exit(1) }
        print("ok   3 MB request carried (answer \(s))")
        relay.stop()
        print("all checks passed")
    }
}
