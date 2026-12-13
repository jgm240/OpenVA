// Renders the OpenVA wordmark lockup in a "liquid glass" style.
//   assets/wordmark.png          transparent background (glass is translucent, so it picks up whatever is behind it)
//   assets/wordmark-preview.png  the same lockup over a colourful backdrop, with the backdrop magnified inside the glass
// Font: assets/fonts/JetBrainsMono-ExtraBold.ttf (SIL Open Font License, see assets/fonts/OFL.txt).
// Build: swiftc -O tools/make_wordmark.swift -o /tmp/make_wordmark && /tmp/make_wordmark assets
import AppKit

let W = 2400, H = 900
let canvas = CGRect(x: 0, y: 0, width: W, height: H)

func col(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat, _ a: CGFloat = 1) -> CGColor { CGColor(red: r, green: g, blue: b, alpha: a) }
let cs = CGColorSpaceCreateDeviceRGB()
func grad(_ stops: [(CGFloat, CGColor)]) -> CGGradient {
    CGGradient(colorsSpace: cs, colors: stops.map { $0.1 } as CFArray, locations: stops.map { $0.0 })!
}

// MARK: - glass

/// Shadow that falls inside `shape`: the caster is drawn far off-screen and its shadow offset back into view.
func innerShadow(_ c: CGContext, _ shape: CGPath, _ color: CGColor, blur: CGFloat, offset: CGSize, passes: Int = 1) {
    let far = CGFloat(W) * 4
    let big = CGMutablePath()
    big.addRect(canvas.insetBy(dx: -CGFloat(W), dy: -CGFloat(H)))
    big.addPath(shape)
    var move = CGAffineTransform(translationX: far, y: 0)
    let caster = big.copy(using: &move)!
    for _ in 0..<passes {
        c.saveGState()
        c.addPath(shape); c.clip()
        c.setShadow(offset: CGSize(width: -far + offset.width, height: offset.height), blur: blur, color: color)
        c.addPath(caster); c.setFillColor(col(0, 0, 0, 1)); c.fillPath(using: .evenOdd)
        c.restoreGState()
    }
}

/// Soft shadow that falls only *outside* the shape (a translucent body must not show its own shadow through).
func outerShadow(_ c: CGContext, _ shape: CGPath, _ color: CGColor, blur: CGFloat, offset: CGSize) {
    let far = CGFloat(W) * 4
    let outside = CGMutablePath()
    outside.addRect(canvas.insetBy(dx: -CGFloat(W), dy: -CGFloat(H)))
    outside.addPath(shape)
    var move = CGAffineTransform(translationX: far, y: 0)
    let caster = shape.copy(using: &move)!
    c.saveGState()
    c.addPath(outside); c.clip(using: .evenOdd)
    c.setShadow(offset: CGSize(width: -far + offset.width, height: offset.height), blur: blur, color: color)
    c.addPath(caster); c.setFillColor(col(0, 0, 0, 1)); c.fillPath()
    c.restoreGState()
}

