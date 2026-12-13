import SwiftUI
import AppKit
import ScreenCaptureKit
import Vision

// MARK: - Visual-Intelligence-style overlay
// "What's on my screen?": the app captures the screen (without its own windows), freezes it, and plays a scanning
// animation with a colour-shifting glow around the edges while the model looks. The answer appears in a card.

final class VisionModel: ObservableObject {
    enum Phase { case scanning, answer }
    @Published var image: NSImage?
    @Published var phase: Phase = .scanning
    @Published var text = ""
    let orb = OverlayModel()
    var onDismiss: (() -> Void)?
}

private let glowColors: [Color] = [
    Color(red: 1.00, green: 0.62, blue: 0.20), Color(red: 1.00, green: 0.32, blue: 0.55), Color(red: 0.62, green: 0.40, blue: 1.00),
    Color(red: 0.30, green: 0.58, blue: 1.00), Color(red: 0.25, green: 0.85, blue: 0.95), Color(red: 1.00, green: 0.62, blue: 0.20)]

struct GlowBorder: View {
    var calm: Bool
    var body: some View {
        TimelineView(.animation) { tl in
            let t = tl.date.timeIntervalSinceReferenceDate
            let grad = AngularGradient(colors: glowColors, center: .center, angle: .degrees((t * (calm ? 25 : 80)).truncatingRemainder(dividingBy: 360)))
            ZStack {
                RoundedRectangle(cornerRadius: 34, style: .continuous).strokeBorder(grad, lineWidth: 26).blur(radius: 30)
                RoundedRectangle(cornerRadius: 34, style: .continuous).strokeBorder(grad, lineWidth: 8).blur(radius: 7)
                RoundedRectangle(cornerRadius: 34, style: .continuous).strokeBorder(grad, lineWidth: 2.5)
            }
            .opacity((calm ? 0.55 : 0.9) + 0.1 * sin(t * 2.4))
        }
    }
}

struct ScanBand: View {
    var body: some View {
        TimelineView(.animation) { tl in
            GeometryReader { g in
                let p = (tl.date.timeIntervalSinceReferenceDate / 2.6).truncatingRemainder(dividingBy: 1)
                LinearGradient(colors: [.clear, Color.white.opacity(0.30), Color(red: 0.7, green: 0.8, blue: 1).opacity(0.18), .clear],
                               startPoint: .top, endPoint: .bottom)
                    .frame(height: 220)
                    .offset(y: -220 + (g.size.height + 220) * p)
                    .blendMode(.plusLighter)
            }
        }
        .allowsHitTesting(false)
    }
}

struct VisionOverlayView: View {
    @ObservedObject var model: VisionModel
    @State private var flash = true

    var body: some View {
        ZStack {
            if let img = model.image {
                Image(nsImage: img).resizable().scaledToFill()
            }
            Color.black.opacity(model.phase == .scanning ? 0.22 : 0.42).animation(.easeInOut(duration: 0.5), value: model.phase)
            if model.phase == .scanning { ScanBand() }
            GlowBorder(calm: model.phase == .answer)
            Color.white.opacity(flash ? 0.65 : 0).animation(.easeOut(duration: 0.45), value: flash).allowsHitTesting(false)   // shutter flash

            VStack {
                Spacer()
                card.padding(.bottom, 70)
            }
        }
        .ignoresSafeArea()
        .contentShape(Rectangle())
        .onTapGesture { model.onDismiss?() }
        .onAppear { DispatchQueue.main.asyncAfter(deadline: .now() + 0.05) { flash = false } }
    }

    var card: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 12) {
                ArcSpinner(model: model.orb).frame(width: 46, height: 46)
                Text(model.phase == .scanning && model.text.isEmpty ? "Looking at your screen…" : model.phase == .scanning ? "Reading…" : "OpenVA")
                    .font(.system(size: 15, weight: .semibold, design: .rounded)).foregroundColor(.white.opacity(0.9))
                Spacer()
                if model.phase == .answer { Text("Click anywhere to close").font(.system(size: 11)).foregroundColor(.white.opacity(0.45)) }
            }
            if !model.text.isEmpty {
                Text(model.text).font(.system(size: 16)).foregroundColor(.white).textSelection(.enabled)
                    .lineLimit(9).fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .padding(18)
        .frame(width: 560)
        .background(RoundedRectangle(cornerRadius: 26, style: .continuous).fill(.ultraThinMaterial)
            .overlay(RoundedRectangle(cornerRadius: 26, style: .continuous).fill(Color(red: 0.05, green: 0.05, blue: 0.15).opacity(0.55)))
            .overlay(RoundedRectangle(cornerRadius: 26, style: .continuous).stroke(Color.white.opacity(0.18))))
        .shadow(color: .black.opacity(0.4), radius: 30, y: 12)
        .preferredColorScheme(.dark)
    }
}

final class VisionWindow: NSWindow {
    var onEscape: (() -> Void)?
    override var canBecomeKey: Bool { true }
    override func cancelOperation(_ sender: Any?) { onEscape?() }
}

