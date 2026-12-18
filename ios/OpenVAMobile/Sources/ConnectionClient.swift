import Foundation
import Network

struct MobileMessage: Identifiable, Equatable {
    var id = UUID()
    var role: String   // "user" or "assistant"
    var text: String
}

struct MobileApproval: Equatable {
    var id: String
    var command: String
    var risky: Bool
    var title: String = ""
    var detail: String = ""
    var button: String = ""
}

enum ConnectionState: Equatable {
    case notPaired
    case connecting
    case connected
    case failed(String)
}

/// Talks to the Mac's MobileServer (app/MobileServer.swift) over plain TCP: a pairing handshake, then the same
/// newline-delimited JSON event stream the Mac's own chat window reads from its Python backend.
final class ConnectionClient: ObservableObject {
    private struct Pairing: Codable { var host: String; var port: UInt16; var token: String }

    @Published var state: ConnectionState = .notPaired
    @Published var messages: [MobileMessage] = []
    @Published var streaming = ""
    @Published var status = "Say \u{201c}Hey OpenVA\u{201d}"
    @Published var busy = false
    @Published var approval: MobileApproval?

    private var connection: NWConnection?
    private var buffer = Data()
    private var pairing: Pairing?
    private static let defaultsKey = "openva.pairing"

    init() {
        if let d = UserDefaults.standard.data(forKey: Self.defaultsKey), let p = try? JSONDecoder().decode(Pairing.self, from: d) {
            pairing = p
            connect()
        }
    }

    /// Handles an `openva-mobile://pair?host=...&port=...&token=...` link, usually from the system Camera app
    /// recognizing the Mac's QR code (see PairingView in app/SettingsUI.swift on the Mac side).
    func pair(from url: URL) {
        guard url.scheme == "openva-mobile", url.host == "pair",
              let comps = URLComponents(url: url, resolvingAgainstBaseURL: false),
              let host = comps.queryItems?.first(where: { $0.name == "host" })?.value,
              let portStr = comps.queryItems?.first(where: { $0.name == "port" })?.value, let port = UInt16(portStr),
              let token = comps.queryItems?.first(where: { $0.name == "token" })?.value
        else { state = .failed("That code wasn't a valid OpenVA pairing link."); return }
        let p = Pairing(host: host, port: port, token: token)
        pairing = p
        if let d = try? JSONEncoder().encode(p) { UserDefaults.standard.set(d, forKey: Self.defaultsKey) }
        messages = []
        connect()
    }

    func forget() {
        UserDefaults.standard.removeObject(forKey: Self.defaultsKey)
        connection?.cancel(); connection = nil
        pairing = nil
        state = .notPaired
        messages = []
    }

    func connect() {
        guard let p = pairing else { state = .notPaired; return }
        connection?.cancel()
        state = .connecting
        buffer = Data()
        let conn = NWConnection(host: .init(p.host), port: .init(integerLiteral: p.port), using: .tcp)
        connection = conn
        conn.stateUpdateHandler = { [weak self] s in
            DispatchQueue.main.async {
                guard let self = self, self.connection === conn else { return }
                switch s {
                case .ready:
                    self.send(["token": p.token])
                case .failed(let err):
                    self.state = .failed(err.localizedDescription)
                case .cancelled:
                    if case .failed = self.state {} else { self.state = .failed("Disconnected from the Mac.") }
                default: break
                }
            }
        }
        conn.start(queue: .main)
        receiveLoop()
    }

    private func receiveLoop() {
        guard let conn = connection else { return }
        conn.receive(minimumIncompleteLength: 1, maximumLength: 65536) { [weak self] data, _, isComplete, error in
            guard let self = self, self.connection === conn else { return }
            if let data = data, !data.isEmpty {
                self.buffer.append(data)
                while let nl = self.buffer.firstIndex(of: 10) {
                    let line = self.buffer.subdata(in: self.buffer.startIndex..<nl)
                    self.buffer.removeSubrange(self.buffer.startIndex...nl)
                    self.handleLine(line)
                }
            }
            if isComplete || error != nil {
                DispatchQueue.main.async { self.state = .failed(error?.localizedDescription ?? "The Mac closed the connection.") }
                return
            }
            self.receiveLoop()
        }
    }

    private func send(_ obj: [String: Any]) {
        guard let d = try? JSONSerialization.data(withJSONObject: obj) else { return }
        var line = d; line.append(10)
        connection?.send(content: line, completion: .contentProcessed { _ in })
    }

    private func handleLine(_ data: Data) {
        guard let o = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return }
        DispatchQueue.main.async { self.apply(o) }
    }

    private func apply(_ o: [String: Any]) {
        if (o["type"] as? String) == "hello_ack" { state = .connected; return }
        guard let st = o["state"] as? String else { return }
        switch st {
        case "reply":
            busy = false; streaming = ""
            messages.append(MobileMessage(role: "assistant", text: (o["text"] as? String) ?? ""))
        case "delta":
            streaming += (o["text"] as? String) ?? ""
        case "speaking":
            // Voice replies spoken by the Mac (e.g. triggered by "Listen on Mac") land here instead of "reply".
            let t = (o["text"] as? String) ?? ""
            if !t.isEmpty { busy = false; streaming = ""; messages.append(MobileMessage(role: "assistant", text: t)) }
        case "thinking":
            busy = true
            if let heard = o["heard"] as? String, !heard.isEmpty { messages.append(MobileMessage(role: "user", text: heard)) }
        case "approval":
            approval = MobileApproval(id: (o["id"] as? String) ?? "", command: (o["command"] as? String) ?? "",
                                       risky: (o["risky"] as? Bool) ?? false, title: (o["title"] as? String) ?? "",
                                       detail: (o["detail"] as? String) ?? "", button: (o["button"] as? String) ?? "")
        case "approvalDone":
            if approval?.id == (o["id"] as? String) { approval = nil }
        case "idle": busy = false; status = "Say \u{201c}Hey OpenVA\u{201d}"
        case "loading": status = "Loading\u{2026}"
        case "listening": status = "Listening\u{2026}"
        case "config": break
        default: break
        }
    }

    func sendMessage(_ text: String) {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return }
        messages.append(MobileMessage(role: "user", text: t))
        busy = true
        send(["cmd": "type", "text": t])
    }

    func listenOnMac() { send(["cmd": "listen"]) }
    func stop() { send(["cmd": "stop"]); busy = false }
    func decide(_ id: String, _ ok: Bool) { send(["cmd": ok ? "approve" : "deny", "id": id]); approval = nil }
}
