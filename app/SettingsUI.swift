import SwiftUI
import AppKit

struct SettingsView: View {
    @ObservedObject var chat: ChatModel
    @State private var loaded = false
    @State private var wake = ""
    @State private var hotkey = Settings.hotKey.label
    @State private var voice = ""
    @State private var voices: [String] = []
    @State private var whisper = "base.en"
    @State private var provider = "auto"
    @State private var ollamaModel = ""
    @State private var ollamaInfo: [(name: String, size: String)] = []
    @State private var anthropicKey = ""
    @State private var anthropicModel = ""
    @State private var customURL = ""
    @State private var customModel = ""
    @State private var customKey = ""
    @State private var musicApp = "auto"
    @State private var clientID = ""
    @State private var clientSecret = ""
    @State private var commandsOn = true
    @State private var webOn = true
    @State private var followUp = true
    @State private var bargeIn = true
    @State private var engine = "system"
    @State private var piperModel = ""
    @State private var wakeModel = ""
    @State private var visionModel = ""
    @State private var memoryCount = 0
    @State private var langs: Set<String> = []
    @State private var speechModelReady = false
    @State private var downloadingModel = false
    @State private var showPullModel = false
    @State private var pullModelName = ""
    @State private var downloadError = ""
    static let allLangs: [(String, String)] = [("de", "German"), ("fr", "French"), ("es", "Spanish"), ("it", "Italian"), ("pt", "Portuguese"), ("nl", "Dutch")]
    @State private var showPrompt = false
    @State private var editPrompt = false
    @State private var needsRestart = false
    @State private var wakeError = ""
    @State private var confirmClear = false
    @State private var checkingUpdate = false
    @State private var updateChecked = false
    @State private var updateAvailable: Updater.Release?
    @State private var updating = false
    @State private var updateStatus = ""
    @State private var updateError = ""
    @State private var showPairing = false

