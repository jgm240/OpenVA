// Renders the OpenVA logo: assets/logo.png (1024) and assets/AppIcon.icns
// Three glass semicircle tubes on an indigo tile (see app/Logo.swift).
import AppKit
// Build: swiftc -parse-as-library tools/make_icon.swift app/Logo.swift -o make_icon

func render(size: Int) -> Data {
    let s = CGFloat(size)
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: size, pixelsHigh: size,
        bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
        colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    let gctx = NSGraphicsContext(bitmapImageRep: rep)!
    NSGraphicsContext.current = gctx
    let c = gctx.cgContext
    drawLogo(c, size: s, phase: 0)
    NSGraphicsContext.current = nil
    return rep.representation(using: .png, properties: [:])!
}

@main enum IconTool {
    static func main() {
        let fm = FileManager.default
        let out = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "assets"
        try? fm.createDirectory(atPath: out, withIntermediateDirectories: true)
        try! render(size: 1024).write(to: URL(fileURLWithPath: out + "/logo.png"))

        let set = out + "/AppIcon.iconset"
        try? fm.removeItem(atPath: set)
        try! fm.createDirectory(atPath: set, withIntermediateDirectories: true)
        for base in [16, 32, 128, 256, 512] {
            try! render(size: base).write(to: URL(fileURLWithPath: "\(set)/icon_\(base)x\(base).png"))
            try! render(size: base * 2).write(to: URL(fileURLWithPath: "\(set)/icon_\(base)x\(base)@2x.png"))
        }
        let p = Process(); p.executableURL = URL(fileURLWithPath: "/usr/bin/iconutil")
        p.arguments = ["-c", "icns", set, "-o", out + "/AppIcon.icns"]
        try! p.run(); p.waitUntilExit()
        try? fm.removeItem(atPath: set)
        print("wrote \(out)/logo.png and AppIcon.icns")
    }
}
