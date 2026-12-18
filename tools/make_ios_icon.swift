// Renders the iOS app icon: a flat, edge-to-edge square (no baked-in corner rounding or shadow — iOS does that
// itself) with the same fox mark used on the Mac (app/FoxMark.swift), white on the same dark tint.
// Build: swiftc -parse-as-library tools/make_ios_icon.swift app/FoxMark.swift -o make_ios_icon
import AppKit

func render(size: CGFloat) -> Data {
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(size), pixelsHigh: Int(size),
        bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
        colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    let gctx = NSGraphicsContext(bitmapImageRep: rep)!
    NSGraphicsContext.current = gctx
    let c = gctx.cgContext
    func col(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat, _ a: CGFloat = 1) -> CGColor { CGColor(red: r, green: g, blue: b, alpha: a) }
    c.setFillColor(col(0.05, 0.05, 0.14))
    c.fill(CGRect(x: 0, y: 0, width: size, height: size))

    let b = FoxMark.bounds
    let scale = (size * 0.58) / max(b.width, b.height)
    let t = CGAffineTransform(translationX: -b.midX, y: -b.midY)
        .concatenating(CGAffineTransform(scaleX: scale, y: -scale))
        .concatenating(CGAffineTransform(translationX: size / 2, y: size / 2))
    c.setFillColor(col(1, 1, 1, 1))
    for shape in FoxMark.shapes() {
        var st = t
        c.addPath(shape.copy(using: &st)!); c.fillPath()
    }
    var t2 = t
    let features = FoxMark.features().copy(using: &t2)!
    c.addPath(features); c.setFillColor(col(0.05, 0.05, 0.14)); c.fillPath()

    NSGraphicsContext.current = nil
    return rep.representation(using: .png, properties: [:])!
}

@main enum IOSIconTool {
    static func main() {
        let out = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "."
        try! render(size: 1024).write(to: URL(fileURLWithPath: out + "/icon-1024.png"))
        print("wrote \(out)/icon-1024.png")
    }
}
