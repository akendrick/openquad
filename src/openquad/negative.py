"""Digital negatives for contact printing (first target: carbon transfer).

A negative is the photo inverted (light tones get the most ink, so they block
the most UV), optionally mirrored, printed in black or a UV-blocking colour,
inside an opaque safe edge. A front indication mark ("F", or up to two characters
of the owner's choosing) goes in a corner of the safe edge: cut clear, it lets light
through, so it shows up in the contact print and tells you whether the mirror setting
was right (it reads correctly when it is); in black ink it shows on the film under a
red safelight; both: a clear shape with the mark in black inside it.

Values here are encoded sRGB 16-bit RGB sent to the printer's normal driver
(the composite path). Process calibration (step 3) will reshape tones first.
"""

from __future__ import annotations

import itertools
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
from numpy.typing import NDArray

from openquad.colour import linear_to_srgb, srgb_to_linear
from openquad.marks import mark_mask, target_mask, target_offsets
from openquad.quadfile import MAX_VALUE

# Candidate negative colours (sRGB 0-1). UV blocking matters, not how dark they look:
# yellow, orange and green inks usually block the near-UV that exposes carbon tissue.
NEGATIVE_COLOURS: dict[str, tuple[float, float, float]] = {
    "black": (0.0, 0.0, 0.0),
    "green": (0.10, 0.45, 0.20),
    "orange": (0.95, 0.45, 0.05),
    "yellow": (1.0, 0.85, 0.0),
    "red": (0.85, 0.10, 0.10),
    "olive": (0.40, 0.40, 0.0),
    # Single printer inks and simple two-ink mixes, for the ink-mixture chart.
    "magenta": (0.90, 0.10, 0.52),
    "blue": (0.0, 0.06, 0.47),
    "cyan": (0.0, 0.62, 0.90),
    "yellow-green": (0.50, 0.75, 0.05),
}
DEFAULT_COLOUR = "black"
# The blocking test's usual six colours, and the ink-mixture chart's ten (printable colours
# made from single inks and simple two-ink mixes).
STANDARD_COLOURS: tuple[str, ...] = ("black", "green", "orange", "yellow", "red", "olive")
MIXTURE_COLOURS: tuple[str, ...] = (
    "yellow", "orange", "red", "magenta", "blue", "cyan", "green", "yellow-green", "olive", "black",
)  # fmt: skip

# 5 x 7 cell bitmap of the letter F: asymmetric both ways, so a mirror flip shows.
F_GLYPH = np.array(
    [
        [1, 1, 1, 1, 1],
        [1, 0, 0, 0, 0],
        [1, 0, 0, 0, 0],
        [1, 1, 1, 1, 0],
        [1, 0, 0, 0, 0],
        [1, 0, 0, 0, 0],
        [1, 0, 0, 0, 0],
    ],
    dtype=bool,
)


# 5 x 7 cell digits, for numbering the negatives of a separation and the steps of its test.
_DIGIT_ROWS = {
    0: ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    1: ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    2: ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    3: ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    4: ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    5: ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    6: ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    7: ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    8: ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    9: ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
}
DIGIT_GLYPHS = {
    n: np.array([[c == "1" for c in row] for row in rows], dtype=bool)
    for n, rows in _DIGIT_ROWS.items()
}


# The front indication mark: which mark, in which corner of the safe edge, in what.
# double: an F top left cut clear and one bottom left in black.
FRONT_KINDS: tuple[str, ...] = ("f", "double", "custom")
FRONT_CORNERS: tuple[str, ...] = ("top-left", "top-right", "bottom-left", "bottom-right")
# white: cut clear; black: black ink; both: in black inside a clear shape.
FRONT_COLOURS: tuple[str, ...] = ("white", "black", "both")
FRONT_SHAPES: tuple[str, ...] = ("square", "circle", "triangle")
FRONT_TEXT_MAX = 2  # characters (as people count them: an emoji is one)


