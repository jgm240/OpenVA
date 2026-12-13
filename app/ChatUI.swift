import SwiftUI
import AppKit

// MARK: - Model

struct ChatStep: Codable, Equatable, Identifiable {
    var id = UUID()
    var kind: String            // "step" or "thought"
    var text: String
    static func from(_ raw: Any?) -> [ChatStep] {
        (raw as? [[String: Any]] ?? []).compactMap { d in
            guard let t = d["text"] as? String else { return nil }
            return ChatStep(kind: (d["kind"] as? String) ?? "step", text: t)
        }
    }
}

struct Approval: Equatable {
    var id: String
    var command: String
    var risky: Bool
    var title: String = ""      // e.g. "Send iMessage to Mom"; empty for plain shell commands
    var detail: String = ""     // e.g. the message text
    var button: String = ""     // e.g. "Send"
}

/// One tool call the assistant made (Claude Code style): a title, a status and a short detail.
struct ToolCall: Codable, Equatable, Identifiable {
    var id: String
    var title: String
    var status: String          // "running", "ok" or "error"
    var detail: String
    static func from(_ raw: Any?) -> [ToolCall] {
        (raw as? [[String: Any]] ?? []).compactMap { d in
            guard let id = d["id"] as? String, let t = d["title"] as? String else { return nil }
            return ToolCall(id: id, title: t, status: (d["status"] as? String) ?? "ok", detail: (d["detail"] as? String) ?? "")
        }
    }
}

struct ChatMessage: Identifiable, Codable, Equatable {
    var id = UUID()
    var role: String            // "user" or "assistant"
    var text: String
    var date = Date()
    var thoughts: [ChatStep]? = nil     // what the assistant did and thought (kept when Verbose was on)
    var tools: [ToolCall]? = nil        // tool calls made while producing this message
    var context: String? = nil          // text the user selected elsewhere and asked about ("Ask OpenVA")
}

final class ChatModel: ObservableObject {
    @Published var messages: [ChatMessage] = []
    @Published var pending = 0                      // typed requests waiting for a reply
    @Published var state: VAState = .loading { didSet { syncOrb() } }
    @Published var wake = "OpenVA"
    var persist = true                              // off for snapshots so they never touch real history
    @Published var tab = 0                          // 0 = Chat, 1 = Settings
    @Published var approval: Approval?              // a command waiting for the user's Allow / Deny
    var onDecision: ((String, Bool) -> Void)?
    @Published var streaming = ""                   // reply text as it arrives, before the final message lands
    @Published var modelBuild = ModelBuildState()   // "Make openva-ai model…" progress (Settings → Model)
    @Published var modelPull = ModelPullState()      // "Pull Model…" progress (Settings → Model)
    var onStop: (() -> Void)?
    /// Smart (default): the AI decides what to do with every request. Off = classic keyword commands (instant, no model needed).
    @Published var smart: Bool = (Settings.load()["answer_mode"] as? String) != "classic" {
        didSet { if persist { Settings.set("answer_mode", smart ? nil : "classic") } }
    }
    @Published var liveTools: [ToolCall] = []       // tool calls in progress (shown live, then attached to the reply)
    @Published var liveTrace: [ChatStep] = []       // steps arriving while a request is being worked on
    @Published var verbose: Bool = (Settings.load()["verbose"] as? Bool) ?? false {
        didSet { if persist { Settings.set("verbose", verbose ? true : nil) } }
    }
    let orb = OverlayModel()                        // drives the arc spinners
    let actions = SettingsActions()
    var onSend: ((String) -> Void)?
    var onListen: (() -> Void)?

