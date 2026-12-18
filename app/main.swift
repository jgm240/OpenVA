import AppKit
import SwiftUI
import Carbon.HIToolbox

// MARK: - Palette & arc spinner

let arcColors: [Color] = [
    Color(red: 1.00, green: 0.42, blue: 0.78),   // outer  pink
    Color(red: 0.31, green: 0.89, blue: 1.00),   // inner  cyan
]

enum VAState: String { case loading, idle, listening, thinking, speaking, quit, config, training, trained, reply, trace, approval, approvalDone, action, tool, followup, delta, timers, capture, modelbuild, modelpull }

final class Phase {                       // integrates rotation so speed changes stay smooth
    var angle = 0.0, last: Date? = nil
    func advance(_ now: Date, speed: Double) -> Double {
        if let l = last { angle += min(now.timeIntervalSince(l), 0.1) * speed }
        last = now
        return angle
    }
}

final class OverlayModel: ObservableObject {
    @Published var state: VAState = .idle
    @Published var text = ""
    var speed: Double { state == .idle ? 0.25 : state == .thinking ? 2.4 : state == .speaking || state == .trained ? 0.7 : 1.0 }
}

/// Two semicircles spinning in opposite directions: outer clockwise, inner counter-clockwise.
struct ArcSpinner: View {
    @ObservedObject var model: OverlayModel
    let phase = Phase()
    var body: some View {
        TimelineView(.animation) { tl in
            let a = phase.advance(tl.date, speed: model.speed)
            Canvas { ctx, size in
                let c = CGPoint(x: size.width / 2, y: size.height / 2)
                let R = min(size.width, size.height) / 2 * 0.68
                let radii = [R, R * 0.5]
                let rates = [150.0, -230.0]                   // deg/sec, opposite directions
                for i in 0..<2 {
                    let start = Angle.degrees(a * rates[i] / 1.0 + Double(i) * 90)
                    var p = Path()
                    p.addArc(center: c, radius: radii[i], startAngle: start,
                             endAngle: start + .degrees(180), clockwise: false)
                    var g = ctx
                    g.addFilter(.shadow(color: arcColors[i].opacity(0.9), radius: 5))
                    g.stroke(p, with: .color(arcColors[i]),
                             style: StrokeStyle(lineWidth: R * 0.2, lineCap: .round))
                }
            }
        }
    }
}

struct OverlayView: View {
    @ObservedObject var model: OverlayModel
    var label: String {
        switch model.state {
        case .listening: return "Listening…"
        case .thinking: return model.text.isEmpty ? "Thinking…" : "“\(model.text)”"
        case .speaking, .training, .trained: return model.text
        default: return ""
        }
    }
    var body: some View {
        HStack(spacing: 4) {
            ArcSpinner(model: model).frame(width: 76, height: 76).padding(.leading, -10)
            Text(label)
                .font(.system(size: 15, weight: .medium, design: .rounded))
                .foregroundColor(.white)
                .lineLimit(3)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, 22).padding(.vertical, 4)
        .background(
            RoundedRectangle(cornerRadius: 34, style: .continuous)
                .fill(Color(red: 0.06, green: 0.06, blue: 0.14).opacity(0.92))
                .overlay(RoundedRectangle(cornerRadius: 34, style: .continuous)
                    .stroke(Color.white.opacity(0.12), lineWidth: 1))
                .shadow(color: .black.opacity(0.4), radius: 20, y: 8)
        )
        .padding(30)
        .animation(.easeInOut(duration: 0.2), value: label)
    }
}

// MARK: - Overlay window

final class OverlayController {
    let model = OverlayModel()
    let panel: NSPanel
    var hideWork: DispatchWorkItem?

    init() {
        panel = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 520, height: 180),
                        styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.level = .statusBar
        panel.ignoresMouseEvents = true
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        let host = NSHostingView(rootView: OverlayView(model: model))
        host.frame = panel.contentRect(forFrameRect: panel.frame)
        host.autoresizingMask = [.width, .height]
        panel.contentView = host
        panel.alphaValue = 0
    }

    func show(_ state: VAState, text: String = "") {
        hideWork?.cancel()
        model.state = state
        model.text = text
        if let s = NSScreen.main {
            let f = s.visibleFrame
            panel.setFrameOrigin(NSPoint(x: f.midX - panel.frame.width / 2, y: f.minY + 30))
        }
        panel.orderFrontRegardless()
        NSAnimationContext.runAnimationGroup { $0.duration = 0.2; panel.animator().alphaValue = 1 }
    }

    func hide(after delay: TimeInterval = 0.4) {
        let w = DispatchWorkItem { [weak self] in
            guard let self = self else { return }
            NSAnimationContext.runAnimationGroup({ $0.duration = 0.3; self.panel.animator().alphaValue = 0 },
                                                 completionHandler: { if self.panel.alphaValue == 0 { self.panel.orderOut(nil) } })
        }
        hideWork = w
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: w)
    }
}

// MARK: - Menu bar icon

func menuIcon(angle: Double) -> NSImage {
    let img = NSImage(size: NSSize(width: 18, height: 18), flipped: false) { rect in
        let c = NSPoint(x: rect.midX, y: rect.midY)
        let radii: [CGFloat] = [7.6, 4.6]
        let rates: [Double] = [1, -1.5]
        NSColor.black.setStroke()
        for i in 0..<2 {
            let a = angle * rates[i] + Double(i) * 90
            let p = NSBezierPath()
            p.appendArc(withCenter: c, radius: radii[i], startAngle: CGFloat(a), endAngle: CGFloat(a + 180))
            p.lineWidth = 1.6
            p.lineCapStyle = .round
            p.stroke()
        }
        return true
    }
    img.isTemplate = true
    return img
}

// MARK: - Type to OpenVA

final class TypePanel: NSPanel {
    override var canBecomeKey: Bool { true }
}

