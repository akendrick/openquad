// Digital negatives for contact printing (carbon). Mirrors openquad/negative.py.
// The photo is inverted (its light tones get the most ink), printed in black or a
// UV-blocking colour, inside a safe edge in that colour with a front indication mark (an
// "F" or the owner's own; see FrontMark) in a corner of it, then mirrored if asked. The mark
// flips with the image, so it reads correctly in the contact print exactly when the mirror
// setting was right.

public enum Negative {
    public static let colours: [String: (Double, Double, Double)] = [
        "black": (0.0, 0.0, 0.0),
        "green": (0.10, 0.45, 0.20),
        "orange": (0.95, 0.45, 0.05),
        "yellow": (1.0, 0.85, 0.0),
        "red": (0.85, 0.10, 0.10),
        "olive": (0.40, 0.40, 0.0),
        // Single printer inks and simple two-ink mixes, for the ink-mixture chart.
        "magenta": (0.90, 0.10, 0.52),
        "blue": (0.0, 0.06, 0.47),
        "cyan": (0.0, 0.62, 0.90),
        "yellow-green": (0.50, 0.75, 0.05),
    ]
    /// The colours in their usual order (the blocking sheet's rows).
    public static let colourOrder = ["black", "green", "orange", "yellow", "red", "olive", "magenta", "blue", "cyan", "yellow-green"]
    /// The blocking test's usual six colours.
    public static let standardColours = ["black", "green", "orange", "yellow", "red", "olive"]
    /// The ink-mixture chart's ten: printable colours from single inks and simple two-ink mixes.
    public static let mixtureColours = ["yellow", "orange", "red", "magenta", "blue", "cyan", "green", "yellow-green", "olive", "black"]
    public static let defaultColour = "black"

    /// The letter F, 7 rows by 5 columns: asymmetric both ways, so a flip shows.
    static let fGlyph: [[Bool]] = [
        [true, true, true, true, true],
        [true, false, false, false, false],
        [true, false, false, false, false],
        [true, true, true, true, false],
        [true, false, false, false, false],
        [true, false, false, false, false],
        [true, false, false, false, false],
    ]

    /// Digits, 7 rows by 5 columns, for numbering the negatives of a separation and the steps of its test.
    static let digitGlyphs: [Int: [[Bool]]] = {
        let rows: [Int: [String]] = [
            0: ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
            1: ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
            2: ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
            3: ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
            4: ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
            5: ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
            6: ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
            7: ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
            8: ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
            9: ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
        ]
        return rows.mapValues { $0.map { $0.map { $0 == "1" } } }
    }()

    /// Where a negative's number starts across the top of the safe edge: just inside the
    /// image's left edge, one place further right per negative, so the numbers each coat
    /// prints don't land on one another. Back to the first place if there isn't room before
    /// the top registration target; nil if even that has no room.
    public static func labelLeft(width: Int, edge: Int, cell: Int, label: Int) -> Int? {
        let glyph = 5 * cell, step = 7 * cell
        let targets = Marks.targetOffsets(length: width, band: edge)
        var gaps = [(edge + cell, targets[0] - edge)]  // clear of the targets either side
        gaps += zip(targets, targets.dropFirst()).map { ($0 + edge, $1 - edge) }
        let places = gaps.flatMap { start, end in end - glyph >= start ? Array(stride(from: start, through: end - glyph, by: step)) : [] }
        if places.isEmpty { return nil }
        return label <= places.count ? places[label - 1] : places[0]
    }

    /// Ink coverage (0-1, perceptual) in `colour`, as 16-bit sRGB on clear film.
    public static func inkToRGB(_ coverage: Double, _ colour: (Double, Double, Double)) -> (UInt16, UInt16, UInt16) {
        let strength = 1.0 - Colour.srgbToLinear(1.0 - clip(coverage, 0.0, 1.0))
        func channel(_ c: Double) -> UInt16 {
            let light = 1.0 - strength * (1.0 - Colour.srgbToLinear(c))
            return UInt16(rint(Colour.linearToSRGB(light) * Double(maxValue)))
        }
        return (channel(colour.0), channel(colour.1), channel(colour.2))
    }
}

public struct NegativeSettings: Sendable {
    public let colour: String
    public let mirror: Bool
    /// Inches of opaque border; 0 for none.
    public let safeEdge: Double
    public let mark: Bool
    /// The front indication mark: which, in which corner, in what.
    public let front: FrontMark
    /// Inches of black between the safe edge and the photo (0 for none): clear film on the
    /// negative, so the deepest black the process gives; a border for light-edged photos.
    public let outline: Double
    /// Darkroom marks in black ink in the safe edge (they show under a red safelight, and
    /// block UV like the safe edge): a guide line round the image, registration marks.
    public let guide: Bool
    public let registration: Bool
    /// Separations: the negative's number (1-6; 0 for none), cut clear into the top of the
    /// safe edge, each number in its own place so every coat leaves its number on the paper;
    /// and the registration targets cut clear, so they expose onto the paper to line up
    /// later negatives on (with registration only).
    public let label: Int
    public let clearTargets: Bool

    public init(colour: String = Negative.defaultColour, mirror: Bool = false, safeEdge: Double = 0.25, mark: Bool = true,
                front: FrontMark = FrontMark(), outline: Double = 0, guide: Bool = false, registration: Bool = false, label: Int = 0,
                clearTargets: Bool = false) {
        precondition(Negative.colours[colour] != nil, "unknown negative colour \(colour)")
        precondition((0.0...2.0).contains(safeEdge), "safe edge must be 0-2 in")
        precondition((0.0...1.0).contains(outline), "black outline must be 0-1 in")
        self.colour = colour
        self.mirror = mirror
        self.safeEdge = safeEdge
        self.mark = mark
        self.front = front
        self.outline = outline
        self.guide = guide
        self.registration = registration
        precondition((0...6).contains(label), "the negative's number must be 1-6")
        self.label = label
        self.clearTargets = clearTargets
    }

