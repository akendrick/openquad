// The Negative tab's separations: splitting into negatives, moving the splits, the step
// scale, the overlap, which negative prints, and saving them all.

import Foundation
import ImageIO
import OpenQuadCore
import Testing
@testable import OpenQuadUI

@MainActor
@Suite("Separations")
struct SeparationTests {
    let folder: URL
    let photo: URL

    init() throws {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent("openquad-seps-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        photo = folder.appendingPathComponent("ramp.tif")
        let pixels = (0..<(60 * 40)).map { UInt16(($0 % 60) * 1110) }
        try ImageFiles.saveGrey(photo, GreyImage(width: 60, height: 40, pixels: pixels, dpi: (300, 300)))
    }

    func negativeModel() -> AppModel {
        let m = AppModel(settingsURL: folder.appendingPathComponent("settings.json"))
        m.openPhoto(photo)
        m.setMode(.negative)
        return m
    }

    @Test func evenBandsOnTheStepScale() {
        let m = negativeModel()
        #expect(m.session.negativeCount == 1 && m.session.separation == nil)
        m.setNegativeCount(3)
        #expect(m.separationSplits == [10, 20] && m.session.negativeCount == 3)
        #expect(m.summary.contains("Separation: 3 negatives, split at steps 10 and 20 of 30"))
        m.setNegativeCount(4)
        #expect(m.separationSplits == [8, 15, 23])  // 7.5 and 22.5 round up
        m.setNegativeCount(1)
        #expect(m.session.separation == nil && m.separationSplits.isEmpty)
        m.setNegativeCount(9)
        #expect(m.session.negativeCount == SeparationPlan.maxNegatives)
    }

    @Test func stacksNegativesOnTheDensityScale() {
        let m = negativeModel()
        m.setRegistration(true)
        m.setSeparationKind(.stacked)
        #expect(m.stackArrangement == .duplicates && m.session.negativeCount == 2)
        m.setStackArrangement(.boost)
        #expect(m.summary.contains("Stack: 2 negatives: steps 0-30, 0-15 (of 30), blend 2 steps"))
        m.setStackArrangement(.duplicates)
        #expect(m.stackRanges == [StackRange(full: 0, clear: 30), StackRange(full: 0, clear: 30)])
        m.setStackCount(3)
        #expect(m.stackArrangement == .duplicates && m.session.negativeCount == 3)
        m.setStackRange(2, full: 4, clear: 12, strength: 60)
        #expect(m.stackArrangement == nil && m.stackRanges[2] == StackRange(full: 4, clear: 12, strength: 60))
        m.setStackRange(2, full: 20)  // never past its clear end, nor off the scale
        #expect(m.stackRanges[2].full == 11)
        m.setStackRange(1, clear: 99)
        #expect(m.stackRanges[1].clear == 30)
        m.setStackSteps(60)
        #expect(m.stackRanges[2] == StackRange(full: 22, clear: 24, strength: 60) && m.stackBlend == 4)
        m.setStackCount(2)
        #expect(m.session.stack?.count == 2 && m.error == nil)
        // Back to coats by tone: one negative, no stack.
        m.setSeparationKind(.tones)
        #expect(m.session.stack == nil && m.session.negativeCount == 1)
    }

    @Test func faceToFaceReversesFilmTwo() throws {
        let m = negativeModel()
        m.setRegistration(true)
        m.setSeparationKind(.stacked)
        m.setStackArrangement(.boost)
        let photo = try #require(m.session.photo)
        let film = { (k: Int) in try m.session.renderLayer(photo.pixels, width: photo.width, height: photo.height,
                                                          layer: k, dpi: 100) }
        let plain = [try film(0), try film(1)]
        m.setFaceToFace(true)
        #expect(m.session.sandwiched && !m.session.reversedFilm(0) && m.session.reversedFilm(1))
        #expect(try film(0) == plain[0])
        // Film 2 is film 2 mirrored: image, targets, F and number all turned.
        let turned = try film(1), w = turned.width
        var flipped = turned.pixels
        for y in 0..<turned.height {
            for x in 0..<w {
                for c in 0..<3 { flipped[(y * w + x) * 3 + c] = turned.pixels[(y * w + w - 1 - x) * 3 + c] }
            }
        }
        #expect(flipped == plain[1].pixels)
        m.setLayer(1)
        #expect(m.summary.contains { $0.hasPrefix("Face to face: film 2 reversed.") })
        // A setup keeps it.
        m.saveSetup(named: "Sandwich")
        m.setFaceToFace(false)
        #expect(m.currentSetup == nil)
        m.applySetup(m.setups.first { $0.name == "Sandwich" }!)
        #expect(m.session.faceToFace && m.currentSetup?.name == "Sandwich")
        // Three films: no change.
        m.setStackCount(3)
        #expect(!m.session.sandwiched && !m.summary.contains { $0.hasPrefix("Face to face") })
    }

    @Test func layersPutTheForegroundNearestTheTissue() throws {
        let m = negativeModel()
        m.setSeparationKind(.layers)
        #expect(m.session.negativeCount == 1 && m.session.layers.isEmpty)
        // A cut-out the photo's size: grey with alpha, opaque in its left half.
        let cutout = folder.appendingPathComponent("near.png")
        var rgba = [UInt8](repeating: 0, count: 60 * 40 * 2)
        for i in 0..<(60 * 40) where i % 60 < 30 { (rgba[i * 2], rgba[i * 2 + 1]) = (180, 255) }
        let provider = CGDataProvider(data: Data(rgba) as CFData)!
        let image = CGImage(width: 60, height: 40, bitsPerComponent: 8, bitsPerPixel: 16, bytesPerRow: 120,
                            space: CGColorSpaceCreateDeviceGray(),
                            bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.last.rawValue),
                            provider: provider, decode: nil, shouldInterpolate: false, intent: .defaultIntent)!
        let destination = CGImageDestinationCreateWithURL(cutout as CFURL, "public.png" as CFString, 1, nil)!
        CGImageDestinationAddImage(destination, image, nil)
        #expect(CGImageDestinationFinalize(destination))
        m.addLayer(cutout)
        #expect(m.error == nil && m.session.negativeCount == 3)
        #expect(m.summary.contains("Layers: 2 layers on 3 negatives: near.png on 1-2, ramp.tif on 2-3"))
        m.setLayer(2)
        #expect(m.summary.contains("This negative: 3 of 3 (ramp.tif)"))
        m.addLayer(photo)  // no transparency
        #expect(m.error != nil && m.session.layers.count == 1)
        m.removeLayer(0)
        #expect(m.session.negativeCount == 1)
        m.setSeparationKind(.stacked)
        #expect(m.session.layers.isEmpty && m.session.negativeCount == 2)
    }