    private let file: URL = {
        let d = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("OpenVA")
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true)
        return d.appendingPathComponent("history.json")
    }()

    init() {
        if let d = try? Data(contentsOf: file), let m = try? JSONDecoder().decode([ChatMessage].self, from: d) { messages = m }
    }

    var busy: Bool { pending > 0 || state == .thinking }
    var status: String {
        if pending > 0 { return "Thinking…" }
        switch state {
        case .loading: return "Loading speech model…"
        case .listening: return "Listening…"
        case .thinking: return "Thinking…"
        case .speaking: return "Speaking…"
        case .training, .trained: return "Training…"
        default: return "Say “Hey \(wake)”"
        }
    }

    func syncOrb() {
        orb.state = pending > 0 ? .thinking : (state == .loading || state == .idle) ? .idle : state
    }

    func upsertTool(_ t: ToolCall) {
        if let i = liveTools.firstIndex(where: { $0.id == t.id }) { liveTools[i] = t } else { liveTools.append(t) }
    }
    func add(_ role: String, _ text: String, thoughts: [ChatStep] = [], tools: [ToolCall] = [], context: String? = nil) {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return }
        messages.append(ChatMessage(role: role, text: t, thoughts: thoughts.isEmpty ? nil : thoughts, tools: tools.isEmpty ? nil : tools, context: context))
        if messages.count > 200 { messages.removeFirst(messages.count - 200) }
        save()
    }
    func send(_ text: String) {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return }
        resetHistory(); liveTrace = []; liveTools = []; add("user", t); pending += 1; syncOrb(); onSend?(t)
    }
    func receiveReply(_ text: String, trace: [ChatStep] = [], tools: [ToolCall] = []) {
        pending = max(0, pending - 1); syncOrb(); liveTrace = []; liveTools = []; streaming = ""; add("assistant", text, thoughts: trace, tools: tools)
    }
    // Terminal-style recall: ↑ walks back through what you've typed, ↓ forward to your draft.
    private var cursor: Int? = nil
    private var draft = ""
    private var userHistory: [String] {
        var out: [String] = []
        for m in messages where m.role == "user" && out.last != m.text { out.append(m.text) }
        return out
    }
    func historyUp(current: String) -> String? {
        let h = userHistory
        guard !h.isEmpty else { return nil }
        if let c = cursor { guard c > 0 else { return h[0] }; cursor = c - 1 }
        else { draft = current; cursor = h.count - 1 }
        return h[cursor!]
    }
    func historyDown() -> String? {
        guard let c = cursor else { return nil }
        let h = userHistory
        if c < h.count - 1 { cursor = c + 1; return h[c + 1] }
        cursor = nil
        return draft
    }
    func resetHistory() { cursor = nil }

    var onAskContext: ((String, String) -> Void)?
    /// "Ask OpenVA" from the right-click Services menu: a question about text selected in another app.
    func ask(question: String, context: String) {
        let q = question.trimmingCharacters(in: .whitespacesAndNewlines)
        let question = q.isEmpty ? "Explain this." : q
        resetHistory(); liveTrace = []; liveTools = []
        add("user", question, context: context)
        pending += 1; syncOrb(); onAskContext?(question, context)
    }

    func clear() { messages = []; save() }
    private func save() {
        guard persist else { return }
        if let d = try? JSONEncoder().encode(messages) { try? d.write(to: file) }
    }
}

// MARK: - Views

private let userGradient = LinearGradient(colors: [Color(red: 0.50, green: 0.38, blue: 1.0), Color(red: 0.95, green: 0.40, blue: 0.80)],
                                          startPoint: .topLeading, endPoint: .bottomTrailing)

