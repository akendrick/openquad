// The front indication mark in a corner of a negative's safe edge. Mirrors the front mark
// in openquad/negative.py: the F (or up to two characters of the owner's choosing, emoji
// too) cut clear, so it shows in the contact print; in black ink, so it shows on the film
// under a red safelight; or both: in black inside a clear square, circle or triangle.
// Custom text is drawn with the Mac's fonts, so it can differ a little from the Python's.

import CoreGraphics
import CoreText
import Foundation

public struct FrontMark: Sendable, Equatable, Hashable, Codable {
    /// "f", "double" (an F top left cut clear and one bottom left in black) or "custom".
    public var kind: String
    public var corner: String
    /// "white" (cut clear), "black" (black ink) or "both" (black inside a clear shape).
    public var colour: String
    /// The clear shape behind the mark, with colour "both".
    public var shape: String
    /// The custom mark (kind "custom"): 1-2 characters.
    public var text: String

    public static let kinds = ["f", "double", "custom"]
    public static let corners = ["top-left", "top-right", "bottom-left", "bottom-right"]
    public static let colours = ["white", "black", "both"]
    public static let shapes = ["square", "circle", "triangle"]
    public static let textMax = 2

    public init(kind: String = "f", corner: String = "top-left", colour: String = "white", shape: String = "square",
                text: String = "") {
        self.kind = Self.kinds.contains(kind) ? kind : "f"
        self.corner = Self.corners.contains(corner) ? corner : "top-left"
        self.colour = Self.colours.contains(colour) ? colour : "white"
        self.shape = Self.shapes.contains(shape) ? shape : "square"
        self.text = String(text.prefix(Self.textMax))
    }

    enum CodingKeys: String, CodingKey { case kind, corner, colour, shape, text }