    var body: some View {
        Form {
            if needsRestart {
                Section {
                    HStack {
                        Label("Restart the assistant to apply your changes.", systemImage: "arrow.clockwise.circle")
                        Spacer()
                        Button("Restart") { chat.actions.restart(); needsRestart = false }.buttonStyle(.borderedProminent)
                    }
                }
            }

            Section("Appearance") {
                Picker("Theme", selection: $chat.appearance) {
                    ForEach(Appearance.allCases) { Text($0.label).tag($0) }
                }.pickerStyle(.segmented)
                HStack(spacing: 10) {
                    Text("Accent color")
                    Spacer()
                    ForEach(AccentChoice.allCases) { a in
                        Button { chat.accent = a } label: {
                            Circle().fill(a.color).frame(width: 22, height: 22)
                                .overlay(Circle().stroke(Color.primary, lineWidth: chat.accent == a ? 2 : 0))
                                .padding(2)
                        }.buttonStyle(.plain)
                    }
                }
            }

            Section("Model") {
                Picker("Answers come from", selection: $provider) {
                    Text("This Mac (Ollama)").tag("ollama")
                    Text("Anthropic (API key)").tag("anthropic")
                    Text("Another server (OpenAI-compatible)").tag("custom")
                    Text("Automatic").tag("auto")
                }
                if provider == "ollama" {
                    if ollamaInfo.isEmpty {
                        Text("No installed models found. Is Ollama running? Install one with: ollama pull gemma3:4b")
                            .font(.caption).foregroundColor(.secondary)
                    } else {
                        Picker("Chat model", selection: $ollamaModel) {
                            ForEach(ollamaInfo, id: \.name) { Text("\($0.name)  ·  \($0.size)").tag($0.name) }
                        }
                        Picker("Screen model", selection: $visionModel) {
                            Text("Automatic (best installed)").tag("")
                            ForEach(ollamaInfo, id: \.name) { Text("\($0.name)  ·  \($0.size)").tag($0.name) }
                        }
                    }
                    HStack {
                        Button("Refresh List") { refreshModels() }
                        Spacer()
                        if !ollamaInfo.isEmpty { Menu("Make openva-ai model…") {
                            ForEach(ollamaInfo, id: \.name) { m in
                                Button(m.name) { chat.actions.makeModel(m.name) }
                            }
                        }.disabled(chat.modelBuild.running) }
                        Button("Pull Model…") { pullModelName = ""; showPullModel = true }.disabled(chat.modelPull.running)
                    }
                    if chat.modelBuild.running || chat.modelBuild.ok != nil {
                        VStack(alignment: .leading, spacing: 5) {
                            HStack {
                                if chat.modelBuild.running {
                                    ProgressView().controlSize(.small)
                                    Text("Building openva-ai from \(chat.modelBuild.base)…").font(.caption)
                                } else if chat.modelBuild.ok == true {
                                    Label("openva-ai is ready, built from \(chat.modelBuild.base).", systemImage: "checkmark.circle.fill").font(.caption).foregroundColor(.green)
                                    Spacer()
                                    Button("Dismiss") { chat.modelBuild = ModelBuildState() }.buttonStyle(.plain).font(.caption)
                                } else {
                                    Label("Couldn't build it: \(chat.modelBuild.error)", systemImage: "xmark.circle.fill").font(.caption).foregroundColor(.red)
                                    Spacer()
                                    Button("Dismiss") { chat.modelBuild = ModelBuildState() }.buttonStyle(.plain).font(.caption)
                                }
                            }
                            if let last = chat.modelBuild.lines.last, chat.modelBuild.running {
                                Text(last).font(.system(size: 10, design: .monospaced)).foregroundColor(.secondary).lineLimit(1)
                            }
                        }
                        .onChange(of: chat.modelBuild.ok) { _, ok in if ok == true { refreshModels() } }
                    }
                    if chat.modelPull.running || chat.modelPull.ok != nil {
                        VStack(alignment: .leading, spacing: 5) {
                            HStack {
                                if chat.modelPull.running {
                                    if let p = chat.modelPull.percent { ProgressView(value: p).frame(width: 90) }
                                    else { ProgressView().controlSize(.small) }
                                    Text("Pulling \(chat.modelPull.model)\(chat.modelPull.percent.map { " · \(Int($0 * 100))%" } ?? "")").font(.caption)
                                } else if chat.modelPull.ok == true {
                                    Label("\(chat.modelPull.model) is pulled and ready.", systemImage: "checkmark.circle.fill").font(.caption).foregroundColor(.green)
                                    Spacer()
                                    Button("Dismiss") { chat.modelPull = ModelPullState() }.buttonStyle(.plain).font(.caption)
                                } else {
                                    Label("Couldn't pull \(chat.modelPull.model): \(chat.modelPull.error)", systemImage: "xmark.circle.fill").font(.caption).foregroundColor(.red)
                                    Spacer()
                                    Button("Dismiss") { chat.modelPull = ModelPullState() }.buttonStyle(.plain).font(.caption)
                                }
                            }
                            if chat.modelPull.running { Text(chat.modelPull.status).font(.system(size: 10, design: .monospaced)).foregroundColor(.secondary).lineLimit(1) }
                        }
                        .onChange(of: chat.modelPull.ok) { _, ok in if ok == true { refreshModels() } }
                    }
                } else if provider == "anthropic" {
                    SecureField("API key", text: $anthropicKey, prompt: Text("sk-ant-…"))
                    TextField("Model", text: $anthropicModel, prompt: Text("claude-haiku-5-5"))
                } else if provider == "custom" {
                    TextField("Server address", text: $customURL, prompt: Text("https://api.groq.com/openai/v1"))
                    TextField("Model", text: $customModel, prompt: Text("llama-3.3-70b-versatile"))
                    SecureField("API key (if the server needs one)", text: $customKey)
                }
                LabeledContent("In use") { Text(activeModelText).foregroundColor(.secondary) }
                Text(provider == "ollama" ? "Everything stays on your Mac. The chat model answers questions and reads your screen; the screen model looks at screenshots."
                     : provider == "anthropic" ? "Your requests go to Anthropic. The key is stored only in a file readable by you (~/.config/openva/anthropic_key)."
                     : provider == "custom" ? "Works with Groq, OpenRouter, Gemini's OpenAI endpoint, LM Studio and similar."
                     : "Uses a configured server or Anthropic key if there is one; otherwise only the built-in commands work.")
                    .font(.caption).foregroundColor(.secondary)
            }

            Section("Wake word") {
                TextField("Say…", text: $wake, prompt: Text("OpenVA, hey computer"))
                    .onSubmit(saveWake)
                HStack {
                    Button("Save", action: saveWake)
                    Button("Train…") { chat.actions.train() }
                    Spacer()
                }
                Text(wakeError.isEmpty ? "Separate several with commas. 3+ letters each. Training teaches OpenVA how your voice sounds saying it." : wakeError)
                    .font(.caption).foregroundColor(wakeError.isEmpty ? .secondary : .red)
            }

            Section("Shortcut") {
                LabeledContent("Type to OpenVA") {
                    Text(hotkey).font(.system(.body, design: .rounded).weight(.medium))
                        .padding(.horizontal, 10).padding(.vertical, 3)
                        .background(RoundedRectangle(cornerRadius: 6).fill(Color.primary.opacity(0.08)))
                }
                Button("Change…") { chat.actions.changeHotKey(); hotkey = Settings.hotKey.label }
            }

            Section("Conversation") {
                Toggle("Keep listening after I answer (no wake word needed for 8 s)", isOn: $followUp)
                Toggle("Let me interrupt by speaking", isOn: $bargeIn)
                Text("When on, talking over a spoken reply stops it and OpenVA listens. Speakers can echo into the mic, so on a laptop without headphones this can cut replies short. Turn it off if it does.")
                    .font(.caption).foregroundColor(.secondary)
            }

            Section("Languages") {
                Text("English is always on. Turn on the languages you speak or type to OpenVA.").font(.caption).foregroundColor(.secondary)
                ForEach(SettingsView.allLangs, id: \.0) { code, name in
                    Toggle(name, isOn: Binding(get: { langs.contains(code) }, set: { on in
                        if on { langs.insert(code) } else { langs.remove(code) }
                        Settings.set("languages", langs.isEmpty ? nil : (["en"] + langs.sorted()))
                        if loaded { needsRestart = true }
                    }))
                }
                if !langs.isEmpty {
                    HStack {
                        Label(speechModelReady ? "Multilingual speech model installed" : "Speaking in these languages needs a speech model (about 145 MB)",
                              systemImage: speechModelReady ? "checkmark.circle.fill" : "arrow.down.circle")
                            .foregroundColor(speechModelReady ? .green : .primary)
                        Spacer()
                        if !speechModelReady {
                            Button(downloadingModel ? "Downloading…" : "Download") { downloadSpeechModel() }.disabled(downloadingModel)
                        }
                    }
                    if !downloadError.isEmpty { Text(downloadError).font(.caption).foregroundColor(.red) }
                    Text("Typing in these languages works right away: your AI model turns it into an English command and translates the answer back. Messages and notes keep your own words. Replies are spoken in a matching system voice.")
                        .font(.caption).foregroundColor(.secondary)
                }
            }

            Section("Voice") {
                Picker("Speaking voice", selection: $voice) {
                    Text("System default").tag("")
                    ForEach(voices, id: \.self) { Text($0).tag($0) }
                }
                Picker("Voice engine", selection: $engine) {
                    Text("System voice").tag("system")
                    Text("Piper (neural, local)").tag("piper")
                }
                if engine == "piper" {
                    TextField("Piper voice file (.onnx)", text: $piperModel, prompt: Text("~/voices/en_US-lessac-medium.onnx"))
                    Text("Needs `pip install piper-tts` in OpenVA's Python environment plus a voice file. If it isn't set up, OpenVA falls back to the system voice.")
                        .font(.caption).foregroundColor(.secondary)
                }
                Picker("Wake word detection", selection: $wakeModel) {
                    Text("Same as recognition").tag("")
                    Text("Tiny model (lighter on CPU)").tag("tiny.en")
                }
                Picker("Speech recognition", selection: $whisper) {
                    Text("Fast (tiny)").tag("tiny.en")
                    Text("Balanced (base)").tag("base.en")
                    Text("Accurate (small)").tag("small.en")
                }
            }

            Section("Internet") {
                Toggle("Let OpenVA search the web", isOn: $webOn)
                Text("Say “search the internet for …”, “google …” or ask for the latest news. Your question is sent to DuckDuckGo (with Wikipedia as a backup), the best pages are read on your Mac, and your model answers with sources. Pages on your own network are never fetched.")
                    .font(.caption).foregroundColor(.secondary)
            }

            Section("Commands") {
                Toggle("Let OpenVA run shell commands", isOn: $commandsOn)
                Text("Say “run command ls -la” or “run a command to show my disk space”. A card shows the exact command and nothing runs until you click Allow. Risky ones (sudo, rm, mv…) can't be approved by voice. Everything is logged to ~/.config/openva/commands.log.")
                    .font(.caption).foregroundColor(.secondary)
            }

            Section("Verbose") {
                Toggle("Show what the assistant is thinking", isOn: $chat.verbose)
                Text("Each reply gets a collapsible “Thought process”: the skill that matched, what it did, and the model's own reasoning when it provides any (Claude uses extended thinking; local reasoning models share theirs).")
                    .font(.caption).foregroundColor(.secondary)
            }

            Section("AI answers") {
                Toggle("Smart mode: the AI decides what to do with every request", isOn: $chat.smart)
                Text("The AI picks a built-in skill (timers, music, messages, watch, calendar…), searches the web, reads files or just answers, in any language, instead of matching keywords. Slower than Classic (a model call per request), and it needs a capable model such as gemma3:4b. With Smart off, or when no model is reachable, the keyword commands are used.")
                    .font(.caption).foregroundColor(.secondary)
            }

            Section("System prompt") {
                HStack {
                    Button("Show System Prompt") { showPrompt = true }
                    Button("Edit System Prompt") { editPrompt = true }
                    Spacer()
                    if SystemPrompt.isCustom { Text("custom").font(.caption).foregroundColor(.orange) }
                }
                Text("The instructions the chat model always gets: its personality, how long answers should be, and that it can't claim to have done things. Applies from your next message.")
                    .font(.caption).foregroundColor(.secondary)
            }
            .sheet(isPresented: $showPrompt) { PromptViewer() }
            .sheet(isPresented: $editPrompt) { PromptEditor() }

            Section("Screen & clipboard") {
                Text("“What's on my screen?” reads the screen text with macOS and uses your Screen model (Model section) to look at the picture. The first screenshot asks for Screen Recording permission.")
                    .font(.caption).foregroundColor(.secondary)
            }

            Section("Memory") {
                HStack {
                    Text(memoryCount == 0 ? "Nothing remembered yet. Say “remember that…”" : "\(memoryCount) remembered fact\(memoryCount == 1 ? "" : "s")")
                    Spacer()
                    Button("Forget Everything…") { try? FileManager.default.removeItem(atPath: NSString("~/.config/openva/memory.json").expandingTildeInPath); memoryCount = 0 }
                        .disabled(memoryCount == 0)
                }
            }

            Section("Music") {
                Picker("Player", selection: $musicApp) {
                    Text("Automatic").tag("auto")
                    Text("Spotify").tag("spotify")
                    Text("Apple Music").tag("music")
                }
                TextField("Spotify client ID", text: $clientID)
                SecureField("Spotify client secret", text: $clientSecret)
                Text("Used only to look up songs, so “play Taylor Swift on Spotify” works. Create a free app at developer.spotify.com/dashboard.")
                    .font(.caption).foregroundColor(.secondary)
            }

            Section("Data") {
                HStack {
                    Button("Clear Conversation…") { confirmClear = true }
                    Button("Open Log") { chat.actions.openLog() }
                    Button("Restart Assistant") { chat.actions.restart() }
                }
            }

            Section("Mobile") {
                HStack {
                    Text(chat.mobileServer.connectionCount > 0
                         ? "\(chat.mobileServer.connectionCount) iPhone\(chat.mobileServer.connectionCount == 1 ? "" : "s") connected"
                         : "No iPhone connected")
                    Spacer()
                    Button("Pair iPhone…") { showPairing = true }
                }
                Text("Scan the code with your iPhone's Camera app to use this Mac from the OpenVA Mobile app, over your local Wi-Fi.")
                    .font(.caption).foregroundColor(.secondary)
            }

            Section("Software Update") {
                HStack {
                    Text("Version \(Updater.currentVersion)")
                    Spacer()
                    if checkingUpdate {
                        ProgressView().controlSize(.small)
                    } else if let r = updateAvailable {
                        Button(updating ? updateStatus : "Update to \(r.tag)") { startUpdate(r) }
                            .buttonStyle(.borderedProminent)
                            .disabled(updating)
                    } else {
                        Button("Check for Updates") { checkUpdate() }
                    }
                }
                if !updateError.isEmpty {
                    Text(updateError).font(.caption).foregroundColor(.red)
                } else if updateChecked && updateAvailable == nil && !checkingUpdate {
                    Text("You're up to date.").font(.caption).foregroundColor(.secondary)
                }
            }
        }
        .formStyle(.grouped)
        .scrollContentBackground(.hidden)
        .onAppear(perform: load)
        .onChange(of: followUp) { _, v in guard loaded else { return }; Settings.set("follow_up", v ? nil : false) }
        .onChange(of: bargeIn) { _, v in guard loaded else { return }; Settings.set("barge_in", v ? nil : false) }
        .onChange(of: engine) { _, v in guard loaded else { return }; saveTTS(); needsRestart = true }
        .sheet(isPresented: $showPairing) { PairingView(server: chat.mobileServer) }
        .sheet(isPresented: $showPullModel) {
            VStack(alignment: .leading, spacing: 12) {
                Text("Pull Model").font(.headline)
                Text("Downloads any model from Ollama's library, the same as running ollama pull in Terminal.").font(.caption).foregroundColor(.secondary)
                TextField("Model name", text: $pullModelName, prompt: Text("gpt-oss:latest"))
                    .textFieldStyle(.roundedBorder)
                    .onSubmit { startPull() }
                HStack {
                    Spacer()
                    Button("Cancel") { showPullModel = false }
                    Button("Pull") { startPull() }.buttonStyle(.borderedProminent)
                        .disabled(pullModelName.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
            .padding(20).frame(width: 360)
        }
        .onChange(of: piperModel) { _, _ in guard loaded else { return }; saveTTS(); needsRestart = true }
        .onChange(of: wakeModel) { _, v in guard loaded else { return }; Settings.set("wake_model", v.isEmpty ? nil : v); needsRestart = true }
        .onChange(of: visionModel) { _, v in guard loaded else { return }; Settings.set("vision_model", v.trimmingCharacters(in: .whitespaces).isEmpty ? nil : v.trimmingCharacters(in: .whitespaces)) }
        .onChange(of: webOn) { _, v in guard loaded else { return }; Settings.set("web_search", v ? nil : false) }
        .onChange(of: commandsOn) { _, v in guard loaded else { return }; Settings.set("commands_enabled", v ? nil : false) }
        .onChange(of: voice) { _, v in guard loaded else { return }; Settings.set("voice", v.isEmpty ? nil : v); needsRestart = true }
        .onChange(of: whisper) { _, v in guard loaded else { return }; Settings.set("whisper_model", v == "base.en" ? nil : v); needsRestart = true }
        .onChange(of: provider) { _, v in
            guard loaded else { return }
            Settings.set("provider", v == "auto" ? nil : v); Settings.set("use_ollama", v == "ollama" ? true : nil)
            saveLLM(); if v == "ollama" { refreshModels() }
        }
        .onChange(of: anthropicKey) { _, v in guard loaded else { return }; SettingsView.writeKey(v) }
        .onChange(of: anthropicModel) { _, _ in guard loaded else { return }; saveLLM() }
        .onChange(of: customURL) { _, _ in guard loaded else { return }; saveLLM() }
        .onChange(of: customModel) { _, _ in guard loaded else { return }; saveLLM() }
        .onChange(of: customKey) { _, _ in guard loaded else { return }; saveLLM() }
        .onChange(of: ollamaModel) { _, v in guard loaded, !v.isEmpty else { return }; Settings.set("ollama_model", v) }
        .onChange(of: musicApp) { _, v in guard loaded else { return }; Settings.set("music_app", v == "auto" ? nil : v) }
        .onChange(of: clientID) { _, _ in saveSpotify() }
        .onChange(of: clientSecret) { _, _ in saveSpotify() }
        .confirmationDialog("Clear the whole conversation?", isPresented: $confirmClear) {
            Button("Clear", role: .destructive) { chat.clear() }
        }
    }

    func load() {
        let c = Settings.load()
        wake = Settings.wakeWords().joined(separator: ", ")
        hotkey = Settings.hotKey.label
        voice = (c["voice"] as? String) ?? ""
        commandsOn = (c["commands_enabled"] as? Bool) ?? true
        webOn = (c["web_search"] as? Bool) ?? true
        followUp = (c["follow_up"] as? Bool) ?? true
        bargeIn = (c["barge_in"] as? Bool) ?? true
        let tts = (c["tts"] as? [String: Any]) ?? [:]
        engine = (tts["engine"] as? String) ?? "system"
        piperModel = (tts["model"] as? String) ?? ""
        wakeModel = (c["wake_model"] as? String) ?? ""
        visionModel = (c["vision_model"] as? String) ?? ""
        langs = Set(((c["languages"] as? [String]) ?? []).filter { $0 != "en" })
        speechModelReady = SettingsView.multilingualModelInstalled()
        if let d = try? Data(contentsOf: URL(fileURLWithPath: NSString("~/.config/openva/memory.json").expandingTildeInPath)),
           let arr = try? JSONSerialization.jsonObject(with: d) as? [Any] { memoryCount = arr.count } else { memoryCount = 0 }
        whisper = (c["whisper_model"] as? String) ?? "base.en"
        provider = Settings.provider ?? "auto"
        ollamaModel = Settings.ollamaModel ?? ""
        let llm = (c["llm"] as? [String: Any]) ?? [:]
        anthropicModel = provider == "anthropic" ? ((llm["model"] as? String) ?? "") : ""
        customURL = (llm["base_url"] as? String) ?? ""
        customModel = provider == "custom" ? ((llm["model"] as? String) ?? "") : ""
        customKey = (llm["api_key"] as? String) ?? ""
        anthropicKey = (try? String(contentsOfFile: SettingsView.keyPath, encoding: .utf8))?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        musicApp = (c["music_app"] as? String) ?? "auto"
        let sp = (c["spotify"] as? [String: Any]) ?? [:]
        clientID = (sp["client_id"] as? String) ?? ""
        clientSecret = (sp["client_secret"] as? String) ?? ""
        voices = SettingsView.englishVoices()
        refreshModels()
        DispatchQueue.main.async { loaded = true }
    }

    func startPull() {
        let name = pullModelName.trimmingCharacters(in: .whitespaces)
        guard !name.isEmpty else { return }
        showPullModel = false
        chat.actions.pullModel(name)
    }
    func refreshModels() {
        DispatchQueue.global().async {
            let info = Settings.ollamaModelInfo()
            DispatchQueue.main.async {
                ollamaInfo = info
                func norm(_ n: String) -> String { n.hasSuffix(":latest") ? String(n.dropLast(7)) : n }      // Ollama lists "name:latest"
                let names = info.map { $0.name }
                let chat = names.first(where: { n in !["moondream", "vision", "llava"].contains(where: { n.lowercased().contains($0) }) }) ?? names.first ?? ""
                let want = names.first(where: { norm($0) == norm(ollamaModel) }) ?? chat
                if want != ollamaModel { loaded = false; ollamaModel = want; DispatchQueue.main.async { loaded = true } }
            }
        }
    }

    static let keyPath = NSString("~/.config/openva/anthropic_key").expandingTildeInPath
    static func writeKey(_ key: String) {
        let k = key.trimmingCharacters(in: .whitespacesAndNewlines)
        if k.isEmpty { try? FileManager.default.removeItem(atPath: keyPath); return }
        try? FileManager.default.createDirectory(atPath: (keyPath as NSString).deletingLastPathComponent, withIntermediateDirectories: true)
        FileManager.default.createFile(atPath: keyPath, contents: Data(k.utf8), attributes: [.posixPermissions: 0o600])
    }

    /// The `llm` block of the config for the chosen provider (Anthropic: model; custom: address, model, key).
    func saveLLM() {
        switch provider {
        case "anthropic": Settings.set("llm", anthropicModel.isEmpty ? nil : ["model": anthropicModel])
        case "custom": Settings.set("llm", ["base_url": customURL, "model": customModel, "api_key": customKey])
        default: break
        }
    }

    var activeModelText: String {
        switch provider {
        case "ollama": return "This Mac · " + (ollamaModel.isEmpty ? "first installed model" : ollamaModel)
        case "anthropic": return "Anthropic · " + (anthropicModel.isEmpty ? "claude-haiku-5-5" : anthropicModel) + (anthropicKey.isEmpty ? " (no key yet)" : "")
        case "custom": return (customModel.isEmpty ? "server's default model" : customModel) + " · " + (URL(string: customURL)?.host ?? "no address yet")
        default: return "Automatic"
        }
    }

    static func multilingualModelInstalled() -> Bool {
        let dir = NSString("~/.cache/huggingface/hub/models--Systran--faster-whisper-base/snapshots").expandingTildeInPath
        return ((try? FileManager.default.contentsOfDirectory(atPath: dir)) ?? []).isEmpty == false
    }

    /// Clicking Download is the consent: fetches Whisper "base" (multilingual, ≈145 MB) from Hugging Face into its usual cache.
    func downloadSpeechModel() {
        downloadingModel = true; downloadError = ""
        let backend = (Bundle.main.resourcePath ?? ".") + "/backend/openva-backend"
        DispatchQueue.global().async {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: backend)
            p.arguments = ["--download-speech-model"]
            let err = Pipe(); p.standardError = err; p.standardOutput = Pipe()
            try? p.run(); p.waitUntilExit()
            let ok = p.terminationStatus == 0 && SettingsView.multilingualModelInstalled()
            DispatchQueue.main.async {
                downloadingModel = false
                speechModelReady = ok
                if ok { needsRestart = true } else { downloadError = "The download didn't finish. Check your connection and try again." }
            }
        }
    }

    func saveTTS() {
        Settings.set("tts", engine == "system" ? nil : ["engine": engine, "model": piperModel.trimmingCharacters(in: .whitespaces)])
    }

    func saveWake() {
        let words = wake.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { $0.filter { $0.isLetter || $0.isNumber }.count >= 3 }
        guard !words.isEmpty else { wakeError = "Use at least 3 letters."; return }
        wakeError = ""
        if words != Settings.wakeWords() {
            Settings.setWakeWords(words)           // also forgets trained spellings of the old word
            chat.wake = words[0]
            needsRestart = true
        }
    }

    func saveSpotify() {
        guard loaded else { return }
        let id = clientID.trimmingCharacters(in: .whitespaces), sec = clientSecret.trimmingCharacters(in: .whitespaces)
        Settings.set("spotify", id.isEmpty && sec.isEmpty ? nil : ["client_id": id, "client_secret": sec])
    }

    func checkUpdate() {
        checkingUpdate = true; updateError = ""
        Updater.checkLatest { release in
            checkingUpdate = false; updateChecked = true; updateAvailable = release
        }
    }

    func startUpdate(_ release: Updater.Release) {
        updating = true; updateStatus = "Starting…"; updateError = ""
        Updater.downloadAndInstall(release, onProgress: { updateStatus = $0 }) { ok, message in
            updating = false
            if !ok { updateError = message }   // on success the app quits and relaunches itself; nothing to show here
        }
    }

    static func englishVoices() -> [String] {
        let p = Process(); p.executableURL = URL(fileURLWithPath: "/usr/bin/say"); p.arguments = ["-v", "?"]
        let pipe = Pipe(); p.standardOutput = pipe
        guard (try? p.run()) != nil else { return [] }
        let out = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        let re = try? NSRegularExpression(pattern: "^(.+?)\\s{2,}(en_[A-Z]{2})\\b")
        var names: [String] = []
        for line in out.split(separator: "\n") {
            let l = String(line)
            if let m = re?.firstMatch(in: l, range: NSRange(l.startIndex..., in: l)), let r = Range(m.range(at: 1), in: l) {
                names.append(String(l[r]))
            }
        }
        return Array(Set(names)).sorted()
    }
}


// MARK: - System prompt (default in the bundle, your override in ~/.config/openva/system_prompt.txt)

enum SystemPrompt {
    static let customURL = URL(fileURLWithPath: NSString("~/.config/openva/system_prompt.txt").expandingTildeInPath)
    static var defaultText: String {
        let path = (Bundle.main.resourcePath ?? ".") + "/openva/system_prompt.txt"
        return ((try? String(contentsOfFile: path, encoding: .utf8)) ?? "You are OpenVA, a voice assistant.").trimmingCharacters(in: .whitespacesAndNewlines)
    }
    static var custom: String? {
        guard let t = try? String(contentsOf: customURL, encoding: .utf8) else { return nil }
        let trimmed = t.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? nil : trimmed
    }
    static var isCustom: Bool { custom != nil }
    static var effective: String { custom ?? defaultText }
    /// Facts from "remember that…" are appended to the prompt automatically.
    static var memoryFacts: [String] {
        guard let d = try? Data(contentsOf: URL(fileURLWithPath: NSString("~/.config/openva/memory.json").expandingTildeInPath)),
              let arr = try? JSONSerialization.jsonObject(with: d) as? [[String: Any]] else { return [] }
        return arr.compactMap { $0["text"] as? String }
    }
    static func save(_ text: String) {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if t.isEmpty || t == defaultText { reset(); return }
        try? FileManager.default.createDirectory(at: customURL.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? t.write(to: customURL, atomically: true, encoding: .utf8)
    }
    static func reset() { try? FileManager.default.removeItem(at: customURL) }
}

struct PromptViewer: View {
    @Environment(\.dismiss) private var dismiss
    var full: String {
        var t = SystemPrompt.effective
        let facts = SystemPrompt.memoryFacts
        if !facts.isEmpty { t += "\n\nThings the user asked you to remember (use them when relevant):\n" + facts.map { "- " + $0 }.joined(separator: "\n") }
        return t
    }
    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("System Prompt").font(.title3.weight(.semibold))
                if SystemPrompt.isCustom { Text("custom").font(.caption).padding(.horizontal, 6).padding(.vertical, 2)
                    .background(Capsule().fill(Color.orange.opacity(0.25))) }
                Spacer()
            }
            ScrollView {
                Text(full).font(.system(size: 12.5, design: .monospaced)).textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading).padding(12)
            }
            .background(RoundedRectangle(cornerRadius: 10).fill(Color.primary.opacity(0.06)))
            Text("This is what the chat model is told before every message. Remembered facts are added automatically. The agent, command and screen features add their own task instructions.")
                .font(.caption).foregroundColor(.secondary)
            HStack {
                Button("Copy") { NSPasteboard.general.clearContents(); NSPasteboard.general.setString(full, forType: .string) }
                Spacer()
                Button("Close") { dismiss() }.keyboardShortcut(.defaultAction)
            }
        }
        .padding(20).frame(width: 560, height: 420)
    }
}