/// Claude Code-style tool calls:   ● Check ~/Downloads
///                                   ⎿ exists · 14 items
struct ToolCallsView: View {
    let tools: [ToolCall]
    var body: some View {
        VStack(alignment: .leading, spacing: 7) {
            ForEach(tools) { t in
                VStack(alignment: .leading, spacing: 2) {
                    HStack(alignment: .firstTextBaseline, spacing: 7) {
                        switch t.status {
                        case "running": ProgressView().controlSize(.mini).scaleEffect(0.8).frame(width: 10, height: 10)
                        case "error": Circle().fill(Color.red).frame(width: 8, height: 8)
                        default: Circle().fill(Color.green).frame(width: 8, height: 8)
                        }
                        Text(t.title).font(.system(size: 12.5, weight: .semibold, design: .monospaced)).foregroundColor(.white.opacity(0.88))
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if !t.detail.isEmpty {
                        let lines = t.detail.components(separatedBy: "\n")
                        VStack(alignment: .leading, spacing: 1) {
                            ForEach(Array(lines.enumerated()), id: \.offset) { i, l in
                                HStack(alignment: .firstTextBaseline, spacing: 6) {
                                    Text(i == 0 ? "⎿" : " ").foregroundColor(.white.opacity(0.3))
                                    Text(l).foregroundColor(.white.opacity(t.status == "error" ? 0.7 : 0.5))
                                }
                            }
                        }
                        .font(.system(size: 11.5, design: .monospaced)).padding(.leading, 17)
                        .textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 12).fill(Color.black.opacity(0.28)))
        .transition(.opacity)
    }
}

/// Claude-style "thought process": collapsed by default on finished replies, open while the assistant is working.
struct ThoughtsView: View {
    let steps: [ChatStep]
    var live = false
    @State private var open = true
    private var thoughts: Int { steps.filter { $0.kind == "thought" }.count }
    var title: String {
        if live { return "Thinking…" }
        return thoughts > 0 ? "Thought process" : "Steps"
    }
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Button { withAnimation(.easeInOut(duration: 0.2)) { open.toggle() } } label: {
                HStack(spacing: 5) {
                    Image(systemName: "chevron.right").font(.system(size: 9, weight: .bold)).rotationEffect(.degrees(open || live ? 90 : 0))
                    Text(title).font(.system(size: 12, weight: .medium))
                    if !live { Text("·  \(steps.count)").font(.system(size: 12)).foregroundColor(.white.opacity(0.35)) }
                }.foregroundColor(.white.opacity(0.55))
            }.buttonStyle(.plain)
            if open || live {
                VStack(alignment: .leading, spacing: 5) {
                    ForEach(steps) { st in
                        if st.kind == "thought" {
                            Text(st.text).font(.system(size: 12.5)).italic().foregroundColor(.white.opacity(0.62))
                                .textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
                        } else {
                            HStack(alignment: .firstTextBaseline, spacing: 6) {
                                Text("›").foregroundColor(.white.opacity(0.3))
                                Text(st.text).font(.system(size: 11.5, design: .monospaced)).foregroundColor(.white.opacity(0.5))
                                    .textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
                            }
                        }
                    }
                }
                .padding(.leading, 10)
                .overlay(Rectangle().fill(Color.white.opacity(0.14)).frame(width: 2), alignment: .leading)
                .transition(.opacity)
            }
        }
    }
}

struct Bubble: View {
    let m: ChatMessage
    var showThoughts = false
    var isUser: Bool { m.role == "user" }
    /// Splits text on ``` fences into prose and code segments.
    static func segments(_ text: String) -> [(code: Bool, text: String)] {
        var out: [(Bool, String)] = []
        for (i, part) in text.components(separatedBy: "```").enumerated() {
            let t = part.trimmingCharacters(in: .whitespacesAndNewlines)
            if !t.isEmpty { out.append((i % 2 == 1, t)) }
        }
        return out.isEmpty ? [(false, text)] : out
    }
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            if isUser, let c = m.context, !c.isEmpty {
                HStack(spacing: 8) {
                    Rectangle().fill(Color.white.opacity(0.35)).frame(width: 3)
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Selected text").font(.system(size: 10, weight: .semibold)).foregroundColor(.white.opacity(0.45))
                        Text(c).font(.system(size: 12)).italic().foregroundColor(.white.opacity(0.65)).lineLimit(4)
                    }
                }
                .padding(8).frame(maxWidth: 300, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.white.opacity(0.06)))
                .frame(maxWidth: .infinity, alignment: .trailing)
            }
            if !isUser, let tl = m.tools, !tl.isEmpty { ToolCallsView(tools: tl) }
            if showThoughts, !isUser, let th = m.thoughts, !th.isEmpty { ThoughtsView(steps: th).padding(.leading, 4) }
        HStack {
            if isUser { Spacer(minLength: 50) }
            VStack(alignment: .leading, spacing: 8) {
                ForEach(Array(Bubble.segments(m.text).enumerated()), id: \.offset) { _, seg in
                    if seg.code, seg.text.hasPrefix("chart\n"), let spec = ChartSpec.parse(String(seg.text.dropFirst(6))) {
                        ChartCard(spec: spec)
                    } else if seg.code {
                        ScrollView(.horizontal, showsIndicators: false) {
                            Text(seg.text).font(.system(size: 12, design: .monospaced)).foregroundColor(.white.opacity(0.9))
                                .textSelection(.enabled).fixedSize(horizontal: true, vertical: true)
                        }
                        .padding(8)
                        .background(RoundedRectangle(cornerRadius: 8).fill(Color.black.opacity(0.35)))
                    } else {
                        Text(seg.text).font(.system(size: 14.5)).foregroundColor(.white).textSelection(.enabled)
                    }
                }
            }
                .padding(.horizontal, 14).padding(.vertical, 9)
                .background(
                    Group {
                        if isUser { RoundedRectangle(cornerRadius: 18, style: .continuous).fill(userGradient) }
                        else {
                            RoundedRectangle(cornerRadius: 18, style: .continuous).fill(Color.white.opacity(0.09))
                                .overlay(RoundedRectangle(cornerRadius: 18, style: .continuous).stroke(Color.white.opacity(0.10)))
                        }
                    })
            if !isUser { Spacer(minLength: 50) }
        }
        }
        .transition(.asymmetric(insertion: .move(edge: .bottom).combined(with: .opacity), removal: .opacity))
    }
}