final class TypeController: NSObject, NSTextFieldDelegate, NSWindowDelegate {
    let panel = TypePanel(contentRect: NSRect(x: 0, y: 0, width: 660, height: 84),
                          styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
    let field = NSTextField()
    let reply = NSTextField(wrappingLabelWithString: "")
    let model = OverlayModel()
    let stack = NSStackView()
    var onSubmit: ((String) -> Void)?
    var onAsk: ((String, String) -> Void)?                  // (question, selected text)
    var chat: ChatModel?
    var context: String?                                    // text from "Ask OpenVA" in the right-click Services menu
    let chip = NSTextField(labelWithString: "")
    let chipRow = NSStackView()
    let fxView = NSVisualEffectView()
    let voiceButton = NSButton()
    var onVoice: ((Bool) -> Void)?                          // true = start listening, false = stop
    var voiceMode = false                                   // the current question is being spoken, not typed

    override init() {
        super.init()
        model.state = .idle
        panel.isOpaque = false; panel.backgroundColor = .clear; panel.hasShadow = true
        panel.level = .floating
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        panel.delegate = self

        let fx = fxView
        fx.material = .hudWindow; fx.state = .active; fx.blendingMode = .behindWindow
        fx.wantsLayer = true; fx.layer?.cornerRadius = 42; fx.layer?.cornerCurve = .continuous; fx.layer?.masksToBounds = true
        fx.layer?.borderWidth = 1; fx.layer?.borderColor = NSColor.white.withAlphaComponent(0.22).cgColor
        panel.contentView = fx

        let spinner = NSHostingView(rootView: ArcSpinner(model: model))
        spinner.translatesAutoresizingMaskIntoConstraints = false
        spinner.widthAnchor.constraint(equalToConstant: 48).isActive = true
        spinner.heightAnchor.constraint(equalToConstant: 48).isActive = true

        field.placeholderString = "Type to OpenVA…"
        field.font = .systemFont(ofSize: 22, weight: .regular)
        field.isBordered = false; field.drawsBackground = false; field.focusRingType = .none
        field.delegate = self; field.target = self; field.action = #selector(submit)
        field.translatesAutoresizingMaskIntoConstraints = false
        field.widthAnchor.constraint(equalToConstant: 440).isActive = true

        reply.font = .systemFont(ofSize: 16)
        reply.textColor = .secondaryLabelColor
        reply.preferredMaxLayoutWidth = 570
        reply.isHidden = true

        chip.font = .systemFont(ofSize: 12); chip.textColor = .secondaryLabelColor; chip.lineBreakMode = .byTruncatingTail
        chip.maximumNumberOfLines = 1; chip.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        let clear = NSButton(title: "✕", target: self, action: #selector(clearContext)); clear.isBordered = false; clear.font = .systemFont(ofSize: 11)
        chipRow.setViews([NSTextField(labelWithString: "📎"), chip, clear], in: .leading); chipRow.spacing = 6; chipRow.isHidden = true
        chip.translatesAutoresizingMaskIntoConstraints = false
        chip.widthAnchor.constraint(lessThanOrEqualToConstant: 520).isActive = true
        voiceButton.bezelStyle = .circular; voiceButton.isBordered = false; voiceButton.imagePosition = .imageOnly
        voiceButton.wantsLayer = true; voiceButton.layer?.cornerRadius = 20; voiceButton.layer?.backgroundColor = NSColor.white.withAlphaComponent(0.14).cgColor
        voiceButton.contentTintColor = .labelColor; voiceButton.toolTip = "Voice: speak to OpenVA"
        voiceButton.target = self; voiceButton.action = #selector(voiceTapped)
        voiceButton.translatesAutoresizingMaskIntoConstraints = false
        voiceButton.widthAnchor.constraint(equalToConstant: 40).isActive = true
        voiceButton.heightAnchor.constraint(equalToConstant: 40).isActive = true
        voiceButton.setContentHuggingPriority(.required, for: .vertical); voiceButton.setContentCompressionResistancePriority(.required, for: .vertical)
        setVoiceIcon(false)
        let row = NSStackView(views: [spinner, field, voiceButton]); row.spacing = 10; row.alignment = .centerY
        stack.orientation = .vertical; stack.alignment = .leading; stack.spacing = 8
        stack.edgeInsets = NSEdgeInsets(top: 16, left: 22, bottom: 18, right: 20)
        stack.addArrangedSubview(chipRow); stack.addArrangedSubview(row); stack.addArrangedSubview(reply)
        stack.translatesAutoresizingMaskIntoConstraints = false
        fx.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: fx.leadingAnchor), stack.trailingAnchor.constraint(equalTo: fx.trailingAnchor),
            stack.topAnchor.constraint(equalTo: fx.topAnchor), stack.bottomAnchor.constraint(equalTo: fx.bottomAnchor)])
    }

    func setVoiceIcon(_ listening: Bool) {
        voiceButton.image = NSImage(systemSymbolName: listening ? "stop.fill" : "mic.fill", accessibilityDescription: listening ? "Stop" : "Voice")?
            .withSymbolConfiguration(.init(pointSize: 16, weight: .semibold))
        voiceButton.layer?.backgroundColor = (listening ? NSColor.systemPink.withAlphaComponent(0.55) : NSColor.white.withAlphaComponent(0.14)).cgColor
    }
    /// The Voice button: speak instead of typing. The assistant's own listening state is mirrored here (no separate overlay).
    @objc func voiceTapped() {
        if voiceMode && model.state == .listening { onVoice?(false); endVoice(); return }
        voiceMode = true
        field.stringValue = ""; field.placeholderString = "Listening…"
        reply.stringValue = ""; reply.isHidden = true
        model.state = .listening; setVoiceIcon(true)
        resize(topAt: panel.frame.maxY)
        onVoice?(true)
    }
    func endVoice() {
        voiceMode = false; setVoiceIcon(false)
        field.placeholderString = context == nil ? "Type to OpenVA…" : "Ask about the selection (Return = explain it)"
        if model.state == .listening { model.state = .idle }
    }
    /// Called with every assistant state change while the panel is open in voice mode.
    func mirror(_ st: VAState, text: String) {
        switch st {
        case .listening: model.state = .listening; field.placeholderString = "Listening…"; setVoiceIcon(true)
        case .thinking: model.state = .thinking; field.stringValue = text; field.placeholderString = ""; setVoiceIcon(false)
        case .speaking: model.state = .speaking
        case .idle: endVoice()
        default: break
        }
    }

    @objc func clearContext() { setContext(nil) }
    func setContext(_ text: String?) {
        context = (text?.trimmingCharacters(in: .whitespacesAndNewlines)).flatMap { $0.isEmpty ? nil : $0 }
        chipRow.isHidden = context == nil
        if let c = context {
            let one = c.replacingOccurrences(of: "\n", with: " ")
            chip.stringValue = "Selected text · “\(one.prefix(90))\(one.count > 90 ? "…" : "")”  (\(c.count) characters)"
        }
        field.placeholderString = context == nil ? "Type to OpenVA…" : "Ask about the selection (Return = explain it)"
        resize(topAt: panel.isVisible ? panel.frame.maxY : nil)
    }

    /// Opened from the right-click Services menu with some selected text (or a file's contents).
    func show(context text: String) {
        if panel.isVisible { hide() }
        show()
        setContext(text)
    }

    func show() {
        if panel.isVisible { hide(); return }          // hotkey toggles
        setContext(nil)
        field.stringValue = ""; reply.stringValue = ""; reply.isHidden = true
        voiceMode = false; setVoiceIcon(false)
        model.state = .idle
        resize(topAt: nil)
        NSApp.activate(ignoringOtherApps: true)
        panel.makeKeyAndOrderFront(nil)
        panel.makeFirstResponder(field)
    }
    func hide() { if voiceMode && model.state == .listening { onVoice?(false) }; voiceMode = false; panel.orderOut(nil) }
    func windowDidResignKey(_ n: Notification) { if !voiceMode { hide() } }

    @objc func submit() {
        let q = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        if let c = context {                           // a question about the selection (empty = "explain this")
            model.state = .thinking
            reply.stringValue = ""; reply.isHidden = true
            let sent = c
            setContext(nil)
            resize(topAt: panel.frame.maxY)
            onAsk?(q, sent)
            return
        }
        guard !q.isEmpty else { return }
        model.state = .thinking
        reply.stringValue = ""; reply.isHidden = true
        resize(topAt: panel.frame.maxY)
        onSubmit?(q)
    }
    func showReply(_ text: String) {
        guard panel.isVisible else { return }
        model.state = .idle; voiceMode = false; setVoiceIcon(false)
        reply.stringValue = text; reply.isHidden = false
        resize(topAt: panel.frame.maxY)
    }
    func control(_ c: NSControl, textView: NSTextView, doCommandBy sel: Selector) -> Bool {
        if sel == #selector(NSResponder.cancelOperation(_:)) { hide(); return true }
        if sel == #selector(NSResponder.moveUp(_:)) || sel == #selector(NSResponder.moveDown(_:)) {
            let up = sel == #selector(NSResponder.moveUp(_:))
            if let t = up ? chat?.historyUp(current: field.stringValue) : chat?.historyDown() {
                field.stringValue = t
                field.currentEditor()?.selectedRange = NSRange(location: (t as NSString).length, length: 0)
            }
            return true
        }
        return false
    }
    /// Keep the top edge fixed while the panel grows to fit the reply; first open centers it high on screen.
    func resize(topAt top: CGFloat?) {
        stack.layoutSubtreeIfNeeded()
        let size = stack.fittingSize
        var f = panel.frame
        f.size = NSSize(width: 660, height: max(size.height, 84))
        fxView.layer?.cornerRadius = min(f.height / 2, 42)
        if let t = top { f.origin.y = t - f.height }
        else if let sc = NSScreen.main?.visibleFrame {
            f.origin.x = sc.midX - 330
            f.origin.y = sc.maxY - sc.height * 0.28 - f.height
        }
        panel.setFrame(f, display: true)
    }
}

