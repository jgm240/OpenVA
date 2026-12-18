import CoreGraphics
import SwiftUI

/// OpenVA's mascot mark: a simple monochrome fox head (short pointed ears, a rounded snout), drawn once as a
/// CGPath in a fixed 680x400 design space and reused for the app icon/Dock (app/Logo.swift) and in-app UI.
enum FoxMark {
    /// The three shapes that make up the mark, each its own closed path, drawn in this order (ears first, head on
    /// top) so the head's edge naturally creates the "seam" where each ear meets it — matching the reference
    /// design, where ears and head are separate overlapping shapes, not one unioned outline. Filling/stroking
    /// them as one combined path instead (as a single `outline()` used to) produced a stray notch where an ear's
    /// boundary crossed the head's boundary, because the two subpaths' winding directions didn't agree there.
    static func leftEar() -> CGPath {
        let p = CGMutablePath()
        p.move(to: CGPoint(x: 252, y: 180))
        p.addLine(to: CGPoint(x: 252, y: 95))
        p.addLine(to: CGPoint(x: 298, y: 170))
        p.closeSubpath()
        return p
    }
    static func rightEar() -> CGPath {
        let p = CGMutablePath()
        p.move(to: CGPoint(x: 428, y: 180))
        p.addLine(to: CGPoint(x: 428, y: 95))
        p.addLine(to: CGPoint(x: 382, y: 170))
        p.closeSubpath()
        return p
    }
    static func head() -> CGPath {
        let p = CGMutablePath()
        p.move(to: CGPoint(x: 270, y: 170))
        p.addCurve(to: CGPoint(x: 232, y: 268), control1: CGPoint(x: 240, y: 180), control2: CGPoint(x: 225, y: 230))
        p.addCurve(to: CGPoint(x: 265, y: 330), control1: CGPoint(x: 236, y: 295), control2: CGPoint(x: 248, y: 315))
        p.addCurve(to: CGPoint(x: 318, y: 365), control1: CGPoint(x: 280, y: 345), control2: CGPoint(x: 300, y: 358))
        p.addQuadCurve(to: CGPoint(x: 362, y: 365), control: CGPoint(x: 340, y: 372))
        p.addCurve(to: CGPoint(x: 415, y: 330), control1: CGPoint(x: 380, y: 358), control2: CGPoint(x: 400, y: 345))
        p.addCurve(to: CGPoint(x: 448, y: 268), control1: CGPoint(x: 432, y: 315), control2: CGPoint(x: 444, y: 295))
        p.addCurve(to: CGPoint(x: 410, y: 170), control1: CGPoint(x: 455, y: 230), control2: CGPoint(x: 440, y: 180))
        p.addCurve(to: CGPoint(x: 340, y: 160), control1: CGPoint(x: 390, y: 163), control2: CGPoint(x: 365, y: 160))
        p.addCurve(to: CGPoint(x: 270, y: 170), control1: CGPoint(x: 315, y: 160), control2: CGPoint(x: 290, y: 163))
        p.closeSubpath()
        return p
    }
    /// All three shapes, in draw order (ears, then head). Fill/stroke each separately — see the note above.
    static func shapes() -> [CGPath] { [leftEar(), rightEar(), head()] }

    /// The two eyes and nose, as filled dots/holes (drawn as a solid fill on top of the outline's fill).
    static func features() -> CGPath {
        let p = CGMutablePath()
        p.addEllipse(in: CGRect(x: 300 - 9, y: 235 - 9, width: 18, height: 18))
        p.addEllipse(in: CGRect(x: 380 - 9, y: 235 - 9, width: 18, height: 18))
        p.addEllipse(in: CGRect(x: 340 - 11, y: 345 - 8, width: 22, height: 16))
        return p
    }

    /// The outline's bounding box in the design space, used to crop/center/scale it.
    static let bounds = CGRect(x: 225, y: 95, width: 230, height: 280)

    /// The stroke width `outline()` was drawn with, in the same design-space units as `bounds`.
    static let strokeWidth: CGFloat = 7
}

/// The fox mark as a SwiftUI view, adapting to light/dark mode: a `fill`-colored face with a `stroke`-colored
/// outline and features (default: the background behind it, and the current text color).
struct FoxMarkView: View {
    var size: CGFloat = 100
    var fill: Color = Color(nsColor: .windowBackgroundColor)
    var stroke: Color = .primary
    var body: some View {
        let b = FoxMark.bounds
        let scale = size / max(b.width, b.height)
        let shapes = FoxMark.shapes().map { shape -> CGPath in
            var t = CGAffineTransform(translationX: -b.minX, y: -b.minY)
            return shape.copy(using: &t)!
        }
        var t2 = CGAffineTransform(translationX: -b.minX, y: -b.minY)
        let features = FoxMark.features().copy(using: &t2)!
        return ZStack {
            ForEach(Array(shapes.enumerated()), id: \.offset) { _, shape in
                Path(shape).fill(fill)
                Path(shape).stroke(stroke, lineWidth: FoxMark.strokeWidth)
            }
            Path(features).fill(stroke)
        }
        .frame(width: b.width, height: b.height)
        .scaleEffect(scale)
        .frame(width: size, height: size)
    }
}