struct ChatView: View {
    @ObservedObject var chat: ChatModel
    @State private var input = ""
    @FocusState private var focused: Bool

    let suggestions = ["What time is it?", "What's the weather?", "Set a timer for 5 minutes",
                       "Remind me to stretch in an hour", "Take a note: buy milk", "Tell me a joke"]

    var body: some View {
        VStack(spacing: 0) {
            header
            if chat.messages.isEmpty && !chat.busy { emptyState } else { transcript }
            inputBar
        }
        .frame(minWidth: 380, minHeight: 500)
        .background(
            ZStack {
                LinearGradient(colors: [Color(red: 0.09, green: 0.08, blue: 0.20), Color(red: 0.04, green: 0.04, blue: 0.10)],
                               startPoint: .top, endPoint: .bottom)
                RadialGradient(colors: [Color(red: 0.45, green: 0.35, blue: 1).opacity(0.18), .clear],
                               center: .top, startRadius: 0, endRadius: 380)
            }.ignoresSafeArea())
        .preferredColorScheme(.dark)
        .onAppear { focused = true }
    }

    var header: some View {
        HStack(spacing: 10) {
            if chat.busy || chat.state == .listening || chat.state == .speaking || chat.state == .training {
                ArcSpinner(model: chat.orb).frame(width: 52, height: 52).transition(.opacity)
            }
            VStack(alignment: .leading, spacing: 1) {
                Wordmark(height: 30).padding(.leading, -6).padding(.vertical, -4)
                Text(chat.status).font(.system(size: 12)).foregroundColor(.white.opacity(0.55))
            }
            Spacer()
            Button { withAnimation(.easeInOut(duration: 0.15)) { chat.smart.toggle() } } label: {
                HStack(spacing: 5) {
                    Image(systemName: chat.smart ? "sparkles" : "bolt").font(.system(size: 11, weight: .semibold))
                    Text(chat.smart ? "Smart" : "Classic").font(.system(size: 11.5, weight: .semibold))
                }
                .padding(.horizontal, 10).padding(.vertical, 5)
                .foregroundColor(chat.smart ? .white : .white.opacity(0.6))
                .background(Capsule().fill(chat.smart ? AnyShapeStyle(userGradient) : AnyShapeStyle(Color.white.opacity(0.08))))
                .overlay(Capsule().stroke(Color.white.opacity(chat.smart ? 0 : 0.14)))
            }
            .buttonStyle(.plain)
            .help(chat.smart ? "Smart: the AI decides what to do with every request (a built-in skill, the web, or an answer). Click for Classic keyword commands (instant, no model needed)."
                             : "Classic: keyword commands, instant and works without a model. Click for Smart (the AI decides).")
            Menu {
                Toggle("Smart Mode (the AI decides)", isOn: $chat.smart)
                Toggle("Verbose Mode", isOn: $chat.verbose)
                Divider()
                Button("Clear Conversation", role: .destructive) { withAnimation { chat.clear() } }
            } label: { Image(systemName: "ellipsis.circle").font(.system(size: 17)).foregroundColor(.white.opacity(0.6)) }
            .menuStyle(.borderlessButton).menuIndicator(.hidden).frame(width: 28)
        }
        .padding(.horizontal, 18).padding(.vertical, 8)
    }

