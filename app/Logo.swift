import AppKit

/// The BREG mark: a closed pipe loop on a 4×4 grid that crosses itself once in the middle.
///
/// The animation has three phases of equal length: fill at constant speed, hold, drain at constant speed.
enum Logo {
    static let width: CGFloat = 0.443  // pipe width, in grid units
    static let outerRadius: CGFloat = 0.12  // outer corner radius
    static let innerRadius: CGFloat = 0.07  // inner corner radius
    static let phase: Double = 1.5  // seconds each for fill, hold and drain
    static let total: CGFloat = 16  // total path length

    private static let half = width / 2
    private static let crossing = CGPoint(x: 2, y: 1)

    /// Starts mid-way along the top edge and loops back. The seam sits on a straight run, so it's invisible when
    /// full. Split into two strands because the pipe crosses itself: the vertical pass must not reveal the later
    /// horizontal one.
    private static let strands: [[CGPoint]] = [
        [p(1, 0), p(2, 0), p(2, 2), p(1, 2), p(1, 1.5)],
        [p(1, 1.5), p(1, 1), p(3, 1), p(3, 3), p(0, 3), p(0, 0), p(1, 0)],
    ]
    private static let splitAt: CGFloat = 4.5
    private static func p(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: x, y: y) }

    /// Which stretch of the pipe holds water at `time` seconds. nil means the whole loop is full.
    static func filled(at time: Double) -> ClosedRange<CGFloat>? {
        let step = (time / phase).truncatingRemainder(dividingBy: 3)
        if step < 1 { return 0...(total * step) }
        if step < 2 { return nil }
        return (total * (step - 2))...total
    }

    /// Draws into a `size` × `size` box. A nil range draws the complete mark.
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
        // The four inner corners at the crossing only exist once both strands have passed
        if range.upperBound > 6 + half, range.lowerBound < 2 - half {
            context.addPath(crossingCorners)
            context.fillPath()
        }
    }

    // MARK: Geometry

    private static let outlines = strands.map(outline)

    /// The complete mark: one outer contour with two holes punched out.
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

    /// Outline of one strand: offset half a pipe width to each side, large radius on outer corners, small on
    /// inner ones.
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

    // MARK: Water level

    /// The visible part of a strand, one rect per straight run.
    ///
    /// The water front tracks the outer edge of the pipe, not the centerline: a run sweeps all the way to the
    /// outside of the corner and the next one picks up from the inside. That keeps corners at constant speed,
    /// with no sudden jump.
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
            // Where this run starts and stops showing. Free ends stay in bounds; inner corners sweep an extra
            // half width
            let head = i == 1 ? 0 : half
            let tail = isLast ? length : length + half
            let from = max(head, range.lowerBound - at + (range.lowerBound <= at ? head : 0))
            let to = min(tail, range.upperBound - at)
            rects.append(contentsOf: box(a, d, from, to, side: half))
            // Inner fillets stick out past the pipe. Widen only within the straight run, or the next run leaks in
            // early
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
}
