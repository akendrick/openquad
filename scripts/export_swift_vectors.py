"""Export test vectors from the Python core for the Swift port (swift/OpenQuadCore).

Each file holds inputs and the outputs the Python reference produces. The Swift
tests must reproduce them; tests/test_swift_vectors.py fails if the committed
files drift from what the Python code produces now.

    uv run python scripts/export_swift_vectors.py [output-dir]
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

from openquad.colour import D50_WHITE as D50
from openquad.colour import linear_rgb_to_lab, linear_to_srgb, srgb_to_linear
from openquad.curves import InkSpec, build_curve, expand, scale_limit
from openquad.quadfile import format_quad, parse_quad
from openquad.separate import max_total_ink, separate

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIR = ROOT / "swift" / "OpenQuadCore" / "Tests" / "OpenQuadCoreTests" / "Vectors"
GOLDEN_QUAD = ROOT / "fixtures" / "golden" / "three-ink.quad"
SAMPLE_EVERY = 37  # expand() tables are 65,536 long: keep every 37th entry (and the last)


def _floats(values: Any) -> list[float]:
    return [float(v) for v in np.asarray(values, dtype=np.float64).ravel()]


def _ints(values: Any) -> list[int]:
    return [int(v) for v in np.asarray(values).ravel()]


def colour_vectors() -> dict[str, Any]:
    encoded = np.linspace(0.0, 1.0, 1001)
    rng = np.random.default_rng(7)
    rgb = rng.random((60, 3))
    rgb[:3] = np.array([[1.0, 1.0, 1.0], [0.0, 0.0, 0.0], [0.18418, 0.18418, 0.18418]])
    return {
        "encoded": _floats(encoded),
        "srgb_to_linear": _floats(srgb_to_linear(encoded)),
        "linear_to_srgb": _floats(linear_to_srgb(encoded)),
        "rgb": _floats(rgb),
        "lab": _floats(linear_rgb_to_lab(rgb)),
    }


def quadfile_vectors() -> dict[str, Any]:
    text = GOLDEN_QUAD.read_text(encoding="utf-8")
    curve = parse_quad(text)
    small = "## QuadToneRIP K,LK\n# K curve\n" + "\n".join(str(i * 257) for i in range(256))
    small += "\n\n# LK curve\n" + "\n".join("5" for _ in range(256)) + "\n# end\n"
    return {
        "golden_text": text,
        "golden_channels": list(curve.channels),
        "golden_values": _ints(curve.values),
        "small_text": small,
        "small_formatted": format_quad(parse_quad(small)),
        "malformed": [
            "",
            "# not a header\n0\n",
            "## QuadToneRIP K\n12x\n",
            "## QuadToneRIP K\n70000\n",
            "## QuadToneRIP K\n" + "0\n" * 255,
        ],
    }


def curves_vectors() -> dict[str, Any]:
    rng = np.random.default_rng(11)
    curves = [
        np.rint(np.linspace(0, 65535, 256)),
        np.sort(rng.integers(0, 65536, 256)),
        rng.integers(0, 65536, 256),
        parse_quad(GOLDEN_QUAD.read_text(encoding="utf-8")).channel("K"),
    ]
    sample = sorted({*range(0, 65536, SAMPLE_EVERY), 65535})
    specs: list[dict[str, Any]] = [
        {"channel": "LK", "limit": 40.0, "start": 0.2, "peak": 0.5, "end": 0.8, "shape": "linear"},
        {"channel": "LK", "limit": 40.0, "start": 0.2, "peak": 0.5, "end": 0.8, "shape": "smooth"},
        {"channel": "K", "limit": 100.0, "start": 0.4, "peak": 1.0, "end": 1.0, "shape": "smooth"},
        {"channel": "K", "limit": 75.0, "start": 0.0, "peak": 1.0, "end": 1.0, "shape": "linear"},
    ]
    positions = np.linspace(0.0, 1.0, 1001)
    three_ink = [
        InkSpec("LLK", limit=30.0, start=0.0, peak=0.33, end=0.66),
        InkSpec("LK", limit=40.0, start=0.2, peak=0.66, end=1.0),
        InkSpec("K", limit=60.0, start=0.5, peak=1.0),
    ]
    smooth_two = [
        InkSpec("LK", limit=45.0, start=0.0, peak=0.5, end=1.0, shape="smooth"),
        InkSpec("K", limit=90.0, start=0.3, peak=1.0, shape="smooth"),
    ]
    return {
        "expand": [
            {
                "points": _ints(c),
                "sample_indices": sample,
                "table_sampled": _ints(expand(c)[sample]),
            }
            for c in curves
        ],
        "scale_limit": {
            "points": _ints(curves[2]),
            "limit": 37.5,
            "result": _ints(scale_limit(curves[2], 37.5)),
        },
        "ramps": {
            "positions": _floats(positions),
            "specs": specs,
            "values": [_floats(InkSpec(**s).ramp(positions)) for s in specs],
        },
        "build_three_ink_gamma_1_2": {
            "channels": ["K", "C", "M", "Y", "LC", "LM", "LK", "LLK"],
            "values": _ints(build_curve(three_ink, gamma=1.2).values),
        },
        "build_smooth_two": {
            "channels": ["K", "LK"],
            "values": _ints(build_curve(smooth_two, channels=("K", "LK")).values),
        },
    }


def separate_vectors() -> dict[str, Any]:
    curve = parse_quad(GOLDEN_QUAD.read_text(encoding="utf-8"))
    rng = np.random.default_rng(3)
    image = rng.integers(0, 65536, (6, 64)).astype(np.uint16)
    image[0] = np.rint(np.linspace(0, 65535, 64)).astype(np.uint16)
    return {
        "height": 6,
        "width": 64,
        "image": _ints(image),
        "channels": list(curve.channels),
        "separation": _ints(separate(image, curve)),
        "max_total_ink": max_total_ink(curve),
    }


def composite_vectors() -> dict[str, Any]:
    from openquad.composite import PRESETS, composite

    rng = np.random.default_rng(5)
    image = rng.integers(0, 65536, (4, 64)).astype(np.uint16)
    image[0] = np.rint(np.linspace(0, 65535, 64)).astype(np.uint16)
    return {
        "height": 4,
        "width": 64,
        "image": _ints(image),
        "presets": {
            name: {
                "layers": [
                    {
                        "name": layer.name,
                        "colour": list(layer.colour),
                        "tone": {
                            "limit": layer.tone.limit,
                            "start": layer.tone.start,
                            "peak": layer.tone.peak,
                            "end": layer.tone.end,
                            "shape": layer.tone.shape,
                        },
                    }
                    for layer in layers
                ],
                "rgb": _ints(composite(image, layers)),
            }
            for name, layers in PRESETS.items()
        },
    }


def negative_vectors() -> dict[str, Any]:
    from openquad.negative import (
        NEGATIVE_COLOURS,
        FrontMark,
        NegativeSettings,
        ink_to_rgb,
        make_negative,
    )

    photo = np.tile(np.rint(np.linspace(0, 65535, 12)).astype(np.uint16), (10, 1))
    photo[3, 4] = 1234
    cases: list[tuple[str, bool, float, bool, float, float, bool, bool]] = [
        ("black", False, 0.0, True, 100.0, 0.0, False, False),
        ("green", False, 0.2, True, 100.0, 0.0, False, False),
        ("orange", True, 0.2, True, 100.0, 0.0, False, False),
        ("red", False, 0.05, False, 100.0, 0.0, False, False),
        ("green", True, 0.2, True, 100.0, 0.05, False, False),  # with a black outline
        ("cyan", False, 0.0, False, 100.0, 0.03, False, False),  # an outline but no safe edge
        ("orange", True, 0.2, True, 100.0, 0.05, True, True),  # darkroom marks
        ("red", False, 0.3, True, 100.0, 0.0, True, False),
        ("yellow", False, 0.1, False, 100.0, 0.0, False, True),
        ("orange", False, 0.0, True, 100.0, 0.0, True, True),  # marks but no safe edge
    ]
    coverage = np.linspace(0.0, 1.0, 101)
    from openquad.marks import add_print_marks, mark_mask

    masks = []
    for width, height, band, dpi, guide, registration in [
        (60, 50, 10, 100.0, True, False), (61, 47, 13, 300.0, False, True),
        (200, 160, 40, 300.0, True, True), (30, 30, 2, 300.0, True, True),
        (180, 220, 75, 300.0, True, True),
    ]:  # fmt: skip
        mask = mark_mask(width, height, band, dpi, guide, registration)
        masks.append({"width": width, "height": height, "band": band, "dpi": dpi,
                      "guide": guide, "registration": registration,
                      "on": _ints(np.flatnonzero(mask))})  # fmt: skip
    printed = add_print_marks(np.stack([photo] * 3, -1), 40.0, True, True)
    rendered = []
    for colour, mirror, edge, mark, dpi, outline, guide, registration in cases:
        settings = NegativeSettings(colour=colour, mirror=mirror, safe_edge=edge, mark=mark,
                                    outline=outline, guide=guide,
                                    registration=registration)  # fmt: skip
        negative = make_negative(photo, settings, dpi)
        rendered.append(
            {
                "colour": colour,
                "mirror": mirror,
                "safe_edge": edge,
                "mark": mark,
                "dpi": dpi,
                "outline": outline,
                "guide": guide,
                "registration": registration,
                "shape": list(negative.shape),
                "rgb": _ints(negative),
            }
        )
    fronts = []  # the front indication mark's corners, colours and shapes (not custom text)
    for kind, corner, colour, shape, mirror, edge, registration in [
        ("f", "top-right", "white", "square", False, 0.4, False),
        ("f", "bottom-left", "black", "square", True, 0.4, False),
        ("f", "bottom-right", "both", "square", False, 0.4, True),
        ("f", "top-left", "both", "circle", False, 0.4, False),
        ("f", "top-right", "both", "triangle", True, 0.5, False),
        ("double", "top-right", "both", "circle", False, 0.4, True),
        ("f", "top-left", "both", "square", False, 0.1, False),  # too thin for the shape
    ]:  # fmt: skip
        front = FrontMark(kind=kind, corner=corner, colour=colour, shape=shape)
        settings = NegativeSettings(colour="orange", mirror=mirror, safe_edge=edge, front=front,
                                    registration=registration)  # fmt: skip
        negative = make_negative(photo, settings, 100.0)
        fronts.append({"kind": kind, "corner": corner, "colour": colour, "shape": shape,
                       "mirror": mirror, "safe_edge": edge, "registration": registration,
                       "shape_px": list(negative.shape), "rgb": _ints(negative)})  # fmt: skip
    return {
        "fronts": fronts,
        "colours": {name: list(rgb) for name, rgb in NEGATIVE_COLOURS.items()},
        "coverage": _floats(coverage),
        "ink_to_rgb": {
            name: _ints(ink_to_rgb(coverage, rgb)) for name, rgb in NEGATIVE_COLOURS.items()
        },
        "photo": {"height": 10, "width": 12, "pixels": _ints(photo)},
        "cases": rendered,
        "masks": masks,
        "print_marks": {"dpi": 40.0, "shape": list(printed.shape), "rgb": _ints(printed)},
    }


def paper_vectors() -> dict[str, Any]:
    from openquad.negative import negative_ppi
    from openquad.paper import PAPER_SIZES, box_ppi, fit_ppi, oriented

    sizes = [(3008, 4032), (4000, 2000), (300, 400), (850, 1100)]
    return {
        "papers": {name: list(size) for name, size in PAPER_SIZES.items()},
        "fit": [
            {"width": w, "height": h, "paper": paper, "ppi": fit_ppi(w, h, paper)}
            for w, h in sizes
            for paper in ("Letter", "A4", "4x6")
        ],
        "landscape": [
            {
                "width": w,
                "height": h,
                "paper": paper,
                "edge": edge,
                "ppi": negative_ppi(w, h, paper, edge, 0.5, landscape=True)
                if edge
                else fit_ppi(w, h, paper, landscape=True),
            }
            for w, h in sizes
            for paper in ("Letter", "4x6")
            for edge in (0.0, 0.25)
        ],
        "negative": [
            {
                "width": w,
                "height": h,
                "paper": "Letter",
                "edge": edge,
                "ppi": negative_ppi(w, h, "Letter", edge, 0.5),
            }
            for w, h in sizes
            for edge in (0.0, 0.25, 0.5)
        ],
        "box": [
            {
                "width": w,
                "height": h,
                "box": list(box),
                "edge": edge,
                "oriented": list(oriented(box, w, h)),
                "ppi": box_ppi(w, h, box, edge),
            }
            for w, h in sizes
            for box in ((8.0, 10.0), (10.0, 8.0), (4.0, 5.0), (7.25, 9.5))
            for edge in (0.0, 0.25)
        ],
    }


def calibration_vectors() -> dict[str, Any]:
    from openquad.chart import ProcessCurve
    from openquad.greybalance import load_calibration

    working = ROOT / "calibration-data" / "canon-mg3600-plain" / "canon-plain.oqcal"
    calibration = load_calibration(working)
    rng = np.random.default_rng(9)
    rgb = rng.integers(0, 65536, (50, 3)).astype(np.uint16)
    levels = np.rint(np.linspace(0, 65535, 21)).astype(np.uint16)
    process_levels = np.rint(np.linspace(0, 65535, 257)).astype(np.uint16)
    process_curve = np.rint(65535 * (process_levels / 65535.0) ** 1.3).astype(np.uint16)
    process = ProcessCurve(
        process_levels,
        process_curve,
        colour="green",
        film="office",
        created="2026-10-24T00:00:00+00:00",  # fixed, so exports are reproducible
    )
    grey = rng.integers(0, 65536, 200).astype(np.uint16)
    return {
        "oqcal_text": working.read_text(encoding="utf-8"),
        "rgb": _ints(rgb),
        "applied": _ints(calibration.apply(rgb)),
        "levels": _ints(levels),
        "sent_for": _ints(calibration.sent_for(levels)),
        "oqproc_text": process.to_json(),
        "grey": _ints(grey),
        "process_applied": _ints(process.apply(grey)),
    }


def builds_vectors() -> dict[str, Any]:
    """Building calibrations from measurements: grey balance, linearization, process curves."""
    from openquad.chart import (
        PATCHES,
        SMOOTHING,
        ChartReading,
        ProcessCurve,
        ascending_fit,
        build_process_curve,
        clipped_tones,
        clipping_advice,
        patch_level,
        smooth_response,
        tone_errors,
    )
    from openquad.curve_export import acv_bytes, amp_bytes, csv_text, cube_text, spline
    from openquad.greybalance import build_calibration, load_calibration
    from openquad.linearize import linearize, srgb_lightness, target_lightness, tone_curve
    from openquad.measure import Measurement

    data = ROOT / "calibration-data" / "canon-mg3600-plain"
    first, second = data / "2026-10-20", data / "2026-10-22"

    def measurement(path: Path) -> tuple[str, Measurement]:
        text = path.read_text(encoding="utf-8")
        return text, Measurement.from_json(text)

    grey = []
    grey_cases: list[tuple[str, float, float | None]] = [
        ("m1.json", 1.0, None),
        ("m5-corrected.json", 1.0, 0.5),
        ("m4-corrected.json", 0.7, None),
    ]
    for name, damping, shadow_damping in grey_cases:
        text, m = measurement(first / name)
        built = build_calibration(m, damping=damping, shadow_damping=shadow_damping)
        grey.append(
            {
                "measurement": text,
                "damping": damping,
                "shadow_damping": shadow_damping,
                "levels": _ints(built.levels),
                "curves": _ints(built.curves),
            }
        )

    linear = []
    for calibration_path, measurement_path in (
        (first / "canon-plain-v3.oqcal", first / "m6-corrected.json"),
        (first / "canon-plain-v4-linear.oqcal", second / "m7-corrected.json"),
    ):
        text, m = measurement(measurement_path)
        calibration = load_calibration(calibration_path)
        result = linearize(calibration, m)
        linear.append(
            {
                "calibration": calibration_path.read_text(encoding="utf-8"),
                "measurement": text,
                "tone_curve": _floats(tone_curve(m)),
                "levels": _ints(result.levels),
                "curves": _ints(result.curves),
                "settings": result.settings,
            }
        )

    # Process curves from simulated chart readings (no carbon print has been read yet).
    rng = np.random.default_rng(11)
    patch_levels = np.array([patch_level(n) for n in range(PATCHES)], dtype=np.uint16)
    passes = []
    previous: ProcessCurve | None = None
    for exponent in (0.6, 0.9):
        sent = (previous or ProcessCurve.identity()).apply(patch_levels).astype(np.float64)
        lightness = 18.0 + 70.0 * (sent / 65535.0) ** exponent + rng.normal(0, 0.4, PATCHES)
        reading = ChartReading(
            levels=patch_levels,
            lightness=lightness,
            strip=np.linspace(18.0, 88.0, 21),
            orientation="F",
            paper=90.0,
        )
        curve = build_process_curve(reading, previous, film="office")
        passes.append(
            {
                "lightness": _floats(lightness),
                "tone_errors": _floats(tone_errors(reading)),
                "levels": _ints(curve.levels),
                "curve": _ints(curve.curve),
            }
        )
        previous = curve

    # Smoothing, lost tones and the exported curve files.
    noisy_rng = np.random.default_rng(23)
    noisy = 18.0 + 70.0 * (patch_levels / 65535.0) ** 0.6 + noisy_rng.normal(0, 0.6, PATCHES)
    noisy_reading = ChartReading(patch_levels, noisy, np.zeros(21), "F", 90.0)
    smoothing = [
        {
            "reach": reach,
            "smoothed": _floats(smooth_response(np.linspace(0, 65535, PATCHES), noisy, reach)),
            "curve": _ints(build_process_curve(noisy_reading, smoothing=reach).curve),
        }
        for reach in SMOOTHING.values()
    ]
    ascending = [[1.0, 3.0, 2.0, 4.0], [5.0, 1.0], _floats(noisy[::-1][:20])]
    clipped = []
    for top, bottom in ((99.0, 0.0), (80.0, 0.0), (99.0, 40.0), (75.0, 35.0)):
        lightness = np.clip(10.0 + 80.0 * (patch_levels / 65535.0), bottom, top)
        lightness = lightness + noisy_rng.normal(0, 0.2, PATCHES)
        counts = clipped_tones(ChartReading(patch_levels, lightness, np.zeros(21), "F", 90.0))
        clipped.append(
            {"lightness": _floats(lightness), "counts": list(counts),
             "advice": clipping_advice(*counts)}
        )  # fmt: skip
    exported = previous or ProcessCurve.identity()
    export = {
        "levels": _ints(exported.levels),
        "curve": _ints(exported.curve),
        "amp": list(amp_bytes(exported)),
        "acv": list(acv_bytes(exported)),
        "spline": [spline([0, 40, 130, 255], [0, 70, 150, 255], x) for x in range(0, 256, 5)],
        "csv": csv_text(exported),
        "cube": cube_text(exported, size=5),
    }

    probe = np.linspace(0.0, 65535.0, 103)
    return {
        "smoothing": smoothing,
        "smoothing_input": _floats(noisy),
        "ascending": [
            {"input": a, "output": _floats(ascending_fit(np.array(a)))} for a in ascending
        ],
        "clipped": clipped,
        "export": export,
        "probe": _floats(probe),
        "srgb_lightness": _floats(srgb_lightness(probe)),
        "target_lightness": _floats(target_lightness(probe, 92.5, 23.5)),
        "grey_balance": grey,
        "linearize": linear,
        "patch_levels": _ints(patch_levels),
        "process": passes,
    }


# Real wedge scans, reduced (box filter) so the vectors stay small, as lossless PNGs.
WEDGE_SCANS = (
    ("wedge-single.png", "2026-10-20/scan1.jpg", 2, None),
    ("wedge-pair-v1.png", "2026-10-20/scan4-document.jpg", 4, "2026-10-20/canon-plain.oqcal"),
    ("wedge-pair-v5.png", "2026-10-22/scan8-v5.jpg", 4, "canon-plain.oqcal"),
)


def _measurement(m: Any) -> dict[str, Any]:
    return {
        "levels": _ints(m.levels),
        "sent": _ints(m.sent),
        "rgb": _floats(m.rgb),
        "lab": _floats(m.lab),
    }


def measure_vectors(directory: Path) -> tuple[dict[str, Any], list[Path]]:
    """Reading wedge scans: frames, marks, splitting a comparison page, measurements."""
    import hashlib

    from PIL import Image

    from openquad.greybalance import load_calibration
    from openquad.measure import (
        count_marks,
        load_scan,
        locate_frame,
        measure_pair,
        measure_scan,
        split_pair,
    )
    from openquad.targets import wedge_levels

    data = ROOT / "calibration-data" / "canon-mg3600-plain"
    scans, written = [], []
    for name, source, factor, calibration in WEDGE_SCANS:
        path = directory / name
        with Image.open(data / source) as image:
            image.convert("RGB").reduce(factor).save(path)
        written.append(path)
        scan = load_scan(path)
        entry: dict[str, Any] = {
            "file": name,
            "shape": list(scan.shape),
            "sha256": hashlib.sha256(np.asarray(Image.open(path)).tobytes()).hexdigest(),
        }
        if calibration is None:
            entry["frame"] = list(locate_frame(scan))
            entry["marks"] = count_marks(scan, locate_frame(scan))
            entry["measurement"] = _measurement(measure_scan(scan))
        else:
            sent = load_calibration(data / calibration).sent_for(wedge_levels(21))
            top, bottom = split_pair(scan)
            entry["split"] = top.shape[0]
            entry["frames"] = [list(locate_frame(part)) for part in (top, bottom)]
            entry["marks"] = [count_marks(part, locate_frame(part)) for part in (top, bottom)]
            entry["sent"] = _ints(sent)
            plain, corrected = measure_pair(scan, sent)
            entry["uncorrected"] = _measurement(plain)
            entry["corrected"] = _measurement(corrected)
        scans.append(entry)
    return {"wedge_levels": _ints(wedge_levels(21)), "scans": scans}, written


# Real carbon prints of the blocking sheet (tilted, sideways, mirrored), reduced.
BLOCKING_SCANS = (
    ("blocking-print-1.png", "2026-10-23/blocking-carbon-print-scan.jpg"),
    ("blocking-print-2.png", "2026-10-24/blocking-carbon-print-2-scan.jpg"),
)
CHART_SCANS = ("chart-mirrored.png", "chart-sideways-tissue.png", "chart-tilted.png")
PAGE_SCAN = "chart-page.png"


def _simulated_charts(directory: Path) -> list[Path]:
    """Simulated carbon prints of the chart (no real one exists yet), as 8-bit PNGs."""
    from PIL import Image

    sys.path.insert(0, str(ROOT))
    from openquad.chart import ProcessCurve, chart_negative, chart_page
    from tests.simulation import contact_print
    from tests.test_blocking import on_tissue, scanned

    printed = contact_print(chart_negative("green", dpi=100))
    sideways = np.ascontiguousarray(np.rot90(on_tissue(printed)))
    tilted = (
        np.asarray(
            Image.fromarray(np.rint(printed * 255).astype(np.uint8)).rotate(
                -2.6, resample=Image.Resampling.BILINEAR, expand=True, fillcolor=(30, 30, 30)
            ),
            dtype=np.float64,
        )
        / 255.0
    )
    darker = ProcessCurve(
        np.array([0, 65535], dtype=np.uint16), np.array([0, 32768], dtype=np.uint16), "orange"
    )
    page = contact_print(chart_page(["green", "orange"], [None, darker], dpi=100))
    scans = (
        (CHART_SCANS[0], scanned(printed, "mirrored")),
        (CHART_SCANS[1], scanned(sideways)),
        (CHART_SCANS[2], scanned(tilted, seed=2)),
        (PAGE_SCAN, scanned(page, "turned 180°")),
    )
    written = []
    for name, scan in scans:
        path = directory / name
        Image.fromarray(np.rint(scan * 255).astype(np.uint8)).save(path)
        written.append(path)
    return written


def reading_vectors(directory: Path) -> tuple[dict[str, Any], list[Path]]:
    """Reading prints: the blocking sheet (real carbon prints) and process charts."""
    import hashlib

    from PIL import Image

    from openquad.blocking import (
        BlockingLayout,
        _deskew,
        _find_sheet,
        _fit_layout,
        _lightness,
        analyse,
    )
    from openquad.chart import ChartLayout, _points, read_chart, read_chart_page
    from openquad.measure import load_scan

    def scan_entry(path: Path) -> tuple[Any, dict[str, Any]]:
        scan = load_scan(path)
        digest = hashlib.sha256(np.asarray(Image.open(path)).tobytes()).hexdigest()
        return scan, {"file": path.name, "shape": list(scan.shape), "sha256": digest}

    def steps(lightness: Any, aspect: float, layout: Any, points: Any) -> dict[str, Any]:
        rough = _find_sheet(lightness, aspect)
        turned, tilt = _deskew(lightness, rough)
        box, fit, score = _fit_layout(turned, rough, layout, *points)
        return {
            "rough": _ints(rough),
            "tilt": float(tilt),
            "box": _ints(box),
            "fit": _ints(fit),
            "score": float(score),
        }

    written: list[Path] = []
    blocking = []
    layout = BlockingLayout()
    for name, source in BLOCKING_SCANS:
        path = directory / name
        with Image.open(ROOT / "calibration-data" / "carbon-ohp" / source) as image:
            image.convert("RGB").reduce(3).save(path)
        written.append(path)
        scan, entry = scan_entry(path)
        lightness = _lightness(scan)
        entry["lightness_sample"] = _floats(lightness[::97, ::89])
        entry["percentiles"] = _floats(np.percentile(lightness, [98, 2, 99, 50, 37.5]))
        entry["steps"] = steps(lightness, layout.width / layout.height, layout, (None, None))
        report = analyse(scan)
        entry["report"] = {
            "orientation": report.orientation,
            "paper": report.paper,
            "edge": report.edge,
            "white": report.white,
            "full": [r.full for r in report.results],
            "wedge": [list(r.wedge) for r in report.results],
            "lines": report.lines(),
        }
        blocking.append(entry)

    written += _simulated_charts(directory)
    charts = []
    chart_layout = ChartLayout()
    for name in CHART_SCANS:
        scan, entry = scan_entry(directory / name)
        lightness = _lightness(scan)
        entry["steps"] = steps(
            lightness, chart_layout.width / chart_layout.height, chart_layout, _points(chart_layout)
        )
        reading = read_chart(scan)
        entry["reading"] = _reading(reading)
        charts.append(entry)
    scan, page = scan_entry(directory / PAGE_SCAN)
    page["readings"] = [_reading(r) for r in read_chart_page(scan, 2)]

    # Pillow's bilinear rotate on float32 images, which the deskew relies on.
    rng = np.random.default_rng(5)
    small = (rng.random((23, 37)) * 100).astype(np.float32)
    rotations = []
    for angle, centre, fill in ((-2.75, None, 50.0), (0.35, None, 7.25), (3.0, (11.5, 20.0), 99.0),
                                (-5.95, (30.0, 4.5), 0.0), (0.0, None, 1.0)):  # fmt: skip
        turned = Image.fromarray(small, mode="F").rotate(
            angle, resample=Image.Resampling.BILINEAR, center=centre, fillcolor=fill
        )
        rotations.append({"angle": angle, "centre": centre, "fill": fill,
                          "pixels": _floats(np.asarray(turned))})  # fmt: skip
    return {
        "blocking": blocking,
        "charts": charts,
        "page": page,
        "rotate_input": _floats(small),
        "rotate_shape": list(small.shape),
        "rotations": rotations,
    }, written


def _reading(reading: Any) -> dict[str, Any]:
    return {
        "levels": _ints(reading.levels),
        "lightness": _floats(reading.lightness),
        "strip": _floats(reading.strip),
        "orientation": reading.orientation,
        "paper": reading.paper,
    }


TIFF_CASES = (
    ("grey16.tif", "uint16", "minisblack", (300.0, 300.0), "INCH"),
    ("grey8.tif", "uint8", "minisblack", None, None),
    ("grey16-white.tif", "uint16", "miniswhite", (240.0, 240.0), "INCH"),
    ("grey16-cm.tif", "uint16", "minisblack", (118.0, 118.0), "CENTIMETER"),
    ("grey16-nounit.tif", "uint16", "minisblack", (72.0, 72.0), "NONE"),
)


def devices_vectors(directory: Path) -> tuple[dict[str, Any], list[Path]]:
    """Scanner (eSCL) and printer (CUPS lp) behaviour, and TIFF files for image I/O."""
    import tifffile

    from openquad.escl import (
        ScanError,
        ScanSettings,
        parse_avahi,
        parse_dns_sd_browse,
        parse_dns_sd_resolve,
        scan,
    )
    from openquad.imageio import load_grey, read_dpi, save_rgb
    from openquad.printing import PrintError, PrintJob, list_printers, send

    settings = [
        {"dpi": 300, "width": 2550, "height": 3300, "intent": "Document"},
        {"dpi": 600, "width": 1275, "height": 1650, "intent": "Photo"},
        {"dpi": 75, "width": 100, "height": 200, "intent": "Preview"},
    ]
    for entry in settings:
        entry["xml"] = ScanSettings(**entry).xml().decode()  # type: ignore[arg-type]

    jpeg = b"\xff\xd8\xff\xe0fake-jpeg"
    scenarios: list[tuple[str, str, list[tuple[int, str, str]]]] = [
        ("ok", "876298000000.local:80",
         [(201, "http://876298000000.local/eSCL/ScanJobs/42", ""), (200, "", "jpeg"),
          (200, "", "")]),
        ("busy", "http://192.168.1.20:8080/",
         [(503, "", ""), (503, "", ""), (201, "/eSCL/ScanJobs/7/", ""), (503, "", ""),
          (200, "", "jpeg"), (200, "", "")]),
        ("refused", "scanner.local", [(409, "", "<error>it's busy</error>")]),
        ("epson-https-job", "EPSON255E1C.local:443",
         [(201, "https://EPSON255E1C.local:443/eSCL/ScanJobs/feaf5e67/", ""), (200, "", "jpeg"),
          (200, "", "")]),
        ("no-image", "scanner.local", [(201, "ScanJobs/9", ""), (500, "", "oops"), (-1, "", "")]),
        ("never-free", "scanner.local", [(503, "", "")] * 10),
    ]  # fmt: skip
    scans = []
    for name, host, responses in scenarios:
        queue = list(responses)
        calls: list[dict[str, Any]] = []
        sleeps: list[float] = []

        def fetch(method: str, url: str, body: bytes | None) -> tuple[int, str, bytes]:
            calls.append({"method": method, "url": url, "body": body.decode() if body else None})  # noqa: B023
            status, location, payload = queue.pop(0)  # noqa: B023
            if status == -1:
                raise ScanError("gone")
            return status, location, jpeg if payload == "jpeg" else payload.encode()

        output = directory / "scan-output.jpg"
        try:
            scan(host, output, fetch=fetch, sleep=sleeps.append)
            result: dict[str, Any] = {"image": output.read_bytes().hex()}
            output.unlink()
        except ScanError as exc:
            result = {"error": str(exc)}
        scans.append({"name": name, "host": host, "responses": responses, "calls": calls,
                      "sleeps": sleeps, **result})  # fmt: skip

    avahi = (
        "+;en0;IPv4;Canon\\032MG3600\\032series;_uscan._tcp;local\n"
        "=;en0;IPv4;Canon\\032MG3600\\032series;_uscan._tcp;local;876298000000.local;"
        '192.168.1.20;80;"rs=eSCL"\n'
    )
    columns = "Timestamp     A/R    Flags  if Domain               Service Type         "
    add = "20:29:23.021  Add        2  11 local.               "
    browse = (
        "Browsing for _uscan._tcp.local.\n"
        f"{columns}Instance Name\n"
        f"{add}_uscan._tcp.         Canon MG3600 series\n"
        f"{add}_uscan._tcp.         Canon MG3600 series\n"
        f"{add}_ipp._tcp.           Other\n"
    )
    resolve = (
        "20:29:43.311  Canon\\032MG3600\\032series._uscan._tcp.local. can be reached at "
        "876298000000.local.:80 (interface 11)\n"
    )
    discovery = {
        "avahi": avahi,
        "avahi_found": [list(x) for x in parse_avahi(avahi)],
        "browse": browse,
        "browse_found": parse_dns_sd_browse(browse),
        "resolve": resolve,
        "resolve_found": parse_dns_sd_resolve(resolve),
        "resolve_odd": parse_dns_sd_resolve("x can be reached at somewhere (if 1)"),
    }

    jobs = []
    for kwargs in (
        {},
        {"ppi": 341.5, "copies": 2, "paper": "4x6"},
        {"ppi": 342.5, "title": "Negative: green"},
        {"paper": "A4", "landscape": True},
        {"options": (("MediaType", "photographic-glossy"), ("print-quality", "5"))},
    ):
        job = PrintJob(Path("/tmp/openquad/neg.tif"), "Canon_MG3600_series", **kwargs)
        entry = {k: v for k, v in kwargs.items() if k != "options"}
        entry["options"] = [list(o) for o in job.options]
        entry["command"] = job.command()
        jobs.append(entry)

    written = []
    rng = np.random.default_rng(13)
    tiffs = []
    for name, dtype, photometric, resolution, unit in TIFF_CASES:
        top = 65535 if dtype == "uint16" else 255
        pixels = rng.integers(0, top + 1, (5, 7)).astype(dtype)
        path = directory / name
        tifffile.imwrite(path, pixels, photometric=photometric, resolution=resolution,
                         resolutionunit=unit)  # fmt: skip
        written.append(path)
        grey = load_grey(path)
        tiffs.append({"file": name, "pixels": _ints(grey.pixels), "shape": list(grey.pixels.shape),
                      "dpi": list(grey.dpi) if grey.dpi else None})  # fmt: skip

    class Done:
        def __init__(self, code: int, out: str, err: str = "") -> None:
            self.returncode, self.stdout, self.stderr = code, out, err

    sent = []
    target = directory / "grey8.tif"
    for code, out, err in ((0, "request id is Canon_MG3600_series-3144 (1 file(s))\n", ""),
                           (1, "", "lp: The printer or class does not exist.\n"),
                           (0, "queued\n", "")):  # fmt: skip
        job = PrintJob(target, "Canon_MG3600_series")
        try:
            outcome: dict[str, Any] = {"id": send(job, lambda c: Done(code, out, err))}  # type: ignore[arg-type,return-value]  # noqa: B023
        except PrintError as exc:
            outcome = {"error": str(exc)}
        sent.append({"code": code, "stdout": out, "stderr": err, **outcome})
    printers = list_printers(lambda c: Done(0, "Canon_MG3600_series\nPDF\n\n"))  # type: ignore[arg-type,return-value]

    sys.path.insert(0, str(ROOT))
    from openquad.printing import media_and_quality, parse_ppd
    from tests import ppd_fixtures

    ppds = []
    for name in ("CANON", "AIRPRINT", "OTHER"):
        text = getattr(ppd_fixtures, name)
        options = parse_ppd(text)
        media, quality = media_and_quality(options)
        ppds.append({
            "name": name, "text": text,
            "options": [{"keyword": o.keyword, "label": o.label, "default": o.default,
                         "choices": [list(c) for c in o.choices]} for o in options],
            "media": media.keyword if media else None,
            "quality": quality.keyword if quality else None,
        })  # fmt: skip

    rgb = rng.integers(0, 65536, (4, 6, 3)).astype(np.uint16)
    path = directory / "rgb16.tif"
    save_rgb(path, rgb, dpi=(200.0, 200.0))
    written.append(path)
    rgb_file = {"file": path.name, "pixels": _ints(rgb), "dpi": list(read_dpi(path) or ())}
    return {
        "scan_settings": settings,
        "scans": scans,
        "discovery": discovery,
        "jobs": jobs,
        "send": sent,
        "printers": printers,
        "ppds": ppds,
        "tiffs": tiffs,
        "rgb_tiff": rgb_file,
    }, written


def session_vectors(directory: Path) -> tuple[dict[str, Any], list[Path]]:
    """Loading photos of every kind, and what a print session renders and reports."""
    import tifffile
    from PIL import Image

    from openquad.photo import load_photo
    from openquad.session import PrintSession

    rng = np.random.default_rng(17)
    ramp = np.tile(np.linspace(0, 255, 24), (18, 1))
    written = []

    def save(name: str, image: Any, **kwargs: Any) -> None:
        path = directory / name
        image.save(path, **kwargs)
        written.append(path)

    grey8 = ramp.astype(np.uint8)
    save("photo-grey.png", Image.fromarray(grey8, "L"), dpi=(300, 300))
    noisy = np.clip(ramp[..., None] + rng.integers(-1, 2, (18, 24, 3)), 0, 255).astype(np.uint8)
    save("photo-rgb-grey.png", Image.fromarray(noisy, "RGB"))
    colour = rng.integers(0, 256, (18, 24, 3)).astype(np.uint8)
    save("photo-colour.png", Image.fromarray(colour, "RGB"), dpi=(240, 240))
    rgba = np.dstack([noisy, np.full((18, 24), 255, np.uint8)])
    rgba[:4, :, 3] = 0  # a transparent band, as left by resizing a canvas
    rgba[:, -3:, 3] = 0
    rgba[8:12, 5:9, 3] = 128  # partly transparent: goes onto paper white
    save("photo-rgba.png", Image.fromarray(rgba, "RGBA"))
    la = np.dstack([grey8, np.where(ramp > 128, 255, 60).astype(np.uint8)])
    save("photo-la.png", Image.fromarray(la, "LA"))
    save("photo-palette.png", Image.fromarray(colour, "RGB").quantize(16))
    tiff16 = (np.tile(np.linspace(0, 65535, 24), (18, 1))).astype(np.uint16)
    path = directory / "photo-grey16.tif"
    tifffile.imwrite(path, tiff16, photometric="minisblack", resolution=(360, 360),
                     resolutionunit="INCH")  # fmt: skip
    written.append(path)
    rgba16 = np.dstack([np.stack([tiff16] * 3, -1), np.full((18, 24), 65535, np.uint16)])
    rgba16[:, :2, 3] = 0
    rgba16[:, :2, :3] = 0
    path = directory / "photo-rgba16.tif"
    tifffile.imwrite(path, rgba16, photometric="rgb", extrasamples=["unassalpha"])
    written.append(path)
    # Colour photos with their own ICC profile, kept for printing in colour.
    profile = _rgb_profile()
    save("photo-colour-icc.png", Image.fromarray(colour, "RGB"), dpi=(200, 200),
         icc_profile=profile)  # fmt: skip
    colour16 = rng.integers(0, 65536, (18, 24, 4)).astype(np.uint16)
    colour16[..., 3] = 65535
    colour16[:3, :, 3] = 0  # a transparent band, cropped off
    colour16[6:9, 4:8, 3] = 30000  # partly transparent: onto paper white
    path = directory / "photo-colour16.tif"
    tifffile.imwrite(path, colour16, photometric="rgb", extrasamples=["unassalpha"],
                     iccprofile=profile)  # fmt: skip
    written.append(path)

    photos = []
    for path in written:
        photo = load_photo(path)
        photos.append({"file": path.name, "shape": list(photo.pixels.shape),
                       "pixels": _ints(photo.pixels), "dpi": list(photo.dpi) if photo.dpi else None,
                       "converted": photo.converted, "cropped": photo.cropped,
                       "colour": None if photo.colour is None else _ints(photo.colour),
                       "has_profile": photo.icc_profile is not None})  # fmt: skip

    calibration = ROOT / "calibration-data" / "canon-mg3600-plain" / "canon-plain.oqcal"
    process = directory / "session-process.oqproc"
    from openquad.chart import ProcessCurve

    levels = np.rint(np.linspace(0, 65535, 257)).astype(np.uint16)
    curve = np.rint(65535 * (levels / 65535.0) ** 0.8).astype(np.uint16)
    process.write_text(
        ProcessCurve(levels, curve, colour="orange", created="2026-10-24T00:00:00+00:00").to_json()
        + "\n"
    )
    written.append(process)
    configurations: list[dict[str, Any]] = [
        {"photo": "photo-grey16.tif"},
        {"photo": "photo-grey16.tif", "preset": "black-red", "calibration": True, "paper": "4x6"},
        {"photo": "photo-grey.png", "fit": False, "ppi": 12.5},
        {"photo": "photo-grey.png", "fit": False},
        {"photo": "photo-rgb-grey.png", "fit": False},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 40.0,
         "negative_colour": "green", "mirror": True, "safe_edge": 0.25},
        {"photo": "photo-grey16.tif", "mode": "negative", "process": True, "safe_edge": 0.1},
        {"photo": "photo-grey16.tif", "mode": "negative", "max_size": [2.0, 3.0],
         "safe_edge": 0.25},
        {"photo": "photo-grey16.tif", "max_size": [2.5, 1.5]},
        {"photo": "photo-grey16.tif", "max_size": [40.0, 30.0], "paper": "4x6"},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 20.0,
         "safe_edge": 0.2, "outline": 0.15},
        {"photo": "photo-grey16.tif", "mode": "negative", "max_size": [2.0, 3.0],
         "safe_edge": 0.25, "outline": 0.1},
        {"photo": "photo-grey16.tif", "mode": "negative", "max_size": [4.0, 5.0],
         "safe_edge": 0.25, "outline": 0.0625, "units": "mm"},
        {"photo": "photo-grey16.tif", "fit": False, "ppi": 7.0, "units": "mm"},
        {"photo": "photo-grey16.tif", "fit": False, "ppi": 20.0, "guide": True,
         "registration": True},
        {"photo": "photo-grey16.tif", "registration": True, "max_size": [3.0, 2.0]},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 20.0,
         "negative_colour": "orange", "safe_edge": 0.3, "outline": 0.05, "guide": True,
         "registration": True},
        {"photo": "photo-colour.png", "colour_print": True, "fit": False},
        {"photo": "photo-colour-icc.png", "colour_print": True, "preset": "black-red",
         "calibration": True, "paper": "4x6"},
        {"photo": "photo-colour16.tif", "colour_print": True, "fit": False, "ppi": 20.0,
         "guide": True, "registration": True},
        {"photo": "photo-colour-icc.png", "colour_print": True, "mode": "negative",
         "fit": False, "ppi": 40.0},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 8.0,
         "placement": [1.0, 2.0]},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 8.0,
         "placement": [-3.0, 50.0], "paper": "5x7", "safe_edge": 0.3, "units": "mm"},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 3.0,
         "placement": [1.0, 1.0]},
        {"photo": "photo-grey16.tif", "fit": False, "ppi": 8.0, "placement": [1.0, 1.0]},
        {"photo": "photo-grey16.tif", "landscape": True, "paper": "4x6"},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 8.0,
         "placement": [1.0, 0.5], "landscape": True, "paper": "5x7"},
        {"photo": "photo-grey16.tif", "mode": "negative", "landscape": True, "wedge": True,
         "paper": "4x6"},
        {"photo": "photo-grey16.tif", "preset": "black-red", "calibration": True, "wedge": True},
        {"photo": "photo-grey.png", "fit": False, "ppi": 20.0, "guide": True, "wedge": True,
         "wedge_side": "left", "wedge_gap": 0.3, "wedge_separate": True},
        {"photo": "photo-grey16.tif", "mode": "negative", "process": True, "mirror": True,
         "safe_edge": 0.1, "wedge": True, "wedge_side": "top", "units": "mm"},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 20.0,
         "mirror": True, "outline": 0.15, "wedge": True, "wedge_side": "right", "wedge_gap": 0.0},
        {"photo": "photo-colour16.tif", "colour_print": True, "fit": False, "ppi": 20.0,
         "wedge": True, "colour_wedge": True, "wedge_side": "right", "wedge_gap": 0.5,
         "wedge_separate": True},
        {"photo": "photo-colour.png", "colour_print": True, "colour_wedge": True,
         "wedge_side": "top", "mirror": True},
        {"photo": "photo-grey16.tif", "mirror": True, "guide": True, "wedge": True},
        {"photo": "photo-colour.png", "colour_wedge": True, "wedge": True, "paper": "4x6"},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 8.0,
         "placement": [1.0, 2.0], "wedge": True},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 100.0,
         "outline": 0.02, "wedge": True, "wedge_gap": 0.03, "wedge_steps": 21,
         "wedge_width": 0.6, "wedge_style": "calibration", "wedge_labels": True},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 100.0,
         "mirror": True, "wedge": True, "wedge_side": "left", "wedge_gap": 0.05,
         "wedge_steps": 11, "wedge_labels": True},
        {"photo": "photo-grey.png", "fit": False, "ppi": 300.0, "wedge": True,
         "wedge_side": "right", "wedge_gap": 0.02, "wedge_steps": 11, "wedge_width": 0.2,
         "wedge_style": "calibration", "wedge_labels": True},
        {"photo": "photo-colour.png", "colour_print": True, "fit": False, "ppi": 100.0,
         "wedge": True, "colour_wedge": True, "wedge_side": "top", "wedge_labels": True,
         "wedge_steps": 51},
        {"photo": "photo-grey16.tif", "guide": True, "registration": True, "marks_in_fit": False},
        {"photo": "photo-grey16.tif", "fit": False, "ppi": 8.0, "registration": True,
         "marks_in_fit": False, "placement": [0.0, 0.0]},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 8.0,
         "marks_in_fit": False, "safe_edge": 0.75, "placement": [9.0, -1.0]},
        {"photo": "photo-grey16.tif", "mode": "negative", "outline": 0.1, "marks_in_fit": False,
         "max_size": [5.0, 7.0]},
        {"photo": "photo-grey16.tif", "mode": "negative", "marks_in_fit": False, "wedge": True,
         "wedge_gap": 0.2, "paper": "4x6"},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 20.0, "wedge": True,
         "wedge_gap": 0.3, "wedge_side": "left", "wedge_background": "black"},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 20.0, "wedge": True,
         "wedge_gap": 0.3, "wedge_side": "top", "wedge_background": "white", "mirror": True},
        {"photo": "photo-grey16.tif", "mode": "negative", "fit": False, "ppi": 20.0, "wedge": True,
         "wedge_gap": 0.3, "wedge_separate": True, "wedge_background": "black"},
        {"photo": "photo-colour.png", "colour_print": True, "fit": False, "ppi": 20.0,
         "guide": True, "wedge": True, "colour_wedge": True, "wedge_gap": 0.2,
         "wedge_background": "black"},
    ]  # fmt: skip
    sessions = []
    for config in configurations:
        session = PrintSession()
        session.open(directory / config["photo"])
        session.set_preset(config.get("preset", "neutral"))
        if config.get("calibration"):
            session.set_calibration(calibration)
        session.set_paper(config.get("paper", "Letter"))
        session.landscape = config.get("landscape", False)
        session.fit = config.get("fit", True)
        session.ppi = config.get("ppi")
        session.set_mode(config.get("mode", "print"))
        if config.get("process"):
            session.set_process(process)
        elif "negative_colour" in config:
            session.set_negative_colour(config["negative_colour"])
        session.mirror = config.get("mirror", False)
        session.safe_edge = config.get("safe_edge", 0.25)
        session.max_size = tuple(config["max_size"]) if "max_size" in config else None
        session.outline = config.get("outline", 0.0)
        session.guide = config.get("guide", False)
        session.registration = config.get("registration", False)
        session.set_units(config.get("units", "in"))
        session.printer = "Canon_MG3600_series"
        session.set_colour_print(config.get("colour_print", False))
        session.wedge = config.get("wedge", False)
        session.colour_wedge = config.get("colour_wedge", False)
        session.set_wedge_side(config.get("wedge_side", "bottom"))
        session.set_wedge_gap(config.get("wedge_gap", 0.25))
        session.wedge_separate = config.get("wedge_separate", False)
        session.set_wedge_steps(config.get("wedge_steps", 31))
        session.set_wedge_width(config.get("wedge_width", 0.4))
        session.set_wedge_style(config.get("wedge_style", "strip"))
        session.wedge_labels = config.get("wedge_labels", False)
        session.marks_in_fit = config.get("marks_in_fit", True)
        session.set_wedge_background(config.get("wedge_background", "colour"))
        session.set_placement(tuple(config["placement"]) if "placement" in config else None)
        rendered = session.render_print()
        sessions.append({**config, "ppi_used": session.effective_ppi(),
                         "prints_colour": session.prints_colour,
                         "size": list(session.size_inches()), "fits": session.fits_on_paper(),
                         "summary": session.summary(), "notes": session.notes,
                         "placed": session.placed, "position": list(session.page_position()),
                         "rendered_shape": list(rendered.shape),
                         "rendered": _ints(rendered)})  # fmt: skip
    # Grey wedges on their own, with numbers every step, every 2nd and 5th.
    from openquad.wedge import grey_wedge

    grey_wedges = []
    for length, thickness, horizontal, steps, calibration_style, frame, band, first, *rest in (
        (330, 24, True, 11, False, 0, 36, False), (200, 30, False, 21, True, 3, 48, True),
        (120, 40, True, 31, True, 2, 24, True), (510, 12, False, 51, False, 0, 60, False),
        (60, 5, True, 11, True, 4, 0, False), (210, 40, True, 21, False, 0, 24, False, True),
        (180, 30, False, 21, False, 0, 0, True, True), (50, 2, True, 21, False, 0, 0, False, True),
    ):  # fmt: skip
        gradient = bool(rest and rest[0])
        made = grey_wedge(length, thickness, horizontal, steps, calibration_style, frame, band,
                          first, gradient)  # fmt: skip
        grey_wedges.append({"length": length, "thickness": thickness, "horizontal": horizontal,
                            "steps": steps, "calibration": calibration_style, "frame": frame,
                            "band": band, "band_first": first, "gradient": gradient,
                            "shape": list(made.shape),
                            "sha256": _digest(made)["sha256"]})  # fmt: skip
    return {"photos": photos, "calibration": calibration.read_text(), "sessions": sessions,
            "grey_wedges": grey_wedges}, written  # fmt: skip


def _rgb_profile() -> bytes:
    """A small sRGB ICC profile made by Little CMS, the same on every run and system."""
    from PIL import ImageCms

    data = bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    data[24:36] = bytes(12)  # no creation date
    data[84:100] = bytes(16)  # no profile ID (an MD5 that would cover the date)
    return bytes(data)


def _jp2_with(
    data: bytes, dpi: tuple[float, float] | None = None, icc: bytes | None = None
) -> bytes:
    """A JP2 from Pillow with a capture resolution ('resc') and an ICC profile (a 'colr' box,
    method 2) put into its header, neither of which Pillow writes."""
    import struct

    from openquad.jpeg2000 import _boxes

    def box(kind: bytes, content: bytes) -> bytes:
        return struct.pack(">I4s", 8 + len(content), kind) + content

    out = b""
    for kind, start, end in _boxes(data, 0, len(data)):
        content = data[start:end]
        if kind == b"jp2h":
            parts = b""
            for sub, s, e in _boxes(data, start, end):
                if sub == b"colr" and icc is not None:
                    parts += box(b"colr", bytes([2, 0, 0]) + icc)
                else:
                    parts += box(sub, data[s:e])
            if dpi is not None:
                # dots per metre, as numerator / denominator x 10^exponent with 1 and 0
                per_metre = [round(d * 10000 / 254) for d in dpi]
                resc = struct.pack(">HHHHbb", per_metre[1], 1, per_metre[0], 1, 0, 0)
                parts += box(b"res ", box(b"resc", resc))
            content = parts
        out += box(kind, content)
    return out


def formats_vectors(directory: Path) -> tuple[dict[str, Any], list[Path]]:
    """JPEG 2000 photos of every kind, read straight through OpenJPEG and as photos, and how
    an XCF is handed to GIMP."""
    import shutil

    from PIL import Image

    from openquad import xcf
    from openquad.jpeg2000 import read_jpeg2000
    from openquad.photo import load_photo

    rng = np.random.default_rng(29)
    written = []

    def save(
        name: str, image: Any, dpi: Any = None, icc: bytes | None = None, **kwargs: Any
    ) -> None:
        path = directory / name
        image.save(path, **kwargs)
        if dpi is not None or icc is not None:
            path.write_bytes(_jp2_with(path.read_bytes(), dpi, icc))
        written.append(path)

    ramp = np.tile(np.linspace(0, 255, 40), (32, 1)).astype(np.uint8)
    save("jp2-grey8.jp2", Image.fromarray(ramp, "L"), dpi=(300, 300))
    ramp16 = np.tile(np.linspace(0, 65535, 40), (32, 1)).astype(np.uint16)
    save("jp2-grey16.j2k", Image.fromarray(ramp16))
    colour = rng.integers(0, 256, (32, 40, 3)).astype(np.uint8)
    save("jp2-rgb8-icc.jp2", Image.fromarray(colour, "RGB"), dpi=(240, 180), icc=_rgb_profile())
    rgba = np.dstack([colour, np.full((32, 40), 255, np.uint8)])
    rgba[:, :3, 3] = 0  # a transparent band, cropped off
    rgba[9:13, 5:9, 3] = 100  # partly transparent: onto paper white
    save("jp2-rgba8.jp2", Image.fromarray(rgba, "RGBA"))
    la = np.dstack([ramp, np.where(ramp > 128, 255, 60).astype(np.uint8)])
    save("jp2-la8.jp2", Image.fromarray(la, "LA"))
    layers = directory / "layers.xcf"  # a two-layer XCF, for the tests that run a real GIMP
    shutil.copyfile(ROOT / "fixtures" / "layers.xcf", layers)
    for fixture in sorted((ROOT / "fixtures" / "jpeg2000").glob("*.j*")):
        path = directory / f"jp2-{fixture.name}"
        shutil.copyfile(fixture, path)
        written.append(path)

    files = []
    for path in written:
        raw, dpi, profile = read_jpeg2000(path)
        photo = load_photo(path)
        files.append({
            "file": path.name, "lossy": "lossy" in path.name,
            "shape": list(raw.shape), "bits": 16 if raw.dtype == np.uint16 else 8,
            "raw": _ints(raw), "dpi": list(dpi) if dpi else None,
            "profile_length": len(profile) if profile else 0,
            "photo": {"shape": list(photo.pixels.shape), "pixels": _ints(photo.pixels),
                      "converted": photo.converted, "cropped": photo.cropped,
                      "colour": None if photo.colour is None else _ints(photo.colour),
                      "has_profile": photo.icc_profile is not None},
        })  # fmt: skip
    gimp = {"script": xcf.SCRIPT, "console_names": list(xcf.CONSOLE_NAMES),
            "arguments": xcf.command(Path("gimp-console"))[1:], "needs_gimp": xcf.NEEDS_GIMP,
            "signature": xcf.SIGNATURE.decode()}  # fmt: skip
    return {"jpeg2000": files, "xcf": gimp}, [*written, layers]


def _digest(pixels: Any) -> dict[str, Any]:
    """Shape and SHA-256 of a uint16 image (little-endian), for images too big to list."""
    import hashlib

    array = np.ascontiguousarray(pixels, dtype="<u2")
    return {"shape": list(array.shape), "sha256": hashlib.sha256(array.tobytes()).hexdigest()}


def wizards_vectors(directory: Path) -> dict[str, Any]:
    """What the calibration wizards print, save and judge."""
    from openquad.calibrate import assess
    from openquad.chart import (
        ChartLayout,
        ChartReading,
        ProcessCurve,
        chart_negative,
        chart_page,
        chart_photo,
        reading_to_json,
        tone_errors,
    )
    from openquad.greybalance import Calibration, comparison_page, load_calibration
    from openquad.measure import Measurement
    from openquad.targets import framed_target

    data = ROOT / "calibration-data" / "canon-mg3600-plain"
    canon = load_calibration(data / "canon-plain.oqcal")
    identity = Calibration.identity()
    levels = np.rint(np.linspace(0, 65535, 257)).astype(np.uint16)
    green = ProcessCurve(levels, np.rint(65535 * (levels / 65535.0) ** 1.2).astype(np.uint16))
    darker = ProcessCurve(
        np.array([0, 65535], dtype=np.uint16), np.array([0, 32768], dtype=np.uint16), "orange"
    )
    renders = {
        "framed_target": _digest(framed_target(dpi=50)),
        "comparison_identity": _digest(comparison_page(identity, 50)),
        "comparison_canon": _digest(comparison_page(canon, 50)),
        "chart_photo": _digest(chart_photo(dpi=50)),
        "chart_photo_compact_2": _digest(chart_photo(ChartLayout.compact(), 50, index=2)),
        "chart_negative": _digest(chart_negative("green", green, mirror=True, dpi=50)),
        "chart_page": _digest(chart_page(["green", "orange"], [None, darker], dpi=60)),
        "chart_page_marked": _digest(chart_page(["green", "orange"], [None, darker], True, 60,
                                                0.8, guide=True, registration=True)),
        "chart_negative_marked": _digest(chart_negative("orange", None, False, 50 * 1.3,
                                                        safe_edge=0.25 / 1.3, guide=True,
                                                        registration=True)),
    }  # fmt: skip
    from openquad.blocking import blocking_scale
    from openquad.chart import chart_scale, page_scale

    scales = {
        "blocking": [[*box, blocking_scale(box)] for box in ((8.0, 10.0), (4.0, 6.0), (5.0, 3.0))],
        "chart": [[*box, chart_scale(box)] for box in ((8.0, 10.0), (4.0, 4.0))],
        "page": [[count, *box, page_scale(count, box)] for count, box in
                 ((1, (8.0, 10.0)), (2, (8.0, 10.0)), (3, (4.0, 6.0)))],
        "page_unturned": [[count, *box, page_scale(count, box, turn=False)] for count, box in
                          ((1, (7.5, 10.0)), (2, (10.0, 7.5)))],
    }  # fmt: skip

    assessments = []
    for session, prefix in (("2026-10-20", "m4"), ("2026-10-20", "m6"), ("2026-10-22", "m8")):
        texts = [(data / session / f"{prefix}-{kind}.json").read_text() for kind in
                 ("uncorrected", "corrected")]  # fmt: skip
        plain, corrected = (Measurement.from_json(t) for t in texts)
        result = assess(plain, corrected)
        assessments.append({
            "uncorrected": texts[0], "corrected": texts[1],
            "worst_cast": result.worst_cast, "mean_cast": result.mean_cast,
            "worst_tone": result.worst_tone, "mean_tone": result.mean_tone,
            "uncorrected_cast": result.uncorrected_cast, "next_step": result.next_step,
            "summary": result.summary(), "measurement_json": corrected.to_json(),
        })  # fmt: skip

    reading_data = json.loads((directory / "reading.json").read_text())
    results = []
    for entry in reading_data["page"]["readings"]:
        reading = ChartReading(
            levels=np.array(entry["levels"], dtype=np.uint16),
            lightness=np.array(entry["lightness"]),
            strip=np.array(entry["strip"]),
            orientation=entry["orientation"],
            paper=entry["paper"],
        )
        errors = np.abs(tone_errors(reading))
        results.append({"worst": float(errors.max()), "mean": float(errors.mean()),
                        "white": reading.white, "black": reading.black,
                        "json": reading_to_json(reading)})  # fmt: skip
    import openquad.blocking as blocking
    from openquad.negative import MIXTURE_COLOURS, STANDARD_COLOURS

    labels = blocking._draw_labels
    blocking._draw_labels = lambda sheet, layout, dpi: None
    try:  # Swift draws the colour names with the system font; compare everything else
        renders["blocking_sheet"] = _digest(blocking.blocking_sheet(dpi=50))
        renders["blocking_sheet_mirrored"] = _digest(
            blocking.blocking_sheet(dpi=60, mirror=True, safe_edge=0.3)
        )
        mixtures = blocking.BlockingLayout(colours=MIXTURE_COLOURS)
        renders["blocking_sheet_mixtures"] = _digest(blocking.blocking_sheet(mixtures, dpi=50))
        marked = blocking.blocking_sheet(dpi=50, scale=1.4, guide=True, registration=True)
        renders["blocking_sheet_marked"] = _digest(marked)
    finally:
        blocking._draw_labels = labels
    return {
        "standard_colours": list(STANDARD_COLOURS),
        "mixture_colours": list(MIXTURE_COLOURS),
        "identity_levels": _ints(identity.levels),
        "identity_curves": _ints(identity.curves),
        "renders": renders,
        "scales": scales,
        "assessments": assessments,
        "chart_results": results,
    }


def _sheet_photo(width: int, height: int, seed: int) -> Any:
    """A made-up photo both languages build the same way."""
    y, x = np.mgrid[0:height, 0:width]
    return ((x * 977 + y * 613 + seed * 4999) % 65536).astype(np.uint16)


def contactsheet_vectors() -> dict[str, Any]:
    """Contact sheet grids, cells, resizing and whole sheets (without file names)."""
    from openquad.contactsheet import SheetLayout, cells, grid, make_sheet, resize

    sample = _sheet_photo(7, 5, 3)
    resizes = []
    for region, size in (((0, 0, 7, 5), (3, 2)), ((1, 1, 5, 3), (2, 2)), ((0, 0, 7, 5), (11, 8)),
                         ((2, 0, 3, 5), (3, 5)), ((0, 0, 7, 5), (1, 1))):  # fmt: skip
        resizes.append({"region": list(region), "size": list(size),
                        "pixels": _ints(resize(sample, region, size))})  # fmt: skip
    grids = []
    grid_cases = [
        (4, 1.5, (1000, 1000), 0, 0), (3, 3.0, (300, 1000), 0, 0), (16, 1.0, (1000, 1000), 10, 0),
        (7, 0.6667, (900, 600), 8, 12), (11, 1.25, (450, 600), 9, 0),
    ]  # fmt: skip
    for count, aspect, room, gap, label in grid_cases:
        found = grid(count, aspect, room, gap, label)
        grids.append({"count": count, "aspect": aspect, "room": list(room), "gap": gap,
                      "label": label, "grid": list(found)})  # fmt: skip
    sizes = [(60, 40), (40, 60), (75, 50), (30, 30), (90, 30)]
    cases = []
    sheet_cases: list[tuple[list[tuple[int, int]], dict[str, Any], float]] = [
        (sizes, {"width": 3.0, "height": 4.0, "gap": 0.1}, 40.0),
        (sizes, {"width": 3.0, "height": 4.0, "gap": 0.1, "background": "white", "crop": True,
                 "wedge": True}, 40.0),
        (sizes * 3 + [(50, 70)], {"width": 7.5, "height": 10.0, "wedge": True}, 30.0),
        ([(4, 3)], {"width": 2.0, "height": 2.0, "gap": 0.0}, 50.0),
        (sizes[:3], {"width": 4.0, "height": 3.0, "labels": True, "gap": 0.2}, 45.0),
    ]  # fmt: skip
    for photos, layout, dpi in sheet_cases:
        sheet_layout = SheetLayout(**{**layout, "labels": False})
        boxes, wedge = cells(photos, SheetLayout(**layout), dpi)
        pixels = [_sheet_photo(w, h, i) for i, (w, h) in enumerate(photos)]
        cases.append({"sizes": [list(p) for p in photos], "layout": layout, "dpi": dpi,
                      "cells": [[b.left, b.top, b.width, b.height] for b in boxes],
                      "wedge": list(wedge) if wedge else None,
                      "sheet": _digest(make_sheet(pixels, None, sheet_layout, dpi))})  # fmt: skip
    return {"sample": _ints(sample), "resizes": resizes, "grids": grids, "cases": cases}


def separations_vectors(directory: Path) -> dict[str, Any]:
    """Tonal separations: band strengths, coat LUTs, numbered negatives with clear targets,
    and a print session rendering every negative (uses session-process.oqproc)."""
    from openquad.marks import target_mask
    from openquad.negative import NegativeSettings, label_left, make_negative
    from openquad.separations import SeparationPlan, coat_lut, step_test, strength
    from openquad.session import PrintSession
    from openquad.stacking import ARRANGEMENTS, StackPlan, arranged_steps, ink, stack_lut

    positions = np.arange(211) / 210.0  # Swift: Double(i) / 210

    def float_digest(values: Any) -> str:  # JSON floats don't round-trip exactly in Swift
        import hashlib

        return hashlib.sha256(np.ascontiguousarray(values, dtype="<f8").tobytes()).hexdigest()

    plans = []
    for splits, steps, overlap in [
        ([10, 20], 30, 0.0), ([10, 20], 30, 2.0), ([5, 12, 25], 30, 5.0), ([7], 21, 3.5),
        ([1, 2, 3, 4, 5], 6, 1.0), ([], 30, 0.0),
    ]:  # fmt: skip
        plan = SeparationPlan.from_steps(splits, steps, overlap)
        plans.append({
            "splits": splits, "steps": steps, "overlap": overlap, "describe": plan.describe(),
            "bands": [list(b) for b in plan.bands],
            "strength": [float_digest(strength(plan, k, positions)) for k in range(plan.count)],
            "luts": [_digest(coat_lut(plan, k)) for k in range(plan.count)],
        })  # fmt: skip
    even = [list(SeparationPlan.even(n).splits) for n in range(1, 7)]
    labels = [[width, edge, cell, n, label_left(width, edge, cell, n)]
              for width, edge, cell in [(1200, 100, 8), (600, 100, 8), (260, 100, 8), (90, 13, 1)]
              for n in range(1, 7)]  # fmt: skip
    sheets = [(200, 160, 40, 300.0), (61, 47, 13, 300.0), (20, 20, 1, 300.0)]
    targets = [{"width": w, "height": h, "band": b, "dpi": d,
                "on": _ints(np.flatnonzero(target_mask(w, h, b, d)))}
               for w, h, b, d in sheets]  # fmt: skip
    photo = np.tile(np.rint(np.linspace(0, 65535, 30)).astype(np.uint16), (12, 1))
    negatives = []
    for colour, mirror, edge, registration, label, clear in [
        ("orange", False, 0.5, True, 1, True), ("green", True, 0.5, True, 3, True),
        ("black", False, 0.5, False, 2, True), ("red", False, 0.05, True, 6, False),
    ]:  # fmt: skip
        settings = NegativeSettings(colour=colour, mirror=mirror, safe_edge=edge,
                                    registration=registration, guide=True, label=label,
                                    clear_targets=clear)  # fmt: skip
        negatives.append({"colour": colour, "mirror": mirror, "safe_edge": edge,
                          "registration": registration, "label": label, "clear": clear,
                          **_digest(make_negative(photo, settings, 100.0))})  # fmt: skip
    session = PrintSession()
    session.open(directory / "photo-grey16.tif")
    session.set_mode("negative")
    session.fit, session.ppi, session.registration = False, 40.0, True
    session.set_process(directory / "session-process.oqproc")
    session.set_separation(SeparationPlan.from_steps([10, 20], 30, 1.0))
    rendered = [_digest(session.render_layer(session._photo().pixels, k)) for k in range(3)]
    summaries = []
    for k in range(3):
        session.set_layer(k)
        summaries.append(session.summary())
    session.set_coats_curve(directory / "session-process.oqproc")
    coated = [_digest(session.render_layer(session._photo().pixels, k)) for k in range(3)]
    coated_summary = session.summary()
    session.wedge = True  # each negative's wedge goes through its own band and curve
    wedged = [_digest(session.render_layer(session._photo().pixels, k)) for k in range(3)]
    session.wedge = False
    stacks = []
    cases: list[tuple[list[tuple[int, ...]], int, float]] = [
        ([(0, 30), (0, 30)], 30, 0.0), ([(0, 30), (0, 15, 80)], 30, 2.0),
        ([(0, 15), (15, 30)], 30, 2.0), ([(2, 20), (1, 7), (9, 20, 35)], 21, 3.5),
    ]  # fmt: skip
    for ranges, steps, blend in cases:
        stack = StackPlan.from_steps(
            [(r[0], r[1], r[2] / 100 if len(r) > 2 else 1.0) for r in ranges], steps, blend
        )
        stacks.append({
            "ranges": [[*r, 100][:3] for r in ranges], "steps": steps, "blend": blend,
            "describe": stack.describe(),
            "ink": [float_digest(ink(stack, k, positions)) for k in range(stack.count)],
            "luts": [_digest(stack_lut(stack, k)) for k in range(stack.count)],
        })  # fmt: skip
    arranged = [{"name": a, "count": n, "steps": s, "ranges": [list(r) for r in
                 arranged_steps(a, n, s)]} for a in ARRANGEMENTS for n in (2, 3, 4)
                for s in (30, 21)]  # fmt: skip
    session.set_stack(StackPlan.from_steps([(0, 30), (0, 15, 0.8)], 30, 2.0))
    stacked = [_digest(session.render_layer(session._photo().pixels, k)) for k in range(2)]
    session.set_layer(1)
    stacked_summary = session.summary()
    # Layers: an 8-bit colour cut-out and a premultiplied 16-bit one, the photo's size.
    import tifffile
    from PIL import Image

    from openquad.layering import load_layer

    height, width = session._photo().pixels.shape
    yy, xx = np.mgrid[0:height, 0:width]
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    near = (xx < width // 2) & (yy > height // 4)
    rgba[near] = (200, 120, 60, 255)
    rgba[(xx == width // 2) & (yy > height // 4)] = (200, 120, 60, 100)
    Image.fromarray(rgba, "RGBA").save(directory / "layer-rgba.png")
    alpha = np.where(xx > width // 3, (xx * 65535 // width), 0).astype(np.uint16)
    grey = ((yy * 65535 // height).astype(np.uint64) * alpha // 65535).astype(np.uint16)
    tifffile.imwrite(directory / "layer-assoc.tif", np.stack([grey, alpha], -1),
                     photometric="minisblack", extrasamples=["assocalpha"])  # fmt: skip
    layer_files = []
    for name in ("layer-rgba.png", "layer-assoc.tif"):
        loaded = load_layer(directory / name)
        layer_files.append({"file": name, "grey": _digest(loaded.grey)["sha256"],
                            "alpha": _digest(loaded.alpha)["sha256"]})  # fmt: skip
    session.set_layers([directory / "layer-rgba.png", directory / "layer-assoc.tif"])
    layered = [_digest(session.render_layer(session._photo().pixels, k)) for k in range(4)]
    session.set_layer(2)
    layered_summary = session.summary()
    session.wedge = True
    layered_wedge = _digest(session.render_layer(session._photo().pixels, 1))
    session.wedge = False
    return {
        "layer_files": layer_files, "layered": layered, "layered_summary": layered_summary,
        "layered_wedge": layered_wedge,
        "stacks": stacks, "arranged": arranged,
        "stacked": stacked, "stacked_summary": stacked_summary,
        "plans": plans, "even": even, "labels": labels,
        "targets": targets, "photo": {"height": 12, "width": 30, "pixels": _ints(photo)},
        "negatives": negatives, "session": {"rendered": rendered, "summaries": summaries,
                                           "coated": coated, "coated_summary": coated_summary,
                                           "wedged": wedged},
        "step_tests": [{"steps": n, "dpi": d, **_digest(step_test(n, d))} for n, d in
                       [(30, 300.0), (21, 100.0), (101, 20.0), (2, 72.0), (101, 300.0)]],
    }  # fmt: skip


def colour_separations_vectors(directory: Path) -> dict[str, Any]:
    """Colour separations: the pigments, each separation's coat densities, its split on a
    small grid, the coat images and proof of a colour photo, and a session's summary."""
    from openquad.colour_separations import (
        DEFAULT_COATS,
        GRID,
        PIGMENTS,
        ColourSeparation,
        coat_density,
        coat_image,
        proof,
        strength_lut,
    )  # fmt: skip
    from openquad.photo import load_photo
    from openquad.session import PrintSession

    photo = load_photo(directory / "photo-colour16.tif")
    assert photo.colour is not None
    colour = photo.colour
    separations = []
    for names, saturation in [
        (DEFAULT_COATS, 1.0), (("Cyanotype blue", "Burnt sienna"), 1.6),
        (("Phthalo blue", "Quinacridone magenta", "Hansa yellow", "Lamp black"), 0.5),
        (("Van Dyke brown", "Phthalo green", "Hansa yellow"), 0.0),
        (DEFAULT_COATS, 2.0),
    ]:  # fmt: skip
        sep = ColourSeparation(tuple(PIGMENTS[n] for n in names), saturation)
        separations.append({
            "coats": [list(c) for c in sep.coats], "saturation": saturation,
            "describe": sep.describe(),
            "density": [coat_density(c) for c in sep.coats],
            "grid5": _floats(strength_lut(sep, 5)),
            "coat_images": [_ints(coat_image(colour, sep, k)) for k in range(sep.count)],
            "proof": _ints(proof(colour, sep)),
        })  # fmt: skip
    session = PrintSession()
    session.open(directory / "photo-colour16.tif")
    session.set_mode("negative")
    session.fit, session.ppi, session.registration = False, 40.0, True
    session.set_colour_separation(ColourSeparation.default())
    summaries = []
    for k in range(3):
        session.set_layer(k)
        summaries.append(session.summary())
    session.wedge, session.mirror = True, True
    session.set_wedge_side("left")
    wedged = [_digest(session.render_layer(session._source(), k)) for k in range(3)]
    return {
        "grid": GRID, "pigments": {n: list(c) for n, c in PIGMENTS.items()},
        "default": list(DEFAULT_COATS), "photo": {"height": colour.shape[0],
                                                  "width": colour.shape[1]},
        "separations": separations, "session": {"summaries": summaries, "wedged": wedged},
    }  # fmt: skip


