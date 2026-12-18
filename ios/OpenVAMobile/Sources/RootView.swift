import SwiftUI

struct RootView: View {
    @EnvironmentObject var client: ConnectionClient
    var body: some View {
        Group {
            switch client.state {
            case .notPaired, .failed:
                PairingPromptView()
            case .connecting:
                VStack(spacing: 12) {
                    ProgressView()
                    Text("Connecting to your Mac\u{2026}").foregroundColor(.secondary)
                }
            case .connected:
                MobileChatView()
            }
        }
    }
}

struct PairingPromptView: View {
    @EnvironmentObject var client: ConnectionClient
    var body: some View {
        VStack(spacing: 16) {
            Spacer()
            Image(systemName: "macbook.and.iphone").font(.system(size: 48)).foregroundColor(.secondary)
            Text("Pair with your Mac").font(.title2.weight(.semibold))
            Text("On your Mac, open OpenVA \u{2192} Settings \u{2192} Mobile \u{2192} Pair iPhone, then scan the code with this iPhone's Camera app.")
                .font(.body).foregroundColor(.secondary).multilineTextAlignment(.center).padding(.horizontal, 32)
            if case .failed(let msg) = client.state {
                Text(msg).font(.caption).foregroundColor(.red).multilineTextAlignment(.center).padding(.horizontal, 32)
                Button("Try Again") { client.connect() }
            }
            Spacer()
        }
    }
}
