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

/// One chat thread in the sidebar's list.
struct Conversation: Identifiable, Codable, Equatable {
    var id = UUID()
    var title: String = ""              // empty until the first user message names it
    var messages: [ChatMessage] = []
    var date = Date()                   // last activity, for sorting newest-first
    var displayTitle: String { title.isEmpty ? "New Chat" : title }
}

/// Light, Dark, or follow the system (default). Stored as "appearance" in config.json.
enum Appearance: String, CaseIterable, Identifiable, Hashable {
    case system, light, dark
    var id: String { rawValue }
    var label: String { rawValue.capitalized }
    /// `nil` means "follow the system" to both SwiftUI's `.preferredColorScheme` and `NSWindow.appearance`.
    var colorScheme: ColorScheme? { self == .light ? .light : self == .dark ? .dark : nil }
    var nsAppearance: NSAppearance? { self == .light ? NSAppearance(named: .aqua) : self == .dark ? NSAppearance(named: .darkAqua) : nil }
    static var current: Appearance { Appearance(rawValue: (Settings.load()["appearance"] as? String) ?? "system") ?? .system }
}

/// A handful of accent colors the user can pick in Settings (Settings → Appearance). Stored as "accent" in config.json.
enum AccentChoice: String, CaseIterable, Identifiable, Hashable {
    case graphite, purple, blue, green, orange, pink
    var id: String { rawValue }
    var label: String {
        switch self {
        case .graphite: return "Graphite"
        case .purple: return "Purple"
        case .blue: return "Blue"
        case .green: return "Green"
        case .orange: return "Orange"
        case .pink: return "Pink"
        }
    }
    var color: Color {
        switch self {
        case .graphite: return Color(red: 0.32, green: 0.33, blue: 0.36)
        case .purple: return Color(red: 0.50, green: 0.38, blue: 1.0)
        case .blue: return Color(red: 0.18, green: 0.47, blue: 0.95)
        case .green: return Color(red: 0.16, green: 0.63, blue: 0.40)
        case .orange: return Color(red: 0.90, green: 0.52, blue: 0.13)
        case .pink: return Color(red: 0.93, green: 0.35, blue: 0.64)
        }
    }
    static var current: AccentChoice { AccentChoice(rawValue: (Settings.load()["accent"] as? String) ?? "graphite") ?? .graphite }
}

final class ChatModel: ObservableObject {
    @Published var conversations: [Conversation] = []
    @Published var currentID = UUID()
    @Published var sidebarOpen: Bool = (Settings.load()["sidebar_open"] as? Bool) ?? true {
        didSet { if persist { Settings.set("sidebar_open", sidebarOpen ? nil : false) } }
    }
    /// The current conversation's messages. Reading/writing this reads/writes `conversations[currentIndex]`,
    /// so `add()`, `send()` etc. below work unchanged — they just operate on "the current conversation".
    var messages: [ChatMessage] {
        get { conversations.indices.contains(currentIndex) ? conversations[currentIndex].messages : [] }
        set {
            guard conversations.indices.contains(currentIndex) else { return }
            conversations[currentIndex].messages = newValue
            if conversations[currentIndex].title.isEmpty, let first = newValue.first(where: { $0.role == "user" }) {
                conversations[currentIndex].title = String(first.text.prefix(48))
            }
        }
    }
    var currentIndex: Int { conversations.firstIndex(where: { $0.id == currentID }) ?? 0 }
    func newConversation() {
        resetHistory(); liveTrace = []; liveTools = []; streaming = ""
        let c = Conversation()
        conversations.insert(c, at: 0)
        currentID = c.id
        save()
    }
    func selectConversation(_ id: UUID) {
        guard id != currentID, conversations.contains(where: { $0.id == id }) else { return }
        resetHistory(); liveTrace = []; liveTools = []; streaming = ""
        currentID = id
    }
    func deleteConversation(_ id: UUID) {
        conversations.removeAll { $0.id == id }
        if conversations.isEmpty { conversations = [Conversation()] }
        if currentID == id { currentID = conversations[0].id }
        save()
    }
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
    @Published var appearance: Appearance = .current {
        didSet { if persist { Settings.set("appearance", appearance == .system ? nil : appearance.rawValue) }; onAppearanceChanged?(appearance) }
    }
    @Published var accent: AccentChoice = .current {
        didSet { if persist { Settings.set("accent", accent == .graphite ? nil : accent.rawValue) } }
    }
    var onAppearanceChanged: ((Appearance) -> Void)?
    let mobileServer = MobileServer()               // lets the OpenVA Mobile iOS app pair with and use this Mac
    let orb = OverlayModel()                        // drives the arc spinners
    let actions = SettingsActions()
    var onSend: ((String) -> Void)?
    var onListen: (() -> Void)?