def _printer_xyz(encoded: Any) -> Any:
    """D50 XYZ of a simulated printer (the colour tests' one) for RGB sent (0-1)."""
    from openquad.colour import d65_to_d50, linear_rgb_to_xyz

    linear = srgb_to_linear(encoded)
    mixed = 0.8 * linear + 0.2 * linear.mean(axis=-1, keepdims=True)
    tinted = mixed * np.array([0.92, 0.9, 0.84]) + np.array([0.01, 0.009, 0.008])
    return d65_to_d50(linear_rgb_to_xyz(tinted))


def sheared(page: np.ndarray, degrees: float, margin: int = 40) -> np.ndarray:
    """A page image with paper round it, each row shifted round(y * tan) pixels: a small tilt
    made with whole pixels only, so Swift builds the same image."""
    from openquad.quadfile import MAX_VALUE

    height, width = page.shape[:2]
    out = np.full((height + 2 * margin, width + 2 * margin, 3), MAX_VALUE, dtype=page.dtype)
    slope = math.tan(math.radians(degrees))
    for y in range(height):
        x = margin + round(y * slope)
        out[margin + y, x : x + width] = page[y]
    return out


def colour_calibration_vectors() -> dict[str, Any]:
    """The colour target, measuring it, the profile and the verification page."""
    from datetime import UTC, datetime

    from openquad.colour import d65_to_d50, delta_e_2000, lab_to_xyz, xyz_to_lab
    from openquad.colour_profile import (
        black_point,
        build_profile,
        compensate_black,
        icc_profile,
        invert,
    )
    from openquad.colour_target import (
        ColourMeasurement,
        _frames,
        _locate,
        _tilt,
        make_target,
        measure_target,
        straightened,
        target_page,
    )
    from openquad.colour_verify import (
        VerificationTarget,
        make_verification,
        refine,
        verification_colours,
        verify,
    )
    from openquad.measure import MeasureError
    from openquad.quadfile import MAX_VALUE
    from openquad.scanner_profile import CURVE_POINTS, ScannerModel

    rng = np.random.default_rng(5)
    xyz = rng.uniform(0.0, 1.0, (40, 3))
    lab1, lab2 = rng.uniform(-60, 90, (40, 3)), rng.uniform(-60, 90, (40, 3))
    lab1[:, 0], lab2[:, 0] = np.abs(lab1[:, 0]), np.abs(lab2[:, 0])
    maths = {
        "xyz": _floats(xyz),
        "lab_d50": _floats(xyz_to_lab(xyz, D50)),
        "back": _floats(lab_to_xyz(xyz_to_lab(xyz, D50), D50)),
        "d50": _floats(d65_to_d50(xyz)),
        "lab1": _floats(lab1),
        "lab2": _floats(lab2),
        "delta_e": _floats(delta_e_2000(lab1, lab2)),
        "permutation": _ints(np.random.default_rng(7).permutation(300)),
        "uniform": _floats(np.random.default_rng(13).uniform(0.03, 0.97, 30)),
    }
    small, fine = make_target(), make_target(9)
    page = target_page(small, 0, dpi=60)
    scan = page.astype(np.float64) / MAX_VALUE
    plain = measure_target([scan], small)
    grid = np.linspace(0, 1, CURVE_POINTS)
    scanner = ScannerModel(
        "poly",
        np.stack([grid**2.1, grid**2.0, grid**2.2]),
        np.random.default_rng(3).uniform(-0.1, 0.6, (11, 3)),
        scanner="Test scanner",
    )
    scanner = ScannerModel.from_json(scanner.to_json())  # as saved (rounded), as Swift reads it
    flipped = np.ascontiguousarray(scan[::-1, ::-1])
    modelled = measure_target([flipped], small, scanner)
    tilts = []
    padded = sheared(page, 0.0).astype(np.float64) / MAX_VALUE  # paper round the page
    centre = (padded.shape[1] / 2, padded.shape[0] / 2)
    for degrees in (0.15, -0.8, 2.5, -4.0):
        # Turned with the straightening itself, which Swift reproduces exactly.
        tilted = straightened(padded, -degrees, centre)
        frame = _frames(tilted)[0]
        case: dict[str, Any] = {
            "degrees": degrees,
            "frame": list(frame),
            "tilt": round(_tilt(tilted, frame, small), 9),  # a median of slopes: exact digits
        }
        try:
            located, _, straight = _locate(tilted, small)
            case["result"] = located
            case["straight_sum"] = int(np.rint(straight * 65535).astype(np.int64).sum())
            case["xyz"] = _floats(measure_target([tilted], small).xyz)
        except MeasureError as exc:
            case["result"] = str(exc)
        tilts.append(case)
    targets = {
        "tilts": tilts,
        "sent": _ints(small.sent),
        "columns": small.columns,
        "pages": len(small.pages),
        "json": small.to_json(),
        "fine_sent": _ints(fine.sent),
        "fine_columns": fine.columns,
        "fine_pages": [len(p) for p in fine.pages],
        "page_size": [page.shape[1], page.shape[0]],
        "page_rows": _ints(page.astype(np.int64).sum(axis=(1, 2))),
        "page_columns": _ints(page.astype(np.int64).sum(axis=(0, 2))),
        "plain_xyz": _floats(plain.xyz),
        "plain_lab": _floats(plain.lab),
        "plain_paper": _floats(plain.paper_xyz),
        "plain_summary": plain.summary(),
        "scanner_model": scanner.to_json(),
        "modelled_xyz": _floats(modelled.xyz),
        "modelled_lab": _floats(modelled.lab),
    }
    paper = _printer_xyz(np.ones(3))
    sent = small.sent / MAX_VALUE
    printed = _printer_xyz(sent)
    measurement = ColourMeasurement(small.sent, printed, xyz_to_lab(printed, paper), paper)
    report = build_profile([measurement])
    model = report.model
    wanted = np.random.default_rng(9).uniform([5, -70, -70], [98, 70, 70], (60, 3))
    created = datetime(2026, 11, 24, 12, 0, 0, tzinfo=UTC)
    profile = icc_profile(model, "Test printer", report.tables, created=created)
    every = 37
    black = black_point(model)
    profiles = {
        "measured_lab": _floats(measurement.lab),
        "paper": _floats(paper),
        "smoothing": model.smoothing,
        "nodes": _floats(model.nodes),
        "held_out": _floats(report.held_out),
        "fitted": _floats(report.fitted),
        "neutral_cast": _floats(report.neutral_cast),
        "summary": report.summary(),
        "model_json": model.to_json(),
        "wanted": _floats(wanted),
        "inverse": _floats(invert(model, wanted)),
        "black": _floats(black),
        "compensated": _floats(compensate_black(wanted, black)),
        "every": every,
        "a2b": _floats(report.tables.a2b),
        "b2a_perceptual": _floats(report.tables.b2a_perceptual[::every]),
        "b2a_colourimetric": _floats(report.tables.b2a_colourimetric[::every]),
        "gamut": _floats(report.tables.gamut[::every]),
        "icc_size": len(profile),
        "icc_head": _ints(np.frombuffer(profile[: 132 + 12 * 11], dtype=np.uint8)),
    }
    made = make_verification(model)
    verification = VerificationTarget.from_json(made.to_json())  # as saved, as Swift reads it
    check = measurement_of(verification.target.sent, paper)
    verified = verify(check, verification)
    names, groups, colours = verification_colours()
    verifications = {
        "names": names,
        "groups": groups,
        "wanted": _floats(colours),
        "page_names": made.names,
        "page_sent": _ints(verification.target.sent),
        "printable": [bool(v) for v in verification.printable],
        "json": verification.to_json(),
        "measured_lab": _floats(check.lab),
        "delta_e": _floats(verified.delta_e),
        "assessment": verified.assessment(),
        "passed": verified.passed,
        "summary": verified.summary(),
        "refined": _floats(refine(model, check).nodes),
    }
    return {"maths": maths, "target": targets, "profile": profiles, "verify": verifications}