// MARK: - Python backend

final class Backend {
    var proc: Process?
    var stdin: FileHandle?
    var onEvent: ((VAState, [String: Any]) -> Void)?
    var onRawEvent: ((String) -> Void)?    // the same events as `onEvent`, as the original JSON line — relayed to paired phones
    var onGaveUp: (() -> Void)?
    var stopping = false
    var quickFailures = 0
    var training = false
    var onTrainingEnded: (() -> Void)?

    func start(training: Bool = false) {
        stopping = false
        self.training = training
        let res = Bundle.main.resourcePath ?? FileManager.default.currentDirectoryPath
        let backend = res + "/backend/openva-backend"
        let p = Process()
        p.executableURL = URL(fileURLWithPath: backend)
        p.arguments = ["--events"] + (training ? ["--train"] : [])
        p.currentDirectoryURL = URL(fileURLWithPath: res)
        var env = ProcessInfo.processInfo.environment
        env["PYTHONUNBUFFERED"] = "1"
        env["PATH"] = (env["PATH"] ?? "") + ":/usr/local/bin:/opt/homebrew/bin"
        if let key = Backend.readKey() { env["ANTHROPIC_API_KEY"] = key }
        p.environment = env

        let out = Pipe(), inp = Pipe()
        p.standardOutput = out
        p.standardInput = inp
        let logURL = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/OpenVA.log")
        FileManager.default.createFile(atPath: logURL.path, contents: nil)
        p.standardError = try? FileHandle(forWritingTo: logURL)
        stdin = inp.fileHandleForWriting

        var buffer = Data()
        out.fileHandleForReading.readabilityHandler = { [weak self] h in
            let d = h.availableData
            if d.isEmpty { return }
            buffer.append(d)
            while let nl = buffer.firstIndex(of: 10) {
                let line = buffer.subdata(in: buffer.startIndex..<nl)
                buffer.removeSubrange(buffer.startIndex...nl)
                if let o = try? JSONSerialization.jsonObject(with: line) as? [String: Any],
                   let s = o["state"] as? String, let st = VAState(rawValue: s) {
                    let raw = String(data: line, encoding: .utf8)
                    DispatchQueue.main.async {
                        if st == .idle { self?.quickFailures = 0 }
                        self?.onEvent?(st, o)
                        if let raw = raw { self?.onRawEvent?(raw) }
                    }
                }
            }
        }
        let started = Date()
        p.terminationHandler = { [weak self, unowned p] _ in
            guard let self = self, !self.stopping, self.proc === p else { return }
            DispatchQueue.main.async {
                if self.training { self.training = false; self.onTrainingEnded?(); return }
                self.quickFailures = Date().timeIntervalSince(started) < 10 ? self.quickFailures + 1 : 0
                if self.quickFailures >= 3 { self.onGaveUp?(); return }
                DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { self.start() }
            }
        }
        do { proc = p; try p.run() } catch { onGaveUp?() }
    }

    func send(_ cmd: String) { stdin?.write((cmd + "\n").data(using: .utf8)!) }
    func stop() { stopping = true; proc?.terminate() }

    /// GUI apps don't see shell env vars; allow a key in ~/.config/openva/anthropic_key
    static func readKey() -> String? {
        let u = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".config/openva/anthropic_key")
        return (try? String(contentsOf: u, encoding: .utf8))?.trimmingCharacters(in: .whitespacesAndNewlines)
    }
}

// MARK: - Settings (~/.config/openva/config.json, shared with the Python side)

enum Settings {
    static let url = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".config/openva/config.json")
    static func load() -> [String: Any] {
        guard let d = try? Data(contentsOf: url) else { return [:] }
        return (try? JSONSerialization.jsonObject(with: d) as? [String: Any]) ?? [:]
    }
    static func set(_ key: String, _ value: Any?) {
        var c = load()
        if let v = value { c[key] = v } else { c.removeValue(forKey: key) }
        try? FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        if let d = try? JSONSerialization.data(withJSONObject: c, options: [.prettyPrinted]) { try? d.write(to: url) }
    }
    /// Provider: "ollama", "anthropic", "custom", or nil (automatic). Older configs only had `use_ollama`.
    static var provider: String? { (load()["provider"] as? String) ?? (((load()["use_ollama"] as? Bool) ?? false) ? "ollama" : nil) }
    static var useOllama: Bool { provider == "ollama" }
    static var ollamaModel: String? { load()["ollama_model"] as? String }
    private static var startingServe = false
    /// The Ollama binary OpenVA will run: the one bundled in the app (MIT-licensed, Contents/Resources/ollama/bin/ollama,
    /// see Contents/Resources/ollama/LICENSE) if there is one, so OpenVA works without the user installing Ollama themselves;
    /// otherwise one already on the Mac.
    static func ollamaBinaryPath() -> String? {
        if let res = Bundle.main.resourcePath {
            let bundled = res + "/ollama/ollama"           // must stay next to its .dylib/.so files, not moved elsewhere
            if FileManager.default.isExecutableFile(atPath: bundled) { return bundled }
        }
        return ["/opt/homebrew/bin/ollama", "/usr/local/bin/ollama", "/usr/bin/ollama", NSHomeDirectory() + "/.ollama/bin/ollama"]
            .first(where: { FileManager.default.isExecutableFile(atPath: $0) })
    }
    /// Starts `ollama serve` in the background if nothing answers on its port yet (mirrors the Python backend's ensure_ollama()).
    /// Harmless to call when it's already running: `ollama serve` just exits because the port is taken.
    private static func startOllamaServe() {
        guard !startingServe else { return }
        startingServe = true
        guard let bin = ollamaBinaryPath() else { startingServe = false; return }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: bin)
        p.arguments = ["serve"]
        p.standardOutput = FileHandle.nullDevice
        p.standardError = FileHandle.nullDevice
        p.terminationHandler = { _ in startingServe = false }
        try? p.run()
    }
    private static func probeOllama(timeout: TimeInterval) -> [String: Any]? {
        guard let u = URL(string: "http://127.0.0.1:11434/api/tags") else { return nil }
        var req = URLRequest(url: u); req.timeoutInterval = timeout
        var result: [String: Any]?
        let sem = DispatchSemaphore(value: 0)
        URLSession.shared.dataTask(with: req) { d, _, _ in
            if let d = d, let o = try? JSONSerialization.jsonObject(with: d) as? [String: Any] { result = o }
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + timeout + 0.5)
        return result
    }
    /// Installed Ollama models with their sizes ("3.4 GB"). Starts `ollama serve` itself and retries once if nothing answered.
    static func ollamaModelInfo() -> [(name: String, size: String)] {
        var o = probeOllama(timeout: 3)
        if o == nil { startOllamaServe(); Thread.sleep(forTimeInterval: 1.2); o = probeOllama(timeout: 3) }
        guard let ms = o?["models"] as? [[String: Any]] else { return [] }
        return ms.compactMap { m in
            guard let n = m["name"] as? String else { return nil }
            return (n, ByteCountFormatter.string(fromByteCount: Int64((m["size"] as? Int) ?? 0), countStyle: .file))
        }
    }
    static func ollamaModels() -> [String] {
        var o = probeOllama(timeout: 0.6)
        if o == nil { startOllamaServe(); Thread.sleep(forTimeInterval: 0.8); o = probeOllama(timeout: 1) }
        return (o?["models"] as? [[String: Any]])?.compactMap { $0["name"] as? String } ?? []
    }
    static func wakeWords() -> [String] { (load()["wake_words"] as? [String]) ?? ["OpenVA"] }
    static func setWakeWords(_ w: [String]) {
        var c = load()
        if w.isEmpty { c.removeValue(forKey: "wake_words") } else { c["wake_words"] = w }
        c.removeValue(forKey: "wake_aliases")      // trained spellings belong to the old word
        try? FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        if let d = try? JSONSerialization.data(withJSONObject: c, options: [.prettyPrinted]) { try? d.write(to: url) }
    }
}