    var emptyState: some View {
        VStack(spacing: 18) {
            Spacer()
            Wordmark(height: 110)
            Text("How can I help?")
                .font(.system(size: 20, weight: .medium, design: .rounded))
                .foregroundColor(.white.opacity(0.8))
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 150), spacing: 8)], spacing: 8) {
                ForEach(suggestions, id: \.self) { s in
                    Button { chat.send(s) } label: {
                        Text(s).font(.system(size: 13)).lineLimit(1)
                            .padding(.horizontal, 12).padding(.vertical, 8).frame(maxWidth: .infinity)
                            .background(Capsule().fill(Color.white.opacity(0.07)))
                            .overlay(Capsule().stroke(Color.white.opacity(0.12)))
                    }.buttonStyle(.plain)
                }
            }
            .padding(.horizontal, 28)
            Spacer()
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    var transcript: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(spacing: 8) {
                    ForEach(chat.messages) { Bubble(m: $0, showThoughts: chat.verbose).id($0.id) }
                    if !chat.liveTools.isEmpty { ToolCallsView(tools: chat.liveTools).id("tools") }
                    if !chat.streaming.isEmpty { Bubble(m: ChatMessage(role: "assistant", text: chat.streaming)).id("stream") }
                    if chat.busy && chat.streaming.isEmpty {
                        HStack {
                            ArcSpinner(model: chat.orb).frame(width: 40, height: 40)
                                .padding(.horizontal, 10)
                                .background(RoundedRectangle(cornerRadius: 18, style: .continuous).fill(Color.white.opacity(0.09)))
                            Spacer()
                        }.id("busy")
                        if chat.verbose && !chat.liveTrace.isEmpty {
                            HStack { ThoughtsView(steps: chat.liveTrace, live: true).padding(.leading, 4); Spacer() }
                        }
                    }
                    Color.clear.frame(height: 1).id("bottom")
                }
                .padding(.horizontal, 16).padding(.top, 6)
            }
            .onChange(of: chat.messages.count) { _ in withAnimation(.easeOut(duration: 0.25)) { proxy.scrollTo("bottom") } }
            .onChange(of: chat.busy) { _ in withAnimation { proxy.scrollTo("bottom") } }
            .onChange(of: chat.liveTools) { _ in proxy.scrollTo("bottom") }
            .onChange(of: chat.streaming) { _ in proxy.scrollTo("bottom") }
            .onAppear { proxy.scrollTo("bottom") }
        }
        .animation(.spring(response: 0.35, dampingFraction: 0.85), value: chat.messages)
    }

    var inputBar: some View {
        HStack(spacing: 8) {
            TextField("Ask OpenVA…", text: $input)
                .textFieldStyle(.plain)
                .font(.system(size: 15))
                .focused($focused)
                .onSubmit(submit)
                .onKeyPress(.upArrow) {
                    if let t = chat.historyUp(current: input) { input = t; return .handled }
                    return .ignored
                }
                .onKeyPress(.downArrow) {
                    if let t = chat.historyDown() { input = t; return .handled }
                    return .ignored
                }
            Button { chat.onListen?() } label: {
                if chat.state == .listening { ArcSpinner(model: chat.orb).frame(width: 30, height: 30) }
                else { Image(systemName: "mic.fill").font(.system(size: 15)).foregroundColor(.white.opacity(0.75)).frame(width: 30, height: 30) }
            }.buttonStyle(.plain).help("Listen now")
            if chat.busy || chat.state == .speaking {
                Button { chat.onStop?() } label: {
                    Image(systemName: "stop.circle.fill").font(.system(size: 26)).foregroundStyle(AnyShapeStyle(userGradient))
                }.buttonStyle(.plain).help("Stop")
            } else {
            Button(action: submit) {
                Image(systemName: "arrow.up.circle.fill").font(.system(size: 26))
                    .foregroundStyle(input.trimmingCharacters(in: .whitespaces).isEmpty ? AnyShapeStyle(Color.white.opacity(0.25)) : AnyShapeStyle(userGradient))
            }.buttonStyle(.plain).disabled(input.trimmingCharacters(in: .whitespaces).isEmpty)
            }
        }
        .padding(.leading, 16).padding(.trailing, 8).padding(.vertical, 7)
        .background(Capsule().fill(Color.white.opacity(0.08)))
        .overlay(Capsule().stroke(Color.white.opacity(0.14)))
        .padding(14)
    }

    func submit() {
        let t = input
        input = ""
        chat.send(t)
    }
}

/// Closures the Settings tab uses to reach the rest of the app.
final class SettingsActions {
    var restart: () -> Void = {}
    var train: () -> Void = {}
    var changeHotKey: () -> Void = {}
    var openLog: () -> Void = {}
    var makeModel: (String) -> Void = { _ in }
    var pullModel: (String) -> Void = { _ in }
}

/// Progress of "Make openva-ai model…" (Settings → Model), filled in from the backend's "modelbuild" events.
struct ModelBuildState {
    var base = ""
    var running = false
    var ok: Bool?
    var error = ""
    var lines: [String] = []
}

/// Progress of "Pull Model…" (Settings → Model), filled in from the backend's "modelpull" events.
struct ModelPullState {
    var model = ""
    var running = false
    var status = ""
    var percent: Double?            // nil while the size isn't known yet (e.g. "pulling manifest")
    var ok: Bool?
    var error = ""
}

