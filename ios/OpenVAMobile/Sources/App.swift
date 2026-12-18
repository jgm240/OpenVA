import SwiftUI

@main
struct OpenVAMobileApp: App {
    @StateObject private var client = ConnectionClient()
    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(client)
                .onOpenURL { url in client.pair(from: url) }
        }
    }
}