// MARK: - Command approval card

/// A floating card that never takes keyboard focus, so a stray Return keypress elsewhere can't approve anything.
final class ApprovalController {
    let panel = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 450, height: 220),
                        styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
    var onDecision: ((String, Bool) -> Void)?
    private var current: Approval?

    init() {
        panel.isOpaque = false; panel.backgroundColor = .clear; panel.hasShadow = true
        panel.level = .floating
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
    }
    func show(_ a: Approval) {
        current = a
        let host = NSHostingController(rootView: ApprovalView(approval: a) { [weak self] ok in
            guard let self = self, let cur = self.current else { return }
            self.hide(); self.onDecision?(cur.id, ok)
        })
        panel.contentViewController = host
        let size = host.view.fittingSize
        panel.setContentSize(size)
        if let sc = NSScreen.main?.visibleFrame {
            panel.setFrameOrigin(NSPoint(x: sc.maxX - size.width - 12, y: sc.maxY - size.height - 12))
        }
        panel.orderFrontRegardless()
        NSSound(named: "Tink")?.play()
    }
    func hide(id: String? = nil) {
        if id == nil || id == current?.id { current = nil; panel.orderOut(nil) }
    }
}

// MARK: - App

struct TimerItem { var id: String; var label: String; var end: Date }

