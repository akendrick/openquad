// The window's pages: Print, Negative, Contact Sheet, Printer Calibration and Process
// Calibration, the last two sharing one Calibrate tab. Each keeps its own work while you use
// the others (calibrate one printer, print on another, refine a process), and results are
// handed between them.

import AppKit
import OpenQuadCore
import SwiftUI

public enum AppTab: String, CaseIterable, Identifiable, Sendable {
    case print
    case negative
    case contactSheet = "contact-sheet"
    case printerCalibration = "printer-calibration"
    case processCalibration = "process-calibration"

    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .print: "Print"
        case .negative: "Negative"
        case .contactSheet: "Contact Sheet"
        case .printerCalibration: "Printer Calibration"
        case .processCalibration: "Process Calibration"
        }
    }

    public var symbol: String {
        switch self {
        case .print: "printer"
        case .negative: "film"
        case .contactSheet: "square.grid.3x3"
        case .printerCalibration: "slider.horizontal.3"
        case .processCalibration: "chart.line.uptrend.xyaxis"
        }
    }

    /// One of the two pages of the Calibrate tab.
    public var calibrates: Bool { self == .printerCalibration || self == .processCalibration }

    /// ⌘1 to ⌘5.
    public var shortcut: KeyEquivalent { KeyEquivalent(Character(String((Self.allCases.firstIndex(of: self) ?? 0) + 1))) }
}

/// What can be kept for next time: each tab's photo and the contact sheet.
public struct Workspace: Codable, Equatable, Sendable {
    public var printPhoto: String?
    public var negativePhoto: String?
    public var sheetPhotos: [String] = []
    public var sheetLandscape = false
    public var sheetBackground = "black"
    public var sheetCrop = false
    public var sheetWedge = false
    public var sheetLabels = false
    public var sheetGap = 0.15

    public var isEmpty: Bool { printPhoto == nil && negativePhoto == nil && sheetPhotos.isEmpty }
}

@MainActor
@Observable
public final class AppRoot {
    public var tab: AppTab {
        didSet {
            UserDefaults.standard.set(tab.rawValue, forKey: Self.tabKey)
            if tab.calibrates { calibrationTab = tab }
            arrived(at: tab)
        }
    }
    /// What the Calibrate tab opens at: the printer or the process, whichever was there last.
    public private(set) var calibrationTab = AppTab.printerCalibration
    public let printModel: AppModel
    public let negativeModel: AppModel
    public let contactSheet: ContactSheetModel
    /// The calibration runs, made when their tab is first opened.
    public private(set) var calibration: CalibrationWizardModel?
    public private(set) var process: ProcessWizardModel?
    public private(set) var blocking: BlockingTestModel?
    /// Process Calibration's two steps: the blocking colour, then the curve.
    public enum ProcessStep: String, CaseIterable, Sendable {
        case blocking = "1. Blocking colour"
        case curve = "2. Process curve"
    }
    public var processStep = ProcessStep.blocking
    /// Process Calibration guided one step at a time, or every control at once. Remembered.
    public enum ProcessMode: String, CaseIterable, Sendable {
        case wizard = "Calibration Wizard"
        case advanced = "Advanced"
    }
    public var processMode: ProcessMode {
        didSet { UserDefaults.standard.set(processMode.rawValue, forKey: Self.processModeKey) }
    }
    /// What a hand-off between tabs just changed, shown under the tab bar.
    public var notice: String?
    /// Ask on quit whether to keep the photos for next time (off for snapshots and tests).
    public var askOnQuit = true

    static let tabKey = "selectedTab"
    static let processModeKey = "processMode"
    let workspaceURL: URL