/// All the text visible in an image, in reading order, using Apple's Vision framework.
func recognizeText(in image: CGImage, limit: Int = 4000) -> String {
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.usesLanguageCorrection = true
    req.automaticallyDetectsLanguage = true
    let handler = VNImageRequestHandler(cgImage: image, options: [:])
    guard (try? handler.perform([req])) != nil, let results = req.results else { return "" }
    // top-to-bottom, then left-to-right (Vision's origin is bottom-left)
    let sorted = results.sorted { a, b in
        abs(a.boundingBox.midY - b.boundingBox.midY) > 0.012 ? a.boundingBox.midY > b.boundingBox.midY : a.boundingBox.minX < b.boundingBox.minX
    }
    var out = ""
    for o in sorted {
        guard let t = o.topCandidates(1).first?.string, !t.isEmpty else { continue }
        out += t + "\n"
        if out.count > limit { break }
    }
    return String(out.prefix(limit)).trimmingCharacters(in: .whitespacesAndNewlines)
}

final class VisionController {
    let model = VisionModel()
    private var window: VisionWindow?
    private var autoClose: DispatchWorkItem?
    var active: Bool { window != nil }

    /// Capture the screen, show the overlay, then hand back a JPEG path for the model (nil if capture failed).
    func begin(_ done: @escaping (String?) -> Void) {
        Task { @MainActor in
            do {
                let (cg, jpeg) = try await VisionController.capture()
                show(NSImage(cgImage: cg, size: NSScreen.main?.frame.size ?? NSSize(width: cg.width, height: cg.height)))
                done(jpeg)
            } catch {
                NSLog("OpenVA screenshot failed: \\(error)")
                done(nil)
            }
        }
    }

    @MainActor private func show(_ image: NSImage) {
        dismiss()
        model.image = image; model.phase = .scanning; model.text = ""; model.orb.state = .thinking
        model.onDismiss = { [weak self] in self?.dismiss() }
        guard let screen = NSScreen.main else { return }
        let w = VisionWindow(contentRect: screen.frame, styleMask: .borderless, backing: .buffered, defer: false)
        w.isOpaque = false; w.backgroundColor = .clear; w.hasShadow = false
        w.level = NSWindow.Level(rawValue: NSWindow.Level.statusBar.rawValue + 5)
        w.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        w.contentView = NSHostingView(rootView: VisionOverlayView(model: model))
        w.onEscape = { [weak self] in self?.dismiss() }
        w.alphaValue = 0
        w.orderFrontRegardless(); w.makeKey()
        NSAnimationContext.runAnimationGroup { $0.duration = 0.25; w.animator().alphaValue = 1 }
        window = w
        schedule(60)                                   // never leave the screen frozen if something goes wrong
    }

    func append(_ chunk: String) { if active { model.text += chunk } }

    func showAnswer(_ text: String) {
        guard active else { return }
        model.text = text; model.phase = .answer; model.orb.state = .idle
        schedule(25)
    }

    func dismiss() {
        autoClose?.cancel()
        guard let w = window else { return }
        window = nil
        NSAnimationContext.runAnimationGroup({ $0.duration = 0.3; w.animator().alphaValue = 0 }, completionHandler: { w.orderOut(nil) })
    }

    private func schedule(_ seconds: Double) {
        autoClose?.cancel()
        let w = DispatchWorkItem { [weak self] in self?.dismiss() }
        autoClose = w
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: w)
    }

    /// Screenshot of the main display without OpenVA's own windows, plus a downscaled JPEG file for the model.
    static func capture() async throws -> (CGImage, String) {
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        let id = (NSScreen.main?.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? CGDirectDisplayID) ?? CGMainDisplayID()
        guard let display = content.displays.first(where: { $0.displayID == id }) ?? content.displays.first else {
            throw NSError(domain: "OpenVA", code: 1, userInfo: [NSLocalizedDescriptionKey: "no display"])
        }
        let me = content.applications.filter { $0.bundleIdentifier == Bundle.main.bundleIdentifier }
        let filter = SCContentFilter(display: display, excludingApplications: me, exceptingWindows: [])
        let cfg = SCStreamConfiguration()
        let scale = NSScreen.main?.backingScaleFactor ?? 2
        cfg.width = Int(CGFloat(display.width) * scale); cfg.height = Int(CGFloat(display.height) * scale)
        cfg.showsCursor = false
        let cg = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: cfg)

        // the model doesn't need 5K pixels: longest side 1568
        let longest = CGFloat(max(cg.width, cg.height)), k = min(1, 1568 / longest)
        let w = Int(CGFloat(cg.width) * k), h = Int(CGFloat(cg.height) * k)
        let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                            space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
        ctx.interpolationQuality = .high
        ctx.draw(cg, in: CGRect(x: 0, y: 0, width: w, height: h))
        let rep = NSBitmapImageRep(cgImage: ctx.makeImage()!)
        let path = NSTemporaryDirectory() + "openva-screen-\\(UUID().uuidString.prefix(6)).jpg"
        try rep.representation(using: .jpeg, properties: [.compressionFactor: 0.8])!.write(to: URL(fileURLWithPath: path))
        return (cg, path)
    }
}