final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuDelegate, NSWindowDelegate {
    let overlay = OverlayController()
    let backend = Backend()
    var item: NSStatusItem!
    var statusLine: NSMenuItem!
    var iconTimer: Timer?
    let typer = TypeController()
    let approvals = ApprovalController()
    let vision = VisionController()
    var timers: [TimerItem] = []
    var tickTimer: Timer?
    var timersMenu: NSMenu!
    let chat = ChatModel()
    var typeItem: NSMenuItem!
    var chatWindowMade = false
    lazy var chatWindow: NSWindow = {
        let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 900, height: 620),
                         styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        w.title = "OpenVA"
        w.titlebarAppearsTransparent = true
        w.titleVisibility = .hidden
        w.appearance = Appearance.current.nsAppearance
        w.contentViewController = NSHostingController(rootView: RootView(chat: chat))
        w.isReleasedWhenClosed = false
        w.setFrameAutosaveName("OpenVAChat")
        w.delegate = self
        w.center()
        chatWindowMade = true
        chat.onAppearanceChanged = { [weak w] a in w?.appearance = a.nsAppearance }
        return w
    }()
    var fullMenu: NSMenu!
    var ollamaItem: NSMenuItem!
    var modelMenu: NSMenu!
    var state: VAState = .loading
    var t0 = Date()
    var wakeName = Settings.wakeWords().first ?? "OpenVA"

    func applicationDidFinishLaunching(_ n: Notification) {
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        item.button?.image = menuIcon(angle: 35)
        item.button?.toolTip = "OpenVA"

        let menu = NSMenu()
        statusLine = NSMenuItem(title: "Starting…", action: nil, keyEquivalent: "")
        menu.addItem(statusLine)
        menu.addItem(.separator())
        menu.addItem(NSMenuItem(title: "Listen Now", action: #selector(listenNow), keyEquivalent: "l"))
        timersMenu = NSMenu(); timersMenu.delegate = self
        let timersItem = NSMenuItem(title: "Timers", action: nil, keyEquivalent: ""); timersItem.submenu = timersMenu
        menu.addItem(timersItem)
        let openItem = NSMenuItem(title: "Open OpenVA", action: #selector(openChat), keyEquivalent: "o")
        menu.addItem(openItem)
        typeItem = NSMenuItem(title: "Type to OpenVA…", action: #selector(typeToVA), keyEquivalent: "")
        menu.addItem(typeItem)
        menu.addItem(NSMenuItem(title: "Change Shortcut…", action: #selector(changeHotKey), keyEquivalent: ""))
        menu.addItem(NSMenuItem(title: "Settings…", action: #selector(openSettings), keyEquivalent: ","))
        menu.addItem(NSMenuItem(title: "Wake Word…", action: #selector(changeWakeWord), keyEquivalent: ""))
        menu.addItem(NSMenuItem(title: "Train Wake Word…", action: #selector(train), keyEquivalent: ""))
        ollamaItem = NSMenuItem(title: "Use Ollama", action: #selector(toggleOllama), keyEquivalent: "")
        ollamaItem.state = Settings.useOllama ? .on : .off
        menu.addItem(ollamaItem)
        modelMenu = NSMenu(); modelMenu.delegate = self
        let mi = NSMenuItem(title: "Ollama Model", action: nil, keyEquivalent: ""); mi.submenu = modelMenu
        menu.addItem(mi)
        menu.addItem(NSMenuItem(title: "Preview Animation", action: #selector(preview), keyEquivalent: ""))
        menu.addItem(NSMenuItem(title: "Restart Assistant", action: #selector(restart), keyEquivalent: ""))
        menu.addItem(NSMenuItem(title: "Open Log", action: #selector(openLog), keyEquivalent: ""))
        menu.addItem(.separator())
        menu.addItem(NSMenuItem(title: "Quit OpenVA", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q"))
        for i in menu.items where i.action != nil && i.action != #selector(NSApplication.terminate(_:)) { i.target = self }
        // The icon only opens Type to OpenVA. The full menu is on right-click / Control-click.
        fullMenu = menu
        item.button?.target = self
        item.button?.action = #selector(statusClicked)
        item.button?.sendAction(on: [.leftMouseUp, .rightMouseUp])

        backend.onEvent = { [weak self] st, o in self?.handle(st, o) }
        backend.onRawEvent = { [weak self] raw in self?.chat.mobileServer.broadcast(raw) }
        chat.mobileServer.onCommand = { [weak self] cmd in self?.backend.send(cmd) }
        chat.mobileServer.start()
        backend.onGaveUp = { [weak self] in
            self?.statusLine.title = "Backend failed — see Open Log"
            self?.setState(.idle)
        }
        installMainMenu()
        chat.onSend = { [weak self] q in
            guard let self = self else { return }
            if self.backend.proc?.isRunning == true { self.backend.send("type " + q.replacingOccurrences(of: "\n", with: " ")) }
            else { self.chat.receiveReply("The assistant isn't running — try Restart Assistant."); self.typer.showReply("The assistant isn't running — try Restart Assistant.") }
        }
        chat.onListen = { [weak self] in self?.listenNow() }
        chat.onStop = { [weak self] in self?.backend.send("stop"); self?.vision.dismiss() }
        typer.onSubmit = { [weak self] q in self?.chat.send(q) }
        typer.onVoice = { [weak self] start in self?.backend.send(start ? "listen" : "stop") }
        typer.chat = chat
        typer.onAsk = { [weak self] q, c in self?.chat.ask(question: q, context: c) }
        chat.onAskContext = { [weak self] q, c in self?.sendContext(q, c) }
        NSApp.servicesProvider = self
        NSUpdateDynamicServices()
        approvals.onDecision = { [weak self] id, ok in self?.backend.send((ok ? "approve " : "deny ") + id) }
        chat.actions.restart = { [weak self] in self?.restart() }
        chat.actions.train = { [weak self] in self?.train() }
        chat.actions.changeHotKey = { [weak self] in self?.changeHotKey() }
        chat.actions.openLog = { [weak self] in self?.openLog() }
        chat.actions.makeModel = { [weak self] base in
            self?.chat.modelBuild = ModelBuildState(base: base, running: true)
            self?.backend.send("makemodel " + base)
        }
        chat.actions.pullModel = { [weak self] name in
            self?.chat.modelPull = ModelPullState(model: name, running: true, status: "Starting…")
            self?.backend.send("pullmodel " + name)
        }
        HotKeyManager.shared.action = { [weak self] in self?.typer.show() }
        if !HotKeyManager.shared.register(Settings.hotKey) { Settings.setHotKey(nil); HotKeyManager.shared.register(.standard) }
        refreshHotKeyTitle()
        backend.start()
        if CommandLine.arguments.contains("--preview") { preview() }
        if !CommandLine.arguments.contains("--background") { openChat() }        // opening the app shows the normal window
    }

    func handle(_ st: VAState, _ o: [String: Any]) {
        if st == .reply {
            let t = (o["text"] as? String) ?? ""
            chat.receiveReply(t, trace: ChatStep.from(o["trace"]), tools: ToolCall.from(o["tools"])); typer.showReply(t)
            vision.showAnswer(t); return
        }
        if st == .delta {
            let c = (o["text"] as? String) ?? ""
            chat.streaming += c; vision.append(c); return
        }
        if st == .timers {
            timers = ((o["list"] as? [[String: Any]]) ?? []).compactMap { d in
                guard let id = d["id"] as? String, let end = d["end"] as? Double else { return nil }
                return TimerItem(id: id, label: (d["label"] as? String) ?? "", end: Date(timeIntervalSince1970: end))
            }
            refreshTimerTitle()
            if !timers.isEmpty && tickTimer == nil {
                tickTimer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in self?.refreshTimerTitle() }
            }
            return
        }
        if st == .modelbuild {
            let line = (o["line"] as? String) ?? ""
            if !line.isEmpty { chat.modelBuild.lines.append(line) }
            chat.modelBuild.base = (o["base"] as? String) ?? chat.modelBuild.base
            if (o["running"] as? Bool) == false {
                chat.modelBuild.running = false
                chat.modelBuild.ok = (o["ok"] as? Bool) ?? false
                chat.modelBuild.error = (o["error"] as? String) ?? ""
            } else {
                chat.modelBuild.running = true
            }
            return
        }
        if st == .modelpull {
            chat.modelPull.model = (o["model"] as? String) ?? chat.modelPull.model
            if let status = o["status"] as? String, !status.isEmpty { chat.modelPull.status = status }
            if let c = o["completed"] as? Double, let t = o["total"] as? Double, t > 0 { chat.modelPull.percent = c / t }
            if (o["running"] as? Bool) == false {
                chat.modelPull.running = false
                chat.modelPull.ok = (o["ok"] as? Bool) ?? false
                chat.modelPull.error = (o["error"] as? String) ?? ""
            } else {
                chat.modelPull.running = true
            }
            return
        }
        if st == .capture {
            let id = (o["id"] as? String) ?? ""
            vision.begin { [weak self] path in
                self?.backend.send("capture_done \(id) \(path ?? "-")")
                if path == nil { self?.vision.dismiss() }
            }
            return
        }
        if st == .followup { statusLine.title = "Listening for a follow-up…"; return }
        if st == .approval {
            let a = Approval(id: (o["id"] as? String) ?? "", command: (o["command"] as? String) ?? "", risky: (o["risky"] as? Bool) ?? false,
                             title: (o["title"] as? String) ?? "", detail: (o["detail"] as? String) ?? "", button: (o["button"] as? String) ?? "")
            chat.approval = a; approvals.show(a); return
        }
        if st == .approvalDone {
            let id = (o["id"] as? String) ?? ""
            if chat.approval?.id == id { chat.approval = nil }
            approvals.hide(id: id)
            if (o["result"] as? String) == "expired" { chat.add("assistant", "The command request expired, so I didn't run it.") }
            return
        }
        if st == .action { chat.liveTools = []; chat.add("assistant", (o["text"] as? String) ?? "", tools: ToolCall.from(o["tools"])); return }
        if st == .tool { chat.upsertTool(ToolCall.from([o]).first ?? ToolCall(id: "", title: "", status: "ok", detail: "")); return }
        if st == .trace {
            chat.liveTrace.append(ChatStep(kind: (o["kind"] as? String) ?? "step", text: (o["text"] as? String) ?? ""))
            return
        }
        chat.state = st
        if st == .config { chat.wake = (o["wake"] as? String) ?? chat.wake }
        if st == .thinking { chat.liveTrace = []; chat.liveTools = []; chat.add("user", (o["heard"] as? String) ?? "") }
        if st == .speaking { chat.add("assistant", (o["text"] as? String) ?? "", thoughts: ChatStep.from(o["trace"]), tools: ToolCall.from(o["tools"])); chat.liveTrace = []; chat.liveTools = []; chat.streaming = ""
            let said = (o["text"] as? String) ?? ""
            vision.showAnswer(said.components(separatedBy: "```").first?.trimmingCharacters(in: .whitespacesAndNewlines) ?? said) }
        if st == .config { wakeName = (o["wake"] as? String) ?? wakeName; return }
        let text = (o["text"] as? String) ?? (o["heard"] as? String) ?? ""
        setState(st)
        if typer.voiceMode && typer.panel.isVisible {                  // spoken from the Type to OpenVA bar: show it there, no second overlay
            typer.mirror(st, text: text)
            if st != .loading && st != .training { return }
        }
        switch st {
        case .loading: statusLine.title = "Loading speech model…"
        case .idle: statusLine.title = "Say “Hey \(wakeName)”"; overlay.hide()
        case .listening: statusLine.title = "Listening…"; showOverlay(.listening)
        case .thinking: statusLine.title = "Thinking…"; showOverlay(.thinking, text: text)
        case .speaking: statusLine.title = "Speaking…"; showOverlay(.speaking, text: text.components(separatedBy: "```").first?.trimmingCharacters(in: .whitespacesAndNewlines) ?? text)
        case .training: statusLine.title = "Training…"; overlay.show(.training, text: text)
        case .trained:
            statusLine.title = "Training finished"
            overlay.show(.trained, text: text)
        case .quit, .config, .reply, .trace, .approval, .approvalDone, .action, .tool, .followup, .delta, .timers, .capture, .modelbuild, .modelpull: break
        }
    }

    func setState(_ s: VAState) {
        state = s
        iconTimer?.invalidate()
        if s == .listening || s == .thinking || s == .speaking || s == .loading || s == .training {
            t0 = Date()
            iconTimer = Timer.scheduledTimer(withTimeInterval: 1.0 / 30, repeats: true) { [weak self] _ in
                guard let self = self else { return }
                self.item.button?.image = menuIcon(angle: Date().timeIntervalSince(self.t0) * 150)
            }
        } else {
            item.button?.image = menuIcon(angle: 35)
        }
    }

    @objc func toggleOllama() {
        let on = !Settings.useOllama
        Settings.set("use_ollama", on ? true : nil)
        Settings.set("provider", on ? "ollama" : nil)
        ollamaItem.state = on ? .on : .off
        if on { DispatchQueue.global().async { _ = Settings.ollamaModels() } }     // get the server starting right away
    }
    /// Fill the model list from what's already pulled each time the submenu opens.
    func menuNeedsUpdate(_ menu: NSMenu) {
        if menu === timersMenu {
            menu.removeAllItems()
            if timers.isEmpty { let n = NSMenuItem(title: "No timers running", action: nil, keyEquivalent: ""); n.isEnabled = false; menu.addItem(n); return }
            for t in timers.sorted(by: { $0.end < $1.end }) {
                let it = NSMenuItem(title: "\(t.label.isEmpty ? "Timer" : t.label) — \(AppDelegate.clock(t.end)) left  (click to cancel)", action: #selector(cancelTimer(_:)), keyEquivalent: "")
                it.target = self; it.representedObject = t.id; menu.addItem(it)
            }
            return
        }
        guard menu === modelMenu else { return }
        menu.removeAllItems()
        let models = Settings.ollamaModels()
        if models.isEmpty {
            let none = NSMenuItem(title: "No pulled models (is Ollama running?)", action: nil, keyEquivalent: "")
            none.isEnabled = false; menu.addItem(none); return
        }
        func norm(_ n: String) -> String { n.hasSuffix(":latest") ? String(n.dropLast(7)) : n }   // Ollama lists "name:latest"
        let current = Settings.ollamaModel ?? models.first(where: { !$0.lowercased().contains("moondream") && !$0.lowercased().contains("vision") }) ?? models[0]
        for m in models {
            let it = NSMenuItem(title: m, action: #selector(pickModel(_:)), keyEquivalent: "")
            it.target = self; it.state = (norm(m) == norm(current)) ? .on : .off
            menu.addItem(it)
        }
    }
    @objc func pickModel(_ s: NSMenuItem) { Settings.set("ollama_model", s.title) }
    /// The chat window already shows progress, so skip the floating overlay while it's frontmost.
    func showOverlay(_ s: VAState, text: String = "") {
        if NSApp.keyWindow === chatWindowIfCreated { return }
        overlay.show(s, text: text)
    }
    var chatWindowIfCreated: NSWindow? { chatWindowMade ? chatWindow : nil }
    static func clock(_ end: Date) -> String {
        let s = max(0, Int(end.timeIntervalSinceNow.rounded(.up)))
        return s >= 3600 ? String(format: "%d:%02d:%02d", s / 3600, (s % 3600) / 60, s % 60) : String(format: "%d:%02d", s / 60, s % 60)
    }
    @objc func cancelTimer(_ s: NSMenuItem) { if let id = s.representedObject as? String { backend.send("canceltimer " + id) } }
    func refreshTimerTitle() {
        guard let next = timers.min(by: { $0.end < $1.end }) else { item.button?.title = ""; tickTimer?.invalidate(); tickTimer = nil; return }
        let text = " " + AppDelegate.clock(next.end) + (timers.count > 1 ? " +\(timers.count - 1)" : "")
        item.button?.attributedTitle = NSAttributedString(string: text, attributes: [.font: NSFont.monospacedDigitSystemFont(ofSize: 12, weight: .medium)])
        item.button?.imagePosition = .imageLeft
    }
    @objc func typeToVA() { typer.show() }
    @objc func statusClicked() {
        let e = NSApp.currentEvent
        if e?.type == .rightMouseUp || (e?.modifierFlags.contains(.control) ?? false) {
            item.menu = fullMenu; item.button?.performClick(nil); item.menu = nil      // temporarily attach so the menu pops up
        } else {
            typer.show()
        }
    }

    // MARK: Services ("Ask OpenVA" in the right-click menu → Services)
    func sendContext(_ q: String, _ c: String) {
        let payload: [String: String] = ["q": q, "context": c]
        guard backend.proc?.isRunning == true, let d = try? JSONSerialization.data(withJSONObject: payload) else {
            chat.receiveReply("The assistant isn't running — try Restart Assistant."); return
        }
        backend.send("askctx " + d.base64EncodedString())
    }
    /// Selected text in any app → Services → Ask OpenVA
    @objc func askOpenVA(_ pboard: NSPasteboard, userData: String, error: AutoreleasingUnsafeMutablePointer<NSString>) {
        guard let text = pboard.string(forType: .string), !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            error.pointee = "There was no text to ask about." as NSString; return
        }
        DispatchQueue.main.async { NSApp.activate(ignoringOtherApps: true); self.typer.show(context: text) }
    }
    /// A file in Finder → Services → Ask OpenVA about this File
    @objc func askOpenVAFile(_ pboard: NSPasteboard, userData: String, error: AutoreleasingUnsafeMutablePointer<NSString>) {
        guard let url = (pboard.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL])?.first else {
            error.pointee = "I couldn't read that file." as NSString; return
        }
        let size = (try? url.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0
        var ctx = "File: \(url.lastPathComponent)  (\(ByteCountFormatter.string(fromByteCount: Int64(size), countStyle: .file)), \(url.pathExtension.isEmpty ? "no extension" : url.pathExtension))"
        if size < 2_000_000, let h = try? FileHandle(forReadingFrom: url), let d = try? h.read(upToCount: 6000),
           let t = String(data: d, encoding: .utf8) { ctx += "\n\n" + t }
        DispatchQueue.main.async { NSApp.activate(ignoringOtherApps: true); self.typer.show(context: ctx) }
    }
    @objc func openSettings() { chat.tab = 1; openChat() }
    var dockTimer: Timer?
    func startDockAnimation() {
        dockTimer?.invalidate()
        dockTimer = Timer.scheduledTimer(withTimeInterval: 0.12, repeats: true) { _ in
            let p = CGFloat(Date().timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 8) / 8)
            NSApp.applicationIconImage = logoImage(size: 256, phase: p)
        }
    }
    @objc func openChat() {
        NSApp.setActivationPolicy(.regular)
        startDockAnimation()
        NSApp.activate(ignoringOtherApps: true)
        chatWindow.makeKeyAndOrderFront(nil)
    }
    /// Clicking the app again (Dock, Finder, Spotlight) while it runs brings the window back.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag { openChat() }
        return true
    }
    func windowWillClose(_ n: Notification) {
        dockTimer?.invalidate(); dockTimer = nil
        NSApp.applicationIconImage = nil
        NSApp.setActivationPolicy(.accessory)
    }
    @objc func changeHotKey() {
        if runHotKeyDialog() != nil { refreshHotKeyTitle() }
    }
    func refreshHotKeyTitle() { typeItem.title = "Type to OpenVA…   \(Settings.hotKey.label)" }
    func installMainMenu() {       // needed for ⌘C/⌘V/⌘W/⌘Q while the chat window is up
        let main = NSMenu()
        func sub(_ title: String, _ items: [(String, Selector, String)]) {
            let host = NSMenuItem(); main.addItem(host)
            let m = NSMenu(title: title); host.submenu = m
            for (t, sel, key) in items { if t == "-" { m.addItem(.separator()) } else { m.addItem(withTitle: t, action: sel, keyEquivalent: key) } }
        }
        sub("OpenVA", [("About OpenVA", #selector(NSApplication.orderFrontStandardAboutPanel(_:)), ""), ("Settings…", #selector(AppDelegate.openSettings), ","), ("-", #selector(NSApplication.hide(_:)), ""),
                       ("Hide OpenVA", #selector(NSApplication.hide(_:)), "h"), ("Quit OpenVA", #selector(NSApplication.terminate(_:)), "q")])
        sub("Edit", [("Cut", #selector(NSText.cut(_:)), "x"), ("Copy", #selector(NSText.copy(_:)), "c"),
                     ("Paste", #selector(NSText.paste(_:)), "v"), ("Select All", #selector(NSText.selectAll(_:)), "a")])
        sub("Window", [("Close", #selector(NSWindow.performClose(_:)), "w"), ("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m")])
        NSApp.mainMenu = main
    }
    @objc func listenNow() { showOverlay(.listening); setState(.listening); backend.send("listen") }
    @objc func preview() {
        setState(.listening); showOverlay(.listening)
        DispatchQueue.main.asyncAfter(deadline: .now() + 6) { [weak self] in
            if self?.state == .listening { self?.setState(.idle); self?.overlay.hide() }
        }
    }
    @objc func changeWakeWord() {
        NSApp.activate(ignoringOtherApps: true)
        let alert = NSAlert()
        alert.messageText = "Wake word"
        alert.informativeText = "What should OpenVA listen for? Use a distinctive word of 3+ letters. Separate several with commas, e.g. jarvis, hey computer."
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 300, height: 24))
        field.stringValue = Settings.wakeWords().joined(separator: ", ")
        alert.accessoryView = field
        alert.addButton(withTitle: "Save")
        alert.addButton(withTitle: "Cancel")
        alert.addButton(withTitle: "Reset to OpenVA")
        alert.window.initialFirstResponder = field
        let r = alert.runModal()
        if r == .alertSecondButtonReturn { return }
        if r == .alertThirdButtonReturn { Settings.setWakeWords([]) }
        else {
            let words = field.stringValue.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }
                .filter { $0.filter { $0.isLetter || $0.isNumber }.count >= 3 }
            if words.isEmpty { NSSound.beep(); return }
            Settings.setWakeWords(words)
        }
        wakeName = Settings.wakeWords().first ?? "OpenVA"
        restart()
    }
    @objc func train() {
        backend.stop()
        backend.onTrainingEnded = { [weak self] in
            guard let self = self else { return }
            self.overlay.hide(after: 3.0)
            DispatchQueue.main.asyncAfter(deadline: .now() + 3.2) { self.setState(.idle); self.backend.start() }
        }
        setState(.training)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { self.backend.start(training: true) }
    }
    @objc func restart() { backend.stop(); DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self.backend.start() } }
    @objc func openLog() {
        NSWorkspace.shared.open(FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/OpenVA.log"))
    }
    func applicationWillTerminate(_ n: Notification) { backend.stop() }
}

// Dev aid: `OpenVA --snapshot out.png [seconds]` renders the overlay to a PNG and exits.
if let i = CommandLine.arguments.firstIndex(of: "--snapshot"), i + 1 < CommandLine.arguments.count {
    let m = OverlayModel(); m.state = .listening
    let view = OverlayView(model: m)
    let v = NSHostingView(rootView: view.padding(10).background(Color(white: 0.5)))
    v.frame = NSRect(x: 0, y: 0, width: 420, height: 160)
    let win = NSWindow(contentRect: v.frame, styleMask: .borderless, backing: .buffered, defer: false)
    win.contentView = v
    win.orderFrontRegardless()
    RunLoop.current.run(until: Date().addingTimeInterval(1.0))
    let rep = v.bitmapImageRepForCachingDisplay(in: v.bounds)!
    v.cacheDisplay(in: v.bounds, to: rep)
    try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: CommandLine.arguments[i + 1]))
    exit(0)
}

if let i = CommandLine.arguments.firstIndex(of: "--snapshot-type"), i + 1 < CommandLine.arguments.count {
    _ = NSApplication.shared
    let t = TypeController()
    if CommandLine.arguments.contains("--voice") { t.voiceMode = true; t.model.state = .listening; t.field.placeholderString = "Listening…"; t.setVoiceIcon(true) }
    if CommandLine.arguments.contains("--reply") { t.reply.stringValue = "It's 9:41 AM."; t.reply.isHidden = false }
    t.resize(topAt: nil)
    let host = NSView(frame: NSRect(x: 0, y: 0, width: 720, height: t.panel.frame.height + 60))
    host.wantsLayer = true; host.layer?.backgroundColor = NSColor(red: 0.30, green: 0.25, blue: 0.55, alpha: 1).cgColor
    t.fxView.removeFromSuperview(); t.fxView.frame = NSRect(x: 30, y: 30, width: 660, height: t.panel.frame.height)
    host.addSubview(t.fxView); t.fxView.state = .active
    let win = NSWindow(contentRect: host.frame, styleMask: .borderless, backing: .buffered, defer: false)
    win.contentView = host; win.orderFrontRegardless()
    RunLoop.current.run(until: Date().addingTimeInterval(1.0))
    let rep = host.bitmapImageRepForCachingDisplay(in: host.bounds)!
    host.cacheDisplay(in: host.bounds, to: rep)
    try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: CommandLine.arguments[i + 1]))
    exit(0)
}

if let i = CommandLine.arguments.firstIndex(of: "--snapshot-chat"), i + 1 < CommandLine.arguments.count {
    let c = ChatModel(); c.persist = false; c.messages = []; c.state = .idle
    if CommandLine.arguments.contains("--settings") { c.tab = 1 }
    if CommandLine.arguments.contains("--pull-demo") { c.tab = 1; c.modelPull = ModelPullState(model: "gpt-oss:latest", running: true, status: "pulling 8f3a9c1b2e4d", percent: 0.42) }
    if CommandLine.arguments.contains("--pull-ok") { c.tab = 1; c.modelPull = ModelPullState(model: "gpt-oss:latest", running: false, ok: true) }
    if CommandLine.arguments.contains("--pull-err") { c.tab = 1; c.modelPull = ModelPullState(model: "nope:latest", running: false, ok: false, error: "pull model manifest: file does not exist") }
    if CommandLine.arguments.contains("--demo") {
        c.add("user", "What time is it?"); c.add("assistant", "It's 9:41 AM.")
        c.add("user", "Remind me to call mom tomorrow at 5pm")
        c.add("assistant", "Okay, I'll remind you to call mom tomorrow at 5 PM.")
        c.add("user", "Tell me a joke"); c.pending = 1; c.syncOrb()
    }
    if CommandLine.arguments.contains("--graph") {
        var pts: [String] = []
        for i in 0..<60 { pts.append("[\(1_765_500_000 + i * 600),\(80 + Int(25 * sin(Double(i) / 7)) + (i % 5))]") }
        c.add("user", "Graph my heart rate today")
        c.add("assistant", "Here's your heart rate today: lowest 78, highest 123, average 97 bpm.\n```chart\n{\"title\":\"Heart rate today\",\"unit\":\"bpm\",\"kind\":\"time\",\"points\":[\(pts.joined(separator: ","))]}\n```")
        c.add("user", "Chart 3, 5, 9, 2")
        c.add("assistant", "Here are your 4 numbers.\n```chart\n{\"title\":\"Your numbers\",\"unit\":\"\",\"kind\":\"bars\",\"points\":[[1,3],[2,5],[3,9],[4,2]]}\n```")
    }
    if CommandLine.arguments.contains("--tools") {
        c.add("user", "Remove the old-installers folder in my downloads")
        c.add("assistant", "old-installers has 3 items, 49.1 KB in total: Xcode_16.dmg, node.pkg, notes.txt. Move it to the Trash? It looks risky. Tap Allow to run it.", tools: [
            ToolCall(id: "1", title: "Check ~/Downloads", status: "ok", detail: "exists · 14 items"),
            ToolCall(id: "2", title: "Find old-installers", status: "ok", detail: "~/Downloads/old-installers (folder)"),
            ToolCall(id: "3", title: "List contents of old-installers", status: "ok", detail: "3 items · 49.1 KB\nXcode_16.dmg  40.0 KB\nnode.pkg  9.0 KB\nnotes.txt  120 B")])
        c.add("assistant", "Done. old-installers is in the Trash, and you can put it back from there.", tools: [
            ToolCall(id: "4", title: "Move old-installers to the Trash", status: "ok", detail: "exit code 0"),
            ToolCall(id: "5", title: "Check old-installers is gone from ~/Downloads", status: "ok", detail: "no longer there")])
        c.liveTools = [ToolCall(id: "6", title: "Check ~/Desktop", status: "running", detail: "")]
    }
    if CommandLine.arguments.contains("--thoughts") {
        c.verbose = true
        c.add("user", "Which is calmer, blue or red?")
        c.add("assistant", "Blue is calmer.", thoughts: [
            ChatStep(kind: "step", text: "Heard: “Which is calmer, blue or red?”"),
            ChatStep(kind: "step", text: "No built-in skill matched."),
            ChatStep(kind: "step", text: "Asking Ollama · llama3.2 with thinking on…"),
            ChatStep(kind: "thought", text: "Blue is associated with calm, red with energy. Keep it to one short sentence."),
            ChatStep(kind: "step", text: "Reply received.")])
        c.add("user", "Remind me to stretch in an hour")
        c.pending = 1; c.syncOrb()
        c.liveTrace = [ChatStep(kind: "step", text: "Heard: “Remind me to stretch in an hour”"),
                       ChatStep(kind: "step", text: "Matched skill “add_reminder” with {'t': 'to stretch in an hour'}"),
                       ChatStep(kind: "step", text: "Parsed reminder: “stretch” due Sat Dec 12, 12:15 PM")]
    }
    let v = NSHostingView(rootView: RootView(chat: c))
    v.frame = NSRect(x: 0, y: 0, width: 440, height: 680)
    let win = NSWindow(contentRect: v.frame, styleMask: .borderless, backing: .buffered, defer: false)
    win.contentView = v; win.orderFrontRegardless()
    RunLoop.current.run(until: Date().addingTimeInterval(1.0))
    let rep = v.bitmapImageRepForCachingDisplay(in: v.bounds)!
    v.cacheDisplay(in: v.bounds, to: rep)
    try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: CommandLine.arguments[i + 1]))
    exit(0)
}

if let i = CommandLine.arguments.firstIndex(of: "--snapshot-approval"), i + 1 < CommandLine.arguments.count {
    let risky = CommandLine.arguments.contains("--risky")
    let a = Approval(id: "x", command: risky ? "rm -rf ~/Downloads/old-installers" : "ls -la ~/Downloads | head -20", risky: risky)
    let v = NSHostingView(rootView: ApprovalView(approval: a) { _ in }.background(Color(white: 0.45)))
    v.frame = NSRect(x: 0, y: 0, width: 460, height: 260)
    let win = NSWindow(contentRect: v.frame, styleMask: .borderless, backing: .buffered, defer: false)
    win.contentView = v; win.orderFrontRegardless()
    RunLoop.current.run(until: Date().addingTimeInterval(0.8))
    let rep = v.bitmapImageRepForCachingDisplay(in: v.bounds)!
    v.cacheDisplay(in: v.bounds, to: rep)
    try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: CommandLine.arguments[i + 1]))
    exit(0)
}

if let i = CommandLine.arguments.firstIndex(of: "--snapshot-vision"), i + 1 < CommandLine.arguments.count {
    let m = VisionModel()
    let size = NSSize(width: 1100, height: 700)
    let img = NSImage(size: size, flipped: false) { r in           // stand-in for a screenshot: a fake window on a wallpaper
        NSGradient(colors: [NSColor(red: 0.2, green: 0.3, blue: 0.5, alpha: 1), NSColor(red: 0.5, green: 0.3, blue: 0.4, alpha: 1)])!.draw(in: r, angle: 35)
        NSColor.white.setFill(); NSBezierPath(roundedRect: NSRect(x: 160, y: 140, width: 780, height: 440), xRadius: 14, yRadius: 14).fill()
        NSColor(white: 0.9, alpha: 1).setFill(); NSBezierPath(roundedRect: NSRect(x: 160, y: 540, width: 780, height: 40), xRadius: 14, yRadius: 14).fill()
        ("Error: could not open file" as NSString).draw(at: NSPoint(x: 220, y: 400), withAttributes: [.font: NSFont.systemFont(ofSize: 34, weight: .bold)])
        return true
    }
    m.image = img; m.orb.state = .thinking
    if CommandLine.arguments.contains("--answer") { m.phase = .answer; m.text = "That's a file-not-found error: the app tried to open a file that doesn't exist or was moved. Check the path, or reopen the file from its original folder."; m.orb.state = .idle }
    else { m.text = "That's a file-not-found" }
    let v = NSHostingView(rootView: VisionOverlayView(model: m))
    v.frame = NSRect(origin: .zero, size: size)
    let win = NSWindow(contentRect: v.frame, styleMask: .borderless, backing: .buffered, defer: false)
    win.contentView = v; win.orderFrontRegardless()
    RunLoop.current.run(until: Date().addingTimeInterval(1.4))
    let rep = v.bitmapImageRepForCachingDisplay(in: v.bounds)!
    v.cacheDisplay(in: v.bounds, to: rep)
    try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: CommandLine.arguments[i + 1]))
    exit(0)
}

if let i = CommandLine.arguments.firstIndex(of: "--snapshot-prompt"), i + 1 < CommandLine.arguments.count {
    let edit = CommandLine.arguments.contains("--edit")
    let v = NSHostingView(rootView: Group { if edit { PromptEditor() } else { PromptViewer() } }.background(Color(red: 0.12, green: 0.11, blue: 0.2)))
    v.frame = NSRect(x: 0, y: 0, width: 620, height: 480)
    let win = NSWindow(contentRect: v.frame, styleMask: .borderless, backing: .buffered, defer: false)
    win.contentView = v; win.orderFrontRegardless()
    RunLoop.current.run(until: Date().addingTimeInterval(0.8))
    let rep = v.bitmapImageRepForCachingDisplay(in: v.bounds)!
    v.cacheDisplay(in: v.bounds, to: rep)
    try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: CommandLine.arguments[i + 1]))
    exit(0)
}

if CommandLine.arguments.contains("--print-pairing-link") {
    let s = MobileServer()
    s.start()
    RunLoop.current.run(until: Date().addingTimeInterval(0.3))
    print("LINK:", s.pairingLink ?? "nil")
    exit(0)
}

if CommandLine.arguments.contains("--ollama-info") {
    let t = Date()
    let info = Settings.ollamaModelInfo()
    print("models:", info.map { "\($0.name) (\($0.size))" }, "| took", String(format: "%.2f", Date().timeIntervalSince(t)), "s")
    exit(0)
}

if let i = CommandLine.arguments.firstIndex(of: "--ocr"), i + 1 < CommandLine.arguments.count {
    if let img = NSImage(contentsOfFile: CommandLine.arguments[i + 1]), let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) {
        print(recognizeText(in: cg))
    } else { print("can't read image") }
    exit(0)
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let delegate = AppDelegate()
app.delegate = delegate
app.run()
