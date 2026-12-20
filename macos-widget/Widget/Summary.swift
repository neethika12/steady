import Foundation

/// What `GET /api/widget/summary` returns (see backend/app/routers/widget.py).
struct Summary: Codable {
    struct Tasks: Codable {
        let done: Int
        let total: Int
        let pct: Int?
        let items: [TaskItem]
    }

    struct TaskItem: Codable, Hashable {
        let title: String
        let priority: String
        let state: String  // planned | completed | not_completed | partial | awaiting_review
        let time: String?  // "09:30"
        let endTime: String?

        var isFinished: Bool { ["completed", "not_completed", "partial"].contains(state) }
    }

    struct Habits: Codable {
        let done: Int
        let scheduled: Int
        let items: [HabitItem]
    }

    struct HabitItem: Codable, Hashable {
        let name: String
        let status: String  // done | pending | missed | ...
        let kind: String  // boolean | duration | count
        let value: Int?
        let target: Int?
        let streak: Int
    }

    struct Money: Codable {
        let setUp: Bool
        let currency: String
        let spentTodayCents: Int
        let spentMonthCents: Int
        let billsNext7Days: [Bill]
    }

    struct Bill: Codable, Hashable {
        let name: String
        let amountCents: Int
        let on: String  // "2026-12-24"
    }

    let date: String
    let name: String?
    let tasks: Tasks
    let habits: Habits
    let money: Money
    let inboxCount: Int
}

enum SteadyAPI {
    static let defaultServer = "https://steady-gray-eight.vercel.app"

    enum LoadError: Error {
        case badKey, server(Int), network
    }

    /// Fetches today's summary with a read-only widget key.
    static func summary(server: String, key: String) async throws -> Summary {
        let base = server.trimmingCharacters(in: .whitespacesAndNewlines).trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: base + "/api/widget/summary") else { throw LoadError.network }
        var request = URLRequest(url: url, timeoutInterval: 20)
        request.setValue("Bearer " + key.trimmingCharacters(in: .whitespacesAndNewlines), forHTTPHeaderField: "Authorization")
        request.cachePolicy = .reloadIgnoringLocalCacheData
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await URLSession.shared.data(for: request)
        } catch {
            throw LoadError.network
        }
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        if status == 401 { throw LoadError.badKey }
        guard (200..<300).contains(status) else { throw LoadError.server(status) }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try decoder.decode(Summary.self, from: data)
    }
}

enum Format {
    static func money(_ cents: Int, _ currency: String) -> String {
        let f = NumberFormatter()
        f.numberStyle = .currency
        f.currencyCode = currency
        f.maximumFractionDigits = cents % 100 == 0 ? 0 : 2
        return f.string(from: NSNumber(value: Double(cents) / 100)) ?? "\(cents / 100) \(currency)"
    }

    /// "09:30" → "9:30 AM" (or the Mac's 24-hour style).
    static func time(_ hhmm: String?) -> String? {
        guard let hhmm else { return nil }
        let parse = DateFormatter()
        parse.locale = Locale(identifier: "en_US_POSIX")
        parse.dateFormat = "HH:mm"
        guard let d = parse.date(from: hhmm) else { return hhmm }
        let out = DateFormatter()
        out.timeStyle = .short
        out.dateStyle = .none
        return out.string(from: d)
    }

    /// "2026-12-24" → "Thu 24".
    static func shortDay(_ iso: String) -> String {
        let parse = DateFormatter()
        parse.locale = Locale(identifier: "en_US_POSIX")
        parse.dateFormat = "yyyy-MM-dd"
        guard let d = parse.date(from: iso) else { return iso }
        let out = DateFormatter()
        out.setLocalizedDateFormatFromTemplate("EEE d")
        return out.string(from: d)
    }
}
