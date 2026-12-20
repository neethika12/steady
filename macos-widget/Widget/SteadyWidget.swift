import AppIntents
import SwiftUI
import WidgetKit

// MARK: - Settings (Edit Widget panel)

struct SteadyWidgetSettings: WidgetConfigurationIntent {
    static var title: LocalizedStringResource = "Steady"
    static var description = IntentDescription("Today's tasks, habits, money and Inbox from Steady.")

    @Parameter(title: "Widget key", description: "Create one in Steady: Settings → Mac widget → Create a widget key.")
    var key: String?

    @Parameter(title: "Steady address", default: "https://steady-gray-eight.vercel.app")
    var server: String
}

// MARK: - Timeline

struct SteadyEntry: TimelineEntry {
    enum State {
        case ready(Summary)
        case needsKey
        case badKey
        case offline
    }

    let date: Date
    let state: State
    let server: String
}

struct SteadyProvider: AppIntentTimelineProvider {
    func placeholder(in context: Context) -> SteadyEntry {
        SteadyEntry(date: .now, state: .ready(.sample), server: SteadyAPI.defaultServer)
    }

    func snapshot(for configuration: SteadyWidgetSettings, in context: Context) async -> SteadyEntry {
        context.isPreview ? placeholder(in: context) : await load(configuration)
    }

    func timeline(for configuration: SteadyWidgetSettings, in context: Context) async -> Timeline<SteadyEntry> {
        let entry = await load(configuration)
        // macOS decides the exact time; ask for a refresh in about 15 minutes.
        let next = Calendar.current.date(byAdding: .minute, value: 15, to: .now) ?? .now.addingTimeInterval(900)
        return Timeline(entries: [entry], policy: .after(next))
    }

    private func load(_ configuration: SteadyWidgetSettings) async -> SteadyEntry {
        let server = configuration.server.isEmpty ? SteadyAPI.defaultServer : configuration.server
        guard let key = configuration.key?.trimmingCharacters(in: .whitespacesAndNewlines), !key.isEmpty else {
            return SteadyEntry(date: .now, state: .needsKey, server: server)
        }
        do {
            return SteadyEntry(date: .now, state: .ready(try await SteadyAPI.summary(server: server, key: key)), server: server)
        } catch SteadyAPI.LoadError.badKey {
            return SteadyEntry(date: .now, state: .badKey, server: server)
        } catch {
            return SteadyEntry(date: .now, state: .offline, server: server)
        }
    }
}

// MARK: - Views

private let accent = Color(red: 0.263, green: 0.220, blue: 0.792)  // #4338ca, Steady's indigo
private let teal = Color(red: 0.059, green: 0.463, blue: 0.431)
private let danger = Color(red: 0.706, green: 0.137, blue: 0.094)

struct SteadyWidgetView: View {
    @Environment(\.widgetFamily) private var family
    let entry: SteadyEntry

    var body: some View {
        Group {
            switch entry.state {
            case .ready(let s):
                switch family {
                case .systemSmall: SmallView(s: s)
                case .systemMedium: MediumView(s: s)
                default: LargeView(s: s)
                }
            case .needsKey:
                Message(title: "Add your widget key",
                        text: "Right-click this widget → Edit “Steady”, and paste a key from Steady’s Settings → Mac widget.")
            case .badKey:
                Message(title: "Key not accepted",
                        text: "It may have been revoked. Create a new one in Steady’s Settings → Mac widget, then edit this widget.")
            case .offline:
                Message(title: "Can’t reach Steady", text: "Check your internet connection. It will try again shortly.")
            }
        }
        .containerBackground(for: .widget) { Color(nsColor: .windowBackgroundColor) }
        .widgetURL(URL(string: entry.server))
    }
}

