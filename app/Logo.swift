import AppKit
import SwiftUI

/// BREG 的标志：一条首尾相接的管线，走在 4×4 的等距格点上，中间自己和自己交叉一次。
///
/// 动起来分三段，每段一样长：匀速灌满、停住、匀速流空。
enum Logo {
    static let width: CGFloat = 0.443  // 管子的粗细，单位是一格
    static let outerRadius: CGFloat = 0.12  // 外角的倒角
    static let innerRadius: CGFloat = 0.07  // 内角的倒角
    static let phase: Double = 1.5  // 灌满、停住、流空各用多少秒
    static let total: CGFloat = 16  // 整条管线的长度

    private static let half = width / 2
    private static let crossing = CGPoint(x: 2, y: 1)

    /// 从上边的中点出发，走一圈回到原处。接口落在直线上，灌满后看不出接缝。
    /// 分成两股，是因为管线在中间交叉：先过的竖向那一股，不能带出后过的横向那一股。
    private static let strands: [[CGPoint]] = [
        [p(1, 0), p(2, 0), p(2, 2), p(1, 2), p(1, 1.5)],
        [p(1, 1.5), p(1, 1), p(3, 1), p(3, 3), p(0, 3), p(0, 0), p(1, 0)],
    ]
    private static let splitAt: CGFloat = 4.5
    private static func p(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: x, y: y) }

    /// 第 time 秒时，管子里有水的是哪一段。nil 表示整条都满。
    static func filled(at time: Double) -> ClosedRange<CGFloat>? {
        let step = (time / phase).truncatingRemainder(dividingBy: 3)
        if step < 1 { return 0...(total * step) }
        if step < 2 { return nil }
        return (total * (step - 2))...total
    }

    /// 画到边长为 size 的方框里。range 为 nil 时画完整的标志。
    static func draw(in context: CGContext, size: CGFloat, range: ClosedRange<CGFloat>? = nil) {
        let scale = size / (3 + width)
        context.saveGState()
        context.scaleBy(x: scale, y: scale)
        context.translateBy(x: half, y: half)
        defer { context.restoreGState() }
        guard let range else {
            context.addPath(whole)
            context.fillPath(using: .evenOdd)
            return
        }
        for (index, strand) in strands.enumerated() {
            let start = index == 0 ? 0 : splitAt
            let windows = windows(along: strand, from: start, showing: range, isFirst: index == 0)
            if windows.isEmpty { continue }
            context.saveGState()
            context.clip(to: windows)
            context.addPath(outlines[index])
            context.fillPath()
            context.restoreGState()
        }
        // 交叉处的四个内角，要等两股都经过了才有
        if range.upperBound > 6 + half, range.lowerBound < 2 - half {
            context.addPath(crossingCorners)
            context.fillPath()
        }
    }

    // MARK: 形状

    private static let outlines = strands.map(outline)

    /// 完整的标志：一圈外边，挖掉两个洞。
    private static let whole: CGPath = {
        let h = half
        let path = CGMutablePath()
        addRounded(
            path, [p(-h, -h), p(2 + h, -h), p(2 + h, 1 - h), p(3 + h, 1 - h), p(3 + h, 3 + h), p(-h, 3 + h)], inner: [2]
        )
        addRounded(
            path,
            [
                p(h, h), p(2 - h, h), p(2 - h, 1 - h), p(1 - h, 1 - h), p(1 - h, 2 + h), p(2 + h, 2 + h),
                p(2 + h, 1 + h),
                p(3 - h, 1 + h), p(3 - h, 3 - h), p(h, 3 - h),
            ], inner: [0, 1, 2, 6, 7, 8, 9])
        addRounded(path, [p(1 + h, 1 + h), p(2 - h, 1 + h), p(2 - h, 2 - h), p(1 + h, 2 - h)], inner: [0, 1, 2, 3])
        return path
    }()

    private static func addRounded(_ path: CGMutablePath, _ points: [CGPoint], inner: Set<Int>) {
        let last = points[points.count - 1]
        path.move(to: p((last.x + points[0].x) / 2, (last.y + points[0].y) / 2))
        for (i, point) in points.enumerated() {
            let next = points[(i + 1) % points.count]
            path.addArc(tangent1End: point, tangent2End: next, radius: inner.contains(i) ? innerRadius : outerRadius)
        }
        path.closeSubpath()
    }

    /// 一股管线的轮廓：两侧各推出半个管径，外侧的角用大倒角，内侧的用小倒角。
    private static func outline(_ line: [CGPoint]) -> CGPath {
        var left: [(CGPoint, CGFloat)] = []
        var right: [(CGPoint, CGFloat)] = []
        for i in line.indices {
            let before = i > 0 ? direction(line[i - 1], line[i]) : nil
            let after = i < line.count - 1 ? direction(line[i], line[i + 1]) : nil
            var shift = CGVector.zero
            for d in [before, after].compactMap({ $0 }) {
                shift.dx += d.dy * half
                shift.dy -= d.dx * half
            }
            var radii: (CGFloat, CGFloat) = (0, 0)
            if let b = before, let a = after {
                radii = b.dx * a.dy - b.dy * a.dx > 0 ? (outerRadius, innerRadius) : (innerRadius, outerRadius)
            }
            left.append((p(line[i].x + shift.dx, line[i].y + shift.dy), radii.0))
            right.append((p(line[i].x - shift.dx, line[i].y - shift.dy), radii.1))
        }
        let corners = left + right.reversed()
        let path = CGMutablePath()
        path.move(to: corners[0].0)
        for i in 1..<corners.count {
            let (point, radius) = corners[i]
            if radius > 0 {
                path.addArc(tangent1End: point, tangent2End: corners[i + 1].0, radius: radius)
            } else {
                path.addLine(to: point)
            }
        }
        path.closeSubpath()
        return path
    }

    private static let crossingCorners: CGPath = {
        let path = CGMutablePath()
        for sx in [-1, 1] as [CGFloat] {
            for sy in [-1, 1] as [CGFloat] {
                let corner = p(crossing.x + sx * half, crossing.y + sy * half)
                path.move(to: p(corner.x, corner.y + sy * innerRadius))
                path.addArc(
                    tangent1End: corner, tangent2End: p(corner.x + sx * innerRadius, corner.y), radius: innerRadius)
                path.addLine(to: corner)
                path.closeSubpath()
            }
        }
        return path
    }()

    private static func direction(_ a: CGPoint, _ b: CGPoint) -> CGVector {
        let length = abs(b.x - a.x) + abs(b.y - a.y)
        return CGVector(dx: (b.x - a.x) / length, dy: (b.y - a.y) / length)
    }

    // MARK: 水流到哪

    /// 这一股里露出来的部分，一段直管一个矩形。
    ///
    /// 水头按管子的外沿算，而不是按中线：一段直管一直扫到拐角的外边，下一段从拐角的内边接着走。
    /// 这样拐角也是匀速扫过去的，不会到了拐角突然冒出一块。
    private static func windows(
        along line: [CGPoint], from start: CGFloat, showing range: ClosedRange<CGFloat>, isFirst: Bool
    ) -> [CGRect] {
        var rects: [CGRect] = []
        var at = start
        for i in 1..<line.count {
            let (a, b) = (line[i - 1], line[i])
            let d = direction(a, b)
            let length = abs(b.x - a.x) + abs(b.y - a.y)
            let isLast = i == line.count - 1
            // 这一段从哪里开始露、到哪里为止；两头的接口不越界，中间的拐角多扫半个管径
            let head = i == 1 ? 0 : half
            let tail = isLast ? length : length + half
            let from = max(head, range.lowerBound - at + (range.lowerBound <= at ? head : 0))
            let to = min(tail, range.upperBound - at)
            rects.append(contentsOf: box(a, d, from, to, side: half))
            // 内侧的倒角比管子宽出一点，只在直管范围内放宽，免得提前露出下一段
            rects.append(
                contentsOf: box(a, d, from, min(to, isLast ? length : length - half), side: half + innerRadius))
            at += length
        }
        return rects
    }

    private static func box(
        _ origin: CGPoint, _ d: CGVector, _ from: CGFloat, _ to: CGFloat, side: CGFloat
    ) -> [CGRect] {
        guard to > from else { return [] }
        let one = p(origin.x + d.dx * from, origin.y + d.dy * from)
        let two = p(origin.x + d.dx * to, origin.y + d.dy * to)
        let rect = CGRect(
            x: min(one.x, two.x), y: min(one.y, two.y), width: abs(one.x - two.x), height: abs(one.y - two.y))
        return [rect.insetBy(dx: d.dx == 0 ? -side : 0, dy: d.dy == 0 ? -side : 0)]
    }

    // MARK: 菜单栏图标

    /// 菜单栏用的图。做成模板图，系统会按深浅色自动上色。
    static func menuImage(range: ClosedRange<CGFloat>? = nil, isFull: Bool = true) -> NSImage {
        let image = NSImage(size: NSSize(width: 18, height: 18), flipped: true) { _ in
            guard let context = NSGraphicsContext.current?.cgContext else { return false }
            context.translateBy(x: 1.5, y: 1.5)
            draw(in: context, size: 15, range: isFull ? nil : range)
            return true
        }
        image.isTemplate = true
        return image
    }
}

/// 界面里的标志。isMoving 时循环流动，否则是完整的静态标志。
struct LogoView: View {
    var isMoving = false
    var color: Color
    @State private var began = Date()
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        TimelineView(.animation(paused: !isMoving || reduceMotion)) { timeline in
            Canvas { context, size in
                let range = isMoving && !reduceMotion ? Logo.filled(at: timeline.date.timeIntervalSince(began)) : nil
                context.withCGContext { cg in
                    cg.setFillColor(NSColor(color).cgColor)
                    Logo.draw(in: cg, size: min(size.width, size.height), range: range)
                }
            }
        }
        .onChange(of: isMoving) { if $0 { began = Date() } }
        .accessibilityLabel("BREG")
    }
}