    private struct ConversationStore: Codable { var conversations: [Conversation]; var currentID: UUID }

    private static let supportDir: URL = {
        let d = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("OpenVA")
        try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true)
        return d
    }()
    private let file = ChatModel.supportDir.appendingPathComponent("conversations.json")
    private let legacyFile = ChatModel.supportDir.appendingPathComponent("history.json")   // single-conversation format, pre-sidebar

    init() {
        if let d = try? Data(contentsOf: file), let s = try? JSONDecoder().decode(ConversationStore.self, from: d), !s.conversations.isEmpty {
            conversations = s.conversations
            currentID = s.conversations.contains { $0.id == s.currentID } ? s.currentID : s.conversations[0].id
        } else if let d = try? Data(contentsOf: legacyFile), let m = try? JSONDecoder().decode([ChatMessage].self, from: d), !m.isEmpty {
            let c = Conversation(title: m.first(where: { $0.role == "user" }).map { String($0.text.prefix(48)) } ?? "", messages: m)
            conversations = [c]
            currentID = c.id
        } else {
            let c = Conversation()
            conversations = [c]
            currentID = c.id
        }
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

    func clear() {
        messages = []
        if conversations.indices.contains(currentIndex) { conversations[currentIndex].title = "" }
        save()
    }
    private func save() {
        guard persist else { return }
        if conversations.indices.contains(currentIndex) { conversations[currentIndex].date = Date() }
        let store = ConversationStore(conversations: conversations, currentID: currentID)
        if let d = try? JSONEncoder().encode(store) { try? d.write(to: file) }
    }
}

// MARK: - Views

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
                        Text(t.title).font(.system(size: 12.5, weight: .semibold, design: .monospaced)).foregroundColor(.primary.opacity(0.88))
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if !t.detail.isEmpty {
                        let lines = t.detail.components(separatedBy: "\n")
                        VStack(alignment: .leading, spacing: 1) {
                            ForEach(Array(lines.enumerated()), id: \.offset) { i, l in
                                HStack(alignment: .firstTextBaseline, spacing: 6) {
                                    Text(i == 0 ? "⎿" : " ").foregroundColor(.secondary.opacity(0.6))
                                    Text(l).foregroundColor(t.status == "error" ? .secondary : .secondary.opacity(0.8))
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
        .background(RoundedRectangle(cornerRadius: 12).fill(Color.primary.opacity(0.05)))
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
                    if !live { Text("·  \(steps.count)").font(.system(size: 12)).foregroundColor(.secondary.opacity(0.7)) }
                }.foregroundColor(.secondary)
            }.buttonStyle(.plain)
            if open || live {
                VStack(alignment: .leading, spacing: 5) {
                    ForEach(steps) { st in
                        if st.kind == "thought" {
                            Text(st.text).font(.system(size: 12.5)).italic().foregroundColor(.secondary)
                                .textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
                        } else {
                            HStack(alignment: .firstTextBaseline, spacing: 6) {
                                Text("›").foregroundColor(.secondary.opacity(0.6))
                                Text(st.text).font(.system(size: 11.5, design: .monospaced)).foregroundColor(.secondary)
                                    .textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
                            }
                        }
                    }
                }
                .padding(.leading, 10)
                .overlay(Rectangle().fill(Color.primary.opacity(0.12)).frame(width: 2), alignment: .leading)
                .transition(.opacity)
            }
        }
    }
}