/// One piece of liquid glass. `backdrop` (preview only) is redrawn inside the shape, slightly magnified, like a lens.
func glass(_ c: CGContext, _ path: CGPath, tint: CGColor, k: CGFloat, backdrop: ((CGContext) -> Void)?) {
    let box = path.boundingBoxOfPath
    let mid = CGPoint(x: box.midX, y: box.midY)

    outerShadow(c, path, col(0.02, 0.05, 0.15, 0.38), blur: k * 22, offset: CGSize(width: 0, height: -k * 12))

    c.saveGState()
    c.addPath(path); c.clip()
    if let backdrop = backdrop {                          // lens: magnified, a touch shifted, brighter
        c.saveGState()
        c.translateBy(x: mid.x, y: mid.y); c.scaleBy(x: 1.07, y: 1.07); c.translateBy(x: -mid.x, y: -mid.y - k * 4)
        backdrop(c)
        c.restoreGState()
        c.setFillColor(col(1, 1, 1, 0.10)); c.fill(box)
    }
    // body: clear glass, whiter toward the top, tinted toward the bottom
    c.drawLinearGradient(grad([(0, col(1, 1, 1, 0.34)), (0.5, col(1, 1, 1, 0.10)), (1, tint)]),
                         start: CGPoint(x: box.midX, y: box.maxY), end: CGPoint(x: box.midX, y: box.minY), options: [])
    c.restoreGState()

    // light catching the top-left inside edge, shade on the bottom-right
    innerShadow(c, path, col(1, 1, 1, 0.95), blur: k * 7, offset: CGSize(width: k * 6, height: -k * 7), passes: 2)
    innerShadow(c, path, col(0.1, 0.2, 0.4, 0.38), blur: k * 9, offset: CGSize(width: -k * 5, height: k * 6))
    // coloured light bleeding up from the lower edge
    innerShadow(c, path, tint.copy(alpha: 0.9)!, blur: k * 12, offset: CGSize(width: 0, height: k * 9))

    // sheen across the top third
    c.saveGState()
    c.addPath(path); c.clip()
    c.drawLinearGradient(grad([(0, col(1, 1, 1, 0.50)), (1, col(1, 1, 1, 0))]),
                         start: CGPoint(x: box.midX, y: box.maxY), end: CGPoint(x: box.midX, y: box.maxY - box.height * 0.42), options: [])
    c.restoreGState()

    // rim: bright on the light side, faint opposite
    c.saveGState()
    c.addPath(path); c.clip()
    c.addPath(path); c.setLineWidth(k * 3.2); c.replacePathWithStrokedPath(); c.clip()
    c.drawLinearGradient(grad([(0, col(1, 1, 1, 1)), (0.45, col(1, 1, 1, 0.45)), (0.55, col(1, 1, 1, 0.30)), (1, col(1, 1, 1, 0.85))]),
                         start: CGPoint(x: box.minX, y: box.maxY), end: CGPoint(x: box.maxX, y: box.minY), options: [])
    c.restoreGState()
}

// MARK: - shapes

/// Letters from an open-licensed font file (JetBrains Mono ExtraBold, SIL OFL), outlined into one path.
/// Returns the path and the font's cap height, so the caller can centre the capitals.
func textPath(_ text: String, size: CGFloat, tracking: CGFloat, fontFile: String) -> (CGPath, CGFloat) {
    guard let descs = CTFontManagerCreateFontDescriptorsFromURL(URL(fileURLWithPath: fontFile) as CFURL) as? [CTFontDescriptor],
          let d = descs.first else { fatalError("can't load font at \(fontFile)") }
    let font = CTFontCreateWithFontDescriptor(d, size, nil)
    let path = CGMutablePath()
    var x: CGFloat = 0
    for ch in text.utf16 {
        var unit = ch, glyph = CGGlyph()
        guard CTFontGetGlyphsForCharacters(font, &unit, &glyph, 1) else { continue }
        if let g = CTFontCreatePathForGlyph(font, glyph, nil) {
            path.addPath(g, transform: CGAffineTransform(translationX: x, y: 0))
        }
        var adv = CGSize.zero
        CTFontGetAdvancesForGlyphs(font, .horizontal, &glyph, &adv, 1)
        x += adv.width + tracking
    }
    return (path, CTFontGetCapHeight(font))
}

/// Rounds every corner of a filled outline by radius `r`: an "opening" (shrink, then grow) rounds the convex
/// corners and a "closing" (grow, then shrink) rounds the concave ones, using round-joined strokes of the outline.
func rounded(_ path: CGPath, radius r: CGFloat) -> CGPath {
    func band(_ p: CGPath) -> CGPath { p.copy(strokingWithWidth: 2 * r, lineCap: .round, lineJoin: .round, miterLimit: 1) }
    func shrink(_ p: CGPath) -> CGPath { p.subtracting(band(p), using: .winding) }
    func grow(_ p: CGPath) -> CGPath { p.union(band(p), using: .winding) }
    return shrink(grow(grow(shrink(path))))
}

/// The three semicircle bands from the app logo, as outlined paths.
func bands(center: CGPoint, scale s: CGFloat) -> [(CGPath, CGColor)] {
    let w = s * 0.105
    let spec: [(r: CGFloat, start: CGFloat, tint: CGColor)] = [
        (0.3335, 35,  col(1.00, 0.35, 0.65, 0.55)),
        (0.2165, 215, col(0.55, 0.40, 1.00, 0.55)),
        (0.0995, 125, col(0.20, 0.80, 1.00, 0.55))]
    return spec.map { b in
        let arc = CGMutablePath()
        let a0 = b.start * .pi / 180
        arc.addArc(center: center, radius: s * b.r, startAngle: a0, endAngle: a0 + .pi, clockwise: false)
        return (arc.copy(strokingWithWidth: w, lineCap: .round, lineJoin: .round, miterLimit: 1), b.tint)
    }
}

