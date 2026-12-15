// Layered stacks: a photo in depth, nearer layers printed on films nearer the tissue. Mirrors
// openquad/layering.py bit for bit.
//
// Films further from the tissue print softer: the light spreads through the films between. The
// photo is the background; a nearer layer is a cut-out of the same scene (transparent everywhere
// else, same size). Each layer goes on two films side by side, nearer layers nearest the tissue:
// film 1 the foreground, film 2 the foreground over the background, film 3 the background.

import Foundation

/// A cut-out layer: greyscale (0 black .. 65535 white) and how opaque it is, uncropped.
public struct Layer: Sendable, Equatable {
    public let width: Int
    public let height: Int
    public let grey: [UInt16]
    public let alpha: [UInt16]
    public let name: String

    public init(width: Int, height: Int, grey: [UInt16], alpha: [UInt16], name: String = "") {
        (self.width, self.height, self.grey, self.alpha, self.name) = (width, height, grey, alpha, name)
    }
}

public enum Layering {
    /// Nearer layers, in front of the photo (so up to 4 films).
    public static let maxFront = 2

    /// A cut-out from an image with transparency (PNG, TIFF), kept at its full canvas size.
    public static func load(_ url: URL) throws -> Layer {
        let d = try Photos.decode(url)
        let name = url.lastPathComponent
        let noTransparency = ImageFormatError(
            description: "\(name) has no transparency: save the layer with everything but it transparent")
        guard d.channels == 2 || d.channels == 4 else { throw noTransparency }
        let channels = d.channels, count = d.width * d.height
        let values = d.values.map { Double($0) / d.scale }
        let alphas = (0..<count).map { values[$0 * channels + channels - 1] }
        if alphas.allSatisfy({ $0 >= 1.0 }) { throw noTransparency }
        if !alphas.contains(where: { $0 > 0 }) {
            throw ImageFormatError(description: "\(name): the layer is fully transparent")
        }
        var converted = false
        if channels == 4 {
            var spread = 0.0
            for i in 0..<count {
                let r = values[i * 4], g = values[i * 4 + 1], b = values[i * 4 + 2]
                spread = max(spread, max(r, g, b) - min(r, g, b))
            }
            converted = spread > Photos.greyTolerance
        }
        var grey = [UInt16](repeating: 0, count: count), alpha = [UInt16](repeating: 0, count: count)
        for i in 0..<count {
            var value: Double
            if channels == 4 {
                let r = values[i * 4], g = values[i * 4 + 1], b = values[i * 4 + 2]
                value = converted
                    ? Colour.linearToSRGB(Colour.luminance(Colour.srgbToLinear(r), Colour.srgbToLinear(g), Colour.srgbToLinear(b)))
                    : (r + g + b) / 3
            } else {
                value = values[i * 2]
            }
            let a = alphas[i]
            if d.premultiplied { value = a > 0 ? value / a : 0.0 }
            if d.minIsWhite { value = 1.0 - value }
            grey[i] = UInt16(rint(min(max(value, 0.0), 1.0) * Double(maxValue)))
            alpha[i] = UInt16(rint(min(max(a, 0.0), 1.0) * Double(maxValue)))
        }
        return Layer(width: d.width, height: d.height, grey: grey, alpha: alpha, name: name)
    }

    /// Films for the photo and `fronts` nearer layers: each layer on two, side by side.
    public static func filmCount(_ fronts: Int) -> Int { fronts + 2 }

    /// The greyscale image film `film` is made from (light where it carries ink, black where
    /// clear): the layers it carries, each where it shows (nearer ones cover those behind).
    public static func image(background: [UInt16], fronts: [Layer], film: Int) throws -> [UInt16] {
        let count = filmCount(fronts.count)
        guard (0..<count).contains(film) else { throw BuildError(description: "there is no film \(film + 1) of \(count)") }
        for front in fronts where front.grey.count != background.count {
            throw BuildError(description: "\(front.name.isEmpty ? "a layer" : front.name) doesn't match the photo's size")
        }
        let top = Double(maxValue)
        return (0..<background.count).map { i in
            var showing = 1.0, value = 0.0
            for k in 0...fronts.count {
                let (alpha, grey) = k < fronts.count
                    ? (Double(fronts[k].alpha[i]) / top, Double(fronts[k].grey[i]) / top)
                    : (1.0, Double(background[i]) / top)
                let weight = alpha * showing
                if film == k || film == k + 1 { value = value + weight * grey }
                showing = showing * (1.0 - alpha)
            }
            return UInt16(rint(min(max(value, 0.0), 1.0) * top))
        }
    }

    static func names(_ fronts: [Layer], photo: String) -> [String] {
        fronts.enumerated().map { $1.name.isEmpty ? "layer \($0 + 1)" : $1.name } + [photo]
    }

    /// e.g. "2 layers on 3 negatives: man.png on 1-2, the photo on 2-3".
    public static func describe(_ fronts: [Layer], photo: String = "the photo") -> String {
        let all = names(fronts, photo: photo)
        let parts = all.enumerated().map { "\($1) on \($0 + 1)-\($0 + 2)" }
        return "\(all.count) layers on \(filmCount(fronts.count)) negatives: \(parts.joined(separator: ", "))"
    }

    /// What film `film` carries, e.g. "man.png and the photo".
    public static func filmContents(_ fronts: [Layer], film: Int, photo: String = "the photo") -> String {
        let all = names(fronts, photo: photo)
        return [film - 1, film].filter { all.indices.contains($0) }.map { all[$0] }.joined(separator: " and ")
    }
}
