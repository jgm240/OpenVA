import AppKit

// The OpenVA app icon: a flat rounded-square tile with the fox mark (app/FoxMark.swift) as a solid white glyph,
// eyes/nose cut out in the tile's own color. Used for the app icon (tools/make_icon.swift) and the Dock icon.
// `phase` is kept for compatibility with existing callers (the Dock animation timer) but no longer animates
// anything: the mark is flat monochrome, so there's nothing to cycle.

func drawLogo(_ c: CGContext, size s: CGFloat, phase: CGFloat = 0) {
    func col(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat, _ a: CGFloat = 1) -> CGColor { CGColor(red: r, green: g, blue: b, alpha: a) }

    // --- tile ---
    let body = CGRect(x: s * 0.1, y: s * 0.1, width: s * 0.8, height: s * 0.8)
    let tile = CGPath(roundedRect: body, cornerWidth: s * 0.8 * 0.2237, cornerHeight: s * 0.8 * 0.2237, transform: nil)
    let tint = col(0.05, 0.05, 0.14)
    c.saveGState()
    c.setShadow(offset: CGSize(width: 0, height: -s * 0.010), blur: s * 0.025, color: col(0, 0, 0, 0.45))
    c.addPath(tile); c.setFillColor(tint); c.fillPath()
    c.restoreGState()

    // --- fox mark: a solid white glyph, eyes/nose cut out in the tile's own color ---
    c.saveGState()
    c.addPath(tile); c.clip()

    let b = FoxMark.bounds
    let scale = (s * 0.56) / max(b.width, b.height)
    // center the mark's own bounding box on the tile's center, at `scale`; flipped vertically because
    // FoxMark's coordinates are y-down (SVG-style) but this CGContext is y-up (AppKit-style).
    let t = CGAffineTransform(translationX: -b.midX, y: -b.midY)
        .concatenating(CGAffineTransform(scaleX: scale, y: -scale))
        .concatenating(CGAffineTransform(translationX: s / 2, y: s / 2))

    c.setFillColor(col(1, 1, 1, 1))
    for shape in FoxMark.shapes() {
        var st = t
        c.addPath(shape.copy(using: &st)!); c.fillPath()
    }
    var t2 = t
    let features = FoxMark.features().copy(using: &t2)!
    c.addPath(features); c.setFillColor(tint); c.fillPath()
    c.restoreGState()
}

/// The fox mark alone, for icon tooling.
func logoImage(size: CGFloat, phase: CGFloat) -> NSImage {
    NSImage(size: NSSize(width: size, height: size), flipped: false) { r in
        guard let ctx = NSGraphicsContext.current?.cgContext else { return false }
        ctx.scaleBy(x: r.width / size, y: r.height / size)
        drawLogo(ctx, size: size, phase: phase)
        return true
    }
}