    /// Inches added round the photo on each side: the outline plus the safe edge.
    public var border: Double { outline + safeEdge }
}

/// A 16-bit RGB image, interleaved R, G, B per pixel, row-major.
public struct RGBImage: Equatable, Sendable {
    public let width: Int
    public let height: Int
    public var pixels: [UInt16]

    public init(width: Int, height: Int, pixels: [UInt16]) {
        precondition(pixels.count == width * height * 3, "pixels must be width x height x 3")
        self.width = width
        self.height = height
        self.pixels = pixels
    }
}

extension Negative {
    /// A greyscale photo (0 black .. 65535 white) as a negative at `dpi`.
    public static func make(_ photo: [UInt16], width: Int, height: Int, settings: NegativeSettings, dpi: Double) -> RGBImage {
        precondition(photo.count == width * height, "photo must be width x height")
        let band = pyRound(settings.outline * dpi)
        if band > 0 {  // the black outline: photo black, so no ink at all
            let wider = width + 2 * band, taller = height + 2 * band
            var padded = [UInt16](repeating: 0, count: wider * taller)
            for y in 0..<height {
                padded.replaceSubrange(((y + band) * wider + band)..<((y + band) * wider + band + width),
                                       with: photo[(y * width)..<((y + 1) * width)])
            }
            return make(padded, width: wider, height: taller,
                        settings: NegativeSettings(colour: settings.colour, mirror: settings.mirror,
                                                   safeEdge: settings.safeEdge, mark: settings.mark, front: settings.front,
                                                   guide: settings.guide, registration: settings.registration,
                                                   label: settings.label, clearTargets: settings.clearTargets), dpi: dpi)
        }
        let colour = colours[settings.colour]!
        var pixels = [UInt16](repeating: 0, count: photo.count * 3)
        for (index, value) in photo.enumerated() {
            let (r, g, b) = inkToRGB(Double(value) / Double(maxValue), colour)
            pixels[index * 3] = r
            pixels[index * 3 + 1] = g
            pixels[index * 3 + 2] = b
        }
        return addSafeEdge(RGBImage(width: width, height: height, pixels: pixels), settings: settings, dpi: dpi)
    }

    /// Surround with the safe edge (in the negative's colour), any darkroom marks and the F;
    /// then mirror if asked.
    public static func addSafeEdge(_ image: RGBImage, settings: NegativeSettings, dpi: Double) -> RGBImage {
        var result = image
        let edge = Int(rint(settings.safeEdge * dpi))
        if edge > 0 {
            let (r, g, b) = inkToRGB(1.0, colours[settings.colour]!)
            let width = image.width + 2 * edge, height = image.height + 2 * edge
            var pixels = [UInt16](repeating: 0, count: width * height * 3)
            for i in 0..<(width * height) {
                pixels[i * 3] = r
                pixels[i * 3 + 1] = g
                pixels[i * 3 + 2] = b
            }
            for y in 0..<image.height {
                let source = y * image.width * 3
                let target = ((y + edge) * width + edge) * 3
                pixels.replaceSubrange(target..<target + image.width * 3,
                                       with: image.pixels[source..<source + image.width * 3])
            }
            if settings.guide || settings.registration {
                let marks = Marks.mask(width: width, height: height, band: edge, dpi: dpi, guide: settings.guide,
                                       registration: settings.registration)
                for (i, on) in marks.enumerated() where on { (pixels[i * 3], pixels[i * 3 + 1], pixels[i * 3 + 2]) = (0, 0, 0) }
                if settings.registration && settings.clearTargets {
                    let clear = UInt16(maxValue)
                    for (i, on) in Marks.targetMask(width: width, height: height, band: edge, dpi: dpi).enumerated() where on {
                        (pixels[i * 3], pixels[i * 3 + 1], pixels[i * 3 + 2]) = (clear, clear, clear)
                    }
                }
            }
            let cell = max(1, edge * 6 / 10 / fGlyph.count)
            /// Cut `glyph` (scaled up by `cell`) clear at (left, top).
            func cut(_ glyph: [[Bool]], left: Int, top: Int) {
                for gy in 0..<(glyph.count * cell) {
                    for gx in 0..<(glyph[0].count * cell) where glyph[gy / cell][gx / cell] {
                        let i = ((top + gy) * width + left + gx) * 3
                        (pixels[i], pixels[i + 1], pixels[i + 2]) = (UInt16(maxValue), UInt16(maxValue), UInt16(maxValue))
                    }
                }
            }
            if settings.label != 0, let left = labelLeft(width: width, edge: edge, cell: cell, label: settings.label),
               7 * cell < edge {
                cut(digitGlyphs[settings.label]!, left: left, top: (edge - 7 * cell) / 2)
            }
            if settings.mark { settings.front.draw(into: &pixels, width: width, height: height, edge: edge, cell: cell) }
            result = RGBImage(width: width, height: height, pixels: pixels)
        }
        if settings.mirror {
            var flipped = result.pixels
            for y in 0..<result.height {
                for x in 0..<result.width {
                    let from = (y * result.width + x) * 3
                    let to = (y * result.width + (result.width - 1 - x)) * 3
                    flipped[to] = result.pixels[from]
                    flipped[to + 1] = result.pixels[from + 1]
                    flipped[to + 2] = result.pixels[from + 2]
                }
            }
            result.pixels = flipped
        }
        return result
    }
}