struct Bubble: View {
    let m: ChatMessage
    var showThoughts = false
    var accent: Color = AccentChoice.graphite.color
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
                    Rectangle().fill(Color.primary.opacity(0.25)).frame(width: 3)
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Selected text").font(.system(size: 10, weight: .semibold)).foregroundColor(.secondary)
                        Text(c).font(.system(size: 12)).italic().foregroundColor(.secondary).lineLimit(4)
                    }
                }
                .padding(8).frame(maxWidth: 300, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.primary.opacity(0.05)))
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
                            Text(seg.text).font(.system(size: 12, design: .monospaced)).foregroundColor(isUser ? .white.opacity(0.9) : .primary.opacity(0.9))
                                .textSelection(.enabled).fixedSize(horizontal: true, vertical: true)
                        }
                        .padding(8)
                        .background(RoundedRectangle(cornerRadius: 8).fill(Color.black.opacity(isUser ? 0.15 : 0.06)))
                    } else {
                        Text(seg.text).font(.system(size: 14.5)).foregroundColor(isUser ? .white : .primary).textSelection(.enabled)
                    }
                }
            }
                .padding(.horizontal, 14).padding(.vertical, 9)
                .background(
                    Group {
                        if isUser { RoundedRectangle(cornerRadius: 18, style: .continuous).fill(accent) }
                        else {
                            RoundedRectangle(cornerRadius: 18, style: .continuous).fill(Color.primary.opacity(0.055))
                                .overlay(RoundedRectangle(cornerRadius: 18, style: .continuous).stroke(Color.primary.opacity(0.08)))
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
        HStack(spacing: 0) {
            if chat.sidebarOpen {
                sidebar.frame(width: 220).transition(.move(edge: .leading).combined(with: .opacity))
                Divider()
            }
            VStack(spacing: 0) {
                header
                if chat.messages.isEmpty && !chat.busy { emptyState } else { transcript }
                inputBar
            }
        }
        .frame(minWidth: 620, minHeight: 420)
        .background(Color(nsColor: .windowBackgroundColor).ignoresSafeArea())
        .onAppear { focused = true }
    }

    var sidebar: some View {
        VStack(spacing: 0) {
            HStack {
                Text("Chats").font(.system(size: 13, weight: .semibold)).foregroundColor(.secondary)
                Spacer()
                Button { withAnimation { chat.newConversation() } } label: {
                    Image(systemName: "square.and.pencil").font(.system(size: 13)).foregroundColor(.secondary)
                }.buttonStyle(.plain).help("New conversation")
            }
            .padding(.horizontal, 14).padding(.top, 14).padding(.bottom, 8)
            ScrollView {
                LazyVStack(spacing: 2) {
                    ForEach(chat.conversations.sorted { $0.date > $1.date }) { conv in
                        Button { withAnimation(.easeInOut(duration: 0.1)) { chat.selectConversation(conv.id) } } label: {
                            HStack {
                                Text(conv.displayTitle).font(.system(size: 13)).lineLimit(1)
                                    .foregroundColor(.primary)
                                Spacer(minLength: 0)
                            }
                            .padding(.horizontal, 10).padding(.vertical, 7)
                            .background(RoundedRectangle(cornerRadius: 7).fill(conv.id == chat.currentID ? Color.primary.opacity(0.08) : Color.clear))
                        }
                        .buttonStyle(.plain)
                        .contextMenu {
                            Button("Delete", role: .destructive) { withAnimation { chat.deleteConversation(conv.id) } }
                        }
                    }
                }
                .padding(.horizontal, 8).padding(.bottom, 8)
            }
        }
        .background(Color.primary.opacity(0.03))
    }

    var header: some View {
        HStack(spacing: 14) {
            Button { withAnimation(.easeInOut(duration: 0.15)) { chat.sidebarOpen.toggle() } } label: {
                Image(systemName: "sidebar.left").font(.system(size: 15)).foregroundColor(.secondary)
            }.buttonStyle(.plain).help("Toggle sidebar")
            Button { withAnimation { chat.newConversation() } } label: {
                Image(systemName: "square.and.pencil").font(.system(size: 15)).foregroundColor(.secondary)
            }.buttonStyle(.plain).help("New conversation")
            if chat.busy || chat.state == .listening || chat.state == .speaking || chat.state == .training {
                HStack(spacing: 6) {
                    ArcSpinner(model: chat.orb).frame(width: 18, height: 18)
                    Text(chat.status).font(.system(size: 12)).foregroundColor(.secondary)
                }.transition(.opacity)
            }
            Spacer()
            Button { withAnimation(.easeInOut(duration: 0.15)) { chat.tab = 1 } } label: {
                Image(systemName: "gearshape").font(.system(size: 15)).foregroundColor(.secondary)
            }.buttonStyle(.plain).help("Settings")
        }
        .padding(.horizontal, 16).padding(.top, 14).padding(.bottom, 2)
    }

    var emptyState: some View {
        VStack(spacing: 18) {
            Spacer()
            FoxMarkView(size: 90)
            Text("How can I help?")
                .font(.system(size: 20, weight: .medium, design: .rounded))
                .foregroundColor(.secondary)
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 150), spacing: 8)], spacing: 8) {
                ForEach(suggestions, id: \.self) { s in
                    Button { chat.send(s) } label: {
                        Text(s).font(.system(size: 13)).lineLimit(1)
                            .padding(.horizontal, 12).padding(.vertical, 8).frame(maxWidth: .infinity)
                            .background(Capsule().fill(Color.primary.opacity(0.05)))
                            .overlay(Capsule().stroke(Color.primary.opacity(0.1)))
                            .foregroundColor(.primary)
                    }.buttonStyle(.plain)
                }
            }
            .padding(.horizontal, 28).frame(maxWidth: 520)
            Spacer()
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    var transcript: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(spacing: 8) {
                    ForEach(chat.messages) { Bubble(m: $0, showThoughts: chat.verbose, accent: chat.accent.color).id($0.id) }
                    if !chat.liveTools.isEmpty { ToolCallsView(tools: chat.liveTools).id("tools") }
                    if !chat.streaming.isEmpty { Bubble(m: ChatMessage(role: "assistant", text: chat.streaming), accent: chat.accent.color).id("stream") }
                    if chat.busy && chat.streaming.isEmpty {
                        HStack {
                            ArcSpinner(model: chat.orb).frame(width: 40, height: 40)
                                .padding(.horizontal, 10)
                                .background(RoundedRectangle(cornerRadius: 18, style: .continuous).fill(Color.primary.opacity(0.055)))
                            Spacer()
                        }.id("busy")
                        if chat.verbose && !chat.liveTrace.isEmpty {
                            HStack { ThoughtsView(steps: chat.liveTrace, live: true).padding(.leading, 4); Spacer() }
                        }
                    }
                    Color.clear.frame(height: 1).id("bottom")
                }
                .padding(.horizontal, 16).padding(.top, 6)
                .frame(maxWidth: 720)
                .frame(maxWidth: .infinity)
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
            TextField("Send a message", text: $input)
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
                else {
                    Image(systemName: "mic.fill").font(.system(size: 13)).foregroundColor(.secondary)
                        .frame(width: 30, height: 30)
                        .background(Circle().fill(Color.primary.opacity(0.06)))
                }
            }.buttonStyle(.plain).help("Listen now")
            Menu {
                Toggle("Smart Mode (the AI decides)", isOn: $chat.smart)
                Toggle("Verbose Mode", isOn: $chat.verbose)
            } label: {
                HStack(spacing: 4) {
                    Image(systemName: chat.smart ? "sparkles" : "bolt").font(.system(size: 10, weight: .semibold))
                    Text(chat.smart ? "Smart" : "Classic").font(.system(size: 12, weight: .medium))
                }
                .padding(.horizontal, 10).padding(.vertical, 6)
                .foregroundColor(.primary.opacity(0.75))
                .background(Capsule().fill(Color.primary.opacity(0.06)))
            }
            .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
            .help(chat.smart ? "Smart: the AI decides what to do with every request. Click for Classic keyword commands (instant, no model needed)."
                             : "Classic: keyword commands, instant and works without a model. Click for Smart (the AI decides).")
            if chat.busy || chat.state == .speaking {
                Button { chat.onStop?() } label: {
                    Image(systemName: "stop.circle.fill").font(.system(size: 26)).foregroundStyle(chat.accent.color)
                }.buttonStyle(.plain).help("Stop")
            } else {
            Button(action: submit) {
                Image(systemName: "arrow.up.circle.fill").font(.system(size: 26))
                    .foregroundStyle(input.trimmingCharacters(in: .whitespaces).isEmpty ? AnyShapeStyle(Color.primary.opacity(0.22)) : AnyShapeStyle(chat.accent.color))
            }.buttonStyle(.plain).disabled(input.trimmingCharacters(in: .whitespaces).isEmpty)
            }
        }
        .padding(.leading, 16).padding(.trailing, 8).padding(.vertical, 7)
        .background(Capsule().fill(Color.primary.opacity(0.05)))
        .overlay(Capsule().stroke(Color.primary.opacity(0.09)))
        .padding(.horizontal, 14).padding(.bottom, 14).padding(.top, 8)
        .frame(maxWidth: 720)
        .frame(maxWidth: .infinity)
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

