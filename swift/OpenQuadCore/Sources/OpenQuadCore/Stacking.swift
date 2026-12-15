// Stacked negatives: one photo printed as several negatives, sandwiched for one exposure so
// their densities add. Mirrors openquad/stacking.py bit for bit (except its test sheet).
//
// Each negative has its own place on the density scale. Tone positions run 0 (paper white,
// where the negative is thickest) to 1 (full black, clear film): a negative prints at its full
// strength up to its `full` position, thins out across its range, and is clear film from its
// `clear` position on. Duplicates all run 0 to 1; a highlight boost is one whole negative and
// others that stop part way; a split gives each its own part of the scale, end to end.

import Foundation

/// Where one negative of a stack prints.
public struct StackedNegative: Sendable, Equatable {
    public let full: Double
    public let clear: Double
    /// How much ink it carries at its thickest, over 0 to 1.
    public let strength: Double

    public init(full: Double = 0, clear: Double = 1, strength: Double = 1) throws {
        guard full >= 0, full < clear, clear <= 1 else {
            throw BuildError(description: "a stacked negative must run from a lighter tone to a darker one")
        }
        guard strength > 0, strength <= 1 else {
            throw BuildError(description: "a stacked negative's strength must be over 0 and up to 100%")
        }
        self.full = full
        self.clear = clear
        self.strength = strength
    }
}

/// One negative's range counted in steps, as the app shows and saves it.
public struct StackRange: Sendable, Equatable, Codable {
    /// Full density up to this step.
    public var full: Int
    /// Clear film from this step on.
    public var clear: Int
    /// Percent of full ink, 1-100.
    public var strength: Int

    public init(full: Int, clear: Int, strength: Int = 100) {
        self.full = full
        self.clear = clear
        self.strength = strength
    }
}

public enum StackArrangement: String, CaseIterable, Sendable {
    case duplicates, boost, split

    /// Each negative's range in a ready-made stack of `count` on a scale of `steps`.
    public func ranges(count: Int, steps: Int) -> [StackRange] {
        let at = { (k: Int) in Int((Double(steps * k) / Double(count) + 0.5).rounded(.down)) }
        return (0..<count).map { k in
            switch self {
            case .duplicates: StackRange(full: 0, clear: steps)
            case .boost: StackRange(full: 0, clear: at(count - k))
            case .split: StackRange(full: at(k), clear: at(k + 1))
            }
        }
    }
}

public struct StackPlan: Sendable, Equatable {
    public static let maxNegatives = 4
    /// How to lay a two-film stack printed face to face (film 2 mirrored), ink to ink.
    public static let faceToFace =
        "Lay film 2 on the tissue ink side up and film 1 on it ink side down, targets lined up."
    public static let defaultBlend = 2.0

    /// The first is the one nearest the paper.
    public let negatives: [StackedNegative]
    /// Width of tone over which a negative's ends are rounded off.
    public let blend: Double
    /// Only how the plan is shown: the scale its ranges are counted on.
    public let steps: Int

    public init(negatives: [StackedNegative], blend: Double = 0, steps: Int = SeparationPlan.defaultSteps) throws {
        guard (2...Self.maxNegatives).contains(negatives.count) else {
            throw BuildError(description: "a stack has 2-\(Self.maxNegatives) negatives, got \(negatives.count)")
        }
        guard steps >= 2 else { throw BuildError(description: "the step scale needs at least 2 steps, got \(steps)") }
        guard blend >= 0, blend <= 1 else { throw BuildError(description: "the blend can be up to \(steps) steps") }
        self.negatives = negatives
        self.blend = blend
        self.steps = steps
    }

    /// Ranges and blend counted in steps of a `steps`-step scale.
    public static func fromSteps(_ ranges: [StackRange], steps: Int, blend: Double = 0) throws -> StackPlan {
        guard steps >= 2 else { throw BuildError(description: "the step scale needs at least 2 steps, got \(steps)") }
        return try StackPlan(negatives: ranges.map {
            try StackedNegative(full: Double($0.full) / Double(steps), clear: Double($0.clear) / Double(steps),
                                strength: Double($0.strength) / 100)
        }, blend: blend / Double(steps), steps: steps)
    }

    public var count: Int { negatives.count }

    /// e.g. "2 negatives: steps 0-30, 0-15 at 80% (of 30), blend 2 steps".
    public func describe() -> String {
        let g = SeparationPlan.g, scale = Double(steps)
        let parts = negatives.map { n in
            "\(g(n.full * scale))-\(g(n.clear * scale))" + (n.strength < 1 ? " at \(g(n.strength * 100))%" : "")
        }
        let amount = g(blend * scale)
        let end = blend != 0 ? ", blend \(amount) step\(amount == "1" ? "" : "s")" : ""
        return "\(count) negatives: steps \(parts.joined(separator: ", ")) (of \(steps))\(end)"
    }

    /// How much ink negative `layer` carries at a tone position, 0 (clear) to 1 (full).
    public func ink(_ layer: Int, at position: Double) -> Double {
        precondition((0..<count).contains(layer), "negative \(layer + 1) of \(count) doesn't exist")
        let n = negatives[layer]
        let width = n.clear - n.full
        let first = n.full == 0, last = n.clear == 1
        var u = (position - n.full) / width
        // Rounding a corner spreads it both ways, so it can't be wider than the room there is.
        var blend = min(self.blend, width)
        if !first { blend = min(blend, 2.0 * n.full) }
        if !last { blend = min(blend, 2.0 * (1.0 - n.clear)) }
        if blend > 0 {
            let h = blend / (2.0 * width)
            u = (SeparationPlan.antiderivative(u + h, first: first, last: last)
                - SeparationPlan.antiderivative(u - h, first: first, last: last)) / (2.0 * h)
        }
        return n.strength * (1.0 - min(max(u, 0.0), 1.0))
    }

    /// The whole stack's ink at a tone position, in full films (2 = two full films).
    public func totalInk(at position: Double) -> Double {
        (0..<count).reduce(0) { $0 + ink($1, at: position) }
    }

    /// Photo pixel (0 black .. 65535 white) -> the pixel negative `layer` is made from.
    public func lut(_ layer: Int) -> [UInt16] {
        (0...maxValue).map { pixel in
            UInt16(rint(ink(layer, at: 1.0 - Double(pixel) / Double(maxValue)) * Double(maxValue)))
        }
    }

    /// The greyscale image negative `layer` is made from: light where it carries ink.
    public func image(_ photo: [UInt16], layer: Int) -> [UInt16] {
        let lut = lut(layer)
        return photo.map { lut[Int($0)] }
    }
}
