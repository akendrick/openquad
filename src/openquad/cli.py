"""OpenQuad command line: make targets, tone images, calibrate and print them."""

from __future__ import annotations

import argparse
import re
import shlex
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import numpy as np
import tifffile
from numpy.typing import NDArray
from PIL import Image

from openquad import __version__
from openquad.blocking import BlockingLayout, analyse, blocking_scale, blocking_sheet
from openquad.chart import (
    PAGE_EDGE,
    SMOOTHING,
    ChartReading,
    ProcessCurve,
    build_process_curve,
    chart_negative,
    chart_page,
    chart_photo,
    chart_scale,
    clipped_tones,
    clipping_advice,
    load_process,
    page_scale,
    read_chart,
    read_chart_page,
    save_process,
    tone_errors,
)
from openquad.colour_convert import to_device
from openquad.colour_profile import build_profile, save_profile
from openquad.colour_target import (
    ColourMeasurement,
    labelled,
    load_target,
    make_target,
    measure_target,
    save_measurement,
    target_page,
)
from openquad.colour_verify import DAMPING, ColourRun, ColourRunError, colour_profiles
from openquad.composite import DEFAULT_PRESET, PRESETS, composite
from openquad.contactsheet import BACKGROUNDS, MAX_PHOTOS, SheetLayout, make_sheet
from openquad.curve_export import FORMATS, export_curve
from openquad.escl import INTENTS, Fetch, ScanError, ScanSettings, http_fetch, scan
from openquad.greybalance import (
    Calibration,
    build_calibration,
    comparison_page,
    load_calibration,
    save_calibration,
)
from openquad.imageio import GreyImage, read_dpi, save_grey, save_rgb, srgb_profile
from openquad.layering import (
    MAX_FRONT,
    Layer,
    describe,
    film_contents,
    film_count,
    layered_image,
    load_layer,
)
from openquad.linearize import linearize, tone_report
from openquad.measure import Measurement, load_scan, measure_pair, measure_scan
from openquad.negative import (
    DEFAULT_COLOUR,
    FRONT_COLOURS,
    FRONT_CORNERS,
    FRONT_SHAPES,
    MIXTURE_COLOURS,
    NEGATIVE_COLOURS,
    FrontMark,
    NegativeSettings,
    make_negative,
    negative_ppi,
)
from openquad.paper import DEFAULT_MARGIN, box_ppi, fit_ppi
from openquad.photo import Photo, load_photo
from openquad.printing import PrintError, PrintJob, Runner, list_printers, run_command, send
from openquad.scanner_profile import (
    KINDS,
    Corners,
    draw_boxes,
    load_model,
    profile_scanner,
    read_reference,
    save_report,
)
from openquad.separations import (
    DEFAULT_STEPS,
    MAX_SEPARATIONS,
    SeparationPlan,
    coat_image,
    step_test,
)
from openquad.settings import data_dir
from openquad.stacking import (
    ARRANGEMENTS,
    FACE_TO_FACE,
    StackPlan,
    stack_image,
    stack_label,
    stack_test,
)
from openquad.targets import framed_target, step_wedge, wedge_levels

DEFAULT_DPI = 300.0


def _colours(text: str) -> list[str]:
    names = [name.strip() for name in text.split(",") if name.strip()]
    unknown = [name for name in names if name not in NEGATIVE_COLOURS]
    if not names or unknown:
        raise argparse.ArgumentTypeError(
            f"choose from {', '.join(NEGATIVE_COLOURS)} (comma-separated), got {text!r}"
        )
    return names


