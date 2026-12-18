import AppKit

/// Checks github.com/jgm240/OpenVA's releases for a newer macOS build and, on request, downloads and installs it.
enum Updater {
    static let repo = "jgm240/OpenVA"
    static var currentVersion: String { (Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String) ?? "0.0.0" }

    struct Release { let tag: String; let assetURL: URL }

    /// `nil` means either up to date or the check failed (no internet, rate-limited, etc.) — never shown as an error,
    /// since "no update found" and "couldn't check" look the same to the user and neither is worth alarming them over.
    static func checkLatest(completion: @escaping (Release?) -> Void) {
        guard let url = URL(string: "https://api.github.com/repos/\(repo)/releases/latest") else { completion(nil); return }
        var req = URLRequest(url: url); req.timeoutInterval = 8
        URLSession.shared.dataTask(with: req) { data, _, _ in
            guard let data = data, let o = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let tag = o["tag_name"] as? String, let assets = o["assets"] as? [[String: Any]],
                  let asset = assets.first(where: { ($0["name"] as? String) == "OpenVA-macOS.zip" }),
                  let urlStr = asset["browser_download_url"] as? String, let assetURL = URL(string: urlStr)
            else { DispatchQueue.main.async { completion(nil) }; return }
            let release = isNewer(tag, than: currentVersion) ? Release(tag: tag, assetURL: assetURL) : nil
            DispatchQueue.main.async { completion(release) }
        }.resume()
    }

    /// True if `tag` (e.g. "v0.2.0") names a version after `version` (e.g. "0.1.0"); a malformed tag never counts as newer.
    static func isNewer(_ tag: String, than version: String) -> Bool {
        func parts(_ s: String) -> [Int] {
            var s = s
            if s.hasPrefix("v") { s.removeFirst() }
            return s.split(separator: ".").map { Int($0) ?? 0 }
        }
        let a = parts(tag), b = parts(version)
        for i in 0..<max(a.count, b.count) {
            let x = i < a.count ? a[i] : 0, y = i < b.count ? b[i] : 0
            if x != y { return x > y }
        }
        return false
    }

    /// Downloads the release zip, unpacks it, and replaces the running app with it — via a short-lived shell
    /// helper, since the app can't safely overwrite its own running bundle. The helper waits for this process to
    /// exit, swaps the bundle in with `ditto` (keeps the ad-hoc signature's resource forks intact, same as
    /// build_app.sh's own packaging step), re-signs it (unsigned/ad-hoc builds aren't notarized), and relaunches it.
    static func downloadAndInstall(_ release: Release, onProgress: @escaping (String) -> Void, completion: @escaping (Bool, String) -> Void) {
        let appPath = Bundle.main.bundlePath
        guard appPath.hasSuffix(".app") else { completion(false, "OpenVA isn't running from a normal .app bundle, so it can't update itself."); return }
        onProgress("Downloading \(release.tag)…")
        let task = URLSession.shared.downloadTask(with: release.assetURL) { tmp, _, err in
            guard let tmp = tmp else { DispatchQueue.main.async { completion(false, err?.localizedDescription ?? "Download failed.") }; return }
            let work = FileManager.default.temporaryDirectory.appendingPathComponent("openva-update-\(UUID().uuidString)")
            do {
                try FileManager.default.createDirectory(at: work, withIntermediateDirectories: true)
                let zip = work.appendingPathComponent("OpenVA-macOS.zip")
                try FileManager.default.moveItem(at: tmp, to: zip)
                DispatchQueue.main.async { onProgress("Unpacking…") }
                let unzip = Process()
                unzip.executableURL = URL(fileURLWithPath: "/usr/bin/ditto")
                unzip.arguments = ["-x", "-k", zip.path, work.path]
                try unzip.run(); unzip.waitUntilExit()
                guard unzip.terminationStatus == 0 else { throw NSError(domain: "Updater", code: 1, userInfo: [NSLocalizedDescriptionKey: "Couldn't unpack the update."]) }
                guard let newApp = (try FileManager.default.contentsOfDirectory(atPath: work.path)).first(where: { $0.hasSuffix(".app") }) else {
                    throw NSError(domain: "Updater", code: 2, userInfo: [NSLocalizedDescriptionKey: "The update didn't contain an app."])
                }
                let newAppPath = work.appendingPathComponent(newApp).path
                DispatchQueue.main.async { onProgress("Installing…") }
                try installAndRelaunch(newAppPath: newAppPath, oldAppPath: appPath)
                // installAndRelaunch quits the app itself once the helper script is running; nothing after this point runs.
            } catch {
                DispatchQueue.main.async { completion(false, error.localizedDescription) }
            }
        }
        task.resume()
    }

    private static func installAndRelaunch(newAppPath: String, oldAppPath: String) throws {
        let pid = ProcessInfo.processInfo.processIdentifier
        let script = """
        #!/bin/bash
        while kill -0 \(pid) 2>/dev/null; do sleep 0.2; done
        rm -rf "\(oldAppPath)"
        ditto "\(newAppPath)" "\(oldAppPath)"
        codesign --force --deep --sign - "\(oldAppPath)" 2>/dev/null
        /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "\(oldAppPath)" >/dev/null 2>&1
        rm -rf "\(URL(fileURLWithPath: newAppPath).deletingLastPathComponent().path)"
        open "\(oldAppPath)"
        """
        let scriptURL = FileManager.default.temporaryDirectory.appendingPathComponent("openva-update-\(UUID().uuidString).sh")
        try script.write(to: scriptURL, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: scriptURL.path)
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/bash")
        p.arguments = [scriptURL.path]
        p.standardOutput = FileHandle.nullDevice
        p.standardError = FileHandle.nullDevice
        try p.run()
        DispatchQueue.main.async { NSApp.terminate(nil) }
    }
}
