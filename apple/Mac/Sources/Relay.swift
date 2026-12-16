// Everyome for Mac: passes phone connections through to Everyome's own sync server.
// Why: on managed Macs the firewall only lets signed apps accept connections from the network. This signed
// app listens on the network ports (8778 sync, 8779 setup) and forwards bytes, unchanged, to the Python
// servers on 127.0.0.1 (ports + 10000). TLS ends in Python, so this relay never sees lab-book contents.
import Foundation
import Network

// Intent: all state is touched only on `queue` (a serial queue), hence @unchecked Sendable.
final class Relay: @unchecked Sendable {
    let outer: UInt16, inner: UInt16
    private var listener: NWListener?
    private let queue: DispatchQueue
    var onState: ((String?) -> Void)?   // nil = listening; otherwise a plain-language problem

    let loopbackOnly: Bool   // tests listen on 127.0.0.1 only, so they never open a port to the network

    init(outer: UInt16, inner: UInt16, loopbackOnly: Bool = false) {
        self.outer = outer; self.inner = inner; self.loopbackOnly = loopbackOnly
        queue = DispatchQueue(label: "everyome.relay.\(outer)")
    }

    func start() {
        do {
            let params = NWParameters.tcp
            if loopbackOnly { params.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: NWEndpoint.Port(rawValue: outer)!) }
            let l = loopbackOnly ? try NWListener(using: params) : try NWListener(using: params, on: NWEndpoint.Port(rawValue: outer)!)
            l.newConnectionHandler = { [weak self] c in self?.accept(c) }
            l.stateUpdateHandler = { [weak self] s in
                guard let self else { return }
                switch s {
                case .ready: self.onState?(nil)
                case .failed(let e): self.onState?("Port \(self.outer) can't be opened (\(e)). Is another copy of Everyome running?")
                default: break
                }
            }
            l.start(queue: queue)
            listener = l
        } catch {
            onState?("Port \(outer) can't be opened: \(error.localizedDescription)")
        }
    }

    func stop() { listener?.cancel(); listener = nil }

    private func accept(_ phone: NWConnection) {
        let mac = NWConnection(host: "127.0.0.1", port: NWEndpoint.Port(rawValue: inner)!, using: .tcp)
        let pair = Pair(phone, mac)
        mac.stateUpdateHandler = { if case .failed = $0 { pair.close() } }
        phone.stateUpdateHandler = { if case .failed = $0 { pair.close() } }
        mac.start(queue: queue)
        phone.start(queue: queue)
        Relay.pipe(phone, to: mac, pair: pair)
        Relay.pipe(mac, to: phone, pair: pair)
    }

    /// The two ends of one phone connection. Both close when either fails or both directions have ended.
    private final class Pair: @unchecked Sendable {
        let a: NWConnection, b: NWConnection
        private var ended = 0
        init(_ a: NWConnection, _ b: NWConnection) { self.a = a; self.b = b }
        func close() { a.cancel(); b.cancel() }
        func directionEnded() { ended += 1; if ended == 2 { close() } }   // always on the relay's queue
    }

    // Intent: copy bytes one way until that side finishes, then pass the end-of-stream on.
    private static func pipe(_ from: NWConnection, to: NWConnection, pair: Pair) {
        from.receive(minimumIncompleteLength: 1, maximumLength: 1 << 16) { data, _, done, err in
            let next: @Sendable () -> Void = {
                if err != nil { pair.close() }
                else if done {
                    to.send(content: nil, contentContext: .finalMessage, isComplete: true,
                            completion: .contentProcessed { _ in pair.directionEnded() })
                } else { pipe(from, to: to, pair: pair) }
            }
            if let data, !data.isEmpty {
                to.send(content: data, completion: .contentProcessed { e in if e != nil { pair.close() } else { next() } })
            } else { next() }
        }
    }
}