struct PromptEditor: View {
    @Environment(\.dismiss) private var dismiss
    @State private var text = SystemPrompt.effective
    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Edit System Prompt").font(.title3.weight(.semibold))
            TextEditor(text: $text)
                .font(.system(size: 12.5, design: .monospaced))
                .scrollContentBackground(.hidden)
                .padding(8)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.primary.opacity(0.06)))
            Text("Keep it short: replies are read aloud. Changes apply from your next message. “Reset to Default” restores the built-in prompt.")
                .font(.caption).foregroundColor(.secondary)
            HStack {
                Button("Reset to Default") { text = SystemPrompt.defaultText }
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Save") { SystemPrompt.save(text); dismiss() }.keyboardShortcut(.defaultAction).buttonStyle(.borderedProminent)
            }
        }
        .padding(20).frame(width: 600, height: 460)
    }
}

/// "Pair iPhone": a QR code of this Mac's pairing link, scannable by the iPhone's own Camera app — no in-app
/// scanner needed, since the OpenVA Mobile app registers the `openva-mobile://` scheme the code links to.
struct PairingView: View {
    @ObservedObject var server: MobileServer
    @Environment(\.dismiss) private var dismiss
    var body: some View {
        VStack(spacing: 14) {
            Text("Pair iPhone").font(.title3.weight(.semibold))
            if let link = server.pairingLink, let qr = MobileServer.qrImage(for: link) {
                Image(nsImage: qr).interpolation(.none).resizable().frame(width: 220, height: 220)
                    .padding(12).background(RoundedRectangle(cornerRadius: 12).fill(Color.white))
                Text("Open the Camera app on your iPhone and point it at this code — it'll offer to open OpenVA Mobile.")
                    .font(.caption).foregroundColor(.secondary).multilineTextAlignment(.center).frame(maxWidth: 280)
                Text(link).font(.system(size: 10, design: .monospaced)).foregroundColor(.secondary.opacity(0.7))
                    .textSelection(.enabled).multilineTextAlignment(.center).frame(maxWidth: 280)
            } else {
                Text("Couldn't find this Mac's Wi-Fi address. Make sure you're connected to a network, then try again.")
                    .font(.caption).foregroundColor(.red).frame(maxWidth: 280)
            }
            HStack {
                Button("New Code") { server.regenerateToken() }
                Spacer()
                Button("Done") { dismiss() }.keyboardShortcut(.defaultAction)
            }.frame(width: 280)
        }
        .padding(24)
    }
}
