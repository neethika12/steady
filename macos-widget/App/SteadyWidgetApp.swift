import AppKit
import SwiftUI

/// The small app that carries the widget. It holds no data: the key lives in the widget's own
/// settings (right-click the widget → Edit "Steady"). Clicking the widget opens Steady.
@main
struct SteadyWidgetApp: App {
    var body: some Scene {
        Window("Steady Widget", id: "main") {
            SetupView()
                .onOpenURL { url in NSWorkspace.shared.open(url) }  // widget clicks land here: open Steady
        }
        .windowResizability(.contentSize)
    }
}

struct SetupView: View {
    private let site = URL(string: "https://steady-gray-eight.vercel.app")!

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(spacing: 10) {
                Image(systemName: "checkmark.square.fill").font(.largeTitle).foregroundStyle(.indigo)
                VStack(alignment: .leading) {
                    Text("Steady Widget").font(.title2.bold())
                    Text("Today’s tasks, habits, money and Inbox on your desktop.").foregroundStyle(.secondary)
                }
            }
            Step(n: 1, title: "Create a widget key",
                 text: "In Steady, open Settings → Mac widget → Create a widget key, and copy it. It can only read today’s summary.")
            Step(n: 2, title: "Add the widget",
                 text: "Right-click your desktop → Edit Widgets… → search “Steady” → drag Steady · Today (small, medium or large) onto the desktop.")
            Step(n: 3, title: "Paste the key",
                 text: "Right-click the widget → Edit “Steady” → paste the key into Widget key. It refreshes about every 15 minutes.")
            HStack {
                Button("Open Steady Settings") { NSWorkspace.shared.open(site) }
                    .keyboardShortcut(.defaultAction)
                Spacer()
                Text("You can close this window; the widget keeps working.").font(.caption).foregroundStyle(.secondary)
            }
        }
        .padding(24)
        .frame(width: 480)
    }
}

private struct Step: View {
    let n: Int
    let title: String
    let text: String
    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Text("\(n)").font(.headline).frame(width: 26, height: 26).background(Circle().fill(.indigo.opacity(0.15)))
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.headline)
                Text(text).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}
