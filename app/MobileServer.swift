import Network
import CoreImage
import AppKit

/// A small local-network-only server letting the OpenVA iOS app ("OpenVA Mobile") use this Mac as the brain:
/// the phone pairs by scanning a QR code (an `openva-mobile://pair?...` link, which iOS's own Camera app already
/// knows how to hand to an app that registers that URL scheme — no in-app QR scanner needed), then connects over
/// plain TCP and gets the exact same JSON event stream the Mac's own chat window reads from the Python backend
/// (app/main.swift's `Backend`), authenticated by a one-time token carried in the pairing link.
///
/// Deliberately local-network-only: no cloud relay, no accounts, nothing to secure beyond "you were in Bluetooth/
/// camera range of this Mac's screen to scan the code." Not encrypted (plain TCP) since it never leaves the LAN.
final class MobileServer: ObservableObject {
    static let port: UInt16 = 7420
    @Published var connectionCount = 0
    @Published private(set) var token = ""
    var onCommand: ((String) -> Void)?

    private var listener: NWListener?
    private var connections: [NWConnection] = []

    var pairingLink: String? {
        guard let ip = MobileServer.localIPAddress() else { return nil }
        return "openva-mobile://pair?host=\(ip)&port=\(MobileServer.port)&token=\(token)"
    }

    func start() {
        guard listener == nil else { return }
        token = MobileServer.randomToken()
        guard let port = NWEndpoint.Port(rawValue: MobileServer.port),
              let l = try? NWListener(using: .tcp, on: port) else { return }
        l.newConnectionHandler = { [weak self] conn in self?.accept(conn) }
        l.start(queue: .main)
        listener = l
    }

    func regenerateToken() { token = MobileServer.randomToken() }

    /// Sends one backend event (already-serialized JSON, one line) to every paired phone.
    func broadcast(_ rawJSONLine: String) {
        guard !connections.isEmpty else { return }
        var line = Data(rawJSONLine.utf8); line.append(10)
        for c in connections { c.send(content: line, completion: .contentProcessed { _ in }) }
    }

    private func accept(_ conn: NWConnection) {
        var authed = false
        var buffer = Data()
        conn.stateUpdateHandler = { [weak self, weak conn] state in
            if case .failed = state { self?.remove(conn) }
            if case .cancelled = state { self?.remove(conn) }
        }
        func receiveLoop() {
            conn.receive(minimumIncompleteLength: 1, maximumLength: 65536) { [weak self, weak conn] data, _, isComplete, error in
                guard let self = self, let conn = conn else { return }
                if let data = data, !data.isEmpty {
                    buffer.append(data)
                    while let nl = buffer.firstIndex(of: 10) {
                        let line = buffer.subdata(in: buffer.startIndex..<nl)
                        buffer.removeSubrange(buffer.startIndex...nl)
                        if !authed {
                            if let o = try? JSONSerialization.jsonObject(with: line) as? [String: Any],
                               let t = o["token"] as? String, t == self.token {
                                authed = true
                                self.send(["type": "hello_ack", "ok": true], to: conn)
                            } else {
                                conn.cancel()
                            }
                        } else {
                            self.handleCommand(line)
                        }
                    }
                }
                if isComplete || error != nil { conn.cancel(); self.remove(conn); return }
                receiveLoop()
            }
        }
        conn.start(queue: .main)
        connections.append(conn)
        connectionCount = connections.count
        receiveLoop()
    }

    private func remove(_ conn: NWConnection?) {
        guard let conn = conn else { return }
        connections.removeAll { $0 === conn }
        connectionCount = connections.count
    }

    /// Commands from the phone, translated into the same stdin command strings the Mac's own chat window sends
    /// to the backend (see Backend.send in app/main.swift) — the phone is just another client of the same brain.
    private func handleCommand(_ line: Data) {
        guard let o = try? JSONSerialization.jsonObject(with: line) as? [String: Any], let cmd = o["cmd"] as? String else { return }
        switch cmd {
        case "type": if let t = o["text"] as? String, !t.isEmpty { onCommand?("type " + t) }
        case "listen": onCommand?("listen")
        case "stop": onCommand?("stop")
        case "approve": if let id = o["id"] as? String { onCommand?("approve " + id) }
        case "deny": if let id = o["id"] as? String { onCommand?("deny " + id) }
        default: break
        }
    }

    private func send(_ obj: [String: Any], to conn: NWConnection) {
        guard let d = try? JSONSerialization.data(withJSONObject: obj) else { return }
        var line = d; line.append(10)
        conn.send(content: line, completion: .contentProcessed { _ in })
    }

    private static func randomToken() -> String {
        let chars = Array("ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789")
        return String((0..<8).map { _ in chars.randomElement()! })
    }

    /// This Mac's own LAN IPv4 address (the Wi-Fi/Ethernet interface), for the pairing link.
    private static func localIPAddress() -> String? {
        var address: String?
        var ifaddr: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&ifaddr) == 0, let first = ifaddr else { return nil }
        defer { freeifaddrs(ifaddr) }
        for ptr in sequence(first: first, next: { $0.pointee.ifa_next }) {
            let iface = ptr.pointee
            guard iface.ifa_addr.pointee.sa_family == UInt8(AF_INET) else { continue }
            let name = String(cString: iface.ifa_name)
            guard name == "en0" else { continue }
            var hostname = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            getnameinfo(iface.ifa_addr, socklen_t(iface.ifa_addr.pointee.sa_len), &hostname, socklen_t(hostname.count), nil, 0, NI_NUMERICHOST)
            address = String(cString: hostname)
        }
        return address
    }

    static func qrImage(for string: String, size: CGFloat = 220) -> NSImage? {
        guard let data = string.data(using: .utf8), let filter = CIFilter(name: "CIQRCodeGenerator") else { return nil }
        filter.setValue(data, forKey: "inputMessage")
        filter.setValue("M", forKey: "inputCorrectionLevel")
        guard let output = filter.outputImage else { return nil }
        let scale = size / output.extent.width
        let scaled = output.transformed(by: CGAffineTransform(scaleX: scale, y: scale))
        let rep = NSCIImageRep(ciImage: scaled)
        let img = NSImage(size: rep.size)
        img.addRepresentation(rep)
        return img
    }
}
