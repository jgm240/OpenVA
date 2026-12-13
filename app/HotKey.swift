import AppKit
import Carbon.HIToolbox

// MARK: - Model + persistence

struct HotKey: Equatable {
    var code: UInt32
    var mods: UInt32          // Carbon modifier mask
    var label: String
    static let standard = HotKey(code: UInt32(kVK_Space), mods: UInt32(optionKey), label: "⌥Space")
}

extension Settings {
    static var hotKey: HotKey {
        guard let d = load()["hotkey"] as? [String: Any],
              let c = d["keyCode"] as? Int, let m = d["mods"] as? Int, let l = d["label"] as? String
        else { return .standard }
        return HotKey(code: UInt32(c), mods: UInt32(m), label: l)
    }
    static func setHotKey(_ h: HotKey?) {
        guard let h = h, h != .standard else { set("hotkey", nil); return }
        set("hotkey", ["keyCode": Int(h.code), "mods": Int(h.mods), "label": h.label])
    }
}

// MARK: - Global registration (Carbon; needs no permissions)

final class HotKeyManager {
    static let shared = HotKeyManager()
    var action: (() -> Void)?
    private var ref: EventHotKeyRef?
    private var installed = false

    @discardableResult
    func register(_ h: HotKey) -> Bool {
        if let r = ref { UnregisterEventHotKey(r); ref = nil }
        if !installed {
            installed = true
            var spec = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
            InstallEventHandler(GetApplicationEventTarget(), { _, _, _ in
                DispatchQueue.main.async { HotKeyManager.shared.action?() }
                return noErr
            }, 1, &spec, nil, nil)
        }
        var r: EventHotKeyRef?
        let st = RegisterEventHotKey(h.code, h.mods, EventHotKeyID(signature: 0x4F564131, id: 1),
                                     GetApplicationEventTarget(), 0, &r)
        if st == noErr { ref = r; return true }
        return false
    }
}

// MARK: - Shortcut recorder

private let keyNames: [Int: String] = [
    kVK_Space: "Space", kVK_Return: "Return", kVK_Tab: "Tab", kVK_Delete: "⌫", kVK_ForwardDelete: "⌦",
    kVK_LeftArrow: "←", kVK_RightArrow: "→", kVK_DownArrow: "↓", kVK_UpArrow: "↑",
    kVK_F1: "F1", kVK_F2: "F2", kVK_F3: "F3", kVK_F4: "F4", kVK_F5: "F5", kVK_F6: "F6",
    kVK_F7: "F7", kVK_F8: "F8", kVK_F9: "F9", kVK_F10: "F10", kVK_F11: "F11", kVK_F12: "F12",
]
private let functionKeyCodes: Set<Int> = [kVK_F1, kVK_F2, kVK_F3, kVK_F4, kVK_F5, kVK_F6,
                                          kVK_F7, kVK_F8, kVK_F9, kVK_F10, kVK_F11, kVK_F12]

final class RecorderView: NSView {
    var hotKey: HotKey { didSet { needsDisplay = true } }
    var recording = true
    init(_ h: HotKey) { hotKey = h; super.init(frame: NSRect(x: 0, y: 0, width: 280, height: 44)) }
    required init?(coder: NSCoder) { fatalError() }

    override var acceptsFirstResponder: Bool { true }
    override func performKeyEquivalent(with e: NSEvent) -> Bool { capture(e) }   // beat menu shortcuts
    override func keyDown(with e: NSEvent) { _ = capture(e) }

    private func capture(_ e: NSEvent) -> Bool {
        let code = Int(e.keyCode)
        if code == kVK_Escape { return false }                // let Esc cancel the dialog
        let f = e.modifierFlags.intersection([.command, .option, .control, .shift])
        let isFn = functionKeyCodes.contains(code)
        // Shift alone would hijack normal typing, so require a real modifier (or an F-key).
        guard isFn || !f.subtracting(.shift).isEmpty else { NSSound.beep(); return true }
        var mods: UInt32 = 0, sym = ""
        if f.contains(.control) { mods |= UInt32(controlKey); sym += "⌃" }
        if f.contains(.option)  { mods |= UInt32(optionKey);  sym += "⌥" }
        if f.contains(.shift)   { mods |= UInt32(shiftKey);   sym += "⇧" }
        if f.contains(.command) { mods |= UInt32(cmdKey);     sym += "⌘" }
        let key = keyNames[code] ?? (e.charactersIgnoringModifiers ?? "?").uppercased()
        hotKey = HotKey(code: UInt32(code), mods: mods, label: sym + key)
        return true
    }

    override func draw(_ r: NSRect) {
        let box = NSBezierPath(roundedRect: bounds.insetBy(dx: 1, dy: 1), xRadius: 10, yRadius: 10)
        NSColor.controlBackgroundColor.setFill(); box.fill()
        (window?.firstResponder === self ? NSColor.controlAccentColor : NSColor.separatorColor).setStroke()
        box.lineWidth = 2; box.stroke()
        let s = NSAttributedString(string: hotKey.label, attributes: [
            .font: NSFont.systemFont(ofSize: 20, weight: .medium), .foregroundColor: NSColor.labelColor])
        let z = s.size()
        s.draw(at: NSPoint(x: (bounds.width - z.width) / 2, y: (bounds.height - z.height) / 2))
    }
    override func becomeFirstResponder() -> Bool { needsDisplay = true; return true }
    override func resignFirstResponder() -> Bool { needsDisplay = true; return true }
    override func mouseDown(with e: NSEvent) { window?.makeFirstResponder(self) }
}

/// Runs the shortcut dialog. Returns the new shortcut if the user saved one (already registered).
func runHotKeyDialog() -> HotKey? {
    NSApp.activate(ignoringOtherApps: true)
    let current = Settings.hotKey
    let rec = RecorderView(current)
    let alert = NSAlert()
    alert.messageText = "Shortcut for Type to OpenVA"
    alert.informativeText = "Click the box, then press the keys you want, for example ⌥Space or ⌃⌘O. It needs at least one of ⌃ ⌥ ⌘ (or an F-key)."
    alert.accessoryView = rec
    alert.addButton(withTitle: "Save")
    alert.addButton(withTitle: "Cancel")
    alert.addButton(withTitle: "Reset to \(HotKey.standard.label)")
    alert.layout()
    alert.window.makeFirstResponder(rec)
    let r = alert.runModal()
    var chosen: HotKey
    switch r {
    case .alertFirstButtonReturn: chosen = rec.hotKey
    case .alertThirdButtonReturn: chosen = .standard
    default: return nil
    }
    if chosen == current { return nil }
    if !HotKeyManager.shared.register(chosen) {
        HotKeyManager.shared.register(current)
        let fail = NSAlert()
        fail.messageText = "\(chosen.label) isn't available"
        fail.informativeText = "Another app or macOS is using that shortcut. Try a different one."
        fail.runModal()
        return nil
    }
    Settings.setHotKey(chosen)
    return chosen
}
