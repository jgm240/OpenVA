import SwiftUI

struct MobileChatView: View {
    @EnvironmentObject var client: ConnectionClient
    @State private var input = ""
    @State private var showUnpair = false

    var body: some View {
        NavigationView {
            VStack(spacing: 0) {
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 10) {
                            ForEach(client.messages) { MobileBubble(m: $0) }
                            if !client.streaming.isEmpty { MobileBubble(m: MobileMessage(role: "assistant", text: client.streaming)).id("stream") }
                            if client.busy && client.streaming.isEmpty {
                                HStack { ProgressView(); Spacer() }.id("busy")
                            }
                            Color.clear.frame(height: 1).id("bottom")
                        }
                        .padding(.horizontal, 14).padding(.top, 8)
                    }
                    .onChange(of: client.messages.count) { _ in withAnimation { proxy.scrollTo("bottom") } }
                    .onChange(of: client.streaming) { _ in proxy.scrollTo("bottom") }
                }
                if let a = client.approval { approvalBar(a) }
                inputBar
            }
            .navigationTitle("OpenVA")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Menu {
                        Text(client.status)
                        Button("Forget this Mac", role: .destructive) { showUnpair = true }
                    } label: { Image(systemName: "ellipsis.circle") }
                }
            }
            .confirmationDialog("Forget this Mac?", isPresented: $showUnpair) {
                Button("Forget", role: .destructive) { client.forget() }
            }
        }
    }

    func approvalBar(_ a: MobileApproval) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(a.title.isEmpty ? "OpenVA wants to run a command" : a.title).font(.subheadline.weight(.semibold))
            if !a.command.isEmpty {
                Text(a.command).font(.system(.caption, design: .monospaced)).foregroundColor(.secondary).lineLimit(3)
            }
            HStack {
                Spacer()
                Button("Deny") { client.decide(a.id, false) }
                Button(a.button.isEmpty ? "Allow" : a.button) { client.decide(a.id, true) }
                    .buttonStyle(.borderedProminent).tint(a.risky ? .orange : .accentColor)
            }
        }
        .padding(12)
        .background(Color(uiColor: .secondarySystemBackground))
    }

    var inputBar: some View {
        HStack(spacing: 10) {
            TextField("Send a message", text: $input, axis: .vertical)
                .textFieldStyle(.roundedBorder)
                .onSubmit(submit)
            Button { client.listenOnMac() } label: {
                Image(systemName: "mic.fill").font(.system(size: 16))
            }.help("Have the Mac listen with its own microphone")
            if client.busy {
                Button { client.stop() } label: { Image(systemName: "stop.circle.fill").font(.system(size: 28)) }
            } else {
                Button(action: submit) { Image(systemName: "arrow.up.circle.fill").font(.system(size: 28)) }
                    .disabled(input.trimmingCharacters(in: .whitespaces).isEmpty)
            }
        }
        .padding(.horizontal, 12).padding(.vertical, 8)
        .background(.bar)
    }

    func submit() {
        let t = input
        input = ""
        client.sendMessage(t)
    }
}

struct MobileBubble: View {
    let m: MobileMessage
    var isUser: Bool { m.role == "user" }
    var body: some View {
        HStack {
            if isUser { Spacer(minLength: 40) }
            Text(m.text).font(.system(size: 15))
                .foregroundColor(isUser ? .white : .primary)
                .padding(.horizontal, 14).padding(.vertical, 9)
                .background(isUser ? Color.accentColor : Color(uiColor: .secondarySystemBackground))
                .clipShape(RoundedRectangle(cornerRadius: 18, style: .continuous))
            if !isUser { Spacer(minLength: 40) }
        }
    }
}