def character_count(text: str) -> int:
    """Characters as people count them: combining marks, variation selectors, skin tones
    and the joiners inside an emoji don't count, and a flag's two letters count as one."""
    count, joined, regional = 0, False, 0
    for ch in text:
        code = ord(ch)
        if ch == "\u200d":
            joined = True
            continue
        extending = (unicodedata.combining(ch) or 0xFE00 <= code <= 0xFE0F
                     or 0x1F3FB <= code <= 0x1F3FF or 0xE0020 <= code <= 0xE007F)  # fmt: skip
        if 0x1F1E6 <= code <= 0x1F1FF:  # regional indicators pair into flags
            regional += 1
            extending = regional % 2 == 0
        else:
            regional = 0
        if not extending and not joined:
            count += 1
        joined = False
    return count


@dataclass(frozen=True)
class FrontMark:
    """The front indication mark in a corner of the safe edge."""

    kind: str = "f"
    corner: str = "top-left"
    colour: str = "white"
    shape: str = "square"  # the clear shape behind the mark, with colour "both"
    text: str = ""  # the custom mark (kind "custom"): 1-2 characters, emoji too

    def __post_init__(self) -> None:
        for value, allowed, what in (
            (self.kind, FRONT_KINDS, "front mark"), (self.corner, FRONT_CORNERS, "corner"),
            (self.colour, FRONT_COLOURS, "front mark colour"), (self.shape, FRONT_SHAPES, "shape"),
        ):  # fmt: skip
            if value not in allowed:
                raise ValueError(f"unknown {what} {value!r}; choose from {', '.join(allowed)}")
        if self.kind == "custom" and not 1 <= character_count(self.text.strip()) <= FRONT_TEXT_MAX:
            raise ValueError(f"a custom front mark is 1-{FRONT_TEXT_MAX} characters")

    def marks(self) -> list[tuple[str, str]]:
        """(corner, colour) of each mark to draw."""
        if self.kind == "double":
            return [("top-left", "white"), ("bottom-left", "black")]
        return [(self.corner, self.colour)]


@dataclass(frozen=True)
class NegativeSettings:
    colour: str = DEFAULT_COLOUR
    mirror: bool = False
    safe_edge: float = 0.25  # inches of opaque border; 0 for none
    mark: bool = True  # the front indication mark in the safe edge
    front: FrontMark = field(default_factory=FrontMark)
    # Inches of black between the safe edge and the photo (0 for none): clear film on the
    # negative, so the deepest black the process gives; a border for light-edged photos.
    outline: float = 0.0
    # Darkroom marks in black ink in the safe edge (they show under a red safelight, and
    # block UV like the safe edge): a guide line round the image, registration marks.
    guide: bool = False
    registration: bool = False
    # Separations: the negative's number (1-6; 0 for none), cut clear into the top of the safe
    # edge, each number in its own place so every coat leaves its number on the paper; and
    # the registration targets cut clear, so they expose onto the paper to line up later
    # negatives on (with registration only).
    label: int = 0
    clear_targets: bool = False

    @property
    def border(self) -> float:
        """Inches added round the photo on each side: the outline plus the safe edge."""
        return self.outline + self.safe_edge

    def __post_init__(self) -> None:
        if self.colour not in NEGATIVE_COLOURS:
            raise ValueError(
                f"unknown negative colour {self.colour!r}; "
                f"choose from {', '.join(NEGATIVE_COLOURS)}"
            )
        if not 0.0 <= self.safe_edge <= 2.0:
            raise ValueError(f"safe edge must be 0-2 in, got {self.safe_edge}")
        if not 0.0 <= self.outline <= 1.0:
            raise ValueError(f"black outline must be 0-1 in, got {self.outline}")
        if not 0 <= self.label <= 6:
            raise ValueError(f"the negative's number must be 1-6, got {self.label}")