    @Test func aSetupKeepsTheStack() {
        let m = AppModel(settingsURL: folder.appendingPathComponent("settings.json"),
                         setupsFolder: folder.appendingPathComponent("setups"))
        m.openPhoto(photo)
        m.setMode(.negative)
        m.setSeparationKind(.stacked)
        m.setStackRange(1, clear: 12, strength: 80)
        m.setStackBlend(5)
        m.saveSetup(named: "Carbon stack")
        #expect(m.error == nil && m.currentSetup?.name == "Carbon stack")
        m.setSeparationKind(.tones)
        #expect(m.currentSetup == nil)
        m.applySetup(m.setups[0])
        #expect(m.separationKind == .stacked && m.stackRanges[1] == StackRange(full: 0, clear: 12, strength: 80))
        #expect(m.stackBlend == 5 && m.session.negativeCount == 2 && m.currentSetup?.name == "Carbon stack")
    }

    @Test func splitsStayBetweenTheirNeighbours() {
        let m = negativeModel()
        m.setNegativeCount(3)
        m.setSplit(0, step: 25)
        #expect(m.separationSplits == [19, 20])
        m.setSplit(1, step: 40)
        #expect(m.separationSplits == [19, 29])
        m.setSplit(0, step: 0)
        #expect(m.separationSplits == [1, 29])
        m.setSplit(5, step: 3)  // no such split: ignored
        #expect(m.separationSplits == [1, 29])
    }

    @Test func rescalingTheStepsKeepsTheSplitsInPlace() {
        let m = negativeModel()
        m.setNegativeCount(3)
        m.setSeparationOverlap(2)
        m.setSeparationSteps(21)
        #expect(m.separationSteps == 21 && m.separationSplits == [7, 14] && m.separationOverlap == 1.5)
        m.setSeparationSteps(3)  // as small as three negatives allow
        #expect(m.separationSplits == [1, 2] && m.separationOverlap == 0)
        #expect(AppModel.spread([3, 3, 3], steps: 10) == [3, 4, 5])
        #expect(AppModel.spread([9, 9], steps: 10) == [8, 9])
    }

    @Test func overlapIsLimitedToTheNarrowestBand() {
        let m = negativeModel()
        m.setNegativeCount(3)
        m.setSplit(0, step: 4)
        #expect(m.narrowestBand == 4)
        m.setSeparationOverlap(10)
        #expect(m.separationOverlap == 4)
        m.setSplit(0, step: 2)  // a narrower band pulls the overlap in
        #expect(m.separationOverlap == 2 && m.error == nil)
        #expect(m.summary.contains("Separation: 3 negatives, split at steps 2 and 20 of 30, overlap 2 steps"))
    }

