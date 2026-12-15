// Controls shared by the Print and Negative tabs and the calibration wizards: darkroom
// marks (a black guide line and registration marks, which show under a red safelight)
// and a test sheet's preferred size.

import OpenQuadCore
import SwiftUI

/// The two darkroom-mark checkboxes, with what they do.
struct DarkroomMarks: View {
    let guide: Bool
    let registration: Bool
    /// On a negative they go in the safe edge; on a print, in a white border round it.
    let negative: Bool
    let units: LengthUnit
    let setGuide: (Bool) -> Void
    let setRegistration: (Bool) -> Void

    var body: some View {
        Toggle(isOn: Binding(get: { guide }, set: setGuide)) { Noted("Guide line in black", note) }
        Toggle("Registration marks", isOn: Binding(get: { registration }, set: setRegistration))
    }

    private var note: String {
        negative
            ? "The guide line and registration marks are in black ink in the safe edge, so you can see where the image is "
                + "under a red safelight (red and orange negatives all but vanish there). Black blocks UV like the safe "
                + "edge, so the marks don't print."
            : "The guide line and registration marks are in black in a \(units.length(Marks.printBorder)) white border round "
                + "the print, for lining it up in the darkroom. The border counts towards the print's size."
    }
}

/// A test sheet's preferred size: its own, or enlarged or shrunk to fit within W x H.
struct SheetSize: View {
    let size: (Double, Double)?
    let units: LengthUnit
    let set: ((Double, Double)?) -> Void

    /// What a set size starts at.
    static let usual = (8.0, 10.0)

    var body: some View {
        // Only real sizes: a width or height of 0 (or less) is ignored.
        let set = { (size: (Double, Double)?) in if size.map({ $0.0 > 0 && $0.1 > 0 }) ?? true { self.set(size) } }
        Picker("Size", selection: Binding(get: { size != nil }, set: { set($0 ? Self.usual : nil) })) {
            Text("Standard").tag(false)
            Text("Fit within a set size").tag(true)
        }
        if let size {
            LabeledContent("Fit within") {
                HStack(spacing: 6) {
                    TextField("Width", value: Binding(get: { units.fromInches(size.0) }, set: { set((units.toInches($0), size.1)) }),
                              format: .number.precision(.fractionLength(0...2)))
                        .frame(width: 56)
                        .multilineTextAlignment(.trailing)
                    Text("×")
                    TextField("Height", value: Binding(get: { units.fromInches(size.1) }, set: { set((size.0, units.toInches($0))) }),
                              format: .number.precision(.fractionLength(0...2)))
                        .frame(width: 56)
                        .multilineTextAlignment(.trailing)
                    Text(units.rawValue)
                    Menu("Sizes") {
                        ForEach(ContentView.setSizes(units), id: \.0) { w, h in
                            Button(String(format: "%g × %g %@", w, h, units.rawValue)) { set((units.toInches(w), units.toInches(h))) }
                        }
                    }
                    .fixedSize()
                }
                .labelsHidden()
            }
            Text("The sheet grows or shrinks to fit (turned to match), safe edge included, and never goes past the page's "
                 + "margins. The patches keep their shape, so the scan reads the same.")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
    }
}

/// A small picture of a sheet as it will print, with its size.
struct SheetPreview: View {
    let image: RGBImage?
    /// Pixels per inch of `image`.
    let ppi: Double
    let units: LengthUnit
    let title: String

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.headline)
            if let image, let picture = image.cgImage(eightBit: true) {
                Image(decorative: picture, scale: 1)
                    .resizable()
                    .interpolation(.medium)
                    .aspectRatio(contentMode: .fit)
                    .frame(maxHeight: 360, alignment: .topLeading)
                    .overlay(Rectangle().stroke(.separator))
                Text("\(units.size(Double(image.width) / ppi, Double(image.height) / ppi)) on film")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            } else {
                Text("Choose 1 to 5 colours to see the page.")
                    .font(.callout)
                    .foregroundStyle(.secondary)
            }
        }
    }
}

/// The front mark on one row: what it is, and Customise… for the rest.
struct FrontMarkRow: View {
    let mark: FrontMark
    let negativeColour: String
    let set: (FrontMark) -> Void
    @State private var customising = false