def ink_to_rgb(
    coverage: NDArray[np.float64], colour: tuple[float, float, float]
) -> NDArray[np.uint16]:
    """Ink coverage 0-1 (perceptual, like a colour layer) in `colour`, as 16-bit sRGB."""
    linear_ink = srgb_to_linear(np.asarray(colour, dtype=np.float64))
    strength = 1.0 - srgb_to_linear(1.0 - np.clip(coverage, 0.0, 1.0))
    light = 1.0 - strength[..., np.newaxis] * (1.0 - linear_ink)
    result: NDArray[np.uint16] = np.rint(linear_to_srgb(light) * MAX_VALUE).astype(np.uint16)
    return result


def make_negative(
    photo: NDArray[np.uint16], settings: NegativeSettings, dpi: float
) -> NDArray[np.uint16]:
    """Render a greyscale photo (0 black, 65535 white) as a negative, (H, W, 3) uint16 sRGB."""
    if photo.dtype != np.uint16 or photo.ndim != 2:
        raise ValueError("photo must be a 2-D uint16 greyscale array")
    band = round(settings.outline * dpi)
    if band > 0:  # the black outline: photo black, so no ink at all
        photo = np.pad(photo, band, constant_values=0)
    coverage = photo.astype(np.float64) / MAX_VALUE  # white in the print = most ink
    image = ink_to_rgb(coverage, NEGATIVE_COLOURS[settings.colour])
    return add_safe_edge(image, settings, dpi)