private struct Message: View {
    let title: String
    let text: String
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Label("Steady", systemImage: "checkmark.square").font(.caption.bold()).foregroundStyle(accent)
            Text(title).font(.headline)
            Text(text).font(.caption).foregroundStyle(.secondary)
            Spacer(minLength: 0)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

private struct Ring: View {
    let done: Int
    let total: Int
    var size: CGFloat = 44
    var body: some View {
        let progress = total == 0 ? 0 : Double(done) / Double(total)
        ZStack {
            Circle().stroke(Color.secondary.opacity(0.2), lineWidth: 5)
            Circle().trim(from: 0, to: progress).stroke(accent, style: StrokeStyle(lineWidth: 5, lineCap: .round))
                .rotationEffect(.degrees(-90))
            Text(total == 0 ? "–" : "\(done)/\(total)").font(.system(size: size * 0.26, weight: .semibold)).monospacedDigit()
        }
        .frame(width: size, height: size)
    }
}

private struct Header: View {
    let s: Summary
    var body: some View {
        HStack(spacing: 4) {
            Image(systemName: "checkmark.square.fill").foregroundStyle(accent)
            Text("Today").font(.caption.bold())
            Spacer()
            if s.inboxCount > 0 {
                Label("\(s.inboxCount)", systemImage: "tray").font(.caption2).foregroundStyle(.secondary).labelStyle(.titleAndIcon)
            }
        }
    }
}

private struct TaskRow: View {
    let t: Summary.TaskItem
    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 5) {
            Image(systemName: t.state == "completed" ? "checkmark.circle.fill" : t.isFinished ? "xmark.circle" : "circle")
                .font(.caption2)
                .foregroundStyle(t.state == "completed" ? accent : .secondary)
            Text(t.title).font(.caption).lineLimit(1).strikethrough(t.state == "completed")
                .foregroundStyle(t.isFinished ? .secondary : .primary)
            Spacer(minLength: 2)
            if let time = Format.time(t.time) {
                Text(time).font(.caption2).foregroundStyle(.secondary).monospacedDigit()
            }
        }
    }
}

private struct HabitRow: View {
    let h: Summary.HabitItem
    var body: some View {
        HStack(spacing: 5) {
            Image(systemName: h.status == "done" ? "checkmark.circle.fill" : "circle")
                .font(.caption2).foregroundStyle(h.status == "done" ? teal : .secondary)
            Text(h.name).font(.caption).lineLimit(1)
            Spacer(minLength: 2)
            if h.kind != "boolean", let target = h.target {
                Text("\(h.value ?? 0)/\(target)").font(.caption2).foregroundStyle(.secondary).monospacedDigit()
            } else if h.streak > 1 {
                Text("\(h.streak)-day streak").font(.caption2).foregroundStyle(.secondary)
            }
        }
    }
}

private struct MoneyLine: View {
    let m: Summary.Money
    var body: some View {
        if m.setUp {
            VStack(alignment: .leading, spacing: 1) {
                Text("Spent today").font(.caption2).foregroundStyle(.secondary)
                Text(Format.money(m.spentTodayCents, m.currency)).font(.callout.weight(.semibold)).monospacedDigit()
                Text("\(Format.money(m.spentMonthCents, m.currency)) this month").font(.caption2).foregroundStyle(.secondary)
            }
        }
    }
}

private func openTasks(_ s: Summary) -> [Summary.TaskItem] { s.tasks.items.filter { !$0.isFinished } }

struct SmallView: View {
    let s: Summary
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Header(s: s)
            HStack(spacing: 10) {
                Ring(done: s.tasks.done, total: s.tasks.total)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Tasks").font(.caption2).foregroundStyle(.secondary)
                    Text("Habits \(s.habits.done)/\(s.habits.scheduled)").font(.caption2).foregroundStyle(teal)
                }
            }
            if let next = openTasks(s).first {
                Text(next.title).font(.caption).lineLimit(2)
            } else if s.tasks.total > 0 {
                Text("All done for today").font(.caption).foregroundStyle(accent)
            }
            Spacer(minLength: 0)
            if s.money.setUp {
                Text("\(Format.money(s.money.spentTodayCents, s.money.currency)) spent today").font(.caption2).foregroundStyle(.secondary)
            }
        }
    }
}