    /// Unknown values (from a newer OpenQuad, or edited by hand) fall back to the defaults.
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        func value(_ key: CodingKeys, _ fallback: String) -> String { (try? c.decode(String.self, forKey: key)) ?? fallback }
        self.init(kind: value(.kind, "f"), corner: value(.corner, "top-left"), colour: value(.colour, "white"),
                  shape: value(.shape, "square"), text: value(.text, ""))
    }

    /// As saved in the app's settings.
    public var json: [String: String] { ["kind": kind, "corner": corner, "colour": colour, "shape": shape, "text": text] }

    public init(json: Any?) {
        let o = json as? [String: Any] ?? [:]
        self.init(kind: o["kind"] as? String ?? "f", corner: o["corner"] as? String ?? "top-left",
                  colour: o["colour"] as? String ?? "white", shape: o["shape"] as? String ?? "square",
                  text: o["text"] as? String ?? "")
    }

    /// The custom text as drawn, or nil when there's nothing to draw (then the F is used).
    public var customText: String? {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        return kind == "custom" && !trimmed.isEmpty ? trimmed : nil
    }

    /// (corner, colour) of each mark to draw.
    var marks: [(String, String)] {
        kind == "double" ? [("top-left", "white"), ("bottom-left", "black")] : [(corner, colour)]
    }

    /// A size x size mask of the clear shape behind a mark.
    static func shapeMask(_ shape: String, size: Int) -> [[Bool]] {
        let half = Double(size) / 2
        return (0..<size).map { y in
            (0..<size).map { x in
                let cx = Double(x) + 0.5 - half, cy = Double(y) + 0.5 - half
                switch shape {
                case "circle": return cx * cx + cy * cy <= half * half
                case "triangle": return abs(cx) <= (Double(y) + 0.5) / 2
                default: return true
                }
            }
        }
    }

    /// The mark at `cell` pixels a cell: the F, or the custom text fitted within `room`.
    func glyph(cell: Int, room: (height: Int, width: Int)) -> [[Bool]] {
        if let text = customText, let mask = Self.textMask(text, height: room.height, width: room.width) { return mask }
        return Negative.fGlyph.flatMap { row in
            [[Bool]](repeating: row.flatMap { [Bool](repeating: $0, count: cell) }, count: cell)
        }
    }

    /// Draw the mark(s) into the safe edge of an interleaved RGB image, in place. A mark is
    /// centred across the safe edge in its corner; one that doesn't fit is left out.
    func draw(into pixels: inout [UInt16], width: Int, height: Int, edge: Int, cell: Int) {
        for (corner, colour) in marks {
            var drawn: [[UInt8]]  // 0 untouched, 1 clear, 2 black
            if colour == "both" {
                let size = 9 * cell
                let inner = shape == "triangle" ? max(1, cell * 2 / 3) : cell
                let mark = glyph(cell: inner, room: (7 * inner, 7 * inner))
                drawn = Self.shapeMask(shape, size: size).map { $0.map { $0 ? 1 : 0 } }
                let top = shape == "triangle" ? size - mark.count - max(1, cell / 2) : (size - mark.count) / 2
                let left = (size - (mark.first?.count ?? 0)) / 2
                guard top >= 0, left >= 0 else { continue }
                for (y, row) in mark.enumerated() { for (x, on) in row.enumerated() where on { drawn[top + y][left + x] = 2 } }
            } else {
                let value: UInt8 = colour == "white" ? 1 : 2
                drawn = glyph(cell: cell, room: (7 * cell, 12 * cell)).map { $0.map { $0 ? value : 0 } }
            }
            let h = drawn.count, w = drawn.first?.count ?? 0
            let offset = (edge - h) / 2
            let tooWide = customText == nil ? w >= edge : w + offset >= min(width, height) / 2
            if h >= edge || tooWide || h == 0 { continue }
            let top = corner.hasPrefix("top") ? offset : height - offset - h
            let left = corner.hasSuffix("left") ? offset : width - offset - w
            for y in 0..<h {
                for x in 0..<w where drawn[y][x] != 0 {
                    let i = ((top + y) * width + left + x) * 3
                    let v: UInt16 = drawn[y][x] == 1 ? UInt16(maxValue) : 0
                    (pixels[i], pixels[i + 1], pixels[i + 2]) = (v, v, v)
                }
            }
        }
    }

    /// `text` as a mask fitted within height x width pixels, its shape kept; emoji become
    /// their silhouettes. Drawn large with the system font (emoji from the emoji font), then
    /// cropped to the ink and scaled down.
    static func textMask(_ text: String, height: Int, width: Int) -> [[Bool]]? {
        guard height > 0, width > 0, let large = rendered(text) else { return nil }
        let scale = min(Double(height) / Double(large.height), Double(width) / Double(large.width))
        let w = max(1, Int((Double(large.width) * scale).rounded())), h = max(1, Int((Double(large.height) * scale).rounded()))
        guard let context = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceGray(),
                                      bitmapInfo: CGImageAlphaInfo.alphaOnly.rawValue) else { return nil }
        context.interpolationQuality = .high
        context.draw(large, in: CGRect(x: 0, y: 0, width: w, height: h))
        guard let data = context.data else { return nil }
        let row = context.bytesPerRow, bytes = data.assumingMemoryBound(to: UInt8.self)
        return (0..<h).map { y in (0..<w).map { x in bytes[y * row + x] >= 128 } }
    }

    /// The text drawn 200 points high, as an alpha-only image cropped to its ink.
    static func rendered(_ text: String) -> CGImage? {
        let font = CTFontCreateWithName("Helvetica Neue Bold" as CFString, 200, nil)
        let line = CTLineCreateWithAttributedString(NSAttributedString(string: text, attributes: [
            NSAttributedString.Key(kCTFontAttributeName as String): font,
        ]))
        let side = 800, baseline = 220.0
        guard let context = CGContext(data: nil, width: side, height: side / 2, bitsPerComponent: 8, bytesPerRow: 0,
                                      space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
        context.textPosition = CGPoint(x: 40, y: Double(side / 2) - baseline)
        CTLineDraw(line, context)
        guard let image = context.makeImage(), let data = context.data else { return nil }
        let row = context.bytesPerRow, bytes = data.assumingMemoryBound(to: UInt8.self)
        var (minX, minY, maxX, maxY) = (side, side, -1, -1)
        for y in 0..<(side / 2) {
            for x in 0..<side where bytes[y * row + x * 4 + 3] > 127 {
                minX = min(minX, x); maxX = max(maxX, x); minY = min(minY, y); maxY = max(maxY, y)
            }
        }
        guard maxX >= minX, maxY >= minY,
              let cropped = image.cropping(to: CGRect(x: minX, y: minY, width: maxX - minX + 1, height: maxY - minY + 1))
        else { return nil }
        return cropped
    }
}
