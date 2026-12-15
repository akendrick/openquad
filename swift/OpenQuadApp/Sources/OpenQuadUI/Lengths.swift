// Lengths in the app's chosen unit (Settings: inches or millimetres). The model always
// keeps inches; these views convert for showing and typing.

import OpenQuadCore
import SwiftUI

/// A length kept in inches, shown, typed and stepped in `units`; typed values are kept in `range`.
struct LengthStepper: View {
    let title: String
    let inches: Double
    /// Allowed values, in inches.
    let range: ClosedRange<Double>
    let inchStep: Double
    let mmStep: Double
    let units: LengthUnit
    let set: (Double) -> Void

    var body: some View {
        let step = units == .millimetres ? mmStep : inchStep
        let limits = units.fromInches(range.lowerBound)...units.fromInches(range.upperBound)
        LabeledContent(title) {
            HStack(spacing: 4) {
                TextField(title, value: Binding(get: { units.fromInches(inches) },
                                                set: { set(min(max(units.toInches($0), range.lowerBound), range.upperBound)) }),
                          format: .number.precision(.fractionLength(0...2)))
                    .labelsHidden()
                    .frame(width: 56)
                    .multilineTextAlignment(.trailing)
                Text(units.rawValue)
                Stepper(title, value: Binding(get: { units.fromInches(inches) },
                                              set: { set(units.toInches(($0 / step).rounded() * step)) }),
                        in: limits, step: step)
                    .labelsHidden()
                    .controlSize(.regular)  // see StepRow
            }
        }
    }
}

/// A stepper on a row of a form. A small stepper in a grouped form is laid out 2 points wide on
/// macOS 27, so its arrows can't be seen or clicked: the arrows are always regular size.
struct StepRow<Value: Strideable, Label: View>: View {
    let value: Binding<Value>
    let range: ClosedRange<Value>
    let step: Value.Stride
    let label: Label

    init(value: Binding<Value>, in range: ClosedRange<Value>, step: Value.Stride = 1, @ViewBuilder label: () -> Label) {
        (self.value, self.range, self.step, self.label) = (value, range, step, label())
    }

    var body: some View {
        LabeledContent {
            Stepper(value: value, in: range, step: step) { label }
                .labelsHidden()
                .controlSize(.regular)
        } label: {
            label
        }
    }
}

extension StepRow where Label == Text {
    init(_ title: String, value: Binding<Value>, in range: ClosedRange<Value>, step: Value.Stride = 1) {
        self.init(value: value, in: range, step: step) { Text(title) }
    }
}

/// The app's settings window (OpenQuad > Settings…).
public struct SettingsView: View {
    @Bindable var root: AppRoot

    public init(root: AppRoot) { self.root = root }

    public var body: some View {
        Form {
            Picker("Lengths in", selection: Binding(get: { root.printModel.units }, set: { root.setUnits($0) })) {
                Text("Inches").tag(LengthUnit.inches)
                Text("Millimetres").tag(LengthUnit.millimetres)
            }
            .pickerStyle(.segmented)
            Text("Safe edge, black outline, set sizes and print sizes are shown and typed in this unit.")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
        .formStyle(.grouped)
        .frame(width: 420)
        .fixedSize()
    }
}