def add_safe_edge(
    image: NDArray[np.uint16], settings: NegativeSettings, dpi: float
) -> NDArray[np.uint16]:
    """Surround with the opaque border (with its orientation mark and any darkroom
    marks), then mirror if asked.

    The mark is added before mirroring, so on the film it reads backwards exactly
    when the image does; in the contact print it reads correctly when mirroring
    was right for the process.
    """
    edge = round(settings.safe_edge * dpi)
    if edge > 0:
        h, w = image.shape[:2]
        # The safe edge uses the negative's own colour: on coated office film, black
        # blocked less UV than the coloured inks (first carbon test, 23 Oct 2026).
        ink = ink_to_rgb(np.ones(1), NEGATIVE_COLOURS[settings.colour])[0]
        framed = np.empty((h + 2 * edge, w + 2 * edge, 3), dtype=np.uint16)
        framed[:] = ink
        framed[edge : edge + h, edge : edge + w] = image
        if settings.guide or settings.registration:
            marks = mark_mask(w + 2 * edge, h + 2 * edge, edge, dpi, settings.guide,
                              settings.registration)  # fmt: skip
            framed[marks] = 0  # black ink
            if settings.registration and settings.clear_targets:
                framed[target_mask(w + 2 * edge, h + 2 * edge, edge, dpi)] = MAX_VALUE
        cell = max(1, edge * 6 // 10 // F_GLYPH.shape[0])
        if settings.mark:
            add_front_mark(framed, edge, cell, settings.front)
        if settings.label:
            glyph = np.kron(DIGIT_GLYPHS[settings.label], np.ones((cell, cell), dtype=bool))
            left = label_left(w + 2 * edge, edge, cell, settings.label)
            top = (edge - glyph.shape[0]) // 2
            if left is not None and glyph.shape[0] < edge:
                region = framed[top : top + glyph.shape[0], left : left + glyph.shape[1]]
                region[glyph] = MAX_VALUE
        image = framed
    if settings.mirror:
        image = image[:, ::-1]
    return np.ascontiguousarray(image)


def _cells(glyph: NDArray[np.bool_], cell: int) -> NDArray[np.bool_]:
    result: NDArray[np.bool_] = np.kron(glyph, np.ones((cell, cell), dtype=bool))
    return result


def front_shape(shape: str, size: int) -> NDArray[np.bool_]:
    """A size x size mask of the clear shape behind a mark: a square, a circle, or a
    triangle standing on its base."""
    centre = (np.arange(size) + 0.5) - size / 2
    if shape == "circle":
        inside: NDArray[np.bool_] = (
            centre[np.newaxis, :] ** 2 + centre[:, np.newaxis] ** 2 <= (size / 2) ** 2
        )
        return inside
    if shape == "triangle":
        rows = (np.arange(size) + 0.5)[:, np.newaxis]
        inside = np.abs(centre[np.newaxis, :]) <= rows / 2
        return inside
    return np.ones((size, size), dtype=bool)


def front_glyph(front: FrontMark, cell: int, room: tuple[int, int]) -> NDArray[np.bool_]:
    """The mark itself at `cell` pixels a cell: the F, or the custom text fitted within
    `room` (height, width) pixels."""
    if front.kind != "custom":
        return _cells(F_GLYPH, cell)
    return text_mask(front.text.strip(), *room)


def add_front_mark(framed: NDArray[np.uint16], edge: int, cell: int, front: FrontMark) -> None:
    """Draw the front indication mark(s) into the safe edge of `framed`, in place. A mark
    is centred across the safe edge in its corner; one that doesn't fit is left out."""
    height, width = framed.shape[:2]
    for corner, colour in front.marks():
        if colour == "both":  # a clear shape, the mark in black inside it
            size = 9 * cell
            inner = max(1, cell * 2 // 3) if front.shape == "triangle" else cell
            glyph = front_glyph(front, inner, (7 * inner, 7 * inner))
            box = front_shape(front.shape, size)
            if front.shape == "triangle":  # low in the triangle, where it is widest
                top = size - glyph.shape[0] - max(1, cell // 2)
            else:
                top = (size - glyph.shape[0]) // 2
            drawn = np.zeros((size, size), dtype=np.uint8)  # 0 untouched, 1 clear, 2 black
            drawn[box] = 1
            left = (size - glyph.shape[1]) // 2
            if top < 0 or left < 0:
                continue
            drawn[top : top + glyph.shape[0], left : left + glyph.shape[1]][glyph] = 2
        else:
            glyph = front_glyph(front, cell, (7 * cell, 12 * cell))
            drawn = np.where(glyph, 1 if colour == "white" else 2, 0).astype(np.uint8)
        h, w = drawn.shape
        offset = (edge - h) // 2
        too_wide = w >= edge if front.kind != "custom" else w + offset >= min(width, height) // 2
        if h >= edge or too_wide:
            continue
        top = offset if corner.startswith("top") else height - offset - h
        left = offset if corner.endswith("left") else width - offset - w
        region = framed[top : top + h, left : left + w]
        region[drawn == 1] = MAX_VALUE  # clear film: light gets through
        region[drawn == 2] = 0  # black ink


_TEXT_FONTS = ("/System/Library/Fonts/HelveticaNeue.ttc", "/System/Library/Fonts/Helvetica.ttc",
               "DejaVuSans-Bold.ttf", "DejaVuSans.ttf")  # fmt: skip
_EMOJI_FONT = "/System/Library/Fonts/Apple Color Emoji.ttc"


def _is_emoji(text: str) -> bool:
    return any(ord(ch) >= 0x2190 and unicodedata.category(ch) == "So" for ch in text)


@lru_cache(maxsize=64)
def _rendered(text: str) -> NDArray[np.float64]:
    """The text drawn large, as coverage 0-1, cropped to its ink."""
    from PIL import Image, ImageDraw, ImageFont

    font: ImageFont.FreeTypeFont | ImageFont.ImageFont | None = None
    colour = False
    if _is_emoji(text):
        try:
            font, colour = ImageFont.truetype(_EMOJI_FONT, 160), True
        except OSError:
            font = None
    if font is None:
        for path in _TEXT_FONTS:
            try:
                font = ImageFont.truetype(path, 200, index=1 if path.endswith(".ttc") else 0)
                break
            except OSError:
                continue
    if font is None:
        font = ImageFont.load_default(200)
    image = Image.new("RGBA", (800, 400), (0, 0, 0, 0))
    ImageDraw.Draw(image).text((40, 40), text, font=font, fill=(0, 0, 0, 255),
                               embedded_color=colour)  # fmt: skip
    alpha = np.asarray(image.getchannel("A"), dtype=np.float64) / 255
    rows, cols = np.flatnonzero(alpha.max(axis=1) > 0.5), np.flatnonzero(alpha.max(axis=0) > 0.5)
    if not len(rows):
        raise ValueError(f"no font here can draw {text!r}")
    return alpha[rows[0] : rows[-1] + 1, cols[0] : cols[-1] + 1]


def text_mask(text: str, height: int, width: int) -> NDArray[np.bool_]:
    """`text` (a custom front mark) as a mask fitted within height x width pixels, its
    shape kept; emoji become their silhouettes."""
    from PIL import Image

    ink = _rendered(text)
    scale = min(height / ink.shape[0], width / ink.shape[1])
    size = (max(1, round(ink.shape[1] * scale)), max(1, round(ink.shape[0] * scale)))
    small = Image.fromarray((ink * 255).astype(np.uint8)).resize(size, Image.Resampling.LANCZOS)
    mask: NDArray[np.bool_] = np.asarray(small) >= 128
    return mask


def label_left(width: int, edge: int, cell: int, label: int) -> int | None:
    """Where a negative's number starts across the top of the safe edge: just inside the
    image's left edge, one place further right per negative, so the numbers each coat
    prints don't land on one another, carrying on past the first top registration target
    if there's no room before it. Back to the first place if there's no room for it at all;
    None if there is no place."""
    glyph, step = 5 * cell, 7 * cell
    targets = target_offsets(width, edge)
    gaps = [(edge + cell, targets[0] - edge)]  # clear of the targets either side
    gaps += [(a + edge, b - edge) for a, b in itertools.pairwise(targets)]
    places = [left for start, end in gaps for left in range(start, end - glyph + 1, step)]
    if not places:
        return None
    return places[label - 1] if label <= len(places) else places[0]


def negative_ppi(
    width_px: int, height_px: int, paper: str, safe_edge: float, margin: float,
    landscape: bool = False,
) -> float:  # fmt: skip
    """Resolution at which the photo plus its safe edge fit within the page's margins."""
    from openquad.paper import PAPER_SIZES, page_size

    if paper not in PAPER_SIZES:
        raise ValueError(f"unknown paper {paper!r}")
    paper_w, paper_h = page_size(paper, landscape)
    room_w, room_h = paper_w - 2 * margin - 2 * safe_edge, paper_h - 2 * margin - 2 * safe_edge
    if room_w <= 0 or room_h <= 0:
        raise ValueError(f"no room for the photo on {paper} with these margins and safe edge")
    return max(width_px / room_w, height_px / room_h)


def fit_scale(
    content: tuple[float, float],
    fixed: tuple[float, float],
    box: tuple[float, float],
    turn: bool = True,
) -> float:
    """How much to enlarge (or shrink) a sheet so it fits within `box` (width, height in
    inches, turned to match the sheet unless `turn` is False, as for the page itself):
    `content` inches scale, `fixed` inches (its safe edges, the gaps between charts) don't."""
    if min(box) <= 0:
        raise ValueError(f"the size must be positive, got {box[0]:g} x {box[1]:g} in")
    total_w, total_h = content[0] + fixed[0], content[1] + fixed[1]
    long, short = max(box), min(box)
    box_w, box_h = ((long, short) if total_w > total_h else (short, long)) if turn else box
    scale = min((box_w - fixed[0]) / content[0], (box_h - fixed[1]) / content[1])
    if scale <= 0:
        raise ValueError(f"no room for the sheet inside {box_w:g} x {box_h:g} in")
    return scale