    public init(settingsURL: URL = AppSettings.defaultURL(), libraryFolder: URL? = nil, setupsFolder: URL? = nil,
                tab: AppTab? = nil, restoreWorkspace: Bool = true) {
        printModel = AppModel(settingsURL: settingsURL, libraryFolder: libraryFolder, setupsFolder: setupsFolder, role: .print)
        negativeModel = AppModel(settingsURL: settingsURL, libraryFolder: libraryFolder, setupsFolder: setupsFolder,
                                 role: .negative)
        contactSheet = ContactSheetModel(room: printModel.printableRoom, units: printModel.units,
                                         folder: printModel.contactSheetFolder)
        workspaceURL = settingsURL.deletingLastPathComponent().appendingPathComponent("workspace.json")
        self.tab = tab ?? UserDefaults.standard.string(forKey: Self.tabKey).flatMap(AppTab.init(rawValue:)) ?? .print
        processMode = UserDefaults.standard.string(forKey: Self.processModeKey).flatMap(ProcessMode.init(rawValue:)) ?? .wizard
        if self.tab.calibrates { calibrationTab = self.tab }
        if restoreWorkspace { restore() }
        arrived(at: self.tab)
        // The printer calibration can open before the printers are looked up.
        printModel.printersLoaded = { [weak self] in self?.calibration?.offerPrinters($0) }
    }

    public func show(_ tab: AppTab) { self.tab = tab }

    /// Lengths in inches or millimetres, everywhere.
    public func setUnits(_ units: LengthUnit) {
        printModel.setUnits(units)
        negativeModel.followUnits()
        contactSheet.units = units
        blocking?.units = units
        process?.units = units
    }

    /// Bring a tab up to date with the others when it is shown.
    func arrived(at tab: AppTab) {
        switch tab {
        case .print: printModel.followUnits()
        case .negative: negativeModel.followUnits()
        case .contactSheet:
            contactSheet.units = printModel.units
            contactSheet.setRooms(print: printModel.printableRoom, negative: negativeModel.printableRoom)
        case .printerCalibration:
            if calibration == nil { calibration = printModel.calibrationWizard() }
            // A colour print in the Print tab: calibrate colour (until a run is started).
            if let wizard = calibration, !wizard.started { wizard.kind = printModel.session.printsColour ? .colour : .blackAndWhite }
        case .processCalibration:
            if blocking == nil { blocking = negativeModel.blockingTest() }
            if process == nil { process = negativeModel.processWizard() }
            // Test sheets print on the Negative tab's paper (a run already started keeps its own).
            blocking?.paper = negativeModel.session.paper
            if process?.started == false { process?.paper = negativeModel.session.paper }
        }
    }

    /// Start a fresh printer calibration (for the Print tab's printer and paper).
    public func newCalibration() { calibration = printModel.calibrationWizard() }

    /// Start a fresh process calibration and blocking test.
    public func newProcess() {
        blocking = negativeModel.blockingTest()
        process = negativeModel.processWizard()
        processStep = .blocking
    }

    // MARK: hand-offs between tabs

    /// A finished colour calibration: the Print tab's colour prints go through its profile
    /// when it prints on that printer.
    public func useColourProfile(_ path: URL, scannerHost: String) {
        printModel.refreshLibrary()
        let entry = printModel.library.colourProfile(path)
        let label = entry?.label ?? path.lastPathComponent
        if let printer = entry?.printer, let current = printModel.session.printer, current != printer {
            notice = "Saved \(label). The Print tab prints on \(LibraryEntry.printerName(current)); "
                + "choose \(LibraryEntry.printerName(printer)) there to use it."
        } else {
            printModel.finishColourProfile(path, scannerHost: scannerHost)
            notice = "Colour prints in the Print tab now go through \(label)."
        }
        tab = .print
    }

    /// A finished printer calibration: used in the Print tab when it prints on that printer
    /// (negatives are shaped by their process curve instead).
    public func useCalibration(_ path: URL, scannerHost: String) {
        if path.pathExtension.lowercased() == "icc" {
            useColourProfile(path, scannerHost: scannerHost)
            return
        }
        let entry = CalibrationLibrary.entry(path)
        let label = entry?.label ?? path.lastPathComponent
        if let printer = entry?.printer, let current = printModel.session.printer, current != printer {
            printModel.refreshLibrary()
            notice = "Saved \(label). The Print tab prints on \(LibraryEntry.printerName(current)); "
                + "choose \(LibraryEntry.printerName(printer)) there to use it."
        } else {
            printModel.finishCalibration(path, scannerHost: scannerHost)
            notice = "The Print tab now uses \(label)."
        }
        tab = .print
    }