def measurement_of(sent: Any, paper: Any) -> Any:
    """The simulated printer's measurement of patches sent (0-65535), drifted a little."""
    from openquad.colour import xyz_to_lab
    from openquad.colour_target import ColourMeasurement
    from openquad.quadfile import MAX_VALUE

    printed = _printer_xyz(sent / MAX_VALUE) * np.array([1.0, 0.97, 0.94])
    return ColourMeasurement(sent, printed, xyz_to_lab(printed, paper), paper)


def export(directory: Path) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name, data in (
        ("colour", colour_vectors()),
        ("quadfile", quadfile_vectors()),
        ("curves", curves_vectors()),
        ("separate", separate_vectors()),
        ("composite", composite_vectors()),
        ("negative", negative_vectors()),
        ("paper", paper_vectors()),
        ("calibration", calibration_vectors()),
        ("builds", builds_vectors()),
        ("contactsheet", contactsheet_vectors()),
        ("colour-calibration", colour_calibration_vectors()),
    ):
        path = directory / f"{name}.json"
        path.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
        written.append(path)
    measured, images = measure_vectors(directory)
    path = directory / "measure.json"
    path.write_text(json.dumps(measured, separators=(",", ":")) + "\n", encoding="utf-8")
    read, prints = reading_vectors(directory)
    reading_path = directory / "reading.json"
    reading_path.write_text(json.dumps(read, separators=(",", ":")) + "\n", encoding="utf-8")
    devices, files = devices_vectors(directory)
    devices_path = directory / "devices.json"
    devices_path.write_text(json.dumps(devices, separators=(",", ":")) + "\n", encoding="utf-8")
    sessions, photos = session_vectors(directory)
    session_path = directory / "session.json"
    session_path.write_text(json.dumps(sessions, separators=(",", ":")) + "\n", encoding="utf-8")
    separations_path = directory / "separations.json"
    separations_path.write_text(
        json.dumps(separations_vectors(directory), separators=(",", ":")) + "\n", encoding="utf-8"
    )
    colour_path = directory / "colour-separations.json"
    colour_path.write_text(
        json.dumps(colour_separations_vectors(directory), separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    formats, formats_files = formats_vectors(directory)
    formats_path = directory / "formats.json"
    formats_path.write_text(json.dumps(formats, separators=(",", ":")) + "\n", encoding="utf-8")
    wizards_path = directory / "wizards.json"
    wizards_path.write_text(
        json.dumps(wizards_vectors(directory), separators=(",", ":")) + "\n", encoding="utf-8"
    )
    return [*written, path, reading_path, devices_path, session_path, separations_path,
            colour_path, formats_path, wizards_path, *images,
            *prints, *files, *photos, *formats_files]  # fmt: skip


def main(argv: list[str]) -> None:
    directory = Path(argv[1]) if len(argv) > 1 else DEFAULT_DIR
    for path in export(directory):
        print(f"wrote {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")


if __name__ == "__main__":
    main(sys.argv)