struct MediumView: View {
    let s: Summary
    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            VStack(alignment: .leading, spacing: 5) {
                Header(s: s)
                let open = openTasks(s)
                if open.isEmpty {
                    Text(s.tasks.total == 0 ? "Nothing planned today" : "All tasks done").font(.caption).foregroundStyle(.secondary)
                }
                ForEach(open.prefix(4), id: \.self) { TaskRow(t: $0) }
                Spacer(minLength: 0)
                Text("\(s.tasks.done) of \(s.tasks.total) tasks done").font(.caption2).foregroundStyle(.secondary)
            }
            Divider()
            VStack(alignment: .leading, spacing: 8) {
                VStack(alignment: .leading, spacing: 1) {
                    Text("Habits").font(.caption2).foregroundStyle(.secondary)
                    Text("\(s.habits.done)/\(s.habits.scheduled)").font(.callout.weight(.semibold)).foregroundStyle(teal).monospacedDigit()
                }
                MoneyLine(m: s.money)
                Spacer(minLength: 0)
            }
            .frame(width: 104, alignment: .leading)
        }
    }
}

struct LargeView: View {
    let s: Summary
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Header(s: s)
            HStack(spacing: 10) {
                Ring(done: s.tasks.done, total: s.tasks.total, size: 52)
                VStack(alignment: .leading, spacing: 2) {
                    Text(s.name.map { "Hi \($0.split(separator: " ").first ?? "")" } ?? "Today").font(.headline)
                    Text("\(s.tasks.done) of \(s.tasks.total) tasks · habits \(s.habits.done)/\(s.habits.scheduled)")
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
            Text("TASKS").font(.caption2.bold()).foregroundStyle(.secondary)
            if s.tasks.items.isEmpty { Text("Nothing planned today").font(.caption).foregroundStyle(.secondary) }
            ForEach(s.tasks.items.prefix(6), id: \.self) { TaskRow(t: $0) }
            if !s.habits.items.isEmpty {
                Text("HABITS").font(.caption2.bold()).foregroundStyle(.secondary).padding(.top, 2)
                ForEach(s.habits.items.prefix(4), id: \.self) { HabitRow(h: $0) }
            }
            Spacer(minLength: 0)
            if s.money.setUp {
                Divider()
                HStack(alignment: .top) {
                    MoneyLine(m: s.money)
                    Spacer()
                    if let bill = s.money.billsNext7Days.first {
                        VStack(alignment: .trailing, spacing: 1) {
                            Text("Next bill").font(.caption2).foregroundStyle(.secondary)
                            Text(bill.name).font(.caption).lineLimit(1)
                            Text("\(Format.money(bill.amountCents, s.money.currency)) · \(Format.shortDay(bill.on))")
                                .font(.caption2).foregroundStyle(danger)
                        }
                    }
                }
            }
        }
    }
}

// MARK: - Widget

@main
struct SteadyWidgetBundle: WidgetBundle {
    var body: some Widget { SteadyTodayWidget() }
}

struct SteadyTodayWidget: Widget {
    var body: some WidgetConfiguration {
        AppIntentConfiguration(kind: "SteadyToday", intent: SteadyWidgetSettings.self, provider: SteadyProvider()) { entry in
            SteadyWidgetView(entry: entry)
        }
        .configurationDisplayName("Steady · Today")
        .description("Today's tasks, habits, money and Inbox. Paste a widget key from Steady's Settings.")
        .supportedFamilies([.systemSmall, .systemMedium, .systemLarge])
    }
}

// MARK: - Sample (widget gallery preview)

extension Summary {
    static let sample = Summary(
        date: "2026-12-20", name: "Neethika",
        tasks: .init(done: 2, total: 5, pct: 40, items: [
            .init(title: "Write the quarterly report", priority: "high", state: "planned", time: "09:30", endTime: "11:00"),
            .init(title: "Reply to emails", priority: "medium", state: "planned", time: "13:00", endTime: nil),
            .init(title: "Book dentist", priority: "low", state: "planned", time: nil, endTime: nil),
            .init(title: "Gym", priority: "medium", state: "completed", time: "07:00", endTime: nil),
        ]),
        habits: .init(done: 1, scheduled: 3, items: [
            .init(name: "Read 10 pages", status: "done", kind: "boolean", value: 1, target: 1, streak: 4),
            .init(name: "Water", status: "pending", kind: "count", value: 3, target: 8, streak: 0),
        ]),
        money: .init(setUp: true, currency: "USD", spentTodayCents: 1840, spentMonthCents: 61250,
                     billsNext7Days: [.init(name: "Phone bill", amountCents: 3000, on: "2026-12-24")]),
        inboxCount: 3)
}