    /// The blocking test's best colour: used for negatives, and the colour the process
    /// curve is calibrated in.
    public func useBlockingColour(_ colour: String, scannerHost: String) {
        negativeModel.useBlockingColour(colour, scannerHost: scannerHost)
        if let process {
            if !process.started {
                process.colours = [colour]
                process.useColour = colour
            } else if process.run?.colours.contains(colour) == true {
                process.useColour = colour
            }  // a run already started in other colours keeps them (New Run… starts one in this colour)
        }
        processStep = .curve
        notice = "Negatives now print in \(colour). Next: calibrate the process curve in \(colour)."
    }

    /// Skip the blocking test: calibrate the curve in the colour the Negative tab already uses.
    public func skipBlocking() {
        let colour = negativeModel.session.negativeColour
        if let process, !process.started {
            process.colours = [colour]
            process.useColour = colour
        }
        processStep = .curve
    }

    /// A finished process curve: used in the Negative tab, with an offer to save a setup.
    public func useProcess(_ path: URL, scannerHost: String) {
        negativeModel.finishProcess(path, scannerHost: scannerHost)
        negativeModel.setupOffer = "Using the new curve \(path.lastPathComponent). Save it as a setup to switch back to it later?"
        notice = "The Negative tab now uses \(path.lastPathComponent)."
        tab = .negative
    }

    /// A made contact sheet, opened in the Print or Negative tab.
    public func useContactSheet(_ url: URL, for role: TabRole) {
        (role == .negative ? negativeModel : printModel).useContactSheet(url)
        notice = "The contact sheet is open in the \(role == .negative ? "Negative" : "Print") tab."
        tab = role == .negative ? .negative : .print
    }

    // MARK: keeping work for next time

    /// What would be kept now.
    public var workspace: Workspace {
        var kept = Workspace()
        kept.printPhoto = printModel.session.source?.path
        kept.negativePhoto = negativeModel.session.source?.path
        kept.sheetPhotos = contactSheet.entries.map(\.url.path)
        kept.sheetLandscape = contactSheet.landscape
        kept.sheetBackground = contactSheet.layout.background.rawValue
        kept.sheetCrop = contactSheet.layout.crop
        kept.sheetWedge = contactSheet.layout.wedge
        kept.sheetLabels = contactSheet.layout.labels
        kept.sheetGap = contactSheet.layout.gap
        return kept
    }

    public func keepWorkspace() throws {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        try FileManager.default.createDirectory(at: workspaceURL.deletingLastPathComponent(), withIntermediateDirectories: true)
        try encoder.encode(workspace).write(to: workspaceURL, options: .atomic)
    }

    public func forgetWorkspace() { try? FileManager.default.removeItem(at: workspaceURL) }

    /// Reopen kept work (once: it is asked about again at the next quit).
    func restore() {
        guard let data = try? Data(contentsOf: workspaceURL),
              let kept = try? JSONDecoder().decode(Workspace.self, from: data) else { return }
        forgetWorkspace()
        let exists = { (path: String) in FileManager.default.fileExists(atPath: path) }
        if let path = kept.printPhoto, exists(path) { printModel.openPhoto(URL(fileURLWithPath: path)) }
        if let path = kept.negativePhoto, exists(path) { negativeModel.openPhoto(URL(fileURLWithPath: path)) }
        contactSheet.setLandscape(kept.sheetLandscape)
        contactSheet.update {
            $0.background = SheetLayout.Background(rawValue: kept.sheetBackground) ?? .black
            $0.crop = kept.sheetCrop
            $0.wedge = kept.sheetWedge
            $0.labels = kept.sheetLabels
            $0.gap = min(max(kept.sheetGap, 0), 1)
        }
        contactSheet.add(kept.sheetPhotos.filter(exists).map { URL(fileURLWithPath: $0) })
    }

