import Charts
import SwiftUI

/// A chart sent by the "graph" skill as a ```chart JSON block inside a reply.
struct ChartSpec {
    var title: String
    var unit: String
    var kind: String            // "time" (x is unix seconds), "number", "bars"
    var points: [(x: Double, y: Double)]

    static func parse(_ json: String) -> ChartSpec? {
        guard let d = json.data(using: .utf8), let o = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
              let raw = o["points"] as? [[Double]] else { return nil }
        let pts = raw.compactMap { $0.count == 2 ? (x: $0[0], y: $0[1]) : nil }
        if pts.count < 2 { return nil }
        return ChartSpec(title: o["title"] as? String ?? "", unit: o["unit"] as? String ?? "", kind: o["kind"] as? String ?? "number", points: pts)
    }
}

struct ChartCard: View {
    let spec: ChartSpec
    private let accent = LinearGradient(colors: [Color(red: 0.45, green: 0.40, blue: 1), Color(red: 0.95, green: 0.45, blue: 0.75)], startPoint: .leading, endPoint: .trailing)

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(spec.title).font(.system(size: 12.5, weight: .semibold)).foregroundColor(.white.opacity(0.85))
            if spec.kind == "time" { timeChart } else { numberChart }
        }
        .padding(10)
        .frame(width: 330)
        .background(RoundedRectangle(cornerRadius: 12).fill(Color.black.opacity(0.35)))
    }

    private var timeChart: some View {
        let pts = spec.points.map { (date: Date(timeIntervalSince1970: $0.x), y: $0.y) }
        return Chart {
            ForEach(Array(pts.enumerated()), id: \.offset) { _, p in
                AreaMark(x: .value("Time", p.date), y: .value(spec.unit, p.y))
                    .foregroundStyle(LinearGradient(colors: [Color(red: 0.6, green: 0.4, blue: 1).opacity(0.35), .clear], startPoint: .top, endPoint: .bottom))
                LineMark(x: .value("Time", p.date), y: .value(spec.unit, p.y)).foregroundStyle(accent).interpolationMethod(.catmullRom)
            }
        }
        .chartYScale(domain: (pts.map { $0.y }.min() ?? 0) * 0.95 ... max((pts.map { $0.y }.max() ?? 1) * 1.05, 1))
        .chartXAxis { AxisMarks(values: .automatic(desiredCount: 4)) { _ in
            AxisGridLine().foregroundStyle(Color.white.opacity(0.08)); AxisValueLabel(format: .dateTime.hour().minute()).foregroundStyle(Color.white.opacity(0.6)) } }
        .chartYAxis { AxisMarks { _ in AxisGridLine().foregroundStyle(Color.white.opacity(0.08)); AxisValueLabel().foregroundStyle(Color.white.opacity(0.6)) } }
        .frame(height: 170)
    }

    private var numberChart: some View {
        Chart {
            ForEach(Array(spec.points.enumerated()), id: \.offset) { _, p in
                if spec.kind == "bars" {
                    BarMark(x: .value("x", p.x), y: .value("y", p.y), width: 22).foregroundStyle(accent).cornerRadius(3)
                } else {
                    LineMark(x: .value("x", p.x), y: .value("y", p.y)).foregroundStyle(accent).interpolationMethod(.catmullRom)
                }
            }
        }
        .chartXAxis { AxisMarks { _ in AxisGridLine().foregroundStyle(Color.white.opacity(0.08)); AxisValueLabel().foregroundStyle(Color.white.opacity(0.6)) } }
        .chartYAxis { AxisMarks { _ in AxisGridLine().foregroundStyle(Color.white.opacity(0.08)); AxisValueLabel().foregroundStyle(Color.white.opacity(0.6)) } }
        .frame(height: 170)
    }
}
