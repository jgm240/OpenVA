import AppKit

// The OpenVA app icon: the liquid-glass "Open / VA" wordmark on an indigo tile. `phase` (0...1) cycles the colour
// behind and inside the glass; 0 is the resting look. Used for the app icon (tools/make_icon.swift) and drawn live
// for the animated Dock icon. The letters come from JetBrains Mono ExtraBold (SIL Open Font License).

private enum LogoText {
    /// Letter outlines at 1000 units per em: baseline at y = 0, centred on x = 0, corners rounded.
    static let open: CGPath = make("Open")
    static let va: CGPath = make("VA")
    static var capHeight: CGFloat = 730

    private static func make(_ text: String) -> CGPath {
        let size: CGFloat = 1000
        var font: CTFont = NSFont.systemFont(ofSize: size, weight: .black) as CTFont
        let candidates = [Bundle.main.path(forResource: "JetBrainsMono-ExtraBold", ofType: "ttf"),
                          "assets/fonts/JetBrainsMono-ExtraBold.ttf"].compactMap { $0 }
        if let f = candidates.first(where: { FileManager.default.fileExists(atPath: $0) }),
           let d = (CTFontManagerCreateFontDescriptorsFromURL(URL(fileURLWithPath: f) as CFURL) as? [CTFontDescriptor])?.first {
            font = CTFontCreateWithFontDescriptor(d, size, nil)
        }
        capHeight = CTFontGetCapHeight(font)
        let path = CGMutablePath()
        var x: CGFloat = 0
        for ch in text.utf16 {
            var unit = ch, glyph = CGGlyph()
            guard CTFontGetGlyphsForCharacters(font, &unit, &glyph, 1) else { continue }
            if let g = CTFontCreatePathForGlyph(font, glyph, nil) { path.addPath(g, transform: CGAffineTransform(translationX: x, y: 0)) }
            var adv = CGSize.zero
            CTFontGetAdvancesForGlyphs(font, .horizontal, &glyph, &adv, 1)
            x += adv.width + 10
        }
        let b = path.boundingBoxOfPath
        var t = CGAffineTransform(translationX: -b.midX, y: 0)
        return roundCorners(path.copy(using: &t)!, radius: 39)
    }

    /// "Opening" (shrink, grow) rounds convex corners, "closing" (grow, shrink) rounds concave ones.
    private static func roundCorners(_ path: CGPath, radius r: CGFloat) -> CGPath {
        func band(_ p: CGPath) -> CGPath { p.copy(strokingWithWidth: 2 * r, lineCap: .round, lineJoin: .round, miterLimit: 1) }
        func shrink(_ p: CGPath) -> CGPath { p.subtracting(band(p), using: .winding) }
        func grow(_ p: CGPath) -> CGPath { p.union(band(p), using: .winding) }
        return shrink(grow(grow(shrink(path))))
    }
}

