// The ⓘ beside a control: its explanation, shown when asked for rather than always.

import SwiftUI

/// An ⓘ that opens a note about the control it is beside.
struct InfoButton: View {
    /// What it explains (for VoiceOver).
    let about: String
    let note: String
    @State private var shown = false

    var body: some View {
        Button { shown.toggle() } label: { Image(systemName: "info.circle") }
            .buttonStyle(.borderless)
            .foregroundStyle(.secondary)
            .help("About \(about)")
            .accessibilityLabel("About \(about)")
            .popover(isPresented: $shown, arrowEdge: .trailing) {
                Text(note)
                    .font(.callout)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(width: 280, alignment: .leading)
                    .padding(12)
            }
    }
}

/// A control's label with an ⓘ after it.
struct Noted: View {
    let title: String
    let note: String

    init(_ title: String, _ note: String) {
        self.title = title
        self.note = note
    }

    var body: some View {
        HStack(spacing: 4) {
            Text(title)
            InfoButton(about: title, note: note)
        }
    }
}