/// Chat, or Settings (reached via the sidebar icon in the chat header, with a way back here).
struct RootView: View {
    @ObservedObject var chat: ChatModel
    var body: some View {
        VStack(spacing: 0) {
            if chat.tab == 1 {
                HStack(spacing: 5) {
                    Button { withAnimation(.easeInOut(duration: 0.15)) { chat.tab = 0 } } label: {
                        HStack(spacing: 4) {
                            Image(systemName: "chevron.left").font(.system(size: 12, weight: .semibold))
                            Text("Chat").font(.system(size: 13))
                        }
                    }.buttonStyle(.plain).foregroundColor(.secondary)
                    Spacer()
                }
                .padding(.horizontal, 16).padding(.top, 12).padding(.bottom, 2)
            }
            if chat.tab == 0 { ChatView(chat: chat) } else { SettingsView(chat: chat) }
        }
        .background(Color(nsColor: .windowBackgroundColor).ignoresSafeArea())
        .preferredColorScheme(chat.appearance.colorScheme)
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
                    .foregroundColor(approval.risky ? .orange : .secondary)
                Text(described ? approval.title : "OpenVA wants to run a command").font(.system(size: 14, weight: .semibold))
            }
            if described && !approval.detail.isEmpty {
                ScrollView {
                    Text(approval.detail).font(.system(size: 14)).foregroundColor(.primary)
                        .textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
                }
                .frame(height: min(110, CGFloat(max(1, approval.detail.count / 44 + 1)) * 19 + 4))
                .padding(10)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.primary.opacity(0.06)))
            }
            if !described || !approval.command.isEmpty {
                ScrollView {
                    Text(approval.command)
                        .font(.system(size: described ? 10.5 : 13, design: .monospaced)).foregroundColor(described ? .secondary : .primary)
                        .textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
                }
                .frame(height: described ? 30 : min(96, CGFloat(max(1, approval.command.count / 42 + 1)) * 19 + 4))
                .padding(described ? 0 : 10)
                .background(described ? AnyView(Color.clear) : AnyView(RoundedRectangle(cornerRadius: 10).fill(Color.primary.opacity(0.08))))
            }
            if approval.risky {
                Text("This looks risky (it can change or delete things). Check it carefully.")
                    .font(.system(size: 12)).foregroundColor(.orange)
            }
            HStack {
                Text(described ? "Nothing happens until you click" : "Runs in your home folder, 30 s limit").font(.system(size: 11)).foregroundColor(.secondary)
                Spacer()
                Button("Deny") { decide(false) }.buttonStyle(.bordered)
                Button(approval.button.isEmpty ? "Allow Once" : approval.button) { decide(true) }
                    .buttonStyle(.borderedProminent).tint(approval.risky ? .orange : .accentColor)
            }
        }
        .padding(16)
        .frame(width: 400)
        .background(RoundedRectangle(cornerRadius: 20, style: .continuous).fill(Color(nsColor: .windowBackgroundColor))
            .overlay(RoundedRectangle(cornerRadius: 20, style: .continuous).stroke(Color.primary.opacity(0.12))))
        .padding(24)
    }
}