def _option(text: str) -> tuple[str, str]:
    name, sep, value = text.partition("=")
    if not sep or not name:
        raise argparse.ArgumentTypeError(f"expected NAME=VALUE, got {text!r}")
    return (name, value)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="openquad", description=__doc__)
    parser.add_argument("--version", action="version", version=f"openquad {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    target = commands.add_parser("target", help="make a target TIFF to print")
    target.add_argument("-o", "--output", type=Path, required=True, help="TIFF to write")
    target.add_argument(
        "--kind",
        choices=[
            "wedge",
            "grey-balance",
            "comparison",
            "blocking",
            "chart",
            "steps",
            "chart-photo",
            "colour",
        ],
        default="wedge",
        help="wedge: greyscale step wedge; grey-balance: framed RGB target to scan; "
        "comparison: uncorrected + corrected targets on one page (needs --calibration); "
        "blocking: digital-negative colour test sheet; "
        "chart: ChartThrob-style process chart as a negative (--colour, --process); "
        "steps: numbered step scale over a continuous gradient, to print through a separation "
        "(openquad negative --separations); "
        "chart-photo: the process chart as a greyscale photo, to print through a separation "
        "and read with openquad chart (calibrates the coats together); "
        "colour: colour target (about 250 RGB patches, one page; --fine for 768 over two), "
        "with its layout saved beside it as JSON for openquad measure-colour",
    )
    target.add_argument(
        "--fine", action="store_true", help="colour: 9 levels a channel (two pages) instead of 6"
    )
    target.add_argument("--steps", type=int,
                        help="wedge patches (default 21); for --kind steps, the step "
                             "scale (default 30)")  # fmt: skip
    target.add_argument("--patch-width", type=int, default=100, help="wedge pixels (default 100)")
    target.add_argument("--patch-height", type=int, default=100, help="wedge pixels (default 100)")
    target.add_argument("--vertical", action="store_true", help="wedge: stack top to bottom")
    target.add_argument("--dpi", type=float, default=DEFAULT_DPI, help="resolution (default 300)")
    target.add_argument("--calibration", type=Path, help="grey-balance: apply this calibration")
    target.add_argument("--mirror", action="store_true", help="blocking/chart: mirror the sheet")
    target.add_argument("--size", metavar="WxH", type=_inches_pair,
                        help="blocking/chart: enlarge or shrink the sheet to fit within W x H "
                             "inches, safe edge included (turned to match)")  # fmt: skip
    _mark_arguments(target, "blocking/chart: ")
    target.add_argument(
        "--mixtures",
        action="store_true",
        help="blocking: the ink-mixture chart (10 printable colours) instead of the usual 6",
    )
    target.add_argument(
        "--colour",
        type=_colours,
        default=["green"],
        help="chart: negative colour, or several stacked on one page, e.g. green,orange",
    )
    target.add_argument(
        "--process",
        type=Path,
        action="append",
        default=[],
        help="chart: print through this process curve (one per colour, in order)",
    )

    comp = commands.add_parser("composite", help="tone a greyscale TIFF with colour layers")
    comp.add_argument("input", type=Path, help="16-bit (or 8-bit) greyscale TIFF")
    comp.add_argument("-o", "--output", type=Path, required=True, help="sRGB TIFF to write")
    comp.add_argument(
        "--preset",
        choices=sorted(PRESETS),
        default=DEFAULT_PRESET,
        help=f"colour layers (default {DEFAULT_PRESET}: no toning)",
    )
    comp.add_argument("--dpi", type=float, help="override the input's resolution")
    comp.add_argument("--calibration", type=Path, help="grey-balance calibration to apply")

    commands.add_parser("presets", help="list the colour-layer presets")

    crt = commands.add_parser("chart", help="read a scanned print of the process chart")
    crt.add_argument("scan", type=Path, help="scan of the contact print (JPEG, PNG or TIFF)")
    crt.add_argument(
        "--colours",
        type=_colours,
        default=None,
        help="a page of stacked charts, top to bottom, e.g. green,orange",
    )
    crt.add_argument(
        "--process",
        type=Path,
        action="append",
        default=[],
        help="process curve each chart was printed through (one per chart, in order)",
    )
    crt.add_argument(
        "-o", "--output", type=Path, help="process curve (.oqproc) to write; NAME-COLOUR for a page"
    )
    crt.add_argument("--film", default="", help="film it was made for")
    crt.add_argument("--printing", default="", help="printer and print dialog settings")
    crt.add_argument(
        "--smoothing",
        choices=list(SMOOTHING),
        default="medium",
        help="how much the curve evens out patch-to-patch noise (default medium)",
    )

    crv = commands.add_parser(
        "curve", help="export a process curve for other software, or apply it to a photo"
    )
    crv.add_argument("curve", type=Path, help="process curve (.oqproc)")
    crv.add_argument(
        "output",
        type=Path,
        help=f"file to write: {', '.join(FORMATS)}, or .tif (with --image) for the curved photo",
    )
    crv.add_argument("--image", type=Path, help="photo to apply the curve to (16-bit grey TIFF)")

    blk = commands.add_parser("blocking", help="read a scanned print of the blocking test")
    blk.add_argument("scan", type=Path, help="scan of the exposed print (JPEG, PNG or TIFF)")
    blk.add_argument("--mixtures", action="store_true", help="it is the ink-mixture chart")

    neg = commands.add_parser("negative", help="make a digital negative for contact printing")
    neg.add_argument("input", type=Path, help="greyscale photo (any bit depth; RGB/RGBA grey too)")
    neg.add_argument("-o", "--output", type=Path, required=True, help="negative TIFF to write")
    neg.add_argument("--colour", choices=sorted(NEGATIVE_COLOURS), default=DEFAULT_COLOUR,
                     help="ink colour of the negative (default black)")  # fmt: skip
    neg.add_argument("--mirror", action="store_true", help="flip left to right")
    neg.add_argument("--safe-edge", type=float, default=0.25, help="opaque border, inches (0.25)")
    neg.add_argument("--no-mark", action="store_true", help="leave the front indication mark out")
    front = neg.add_mutually_exclusive_group()
    front.add_argument("--front-text", metavar="TEXT",
                       help="custom front mark: 1-2 characters or emoji")  # fmt: skip
    front.add_argument("--double-front", action="store_true",
                       help="F top left cut clear, F bottom left black")  # fmt: skip
    neg.add_argument("--front-corner", choices=FRONT_CORNERS, default="top-left",
                     help="the front mark's corner (default top-left)")  # fmt: skip
    neg.add_argument("--front-colour", choices=FRONT_COLOURS, default="white",
                     help="white: clear; black: ink; both: shape")  # fmt: skip
    neg.add_argument("--front-shape", choices=FRONT_SHAPES, default="square",
                     help="the clear shape behind the mark with --front-colour both")  # fmt: skip
    neg.add_argument("--outline", type=float, default=0.0, metavar="INCHES",
                     help="black outline inside the safe edge (default none)")  # fmt: skip
    neg.add_argument("--process", type=Path, help="process curve (.oqproc) to apply first")
    _mark_arguments(neg)
    size = neg.add_mutually_exclusive_group()
    size.add_argument("--dpi", type=float, help="print resolution (default: the photo's own)")
    size.add_argument("--fit", metavar="PAPER", help="size photo + safe edge to fit PAPER")
    neg.add_argument("--max-size", metavar="WxH", type=_inches_pair,
                     help="with --fit: also keep within W x H inches, safe edge included "
                          "(e.g. 8x10 for the tissue; turned to match the photo)")  # fmt: skip
    seps = neg.add_argument_group(
        "separations", "split the negative by tone into several, printed one after another in "
        "register on one sheet (writes OUTPUT-1of3.tif, OUTPUT-2of3.tif, ...)")  # fmt: skip
    seps.add_argument("--separations", type=int, default=1, metavar="N",
                      help=f"how many negatives (1-{MAX_SEPARATIONS}; default 1)")  # fmt: skip
    seps.add_argument("--splits", type=_step_list, metavar="STEPS",
                      help="where the bands meet, in steps from paper white, lightest first "
                           "(e.g. 10,20; default: even bands)")  # fmt: skip
    seps.add_argument("--steps", type=int, default=DEFAULT_STEPS,
                      help=f"the step scale --splits and --overlap count on "
                           f"(default {DEFAULT_STEPS})")  # fmt: skip
    seps.add_argument("--overlap", type=float, default=0.0, metavar="STEPS",
                      help="how many steps neighbouring bands blend over (default 0)")  # fmt: skip
    seps.add_argument("--stack", metavar="RANGES",
                      help="instead: negatives sandwiched together for one exposure, to build up "
                           "density. duplicates, boost or split (with --separations N, default "
                           "2), or each negative's range of steps, full density to clear film, "
                           "with a strength if under 100%% (e.g. 0-30,0-15 or 0-30,0-15@80). "
                           "--overlap rounds off the ends")  # fmt: skip
    seps.add_argument("--layer", action="append", default=[], type=Path, metavar="CUTOUT",
                      help="or layered in depth: a cut-out of what is nearer (the photo's size, "
                           "the rest transparent; repeat, nearest first, up to 2). Each layer goes "
                           "on two films, nearer ones nearest the tissue, where they print "
                           "sharpest")  # fmt: skip
    seps.add_argument("--layer-process", action="append", default=[], metavar="K=CURVE",
                      help="process curve for negative K alone "
                           "(repeat; the others use --process)")  # fmt: skip
    seps.add_argument(
        "--face-to-face",
        action="store_true",
        help="with a stack of 2: mirror film 2, to sandwich the films ink to ink "
        "(film 2 on the tissue ink side up, film 1 on it ink side down)",
    )
    seps.add_argument("--coats-curve", type=Path, metavar="CURVE",
                      help="the coats calibrated together: a curve read from the chart photo "
                           "printed through every negative, applied before splitting")  # fmt: skip

    # fmt: off
    stk = commands.add_parser(
        "stack-test", help="one sheet comparing a single negative with stacks of two or more")
    stk.add_argument("-o", "--output", type=Path, required=True,
                     help="writes OUTPUT-1of2.tif, OUTPUT-2of2.tif, ...: sandwich them")
    stk.add_argument("--stack", action="append", metavar="RANGES",
                     help="a stack to compare (repeat; as for negative --stack; default: "
                          "duplicates, boost and split)")
    stk.add_argument("--negatives", type=int, default=2, metavar="N",
                     help="films for duplicates, boost and split (default 2)")
    stk.add_argument("--no-single", action="store_true", help="leave the single negative out")
    stk.add_argument("--width", type=float, metavar="INCHES",
                     help="make the sheet this wide, safe edge included (default about 7)")
    stk.add_argument("--blend", type=float, default=2.0, metavar="STEPS",
                     help="how many steps a negative's ends are rounded off over (default 2)")
    stk.add_argument("--photo", type=Path, help="also print this photo small through each stack")
    stk.add_argument("--process", type=Path, help="process curve (.oqproc) for every film")
    stk.add_argument("--colour", default=DEFAULT_COLOUR, choices=sorted(NEGATIVE_COLOURS),
                     help=f"ink colour, without --process (default {DEFAULT_COLOUR})")
    stk.add_argument("--mirror", action="store_true", help="flip left to right")
    stk.add_argument("--note", default="", help="added to the label (printer, film, date)")
    stk.add_argument("--dpi", type=float, default=300.0, help="resolution (default 300)")
    # fmt: on

    sheet = commands.add_parser("contact-sheet", help="up to 16 photos as thumbnails on one sheet")
    sheet.add_argument("inputs", type=Path, nargs="+", metavar="PHOTO", help="photos (1-16)")
    sheet.add_argument("-o", "--output", type=Path, required=True, help="greyscale TIFF to write")
    sheet.add_argument(
        "--size",
        metavar="WxH",
        type=_inches_pair,
        default=(7.5, 10.0),
        help="sheet size in inches (default 7.5x10: Letter inside 0.5 in margins)",
    )
    sheet.add_argument("--dpi", type=float, default=DEFAULT_DPI, help="resolution (default 300)")
    sheet.add_argument("--gap", type=float, default=0.15, help="inches between photos (0.15)")
    sheet.add_argument(
        "--background",
        choices=BACKGROUNDS,
        default="black",
        help="sheet background (default black)",
    )
    sheet.add_argument("--crop", action="store_true", help="crop photos to fill their cells")
    sheet.add_argument(
        "--wedge", action="store_true", help="a 21-step greyscale wedge at the bottom"
    )
    sheet.add_argument("--labels", action="store_true", help="file names under the photos")

    prt = commands.add_parser("print", help="print a TIFF through the printer's normal driver")
    prt.add_argument("input", type=Path, help="TIFF to print")
    prt.add_argument("--printer", required=True, help="CUPS printer name (see 'printers')")
    prt.add_argument("--paper", default="Letter", help="page size (default Letter)")
    prt.add_argument("--copies", type=int, default=1)
    size = prt.add_mutually_exclusive_group()
    size.add_argument("--ppi", type=float, help="print resolution; default: the file's own DPI")
    size.add_argument(
        "--fit", action="store_true", help="scale to fit the paper with 0.5 in margins"
    )
    prt.add_argument(
        "--preset",
        choices=sorted(PRESETS),
        help="tone a greyscale input first (default: print the file as it is)",
    )
    prt.add_argument("--calibration", type=Path, help="grey-balance calibration to apply")
    prt.add_argument(
        "--colour-profile",
        type=Path,
        help="print a colour photo through this OpenQuad printer profile (openquad profile): "
        "converted from its own profile, sent as sRGB as the colour target was",
    )
    prt.add_argument("--title", help="job title shown in the print queue")
    prt.add_argument(
        "--option",
        type=_option,
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="extra driver option passed to lp -o (repeatable)",
    )
    prt.add_argument("--dry-run", action="store_true", help="show the lp command, don't print")

    commands.add_parser("printers", help="list printers set up on this computer")

    scn = commands.add_parser("scan", help="scan the platen over eSCL (AirScan) to a JPEG")
    scn.add_argument(
        "--host",
        required=True,
        help="scanner host, e.g. 876298000000.local; host:443 or https://host for scanners "
        "that answer only over https (Epson)",
    )
    scn.add_argument("-o", "--output", type=Path, required=True, help="JPEG to write")
    scn.add_argument("--dpi", type=int, default=300, help="scan resolution (default 300)")
    scn.add_argument(
        "--intent", choices=INTENTS, default="Document", help="scanner mode (default Document)"
    )

    msr = commands.add_parser("measure", help="measure a scanned grey-balance target")
    msr.add_argument("scan", type=Path, help="scan of the printed target (JPEG, PNG or TIFF)")
    msr.add_argument("-o", "--output", type=Path, required=True, help="measurement JSON")
    msr.add_argument("--calibration", type=Path, help="calibration used when printing it")
    msr.add_argument(
        "--pair",
        action="store_true",
        help="scan of a comparison page: writes OUTPUT-uncorrected.json and -corrected.json",
    )

    gb = commands.add_parser("greybalance", help="build a grey-balance calibration")
    gb.add_argument("measurement", type=Path, help="measurement JSON from 'measure'")
    gb.add_argument("-o", "--output", type=Path, required=True, help="calibration to write")
    gb.add_argument(
        "--damping", type=float, default=1.0, help="fraction of each correction to apply (0-1)"
    )
    gb.add_argument(
        "--shadow-damping", type=float, help="damping for the darkest steps (17-21) instead"
    )
    gb.add_argument("--printer", default="", help="printer it was made for")
    gb.add_argument("--paper", default="", help="paper it was made for")
    gb.add_argument("--settings", default="", help="driver settings it was made with")

    lin = commands.add_parser(
        "linearize", help="even out tone: fold a tone curve into a calibration"
    )
    lin.add_argument("measurement", type=Path, help="measurement of a target printed with CAL")
    lin.add_argument("--calibration", type=Path, required=True, help="CAL the target used")
    lin.add_argument("-o", "--output", type=Path, help="linearized calibration to write")

    sp = commands.add_parser(
        "scanner-profile", help="measure how well the scanner sees colour, from an IT8.7/2 target"
    )
    sp.add_argument(
        "scans", type=Path, nargs="+", help="scans of the target (two or more for repeatability)"
    )
    sp.add_argument(
        "--reference", type=Path, required=True, help="the target's CGATS reference file"
    )
    sp.add_argument(
        "--corners",
        action="append",
        required=True,
        help='patch centres in pixels, "x,y x,y x,y x,y x,y" for A1 A22 L1 GS0 GS23: '
        "once for all the scans, or once per scan",
    )
    sp.add_argument(
        "-o", "--output", type=Path, required=True, help="scanner model and report (JSON)"
    )
    sp.add_argument(
        "--model", choices=("auto", *KINDS), default="auto", help="scanner model (default auto)"
    )
    sp.add_argument("--scanner", default="", help="scanner it was made for")
    sp.add_argument(
        "--check-image", type=Path, help="PNG of the first scan with the sampled boxes outlined"
    )

    mc = commands.add_parser(
        "measure-colour", help="measure scans of the colour target (openquad target --kind colour)"
    )
    mc.add_argument("scans", type=Path, nargs="+", help="one scan of each page, in any order")
    mc.add_argument(
        "--target", type=Path, required=True, help="the target's layout (JSON written with it)"
    )
    mc.add_argument(
        "--scanner-model",
        type=Path,
        help="scanner model from openquad scanner-profile (without one the scan is taken as sRGB)",
    )
    mc.add_argument("-o", "--output", type=Path, required=True, help="measurement to write (JSON)")

    profile = commands.add_parser("profile", help="build a printer's colour profile (ICC)")
    profile_commands = profile.add_subparsers(dest="profile_command", metavar="ACTION")
    pb = profile_commands.add_parser(
        "build", help="build an ICC profile from measurements of the colour target"
    )
    pb.add_argument(
        "measurements",
        type=Path,
        nargs="+",
        help="openquad measure-colour results: one print, or several to average",
    )
    pb.add_argument("-o", "--output", type=Path, required=True, help="ICC profile to write (.icc)")
    pb.add_argument(
        "--description",
        help="the profile's name, as apps list it (default: the output's file name)",
    )
    pb.add_argument(
        "--smoothing",
        type=float,
        help="forward model smoothing (default: chosen by leaving patches out)",
    )
    ps = profile_commands.add_parser(
        "start", help="start a calibration run: a first profile, then verify and refine it"
    )
    ps.add_argument("folder", type=Path, help="run folder (everything for the run is kept here)")
    ps.add_argument("measurements", type=Path, nargs="+", help="colour target measurements")
    ps.add_argument("--name", required=True, help="profile file name, e.g. mg3600-plain")
    ps.add_argument("--description", default="", help="the profile's name, as apps list it")
    ps.add_argument("--printer", default="", help="CUPS printer the target was printed on")
    ps.add_argument("--paper", default="", help='paper it was printed on, e.g. "Letter plain"')
    ps.add_argument(
        "--settings", default="", help='how it was printed, e.g. "straight to the printer (lp)"'
    )
    pl = profile_commands.add_parser(
        "list", help="list the colour profiles in a library folder of calibration runs"
    )
    pl.add_argument(
        "folder", type=Path, nargs="?", help="folder of runs (default: the app's calibrations)"
    )
    pp = profile_commands.add_parser(
        "page", help="write the run's verification page, to print through its current profile"
    )
    pp.add_argument("folder", type=Path, help="run folder")
    pp.add_argument("--dpi", type=float, default=DEFAULT_DPI, help="resolution (default 300)")
    pp.add_argument(
        "--driver",
        action="store_true",
        help="the driver comparison instead: the same colours sent as plain sRGB, for the "
        "driver's own colour management to print",
    )
    pv = profile_commands.add_parser(
        "verify", help="measure scans of the verification page and judge the profile"
    )
    pv.add_argument("folder", type=Path, help="run folder")
    pv.add_argument("scans", type=Path, nargs="+", help="one scan of each page, in any order")
    pv.add_argument("--scanner-model", type=Path, help="scanner model (openquad scanner-profile)")
    pv.add_argument(
        "--driver", action="store_true", help="judge scans of the driver comparison page"
    )
    pr = profile_commands.add_parser(
        "refine", help="build the run's next profile from what the verification page measured"
    )
    pr.add_argument("folder", type=Path, help="run folder")
    pr.add_argument(
        "--damping",
        type=float,
        default=DAMPING,
        help=f"share of the measured error to correct (default {DAMPING:g})",
    )
    return parser


def _mark_arguments(parser: argparse.ArgumentParser, prefix: str = "") -> None:
    parser.add_argument("--guide", action="store_true",
                        help=f"{prefix}black guide line round the image, in the safe edge "
                             "(shows under a red safelight)")  # fmt: skip
    parser.add_argument("--registration", action="store_true",
                        help=f"{prefix}black registration marks in the safe edge")  # fmt: skip


def _calibration(path: Path | None) -> Calibration | None:
    return load_calibration(path) if path else None


def _colour_target(args: argparse.Namespace) -> None:
    target = make_target(9 if args.fine else 6)
    pages = len(target.pages)
    output: Path = args.output
    paths = (
        [output]
        if pages == 1
        else [
            output.with_name(f"{output.stem}-{i + 1}of{pages}{output.suffix}") for i in range(pages)
        ]
    )
    today = datetime.now().date().isoformat()
    for page, path in enumerate(paths):
        text = (
            f"OpenQuad colour target{' (fine)' if args.fine else ''} · {len(target.sent)} "
            f"patches · page {page + 1} of {pages} · {path.name} · {today}"
        )
        sheet = labelled(target_page(target, page, args.dpi), text, args.dpi)
        save_rgb(path, sheet, (args.dpi, args.dpi), srgb_profile())
        width, height = target.page_size(page)
        print(f"wrote {path} (page {page + 1} of {pages}, {width:.2f} x {height:.2f} in)")
    layout = output.with_suffix(".json")
    layout.write_text(target.to_json() + "\n", encoding="utf-8")
    print(f"wrote {layout} ({len(target.sent)} patches; keep it to measure the scans)")
    print("print it as you print photos (sRGB, no colour management changes), at 100%,")
    print(f"then scan each page: openquad measure-colour SCAN... --target {layout} -o OUT.json")


def _measure_colour(args: argparse.Namespace) -> None:
    model = load_model(args.scanner_model) if args.scanner_model else None
    measurement = measure_target(
        [load_scan(path) for path in args.scans], load_target(args.target), model
    )
    save_measurement(measurement, args.output)
    print(measurement.summary())
    print(f"wrote {args.output}")


def _profile(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    command = args.profile_command
    if command == "build":
        measurements = [_colour_measurement(path) for path in args.measurements]
        report = build_profile(measurements, args.smoothing)
        output: Path = args.output
        model_path = save_profile(report, output, args.description or output.stem)
        print(report.summary())
        print(f"wrote {output} and {model_path} (the forward model)")
    elif command == "start":
        measurements = [_colour_measurement(path) for path in args.measurements]
        run, summary = ColourRun.start(args.folder, args.name, measurements, args.description)
        labels = {"printer": args.printer, "paper_label": args.paper, "settings": args.settings}
        if any(labels.values()):
            run.extra.update(labels)
            run.save()
        print(summary)
        print(f"wrote {run.folder / run.current.profile} (round {run.current.version})")
        print(f"next: openquad profile page {run.folder}")
    elif command == "list":
        folder = args.folder or data_dir() / "calibrations"
        entries = colour_profiles(folder)
        for entry in entries:
            print(f"{entry.label}\n  {entry.path}")
        if not entries:
            print(f"no colour profiles in {folder}")
    elif command == "page" and args.driver:
        run = ColourRun.resume(args.folder)
        for path in run.make_driver_pages(args.dpi):
            print(f"wrote {path}")
        print("print it exactly as you printed the colour target: the driver's own colour")
        print(
            f"management does the work. Then: openquad profile verify --driver {run.folder} SCAN..."
        )
    elif command == "verify" and args.driver:
        run = ColourRun.resume(args.folder)
        scanner = load_model(args.scanner_model) if args.scanner_model else None
        print("The driver's own colour management:")
        print(run.measure_driver(args.scans, scanner).summary())
    elif command == "page":
        run = ColourRun.resume(args.folder)
        for path in run.make_pages(args.dpi):
            print(f"wrote {path}")
        print("print it exactly as you printed the colour target: the profile is already")
        print(f"applied to it. Then scan it: openquad profile verify {run.folder} SCAN...")
    elif command == "verify":
        run = ColourRun.resume(args.folder)
        scanner = load_model(args.scanner_model) if args.scanner_model else None
        verdict = run.measure(args.scans, scanner)
        print(verdict.summary())
        if not verdict.passed:
            print(f"next: openquad profile refine {run.folder}")
    elif command == "refine":
        run = ColourRun.resume(args.folder)
        current = run.refine(args.damping)
        print(f"wrote {run.folder / current.profile} (round {current.version})")
        print(f"next: openquad profile page {run.folder}")
    else:
        parser.parse_args(["profile", "--help"])


def _colour_measurement(path: Path) -> ColourMeasurement:
    return ColourMeasurement.from_json(path.read_text(encoding="utf-8"))


def _target(args: argparse.Namespace) -> None:
    dpi = (args.dpi, args.dpi)
    if args.kind == "colour":
        _colour_target(args)
        return
    marks = {"guide": args.guide, "registration": args.registration}
    if args.kind == "chart-photo":
        save_grey(args.output, GreyImage(chart_photo(dpi=args.dpi), dpi=dpi))
        print(f"wrote {args.output} (the process chart as a photo, {args.dpi:g} dpi)")
        return
    if args.kind == "steps":
        steps = args.steps or DEFAULT_STEPS
        test = step_test(steps, args.dpi)
        save_grey(args.output, GreyImage(test, dpi=dpi))
        height, width = test.shape
        size = f"{width / args.dpi:.2f} x {height / args.dpi:.2f} in"
        print(f"wrote {args.output} (steps 0-{steps}, {size} at {args.dpi:g} dpi)")
        return
    if args.kind == "chart":
        processes = [load_process(path) for path in args.process]
        colours = [pr.colour for pr in processes] if processes else args.colour
        if processes and len(processes) != len(args.colour) and args.colour != ["green"]:
            raise ValueError("give one --process per colour")
        if len(colours) > 1:
            curves: list[ProcessCurve | None] = list(processes) or [None] * len(colours)
            scale = page_scale(len(colours), args.size) if args.size else 1.0
            sheet = chart_page(colours, curves, args.mirror, args.dpi, scale, **marks)
        else:
            process = processes[0] if processes else None
            scale = chart_scale(args.size) if args.size else 1.0
            sheet = chart_negative(colours[0], process, args.mirror, args.dpi * scale,
                                   safe_edge=PAGE_EDGE / scale, **marks)  # fmt: skip
        colour = " over ".join(colours)
        save_rgb(args.output, sheet, dpi, srgb_profile())
        width, height = sheet.shape[1] / args.dpi, sheet.shape[0] / args.dpi
        through = f", through {', '.join(p.name for p in args.process)}" if args.process else ""
        print(
            f"wrote {args.output} (process chart, {colour}{through}, {width:.2f} x {height:.2f} in)"
        )
        print("print it on film, contact print it, then scan the print: openquad chart SCAN")
        return
    if args.kind == "blocking":
        layout = _blocking_layout(args.mixtures)
        scale = blocking_scale(args.size, layout) if args.size else 1.0
        sheet = blocking_sheet(layout, args.dpi, args.mirror, scale=scale, **marks)
        save_rgb(args.output, sheet, dpi, srgb_profile())
        width, height = sheet.shape[1] / args.dpi, sheet.shape[0] / args.dpi
        print(f"wrote {args.output} (blocking test, {width:.2f} x {height:.2f} in): print it on")
        print("film, expose it at your usual time, then scan the print: openquad blocking SCAN")
        return
    if args.kind == "comparison":
        calibration = _calibration(args.calibration)
        if not calibration:
            raise ValueError("--kind comparison needs --calibration")
        save_rgb(args.output, comparison_page(calibration, args.dpi), dpi, srgb_profile())
        print(f"wrote {args.output} (comparison page: 1 mark uncorrected, 2 marks corrected)")
        return
    if args.kind == "grey-balance":
        sheet = framed_target(dpi=args.dpi)
        calibration = _calibration(args.calibration)
        if calibration:
            sheet = calibration.apply(sheet)
        save_rgb(args.output, sheet, dpi, srgb_profile())
        note = " with calibration" if calibration else ""
        print(f"wrote {args.output} (grey-balance target{note}, {args.dpi:g} dpi)")
        return
    steps = args.steps or 21
    pixels = step_wedge(steps, args.patch_width, args.patch_height, vertical=args.vertical)
    save_grey(args.output, GreyImage(pixels, dpi=dpi))
    print(f"wrote {args.output} ({steps} steps, {args.dpi:g} dpi)")


def _composite_file(
    source: Path, output: Path, preset: str, dpi: float | None, calibration: Calibration | None
) -> None:
    image = load_photo(source)
    resolution = (dpi, dpi) if dpi else image.dpi or (DEFAULT_DPI, DEFAULT_DPI)
    rgb = composite(image.pixels, PRESETS[preset])
    if calibration:
        rgb = calibration.apply(rgb)
    save_rgb(output, rgb, resolution, srgb_profile())


def _calibrate_file(source: Path, output: Path, calibration: Calibration) -> None:
    pixels: NDArray[np.uint16] = np.asarray(tifffile.imread(source))
    if pixels.dtype == np.uint8:
        pixels = pixels.astype(np.uint16) * 257
    if pixels.ndim == 2:
        pixels = np.repeat(pixels[..., np.newaxis], 3, axis=-1)
    if pixels.dtype != np.uint16 or pixels.ndim != 3 or pixels.shape[-1] != 3:
        raise ValueError(f"{source}: expected an 8/16-bit greyscale or RGB TIFF")
    save_rgb(output, calibration.apply(pixels), read_dpi(source), srgb_profile())


def _profile_file(source: Path, output: Path, profile: Path) -> None:
    """A colour photo converted through an OpenQuad printer profile, as an sRGB-tagged TIFF."""
    photo = load_photo(source)
    if photo.colour is None:
        raise ValueError(f"{source.name} isn't a colour photo")
    device = to_device(photo.colour, photo.icc_profile, profile.read_bytes())
    save_rgb(output, device, photo.dpi, srgb_profile())


def _pixel_size(path: Path) -> tuple[int, int]:
    """(width, height) in pixels, without decoding the image."""
    if path.suffix.lower() in (".tif", ".tiff"):
        with tifffile.TiffFile(path) as tif:
            shape = tif.pages.first.shape
        return (int(shape[1]), int(shape[0]))
    with Image.open(path) as image:
        return image.size


def _blocking_layout(mixtures: bool) -> BlockingLayout:
    return BlockingLayout(colours=MIXTURE_COLOURS) if mixtures else BlockingLayout()


def _blocking(args: argparse.Namespace) -> None:
    report = analyse(load_scan(args.scan), _blocking_layout(args.mixtures))
    print(f"Read the print {report.orientation}.")
    for line in report.lines():
        print(line)


def _report_chart(reading: ChartReading, label: str) -> None:
    errors = tone_errors(reading)
    print(f"{label}: read {reading.orientation}.")
    print(f"Process white L* {reading.white:.1f}, black L* {reading.black:.1f} "
          f"(range {reading.white - reading.black:.1f}).")  # fmt: skip
    print("patch  tone   measured  target  error")
    for n in range(0, 101, 10):
        target = reading.lightness[n] - errors[n]
        print(
            f"{n:>5} {100 - n:>4}%  {reading.lightness[n]:8.1f}  {target:6.1f}  {errors[n]:+5.1f}"
        )
    worst, mean = abs(errors).max(), abs(errors).mean()
    print(f"tone error: worst {worst:.1f} L*, mean {mean:.2f} (goal under 3)")
    advice = clipping_advice(*clipped_tones(reading))
    if advice:
        print(f"warning: {advice}")


def _chart(args: argparse.Namespace) -> None:
    scan = load_scan(args.scan)
    colours = args.colours or [None]
    previous = [load_process(path) for path in args.process]
    if previous and len(previous) != len(colours):
        raise ValueError("give one --process per chart")
    readings = read_chart_page(scan, len(colours)) if args.colours else [read_chart(scan)]
    for k, (colour, reading) in enumerate(zip(colours, readings, strict=True)):
        label = f"Chart {k + 1} ({colour})" if colour else "Chart"
        _report_chart(reading, label)
        if args.output:
            before = previous[k] if previous else None
            if before is None and colour:
                before = ProcessCurve.identity(colour)
            curve = build_process_curve(
                reading, before, smoothing=SMOOTHING[args.smoothing], film=args.film,
                printing=args.printing,
            )  # fmt: skip
            path = args.output
            if args.colours:
                path = args.output.with_name(f"{args.output.stem}-{colour}{args.output.suffix}")
            save_process(curve, path)
            print(f"wrote {path}")


def _curve(args: argparse.Namespace) -> None:
    curve = load_process(args.curve)
    if args.output.suffix.lower() in (".tif", ".tiff"):
        if not args.image:
            raise ValueError("give --image PHOTO to write a curved photo")
        photo = load_photo(args.image)
        save_grey(args.output, GreyImage(curve.apply(photo.pixels), photo.dpi))
    elif args.image:
        raise ValueError("--image needs a .tif output")
    else:
        export_curve(curve, args.output)
    print(f"wrote {args.output}")


def _step_list(text: str) -> list[float]:
    """'10,20' -> [10.0, 20.0]."""
    try:
        return [float(part) for part in text.replace(" ", "").split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected steps like 10,20, got {text!r}") from None


def _separation(args: argparse.Namespace) -> SeparationPlan | None:
    """The separation the negative command asks for, or None for one negative."""
    if args.separations == 1 and args.splits is None:
        if args.layer_process or args.coats_curve:
            raise ValueError("--layer-process and --coats-curve need --separations")
        return None
    if args.splits is None:
        plan = SeparationPlan.even(args.separations, args.overlap / args.steps, args.steps)
    else:
        if args.separations not in (1, len(args.splits) + 1):
            raise ValueError(
                f"{len(args.splits)} split points make {len(args.splits) + 1} negatives, "
                f"not {args.separations}"
            )
        plan = SeparationPlan(
            tuple(s / args.steps for s in args.splits), args.overlap / args.steps, args.steps
        )
    return plan if plan.count > 1 else None


def _stack(text: str, count: int, steps: int, blend: float) -> StackPlan:
    """'boost', or '0-30,0-15@80' -> the stack it describes."""
    if text in ARRANGEMENTS:
        return StackPlan.arranged(text, count, steps, blend)
    ranges = []
    for part in text.replace(" ", "").split(","):
        match = re.fullmatch(r"([\d.]+)-([\d.]+)(?:@([\d.]+)%?)?", part)
        if not match:
            raise ValueError(
                f"--stack takes {', '.join(ARRANGEMENTS)} or ranges like 0-30,0-15, got {text!r}"
            )
        full, clear, strength = match.groups()
        ranges.append((float(full), float(clear), float(strength or 100) / 100))
    return StackPlan.from_steps(ranges, steps, blend)


def _stack_test(args: argparse.Namespace) -> None:
    process = load_process(args.process) if args.process else None
    colour = process.colour if process else args.colour
    strips: list[tuple[str, StackPlan | None]] = []
    if not args.no_single:
        strips.append(("A  single negative", None))
    for k, text in enumerate(args.stack or ARRANGEMENTS):
        blend = 0.0 if text == "duplicates" else args.blend
        plan = _stack(text, args.negatives, DEFAULT_STEPS, blend)
        name = f"{text}: " if text in ARRANGEMENTS else ""
        strips.append((f"{'BCDEFGH'[k]}  {name}{plan.describe()}", plan))
    photo = load_photo(args.photo).pixels if args.photo else None
    # Both safe edges come out of the width.
    films = stack_test(strips, args.dpi, photo, args.width - 0.5 if args.width else None)
    for k, image in enumerate(films):
        # Each film names itself at its own place along the foot, clear of the others'.
        label = f"Stack test, film {k + 1} of {len(films)}, {colour}"
        label += f", {args.note}" if args.note else ""
        foot = stack_label(label, image.shape[1], args.dpi)
        pixels = np.concatenate([image, np.zeros((len(films) * foot.shape[0], image.shape[1]),
                                                 dtype=np.uint16)])  # fmt: skip
        top = image.shape[0] + k * foot.shape[0]
        pixels[top : top + foot.shape[0]] = foot
        settings = NegativeSettings(
            colour=colour, mirror=args.mirror, safe_edge=0.25, registration=True, label=k + 1,
            clear_targets=True,
        )  # fmt: skip
        negative = make_negative(process.apply(pixels) if process else pixels, settings, args.dpi)
        path = args.output.with_name(f"{args.output.stem}-{k + 1}of{len(films)}.tif")
        save_rgb(path, negative, (args.dpi, args.dpi), srgb_profile())
        height, width = (n / args.dpi for n in negative.shape[:2])
        print(f"wrote {path} ({colour}, {width:.2f} x {height:.2f} in)")
    for title, _ in strips:
        print(f"  {title}")


def _layer_processes(args: argparse.Namespace, count: int) -> dict[int, ProcessCurve]:
    curves = {}
    for item in args.layer_process:
        number, _, path = item.partition("=")
        if not number.isdigit() or not path or not 1 <= int(number) <= count:
            raise ValueError(f"--layer-process takes K=CURVE with K 1-{count}, got {item!r}")
        curves[int(number) - 1] = load_process(Path(path))
    return curves


def _inches_pair(text: str) -> tuple[float, float]:
    """'8x10' (or '8 x 10', '8.5X11') -> (8.0, 10.0)."""
    parts = text.lower().replace(" ", "").split("x")
    try:
        width, height = (float(p) for p in parts)
    except ValueError:
        message = f"expected W x H in inches, like 8x10, got {text!r}"
        raise argparse.ArgumentTypeError(message) from None
    if width <= 0 or height <= 0:
        raise argparse.ArgumentTypeError(f"the size must be positive, got {text!r}")
    return (width, height)


def _contact_sheet(args: argparse.Namespace) -> None:
    if len(args.inputs) > MAX_PHOTOS:
        raise ValueError(f"a contact sheet takes up to {MAX_PHOTOS} photos, got {len(args.inputs)}")
    layout = SheetLayout(
        width=args.size[0], height=args.size[1], gap=args.gap, background=args.background,
        crop=args.crop, wedge=args.wedge, labels=args.labels,
    )  # fmt: skip
    photos = [load_photo(path).pixels for path in args.inputs]
    sheet = make_sheet(photos, [path.name for path in args.inputs], layout, args.dpi)
    save_grey(args.output, GreyImage(sheet, dpi=(args.dpi, args.dpi)))
    print(f"wrote {args.output} ({len(photos)} photos on {args.size[0]:g} x {args.size[1]:g} in)")


def _negative(args: argparse.Namespace) -> None:
    photo = load_photo(args.input)
    process = load_process(args.process) if args.process else None
    colour = args.colour
    if process is not None:
        if args.colour != DEFAULT_COLOUR and args.colour != process.colour:
            raise ValueError(
                f"the process curve is for {process.colour} negatives, not {args.colour}"
            )
        colour = process.colour
    settings = NegativeSettings(
        colour=colour,
        mirror=args.mirror,
        safe_edge=args.safe_edge,
        mark=not args.no_mark,
        front=FrontMark(
            kind="double" if args.double_front else "custom" if args.front_text else "f",
            corner=args.front_corner,
            colour=args.front_colour,
            shape=args.front_shape,
            text=args.front_text or "",
        ),
        outline=args.outline,
        guide=args.guide,
        registration=args.registration,
    )
    if args.max_size and not args.fit:
        raise ValueError("--max-size works with --fit PAPER")
    if args.fit:
        dpi = negative_ppi(*photo.size, args.fit, settings.border, DEFAULT_MARGIN)
        if args.max_size:
            dpi = max(dpi, box_ppi(*photo.size, args.max_size, settings.border))
    else:
        dpi = args.dpi or (photo.dpi[0] if photo.dpi else DEFAULT_DPI)
    width, height = (n / dpi + 2 * settings.border for n in photo.size)
    flip = ", mirrored" if settings.mirror else ""
    size = f"{width:.2f} x {height:.2f} in at {dpi:.0f} dpi"
    if args.layer:
        _layered_negative(args, photo, process, settings, dpi, f"{flip}, {size}")
        return
    stack = None
    if args.stack:
        if args.splits is not None:
            raise ValueError("--stack and --splits are different things: choose one")
        stack = _stack(args.stack, max(args.separations, 2), args.steps, args.overlap)
    if args.face_to_face and (stack is None or stack.count != 2):
        raise ValueError("--face-to-face is for a stack of 2 films: add --stack, 2 negatives")
    plan = None if stack else _separation(args)
    if plan is None and stack is None:
        pixels = process.apply(photo.pixels) if process else photo.pixels
        save_rgb(args.output, make_negative(pixels, settings, dpi), (dpi, dpi), srgb_profile())
        print(f"wrote {args.output} ({settings.colour}{flip}, {size})")
        return
    layers = stack or plan
    assert layers is not None
    own = _layer_processes(args, layers.count)
    coats = load_process(args.coats_curve) if args.coats_curve else None
    print(layers.describe())
    source = coats.apply(photo.pixels) if coats else photo.pixels
    for k in range(layers.count):
        curve = own.get(k, process)
        if stack is not None:
            pixels = stack_image(source, stack, k)
            n = stack.negatives[k]
            band = f"steps {n.full * stack.steps:g}-{n.clear * stack.steps:g}"
        else:
            assert plan is not None
            pixels = coat_image(source, plan, k)
            lower, upper = plan.bands[k]
            band = f"steps {lower * plan.steps:g}-{upper * plan.steps:g}"
        pixels = curve.apply(pixels) if curve else pixels
        layer = replace(settings, colour=curve.colour if curve else colour, label=k + 1,
                        clear_targets=True)  # fmt: skip
        if args.face_to_face and k == 1:
            layer = replace(layer, mirror=not layer.mirror)
        path = args.output.with_name(f"{args.output.stem}-{k + 1}of{layers.count}.tif")
        save_rgb(path, make_negative(pixels, layer, dpi), (dpi, dpi), srgb_profile())
        turned = ", face to face" if args.face_to_face and k == 1 else ""
        print(f"wrote {path} ({band}, {layer.colour}{flip}{turned}, {size})")
    if args.face_to_face:
        print(FACE_TO_FACE)


def _layered_negative(
    args: argparse.Namespace, photo: Photo, process: ProcessCurve | None,
    settings: NegativeSettings, dpi: float, how: str,
) -> None:  # fmt: skip
    if args.stack or args.splits is not None or args.separations > 1 or args.face_to_face:
        raise ValueError(
            "--layer makes its own stack: leave out --stack, --splits, --separations, "
            "--face-to-face"
        )
    if len(args.layer) > MAX_FRONT:
        raise ValueError(f"up to {MAX_FRONT} --layer cut-outs, got {len(args.layer)}")
    fronts = [load_layer(path) for path in args.layer]
    for front in fronts:
        if front.size != photo.size:
            raise ValueError(f"{front.name} is {front.size[0]} x {front.size[1]} px; the photo is "
                             f"{photo.size[0]} x {photo.size[1]}: they must match")  # fmt: skip
    count = film_count(len(fronts))
    own = _layer_processes(args, count)
    coats = load_process(args.coats_curve) if args.coats_curve else None
    if coats is not None:
        fronts = [Layer(coats.apply(f.grey), f.alpha, f.name) for f in fronts]
    source = coats.apply(photo.pixels) if coats else photo.pixels
    print(describe(fronts, args.input.name))
    for k in range(count):
        curve = own.get(k, process)
        pixels = layered_image(source, fronts, k)
        pixels = curve.apply(pixels) if curve else pixels
        layer = replace(settings, colour=curve.colour if curve else settings.colour,
                        label=k + 1, clear_targets=True)  # fmt: skip
        path = args.output.with_name(f"{args.output.stem}-{k + 1}of{count}.tif")
        save_rgb(path, make_negative(pixels, layer, dpi), (dpi, dpi), srgb_profile())
        print(f"wrote {path} ({film_contents(fronts, k, args.input.name)}, {layer.colour}{how})")


def _composite(args: argparse.Namespace) -> None:
    calibration = _calibration(args.calibration)
    _composite_file(args.input, args.output, args.preset, args.dpi, calibration)
    print(f"wrote {args.output} (preset {args.preset})")


def _presets() -> None:
    for name in sorted(PRESETS):
        layers = ", ".join(layer.name for layer in PRESETS[name])
        print(f"{name}: {layers}")


def _print(args: argparse.Namespace, runner: Runner) -> None:
    if not args.input.is_file():
        raise PrintError(f"file not found: {args.input}")
    calibration = _calibration(args.calibration)
    with tempfile.TemporaryDirectory(prefix="openquad-") as scratch:
        path = args.input
        if args.preset:
            path = Path(scratch) / f"{args.input.stem}-{args.preset}.tif"
            _composite_file(args.input, path, args.preset, args.ppi, calibration)
        elif calibration:
            path = Path(scratch) / f"{args.input.stem}-calibrated.tif"
            _calibrate_file(args.input, path, calibration)
        if args.colour_profile:
            if args.preset or calibration:
                raise ValueError("--colour-profile prints in colour: leave out --preset and "
                                 "--calibration")  # fmt: skip
            path = Path(scratch) / f"{args.input.stem}-profiled.tif"
            _profile_file(args.input, path, args.colour_profile)
        if args.fit:
            ppi = fit_ppi(*_pixel_size(path), args.paper)
        else:
            ppi = args.ppi or (read_dpi(path) or (DEFAULT_DPI, DEFAULT_DPI))[0]
        job = PrintJob(
            path=path,
            printer=args.printer,
            paper=args.paper,
            ppi=ppi,
            copies=args.copies,
            title=args.title or f"OpenQuad: {args.input.name}",
            options=tuple(args.option),
        )
        if args.dry_run:
            print(shlex.join(job.command()))
            return
        print(f"printing {args.input} on {args.printer}: job {send(job, runner)}")


def _scan(args: argparse.Namespace, fetch: Fetch) -> None:
    path = scan(args.host, args.output, ScanSettings(dpi=args.dpi, intent=args.intent), fetch=fetch)
    print(f"wrote {path} ({args.dpi} dpi, {args.intent})")


def _measure_pair(args: argparse.Namespace, calibration: Calibration | None) -> None:
    if not calibration:
        raise ValueError("--pair needs the --calibration used for the corrected target")
    plain, corrected = measure_pair(load_scan(args.scan), calibration.sent_for(wedge_levels(21)))
    stem = args.output.with_suffix("")
    for name, measurement in (("uncorrected", plain), ("corrected", corrected)):
        path = stem.with_name(f"{stem.name}-{name}.json")
        path.write_text(measurement.to_json() + "\n", encoding="utf-8")
        print(f"wrote {path}")
    print("step   level    uncorrected L* a* b*     corrected L* a* b*")
    for step, (level, a, b) in enumerate(
        zip(plain.levels, plain.lab, corrected.lab, strict=True), start=1
    ):
        print(
            f"{step:>4} {int(level):>7}   {a[0]:6.1f} {a[1]:5.1f} {a[2]:5.1f}"
            f"      {b[0]:6.1f} {b[1]:5.1f} {b[2]:5.1f}"
        )
    print(
        f"worst cast: uncorrected {plain.worst_cast():.1f}, corrected {corrected.worst_cast():.1f}"
    )


def _measure(args: argparse.Namespace) -> None:
    calibration = _calibration(args.calibration)
    if args.pair:
        _measure_pair(args, calibration)
        return
    sent = calibration.sent_for(wedge_levels(21)) if calibration else None
    measurement = measure_scan(load_scan(args.scan), sent=sent)
    args.output.write_text(measurement.to_json() + "\n", encoding="utf-8")
    print("step   level     L*      a*      b*")
    for step, (level, (l_star, a_star, b_star)) in enumerate(
        zip(measurement.levels, measurement.lab, strict=True), start=1
    ):
        print(f"{step:>4} {int(level):>7} {l_star:6.1f} {a_star:7.1f} {b_star:7.1f}")
    print(f"worst cast (largest |a*| or |b*|): {measurement.worst_cast():.1f}")
    print(f"wrote {args.output}")


def _scanner_profile(args: argparse.Namespace) -> None:
    corners = [Corners.parse(text) for text in args.corners]
    scans = [load_scan(path) for path in args.scans]
    if args.check_image:
        Image.fromarray(draw_boxes(scans[0], corners[0])).save(args.check_image)
        print(f"wrote {args.check_image}")
    report = profile_scanner(
        scans,
        corners,
        read_reference(args.reference),
        kind=args.model,
        scanner=args.scanner,
        reference_name=args.reference.name,
    )
    save_report(report, args.output)
    print(report.summary())
    print(f"wrote {args.output}")


def _greybalance(args: argparse.Namespace) -> None:
    measurement = Measurement.from_json(args.measurement.read_text(encoding="utf-8"))
    calibration = build_calibration(
        measurement,
        damping=args.damping,
        shadow_damping=args.shadow_damping,
        printer=args.printer,
        paper=args.paper,
        settings=args.settings,
    )
    save_calibration(calibration, args.output)
    print(f"wrote {args.output} (from a wedge with worst cast {measurement.worst_cast():.1f})")


def _linearize(args: argparse.Namespace) -> None:
    measurement = Measurement.from_json(args.measurement.read_text(encoding="utf-8"))
    report = tone_report(measurement)
    print("step   level   measured L*   target L*   error")
    for step, (level, measured, target) in enumerate(
        zip(report.levels[::-1], report.measured[::-1], report.target[::-1], strict=True), start=1
    ):
        print(
            f"{step:>4} {int(level):>7}   {measured:10.1f}   {target:9.1f}"
            f"   {measured - target:+5.1f}"
        )
    print(f"worst tone error: {report.worst():.1f} L*")
    if args.output:
        calibration = linearize(load_calibration(args.calibration), measurement)
        save_calibration(calibration, args.output)
        print(f"wrote {args.output}")


def main(
    argv: Sequence[str] | None = None, runner: Runner = run_command, fetch: Fetch = http_fetch
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "target":
            _target(args)
        elif args.command == "composite":
            _composite(args)
        elif args.command == "presets":
            _presets()
        elif args.command == "negative":
            _negative(args)
        elif args.command == "stack-test":
            _stack_test(args)
        elif args.command == "contact-sheet":
            _contact_sheet(args)
        elif args.command == "blocking":
            _blocking(args)
        elif args.command == "chart":
            _chart(args)
        elif args.command == "curve":
            _curve(args)
        elif args.command == "print":
            _print(args, runner)
        elif args.command == "printers":
            for name in list_printers(runner):
                print(name)
        elif args.command == "scan":
            _scan(args, fetch)
        elif args.command == "measure":
            _measure(args)
        elif args.command == "greybalance":
            _greybalance(args)
        elif args.command == "linearize":
            _linearize(args)
        elif args.command == "scanner-profile":
            _scanner_profile(args)
        elif args.command == "measure-colour":
            _measure_colour(args)
        elif args.command == "profile":
            _profile(args, parser)
        else:
            parser.print_help()
    except (OSError, ValueError, PrintError, ScanError, ColourRunError) as exc:
        print(f"openquad: error: {exc}", file=sys.stderr)
        return 1
    return 0