    /// On quit: if there is work open, ask whether to keep it. False cancels the quit.
    public func confirmQuit() -> Bool {
        guard askOnQuit, !workspace.isEmpty else {
            forgetWorkspace()
            return true
        }
        let alert = NSAlert()
        alert.messageText = "Keep your photos for next time?"
        alert.informativeText = "OpenQuad can reopen the photos in Print and Negative and the contact sheet's photos "
            + "the next time it starts, so you can carry on where you left off."
        alert.addButton(withTitle: "Keep for Next Time")
        alert.addButton(withTitle: "Start Fresh")
        alert.addButton(withTitle: "Cancel")
        switch alert.runModal() {
        case .alertFirstButtonReturn:
            try? keepWorkspace()
            return true
        case .alertSecondButtonReturn:
            forgetWorkspace()
            return true
        default:
            return false
        }
    }
}

/// The window: the tab bar in the toolbar and the chosen tab's page.
public struct RootView: View {
    @Bindable var root: AppRoot
    @State private var showGuide = false
    @AppStorage("guideSeen") private var guideSeen = 0
    /// The walkthroughs beside the tab: open or not (remembered), and which one each tab shows.
    @State private var walkthroughsShown: Bool
    @State private var walkthroughChoice: [AppTab: Int] = [:]
    let guideOnLaunch: Bool
    let walkthrough: Int?

    /// `walkthrough`: open the walkthroughs at that one for the first tab (for snapshots).
    public init(root: AppRoot, guideOnLaunch: Bool = true, walkthrough: Int? = nil) {
        self.root = root
        self.guideOnLaunch = guideOnLaunch
        self.walkthrough = walkthrough
        _walkthroughsShown = State(initialValue: walkthrough != nil || UserDefaults.standard.bool(forKey: "walkthroughsShown"))
    }

    public var body: some View {
        VStack(spacing: 0) {
            if let notice = root.notice {
                HStack {
                    Image(systemName: "checkmark.circle").foregroundStyle(.green)
                    Text(notice).font(.callout)
                    Spacer()
                    Button { root.notice = nil } label: { Image(systemName: "xmark") }
                        .buttonStyle(.borderless)
                        .accessibilityLabel("Dismiss")
                        .help("Dismiss")
                }
                .padding(.horizontal)
                .padding(.vertical, 6)
                .background(Color.green.opacity(0.08))
                Divider()
            }
            HStack(spacing: 0) {
                page
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                if walkthroughsShown {  // the tab's walkthroughs, beside it
                    Divider()
                    TabWalkthroughsView(tab: root.tab, selection: $walkthroughChoice)
                        .frame(width: 330)
                        .frame(maxHeight: .infinity)
                        .background(.background)
                        .transition(.move(edge: .trailing))
                }
            }
            .animation(.default, value: walkthroughsShown)
        }
        .frame(minWidth: walkthroughsShown ? 1100 : 900, minHeight: 620)
        .toolbar {
            ToolbarItem(placement: .principal) { TabBar(selection: $root.tab, calibration: root.calibrationTab) }
            ToolbarItem(placement: .primaryAction) {
                Button { walkthroughsShown.toggle() } label: { Label("Walkthroughs", systemImage: "questionmark.circle") }
                    .help(walkthroughsShown ? "Hide the walkthroughs" : "Step-by-step walkthroughs for this tab, beside it")
            }
        }
        .navigationTitle("")
        .sheet(isPresented: $showGuide) { GuideView { guideSeen = GuideView.version } }
        .onReceive(NotificationCenter.default.publisher(for: GuideView.showNotification)) { _ in showGuide = true }
        .onReceive(NotificationCenter.default.publisher(for: GuideView.showWalkthroughsNotification)) { _ in
            walkthroughsShown = true
        }
        .onChange(of: walkthroughsShown) { _, shown in
            if walkthrough == nil { UserDefaults.standard.set(shown, forKey: "walkthroughsShown") }  // not snapshots
        }
        .onAppear {
            if guideOnLaunch && guideSeen < GuideView.version { showGuide = true }  // first launch: the intro
            if let walkthrough { walkthroughChoice[root.tab] = walkthrough }
            root.printModel.loadPrinters()  // whichever tab opens first, the wizards get the printers too
        }
    }