/// Chat | Settings, switched with a segmented control.
struct RootView: View {
    @ObservedObject var chat: ChatModel
    var body: some View {
        VStack(spacing: 0) {
            Picker("", selection: $chat.tab) {
                Text("Chat").tag(0)
                Text("Settings").tag(1)
            }
            .pickerStyle(.segmented).labelsHidden()
            .frame(width: 190).padding(.top, 2).padding(.bottom, 2)
            if chat.tab == 0 { ChatView(chat: chat) } else { SettingsView(chat: chat) }
        }
        .background(Color(red: 0.09, green: 0.08, blue: 0.20).ignoresSafeArea())
        .preferredColorScheme(.dark)
    }
}

/// The logo with cycling colour gradients (one lap every 8 seconds).
func logoImage(size: CGFloat, phase: CGFloat) -> NSImage {
    NSImage(size: NSSize(width: size, height: size), flipped: false) { r in
        guard let ctx = NSGraphicsContext.current?.cgContext else { return false }
        ctx.scaleBy(x: r.width / size, y: r.height / size)
        drawLogo(ctx, size: size, phase: phase)
        return true
    }
}

/// The glass "OpenVA" wordmark (letters only), loaded from the app bundle.
struct Wordmark: View {
    var height: CGFloat
    private static let image: NSImage? = Bundle.main.path(forResource: "wordmark-text", ofType: "png").flatMap { NSImage(contentsOfFile: $0) }
    var body: some View {
        if let img = Wordmark.image {
            Image(nsImage: img).resizable().interpolation(.high).scaledToFit().frame(height: height)
        } else {
            Text("OpenVA").font(.system(size: height * 0.55, weight: .semibold, design: .rounded))
        }
    }
}

/// "OpenVA wants to run a command": nothing runs until the user clicks Allow.
struct ApprovalView: View {
    let approval: Approval
    let decide: (Bool) -> Void
    var described: Bool { !approval.title.isEmpty }
    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 8) {
                Image(systemName: approval.risky ? "exclamationmark.triangle.fill" : (described ? "paperplane.fill" : "terminal.fill"))
                    .foregroundColor(approval.risky ? .orange : .white.opacity(0.8))
                Text(described ? approval.title : "OpenVA wants to run a command").font(.system(size: 14, weight: .semibold))
            }
            if described && !approval.detail.isEmpty {
                ScrollView {
                    Text(approval.detail).font(.system(size: 14)).foregroundColor(.white)
                        .textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
                }
                .frame(height: min(110, CGFloat(max(1, approval.detail.count / 44 + 1)) * 19 + 4))
                .padding(10)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.white.opacity(0.08)))
            }
            if !described || !approval.command.isEmpty {
                ScrollView {
                    Text(approval.command)
                        .font(.system(size: described ? 10.5 : 13, design: .monospaced)).foregroundColor(.white.opacity(described ? 0.4 : 1))
                        .textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
                }
                .frame(height: described ? 30 : min(96, CGFloat(max(1, approval.command.count / 42 + 1)) * 19 + 4))
                .padding(described ? 0 : 10)
                .background(described ? AnyView(Color.clear) : AnyView(RoundedRectangle(cornerRadius: 10).fill(Color.black.opacity(0.4))))
            }
            if approval.risky {
                Text("This looks risky (it can change or delete things). Check it carefully.")
                    .font(.system(size: 12)).foregroundColor(.orange)
            }
            HStack {
                Text(described ? "Nothing happens until you click" : "Runs in your home folder, 30 s limit").font(.system(size: 11)).foregroundColor(.white.opacity(0.4))
                Spacer()
                Button("Deny") { decide(false) }.buttonStyle(.bordered)
                Button(approval.button.isEmpty ? "Allow Once" : approval.button) { decide(true) }
                    .buttonStyle(.borderedProminent).tint(approval.risky ? .orange : .accentColor)
            }
        }
        .padding(16)
        .frame(width: 400)
        .background(RoundedRectangle(cornerRadius: 20, style: .continuous).fill(Color(red: 0.08, green: 0.07, blue: 0.18).opacity(0.97))
            .overlay(RoundedRectangle(cornerRadius: 20, style: .continuous).stroke(Color.white.opacity(0.14))))
        .padding(24)
        .preferredColorScheme(.dark)
    }
}