// MARK: - backdrop for the preview

func drawBackdrop(_ c: CGContext) {
    c.drawLinearGradient(grad([(0, col(0.05, 0.12, 0.35)), (0.55, col(0.10, 0.30, 0.55)), (1, col(0.02, 0.45, 0.60))]),
                         start: CGPoint(x: 0, y: CGFloat(H)), end: CGPoint(x: CGFloat(W), y: 0), options: [])
    func blob(_ x: CGFloat, _ y: CGFloat, _ r: CGFloat, _ color: (CGFloat, CGFloat, CGFloat)) {
        c.drawRadialGradient(grad([(0, col(color.0, color.1, color.2, 0.95)), (1, col(color.0, color.1, color.2, 0))]),
                             startCenter: CGPoint(x: x, y: y), startRadius: 0, endCenter: CGPoint(x: x, y: y), endRadius: r, options: [])
    }
    blob(2050, 760, 760, (1.0, 0.55, 0.20))
    blob(300, 120, 700, (0.95, 0.20, 0.55))
    blob(1250, 880, 520, (0.55, 0.35, 1.0))
    blob(1500, 80, 600, (1.0, 0.85, 0.30))
    // fine lines so the lens effect is visible
    c.setStrokeColor(col(1, 1, 1, 0.16)); c.setLineWidth(3)
    var x: CGFloat = 0
    while x < CGFloat(W) { c.move(to: CGPoint(x: x, y: 0)); c.addLine(to: CGPoint(x: x, y: CGFloat(H))); x += 60 }
    var y: CGFloat = 0
    while y < CGFloat(H) { c.move(to: CGPoint(x: 0, y: y)); c.addLine(to: CGPoint(x: CGFloat(W), y: y)); y += 60 }
    c.strokePath()
}

// MARK: - lockup

/// `mark` used to add a ring glyph left of the wordmark; dropped (now letters-only everywhere, see wordmark-text.png)
/// so the published logo can't be read as a redrawing of a rings-style trademark (e.g. Apple's Activity/Fitness rings).
func lockup(_ c: CGContext, fontFile: String, textOnly: Bool = false, mark: Bool = false, backdrop: ((CGContext) -> Void)?) {
    let (text, cap) = textPath("OpenVA", size: 380, tracking: 4, fontFile: fontFile)
    let b = text.boundingBoxOfPath
    var t = CGAffineTransform(translationX: (textOnly ? 860 : 470) - b.minX, y: 450 - cap / 2)
    glass(c, rounded(text.copy(using: &t)!, radius: 15), tint: col(0.45, 0.70, 1.0, 0.50), k: 3.0, backdrop: backdrop)
}

func render(preview: Bool, fontFile: String, textOnly: Bool = false, mark: Bool = false) -> Data {
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: W, pixelsHigh: H, bitsPerSample: 8, samplesPerPixel: 4,
                               hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    let g = NSGraphicsContext(bitmapImageRep: rep)!
    NSGraphicsContext.current = g
    let c = g.cgContext
    if preview { drawBackdrop(c) }
    lockup(c, fontFile: fontFile, textOnly: textOnly, mark: mark, backdrop: preview ? drawBackdrop : nil)
    NSGraphicsContext.current = nil
    if textOnly {                                    // tight crop (pixel rows count from the top) for use inside the app
        let crop = CGRect(x: 820, y: 270, width: 1470, height: 450)
        let img = NSBitmapImageRep(cgImage: rep.cgImage!.cropping(to: crop)!)
        return img.representation(using: .png, properties: [:])!
    }
    return rep.representation(using: .png, properties: [:])!
}

@main enum Tool {
    static func main() {
        let out = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "assets"
        let font = out + "/fonts/JetBrainsMono-ExtraBold.ttf"
        try? FileManager.default.createDirectory(atPath: out, withIntermediateDirectories: true)
        try! render(preview: false, fontFile: font, textOnly: false, mark: false).write(to: URL(fileURLWithPath: out + "/wordmark.png"))
        try! render(preview: true, fontFile: font, textOnly: false, mark: false).write(to: URL(fileURLWithPath: out + "/wordmark-preview.png"))
        try! render(preview: false, fontFile: font, textOnly: true).write(to: URL(fileURLWithPath: out + "/wordmark-text.png"))
        print("wrote \(out)/wordmark.png and wordmark-preview.png")
    }
}