    @ViewBuilder private var page: some View {
        switch root.tab {
        case .print:
            ContentView(model: root.printModel, goTo: root.show).id(AppTab.print)
        case .negative:
            ContentView(model: root.negativeModel, goTo: root.show).id(AppTab.negative)
        case .contactSheet:
            ContactSheetView(model: root.contactSheet) { url, role in root.useContactSheet(url, for: role) }
        case .printerCalibration:
            VStack(spacing: 0) {
                calibrateBar { EmptyView() }
                if let wizard = root.calibration {
                    CalibrationWizardView(model: wizard) { root.useCalibration($0, scannerHost: wizard.scannerHost) }
                        .id(ObjectIdentifier(wizard))
                }
            }
            .toolbar {
                ToolbarItem { Button("New Calibration", action: root.newCalibration).help("Start again for the Print tab's printer and paper") }
            }
        case .processCalibration:
            VStack(spacing: 0) {
                calibrateBar {
                    if root.processMode == .advanced {
                        Picker("Step", selection: $root.processStep) {
                            ForEach(AppRoot.ProcessStep.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                        }
                        .pickerStyle(.segmented)
                        .labelsHidden()
                        .fixedSize()
                    }
                    Spacer()
                    Picker("Mode", selection: $root.processMode) {
                        ForEach(AppRoot.ProcessMode.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                    }
                    .fixedSize()
                    .labelsHidden()
                    .help("The Calibration Wizard takes you through one step at a time; Advanced shows every setting")
                }
                if root.processMode == .wizard {
                    ProcessGuideView(root: root)
                } else {
                    switch root.processStep {
                    case .blocking:
                        if let test = root.blocking {
                            BlockingTestView(model: test) { root.useBlockingColour($0, scannerHost: test.scannerHost) }
                                .id(ObjectIdentifier(test))
                        }
                    case .curve:
                        if let wizard = root.process {
                            ProcessWizardView(model: wizard) { root.useProcess($0, scannerHost: wizard.scannerHost) }
                                .id(ObjectIdentifier(wizard))
                        }
                    }
                }
            }
            .toolbar {
                ToolbarItem { Button("New Process", action: root.newProcess).help("Start the blocking test and curve again") }
            }
        }
    }

    /// The top of the Calibrate tab: the printer or the process, then that page's own choices.
    private func calibrateBar<Choices: View>(@ViewBuilder choices: () -> Choices) -> some View {
        VStack(spacing: 0) {
            HStack(spacing: 16) {
                Picker("Calibrate", selection: $root.tab) {
                    Text("Printer").tag(AppTab.printerCalibration)
                    Text("Process").tag(AppTab.processCalibration)
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .fixedSize()
                .help("Printer: neutral, even tones on paper. Process: the best negative colour and the curve for a "
                      + "contact-printing process.")
                choices()
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(10)
            Divider()
        }
    }
}

/// Four labelled icons, the chosen one highlighted: the two calibrations share Calibrate.
struct TabBar: View {
    @Binding var selection: AppTab
    /// Where Calibrate goes: the calibration opened last.
    let calibration: AppTab

    private struct Item {
        let tab: AppTab
        let title: String
        let help: String
    }

    private var items: [Item] {
        [AppTab.print, .negative, .contactSheet].enumerated().map { Item(tab: $1, title: $1.title, help: "\($1.title) (⌘\($0 + 1))") }
            + [Item(tab: calibration, title: "Calibrate", help: "Calibrate a printer (⌘4) or a contact-printing process (⌘5)")]
    }

    var body: some View {
        let items = items
        HStack(spacing: 6) {
            ForEach(Array(items.enumerated()), id: \.element.title) { n, item in
                let chosen = selection == item.tab
                Button { selection = item.tab } label: {
                    VStack(spacing: 2) {
                        Image(systemName: item.tab.calibrates ? "slider.horizontal.3" : item.tab.symbol).font(.system(size: 15))
                        Text(item.title).font(.caption)
                    }
                    .frame(minWidth: 100)
                    .padding(.vertical, 3)
                    .contentShape(Rectangle())
                    .foregroundStyle(chosen ? Color.accentColor : .secondary)
                    .background(chosen ? Color.accentColor.opacity(0.14) : .clear, in: RoundedRectangle(cornerRadius: 6))
                }
                .buttonStyle(.plain)
                .help(item.help)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(item.title)
                .accessibilityHint("Tab \(n + 1) of \(items.count)")
                .accessibilityAddTraits(chosen ? .isSelected : [])
            }
        }
    }
}