func drawLogo(_ c: CGContext, size s: CGFloat, phase: CGFloat = 0) {
    let cs = CGColorSpaceCreateDeviceRGB()
    let canvas = CGRect(x: 0, y: 0, width: s, height: s)
    func col(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat, _ a: CGFloat = 1) -> CGColor { CGColor(red: r, green: g, blue: b, alpha: a) }
    func hsb(_ h: CGFloat, _ sat: CGFloat, _ br: CGFloat, _ a: CGFloat = 1) -> CGColor {
        NSColor(hue: h - floor(h), saturation: sat, brightness: br, alpha: a).cgColor
    }
    func grad(_ stops: [(CGFloat, CGColor)]) -> CGGradient {
        CGGradient(colorsSpace: cs, colors: stops.map { $0.1 } as CFArray, locations: stops.map { $0.0 })!
    }

    // --- tile ---
    let body = CGRect(x: s * 0.1, y: s * 0.1, width: s * 0.8, height: s * 0.8)
    let tile = CGPath(roundedRect: body, cornerWidth: s * 0.8 * 0.2237, cornerHeight: s * 0.8 * 0.2237, transform: nil)
    c.saveGState()
    c.setShadow(offset: CGSize(width: 0, height: -s * 0.010), blur: s * 0.025, color: col(0, 0, 0, 0.45))
    c.addPath(tile); c.setFillColor(col(0.05, 0.05, 0.14)); c.fillPath()
    c.restoreGState()

    /// What sits behind the glass: deep indigo with two slow colour blobs (they cycle with `phase`).
    func backdrop(_ c: CGContext) {
        c.drawLinearGradient(grad([(0, col(0.12, 0.11, 0.28)), (1, col(0.03, 0.03, 0.10))]),
                             start: CGPoint(x: s / 2, y: body.maxY), end: CGPoint(x: s / 2, y: body.minY), options: [])
        func blob(_ x: CGFloat, _ y: CGFloat, _ r: CGFloat, _ h: CGFloat) {
            c.drawRadialGradient(grad([(0, hsb(h, 0.75, 1, 0.62)), (1, hsb(h, 0.75, 1, 0))]),
                                 startCenter: CGPoint(x: x, y: y), startRadius: 0, endCenter: CGPoint(x: x, y: y), endRadius: r, options: [])
        }
        blob(s * 0.28, s * 0.30, s * 0.55, 0.62 + phase)
        blob(s * 0.74, s * 0.72, s * 0.50, 0.90 + phase)
        blob(s * 0.70, s * 0.22, s * 0.30, 0.12 + phase)
    }
    c.saveGState()
    c.addPath(tile); c.clip()
    backdrop(c)

    // --- glass helpers ---
    func innerShadow(_ shape: CGPath, _ color: CGColor, blur: CGFloat, offset: CGSize, passes: Int = 1) {
        let far = s * 6
        let big = CGMutablePath()
        big.addRect(canvas.insetBy(dx: -s, dy: -s)); big.addPath(shape)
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
    func outerShadow(_ shape: CGPath, _ color: CGColor, blur: CGFloat, offset: CGSize) {
        let far = s * 6
        let outside = CGMutablePath()
        outside.addRect(canvas.insetBy(dx: -s, dy: -s)); outside.addPath(shape)
        var move = CGAffineTransform(translationX: far, y: 0)
        let caster = shape.copy(using: &move)!
        c.saveGState()
        c.addPath(outside); c.clip(using: .evenOdd)
        c.setShadow(offset: CGSize(width: -far + offset.width, height: offset.height), blur: blur, color: color)
        c.addPath(caster); c.setFillColor(col(0, 0, 0, 1)); c.fillPath()
        c.restoreGState()
    }
    func glass(_ path: CGPath, tint: CGColor, k: CGFloat) {
        let box = path.boundingBoxOfPath
        let mid = CGPoint(x: box.midX, y: box.midY)
        outerShadow(path, col(0.02, 0.03, 0.12, 0.55), blur: k * 22, offset: CGSize(width: 0, height: -k * 12))
        c.saveGState()
        c.addPath(path); c.clip()
        c.saveGState()                                   // lens: the backdrop again, magnified and nudged
        c.translateBy(x: mid.x, y: mid.y); c.scaleBy(x: 1.07, y: 1.07); c.translateBy(x: -mid.x, y: -mid.y - k * 4)
        backdrop(c)
        c.restoreGState()
        c.setFillColor(col(1, 1, 1, 0.10)); c.fill(box)
        c.drawLinearGradient(grad([(0, col(1, 1, 1, 0.36)), (0.5, col(1, 1, 1, 0.10)), (1, tint)]),
                             start: CGPoint(x: box.midX, y: box.maxY), end: CGPoint(x: box.midX, y: box.minY), options: [])
        c.restoreGState()
        innerShadow(path, col(1, 1, 1, 0.95), blur: k * 7, offset: CGSize(width: k * 6, height: -k * 7), passes: 2)
        innerShadow(path, col(0.1, 0.2, 0.4, 0.38), blur: k * 9, offset: CGSize(width: -k * 5, height: k * 6))
        innerShadow(path, tint.copy(alpha: 0.9)!, blur: k * 12, offset: CGSize(width: 0, height: k * 9))
        c.saveGState()
        c.addPath(path); c.clip()
        c.drawLinearGradient(grad([(0, col(1, 1, 1, 0.50)), (1, col(1, 1, 1, 0))]),
                             start: CGPoint(x: box.midX, y: box.maxY), end: CGPoint(x: box.midX, y: box.maxY - box.height * 0.42), options: [])
        c.restoreGState()
        c.saveGState()                                   // rim light
        c.addPath(path); c.clip()
        c.addPath(path); c.setLineWidth(k * 3.2); c.replacePathWithStrokedPath(); c.clip()
        c.drawLinearGradient(grad([(0, col(1, 1, 1, 1)), (0.45, col(1, 1, 1, 0.45)), (0.55, col(1, 1, 1, 0.30)), (1, col(1, 1, 1, 0.85))]),
                             start: CGPoint(x: box.minX, y: box.maxY), end: CGPoint(x: box.maxX, y: box.minY), options: [])
        c.restoreGState()
    }

    // --- "Open" over "VA", centred ---
    let f = s * 0.255                                      // font size
    let u = f / 1000, cap = LogoText.capHeight * u
    let lineGap = f * 1.02
    let baseline1 = s / 2 + (lineGap - cap) / 2
    let tint = hsb(0.58 + phase, 0.55, 1.0, 0.5)
    for (path, y) in [(LogoText.open, baseline1), (LogoText.va, baseline1 - lineGap)] {
        var t = CGAffineTransform(translationX: s / 2, y: y).scaledBy(x: u, y: u)
        glass(path.copy(using: &t)!, tint: tint, k: f * 0.0079)
    }
    c.restoreGState()
}