    @Test func theShownNegativeIsPrintedAndAllCanBeSaved() async throws {
        let m = negativeModel()
        m.setRegistration(true)
        m.setNegativeCount(3)
        m.setLayer(2)
        #expect(m.summary.contains("This negative: 3 of 3 (steps 20-30, then full strength)"))
        #expect(m.session.jobTitle == "OpenQuad: ramp.tif (negative 3 of 3)")
        m.setLayer(5)  // no such negative
        #expect(m.error != nil && m.session.layer == 2)
        let curve = folder.appendingPathComponent("deep.oqproc")
        try ProcessCurve.identity(colour: "green").encode().write(to: curve)
        m.setLayerProcess(2, curve)
        #expect(m.summary.contains("Process curve: deep.oqproc") && m.summary.contains("Colour: green"))
        m.setLayerProcess(2, nil)
        #expect(m.session.layerProcessPaths.isEmpty)
        await m.saveSeparations(to: folder)
        #expect(m.error == nil)
        for k in 1...3 { #expect(FileManager.default.fileExists(atPath: folder.appendingPathComponent("ramp-\(k)of3.tif").path)) }
        #expect(m.status?.hasPrefix("Saved ramp-1of3.tif") == true)
    }

    @Test func theStepTestBecomesThePhoto() throws {
        let m = negativeModel()
        let before = m.settings.lastFolder
        m.setNegativeCount(3)
        m.setSeparationSteps(21)
        m.openStepTest()
        #expect(m.error == nil)
        #expect(m.session.source?.lastPathComponent == "step-test-21.tif")
        #expect(m.session.photo?.width == 22 * 95 + 90)  // 7 in across 22 patches at 300 dpi, in a 0.15 in frame
        #expect(m.settings.lastFolder == before)
        #expect(m.summary.contains("Photo: step-test-21.tif"))
    }

    @Test func readingTheCoatsChartBuildsAndUsesTheNextCoatsCurve() async throws {
        let m = negativeModel()
        m.setRegistration(true)
        m.setNegativeCount(3)
        m.openCoatsChart()
        #expect(m.session.source?.lastPathComponent == "coats-chart.tif" && m.error == nil)
        // The chart photo itself stands in for a perfect print of it, on paper as scanned.
        let scan = folder.appendingPathComponent("scan.tif")
        let chart = Chart.photo(dpi: 100), margin = 40, width = chart.width + 2 * margin
        var pixels = [UInt16](repeating: 59000, count: width * (chart.height + 2 * margin))
        for y in 0..<chart.height {
            pixels.replaceSubrange(((y + margin) * width + margin)..<((y + margin) * width + margin + chart.width),
                                   with: chart.pixels[(y * chart.width)..<((y + 1) * chart.width)])
        }
        try ImageFiles.saveGrey(scan, GreyImage(width: width, height: chart.height + 2 * margin, pixels: pixels, dpi: (100, 100)))
        await m.readCoatsScan(scan)
        #expect(m.error == nil, "\(m.error ?? "")")
        #expect(m.session.coatsCurvePath?.lastPathComponent == "coats-1.oqproc")
        #expect(m.status?.hasPrefix("Read the chart:") == true)
        #expect(m.summary.contains("Coats curve: coats-1.oqproc"))
        await m.readCoatsScan(scan)  // the next round builds on the curve in use
        #expect(m.session.coatsCurvePath?.lastPathComponent == "coats-2.oqproc")
        m.setCoatsCurve(nil)
        #expect(m.session.coatsCurve == nil)
        await m.readCoatsScan(folder.appendingPathComponent("missing.tif"))
        #expect(m.error != nil)
    }

    @Test func curvesAlreadyInOpenQuadAreOffered() throws {
        let m = AppModel(settingsURL: folder.appendingPathComponent("settings.json"),
                         setupsFolder: folder.appendingPathComponent("setups"))
        #expect(m.knownCurves.isEmpty)
        let curve = folder.appendingPathComponent("carbon.oqproc")
        try ProcessCurve.identity(colour: "black").encode().write(to: curve)
        m.setMode(.negative)
        m.setProcess(curve)
        m.saveSetup(named: "Carbon on Pictorico")
        let run = try ProcessRun.start(folder: folder.appendingPathComponent("processes/cyanotype"), name: "Cyanotype",
                                       colours: ["green", "red"])
        let seps = folder.appendingPathComponent("separations")
        try FileManager.default.createDirectory(at: seps, withIntermediateDirectories: true)
        for n in [10, 2] { try ProcessCurve.identity(colour: "black").encode().write(to: seps.appendingPathComponent("coats-\(n).oqproc")) }
        m.forgetKnownCurves()  // they are read again every few seconds
        let curves = m.knownCurves
        #expect(curves.map(\.group) == ["Setups", "Process calibrations", "Process calibrations", "Coats curves", "Coats curves"])
        #expect(curves.map(\.label) == ["Carbon on Pictorico", "Cyanotype, green: round 0", "Cyanotype, red: round 0",
                                         "coats-2", "coats-10"])
        #expect(curves[1].url.resolvingSymlinksInPath() == run.curvePath("green").resolvingSymlinksInPath())
        m.setNegativeCount(2)
        m.setLayerProcess(1, curves[2].url)  // a calibration's curve is usable straight from the menu
        #expect(m.session.layerProcessPaths[1] == curves[2].url && m.error == nil)
    }

    @Test func aSetupKeepsTheSeparationAndItsCurves() throws {
        let m = AppModel(settingsURL: folder.appendingPathComponent("settings.json"),
                         setupsFolder: folder.appendingPathComponent("setups"))
        m.openPhoto(photo)
        m.setMode(.negative)
        let curve = { (name: String) -> URL in
            let url = folder.appendingPathComponent(name)
            try? ProcessCurve.identity(colour: "green").encode().write(to: url)
            return url
        }
        m.setProcess(curve("gum.oqproc"))
        m.setRegistration(true)
        m.setNegativeCount(3)
        m.setSplit(0, step: 8)
        m.setSeparationOverlap(1.5)
        m.setLayerProcess(2, curve("deep.oqproc"))
        m.setCoatsCurve(curve("coats-1.oqproc"))
        m.saveSetup(named: "Gum, 3 coats")
        #expect(m.error == nil && m.currentSetup?.name == "Gum, 3 coats")
        #expect(m.session.layerProcessPaths[2]?.lastPathComponent == "gum-3-coats.neg3.oqproc")
        #expect(m.session.coatsCurvePath?.lastPathComponent == "gum-3-coats.coats.oqproc")
        // Back to one negative: no longer the setup; choosing it brings the whole separation back.
        m.setNegativeCount(1)
        m.setCoatsCurve(nil)
        #expect(m.currentSetup == nil)
        m.applySetup(m.setups[0])
        #expect(m.separationSplits == [8, 20] && m.separationOverlap == 1.5 && m.session.negativeCount == 3)
        #expect(m.session.layerProcessPaths.keys.sorted() == [2] && m.session.coatsCurvePath != nil)
        #expect(m.currentSetup?.name == "Gum, 3 coats" && m.error == nil)
        // Changing the overlap makes it a custom setup again.
        m.setSeparationOverlap(1)
        #expect(m.currentSetup == nil)
    }

    @Test func printAllSendsEveryFilmInOrder() async {
        let m = AppModel(settingsURL: folder.appendingPathComponent("settings.json"))
        m.openPhoto(photo)
        m.setMode(.negative)
        m.setPrinter("Epson_ET_2900")
        m.setSeparationKind(.stacked)
        m.setLayer(1)
        nonisolated(unsafe) var titles = [String]()
        let jobs = await m.printAllDirect { command in
            titles.append(command[command.firstIndex(of: "-t")! + 1])
            return (0, "request id is Epson_ET_2900-\(titles.count) (1 file(s))\n", "")
        }
        #expect(jobs == ["Epson_ET_2900-1", "Epson_ET_2900-2"] && m.error == nil)
        #expect(titles.enumerated().allSatisfy { $1.hasSuffix("(negative \($0 + 1) of 2)") })
        #expect(m.session.layer == 1)  // the one on show stays
        // One that fails stops the rest, and says so.
        titles = []
        let failed = await m.printAllDirect { command in
            titles.append("")
            return titles.count == 1 ? (0, "request id is Epson_ET_2900-3 (1 file(s))\n", "") : (1, "", "no such printer")
        }
        #expect(failed == ["Epson_ET_2900-3"] && titles.count == 2 && m.error != nil)
        #expect(m.status?.hasPrefix("Sent 1 of 2 films") == true)
    }

    @Test func theSwitchAboveThePreviewShowsANegativeOrAllTheCoats() {
        let m = AppModel(settingsURL: folder.appendingPathComponent("settings.json"))
        m.openPhoto(photo)
        m.setMode(.negative)
        m.setNegativeCount(3)
        #expect(m.canShowCoats && m.negativeName == "Negative")
        m.showNegative(-1)
        #expect(m.showingCoats && m.session.layer == 0)
        m.showNegative(2)
        #expect(!m.showingCoats && m.session.layer == 2)
        m.setSeparationKind(.stacked)  // films are sandwiched: there are no coats to show together
        #expect(!m.canShowCoats && m.negativeName == "Film")
    }
}