    static func kindName(_ mark: FrontMark) -> String {
        mark.kind == "double" ? "double F" : mark.kind == "custom" && !mark.text.isEmpty ? "mark \(mark.text)" : "F"
    }

    private var summary: String {
        if mark.kind == "double" { return "Double F" }
        let letter = mark.kind == "custom" && !mark.text.isEmpty ? mark.text : "F"
        let colour = mark.colour == "white" ? "clear" : mark.colour == "both" ? "black in a clear \(mark.shape)" : "black"
        return "\(letter), \(mark.corner.replacingOccurrences(of: "-", with: " ")), \(colour)"
    }

    var body: some View {
        LabeledContent("Front mark") {
            HStack {
                Text(summary).lineLimit(1).truncationMode(.tail)
                Button("Customise…") { customising = true }
                    .popover(isPresented: $customising, arrowEdge: .trailing) {
                        Form { FrontMarkControls(mark: mark, negativeColour: negativeColour, set: set) }
                            .controlSize(.small)
                            .multilineTextAlignment(.leading)  // not the row's
                            .formStyle(.grouped)
                            .frame(width: 340, height: 250)
                    }
            }
        }
    }
}

/// The negative's front indication mark: which mark, its corner, its colour and the shape
/// behind it, or up to two characters of your own.
struct FrontMarkControls: View {
    let mark: FrontMark
    let negativeColour: String
    let set: (FrontMark) -> Void

    static let kindLabels = [("f", "F"), ("double", "Double front indicator"), ("custom", "Custom indicator")]
    static let cornerLabels = [("top-left", "Top left"), ("top-right", "Top right"), ("bottom-left", "Bottom left"),
                               ("bottom-right", "Bottom right")]
    static let colourLabels = [("white", "White (cut clear)"), ("black", "Black"), ("both", "Both")]
    static let shapeLabels = [("square", "Square"), ("circle", "Circle"), ("triangle", "Triangle")]

    private func binding(_ path: WritableKeyPath<FrontMark, String>) -> Binding<String> {
        Binding(get: { mark[keyPath: path] }, set: { value in
            var changed = mark
            changed[keyPath: path] = value
            set(FrontMark(kind: changed.kind, corner: changed.corner, colour: changed.colour, shape: changed.shape,
                          text: changed.text))
        })
    }

    var body: some View {
        Picker("Front Indication Mark", selection: binding(\.kind)) {
            ForEach(Self.kindLabels, id: \.0) { Text($0.1).tag($0.0) }
        }
        if mark.kind == "custom" {
            TextField("Indicator", text: binding(\.text), prompt: Text("1–2 characters"))
                .help("Type or paste up to two characters, emoji too")
        }
        if mark.kind == "double" {
            Text("An F top left cut clear, so it prints, and an F bottom left in black, which shows on the film under a "
                 + "red safelight.")
                .font(.caption)
                .foregroundStyle(.secondary)
        } else {
            Picker("Corner", selection: binding(\.corner)) {
                ForEach(Self.cornerLabels, id: \.0) { Text($0.1).tag($0.0) }
            }
            Picker("Colour", selection: binding(\.colour)) {
                ForEach(Self.colourLabels, id: \.0) { Text($0.1).tag($0.0) }
            }
            if mark.colour == "both" {
                Picker("Shape", selection: binding(\.shape)) {
                    ForEach(Self.shapeLabels, id: \.0) { Text($0.1).tag($0.0) }
                }
            }
            Text(note)
                .font(.caption)
                .foregroundStyle(.secondary)
        }
    }

    private var note: String {
        var text = switch mark.colour {
        case "black": "In black ink: it shows on the film under a red safelight but doesn't print."
        case "both": "A clear \(mark.shape) that prints, with the mark in black inside it, readable on the film under a "
            + "red safelight."
        default: "Cut clear: it prints, and reads correctly in the contact print when the mirror setting is right."
        }
        if mark.colour != "white" && negativeColour == "black" { text += " On a black negative black marks don't show." }
        if mark.kind == "custom" && mark.customText == nil { text += " Type a mark; until then the F is used." }
        return text
    }
}
