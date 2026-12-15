"""Stacked negatives: one photo printed as several negatives, sandwiched for one exposure.

One film can only hold so much ink, so a single inkjet negative may not block enough UV to
keep a long-scale process's highlights clean. Two or more negatives of the same photo, laid
on top of each other in register, add their densities together. (Separations are different:
those negatives are exposed one after another, a coat each.)

Each negative of the stack has its own place on the density scale. Tone positions run 0
(paper white, where the negative is thickest) to 1 (full black, clear film). A negative
prints at its full strength up to its `full` position, thins out across its range, and is
clear film from its `clear` position on. So:

- duplicates: every negative runs 0 to 1, and the density doubles everywhere;
- highlight boost: one negative carries the whole photo, the others stop part way, so only
  the lightest tones are doubled up;
- split: each negative has its own part of the scale, the parts end to end, so the stack's
  ink climbs in one straight line.

`strength` (0-1) holds a negative back from full ink, and `blend` rounds off the corners
where a negative starts and stops, so its edge doesn't show as a line in the tones.

How the stack prints is calibrated as one process, with a curve applied to the photo before
it is split (the session's coats curve). Plain float64 arithmetic in a fixed order, so Swift
(Stacking.swift) matches bit for bit.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from openquad.quadfile import MAX_VALUE
from openquad.separations import (
    DEFAULT_STEPS,
    TEST_FRAME,
    TEST_STEPS,
    _antiderivative,
    step_test,
)

MAX_STACKED = 4
ARRANGEMENTS = ("duplicates", "boost", "split")
# How to lay a two-film stack printed face to face (film 2 mirrored), ink to ink.
FACE_TO_FACE = (
    "Lay film 2 on the tissue ink side up and film 1 on it ink side down, targets lined up."
)
DEFAULT_BLEND = 2.0  # steps of the default scale, for arrangements that stop part way
# The stack test: inches of heading over each strip, and between strips.
TEST_HEADING, TEST_GAP = 0.16, 0.06
TEST_PATCHES, TEST_RAMP = 0.45, 0.2  # heights of its steps and gradients


@dataclass(frozen=True)
class StackedNegative:
    """Where one negative prints: full strength up to `full`, clear film from `clear`."""

    full: float = 0.0
    clear: float = 1.0
    strength: float = 1.0

    def __post_init__(self) -> None:
        if not 0.0 <= self.full < self.clear <= 1.0:
            raise ValueError("a stacked negative must run from a lighter tone to a darker one")
        if not 0.0 < self.strength <= 1.0:
            raise ValueError("a stacked negative's strength must be over 0 and up to 100%")


@dataclass(frozen=True)
class StackPlan:
    """The negatives of a stack, the first one nearest the paper, and how softly they end.

    `steps` is only how the plan is shown: the scale its ranges are counted on.
    """

    negatives: tuple[StackedNegative, ...]
    blend: float = 0.0  # width of tone over which a negative's ends are rounded off
    steps: int = DEFAULT_STEPS

    def __post_init__(self) -> None:
        if not 2 <= len(self.negatives) <= MAX_STACKED:
            raise ValueError(f"a stack has 2-{MAX_STACKED} negatives, got {len(self.negatives)}")
        if self.steps < 2:
            raise ValueError(f"the step scale needs at least 2 steps, got {self.steps}")
        if not 0.0 <= self.blend <= 1.0:
            raise ValueError(f"the blend can be up to {self.steps} steps")

    @property
    def count(self) -> int:
        return len(self.negatives)

    @classmethod
    def from_steps(
        cls,
        ranges: Sequence[tuple[float, float] | tuple[float, float, float]],
        steps: int = DEFAULT_STEPS,
        blend: float = 0.0,
    ) -> StackPlan:
        """(full, clear) or (full, clear, strength) for each negative, in steps of a scale."""
        if steps < 2:
            raise ValueError(f"the step scale needs at least 2 steps, got {steps}")
        return cls(
            tuple(StackedNegative(r[0] / steps, r[1] / steps, *r[2:]) for r in ranges),
            blend / steps, steps,
        )  # fmt: skip

    @classmethod
    def arranged(
        cls, arrangement: str, count: int = 2, steps: int = DEFAULT_STEPS, blend: float = 0.0
    ) -> StackPlan:
        """A ready-made stack: "duplicates", "boost" or "split"."""
        return cls.from_steps(arranged_steps(arrangement, count, steps), steps, blend)

    def describe(self) -> str:
        """e.g. "2 negatives: steps 0-30, 0-15 at 80% (of 30), blend 2 steps"."""
        parts = []
        for n in self.negatives:
            held = f" at {n.strength * 100:g}%" if n.strength < 1.0 else ""
            parts.append(f"{n.full * self.steps:g}-{n.clear * self.steps:g}{held}")
        amount = f"{self.blend * self.steps:g}"
        blend = f", blend {amount} step{'' if amount == '1' else 's'}" if self.blend else ""
        return f"{self.count} negatives: steps {', '.join(parts)} (of {self.steps}){blend}"


def arranged_steps(arrangement: str, count: int, steps: int) -> list[tuple[int, int]]:
    """Each negative's (full, clear) steps in a ready-made stack."""
    if arrangement not in ARRANGEMENTS:
        raise ValueError(f"unknown stack {arrangement!r}; choose from {', '.join(ARRANGEMENTS)}")
    if not 2 <= count <= MAX_STACKED:
        raise ValueError(f"a stack has 2-{MAX_STACKED} negatives, got {count}")
    if steps < count:
        raise ValueError(f"{count} negatives need at least {count} steps, got {steps}")

    def at(k: int) -> int:
        return math.floor(steps * k / count + 0.5)

    if arrangement == "duplicates":
        return [(0, steps)] * count
    if arrangement == "boost":
        return [(0, at(count - k)) for k in range(count)]
    return [(at(k), at(k + 1)) for k in range(count)]


def ink(plan: StackPlan, layer: int, positions: NDArray[np.float64]) -> NDArray[np.float64]:
    """How much ink negative `layer` carries at each tone position, 0 (clear) to 1 (full)."""
    if not 0 <= layer < plan.count:
        raise ValueError(f"negative {layer + 1} of {plan.count} doesn't exist")
    n = plan.negatives[layer]
    width = n.clear - n.full
    first, last = n.full == 0.0, n.clear == 1.0
    u = (positions - n.full) / width
    # Rounding a corner spreads it both ways, so it can't be wider than the room there is.
    blend = min(plan.blend, width)
    blend = blend if first else min(blend, 2.0 * n.full)
    blend = blend if last else min(blend, 2.0 * (1.0 - n.clear))
    if blend > 0.0:
        h = blend / (2.0 * width)
        u = (_antiderivative(u + h, first, last) - _antiderivative(u - h, first, last)) / (2.0 * h)
    result: NDArray[np.float64] = n.strength * (1.0 - np.clip(u, 0.0, 1.0))
    return result


def total_ink(plan: StackPlan, positions: NDArray[np.float64]) -> NDArray[np.float64]:
    """The whole stack's ink at each tone position, in full films (2 = two full films)."""
    total = np.zeros_like(positions)
    for k in range(plan.count):
        total = total + ink(plan, k, positions)
    return total


def stack_lut(plan: StackPlan, layer: int) -> NDArray[np.uint16]:
    """Photo pixel (0 black .. 65535 white) -> the pixel negative `layer` is made from."""
    positions = 1.0 - np.arange(MAX_VALUE + 1, dtype=np.float64) / MAX_VALUE
    result: NDArray[np.uint16] = np.rint(ink(plan, layer, positions) * MAX_VALUE).astype(np.uint16)
    return result


def stack_image(photo: NDArray[np.uint16], plan: StackPlan, layer: int) -> NDArray[np.uint16]:
    """The greyscale image negative `layer` is made from: light where it carries ink."""
    if photo.dtype != np.uint16:
        raise TypeError(f"photo must be uint16, got {photo.dtype}")
    result: NDArray[np.uint16] = stack_lut(plan, layer)[photo]
    return result


def stack_test(
    strips: Sequence[tuple[str, StackPlan | None]],
    dpi: float = 300.0,
    photo: NDArray[np.uint16] | None = None,
    width: float | None = None,
) -> list[NDArray[np.uint16]]:
    """One sheet comparing stacks, as the greyscale image of each of its films.

    A numbered step scale (with its gradient) for each (heading, plan), one above the other;
    None is a single negative, with clear film over it. With a photo, it is repeated along the
    foot of the sheet, once through each plan under its heading, to judge sharpness and grain.
    `width` (inches) makes the sheet larger than its usual size.
    Every strip gets the same exposure, so the print compares the stacks alone."""
    if not strips:
        raise ValueError("a stack test needs at least one strip")
    films = max((plan.count for _, plan in strips if plan), default=1)
    steps = {plan.steps for _, plan in strips if plan} or {DEFAULT_STEPS}
    if len(steps) > 1:
        raise ValueError("the stacks in one test must use the same step scale")
    count = steps.pop()
    scale = _compact_scale(count, dpi)
    if width is not None:
        if width <= 0:
            raise ValueError("the sheet's width must be over 0")
        scale = _compact_scale(count, dpi * (width * dpi) / scale.shape[1])
    across = scale.shape[1]
    heading, gap = round(TEST_HEADING * dpi), round(TEST_GAP * dpi)

    def through(image: NDArray[np.uint16], plan: StackPlan | None, film: int) -> NDArray[np.uint16]:
        if plan is None:
            return image if film == 0 else np.zeros_like(image)
        return stack_image(image, plan, film) if film < plan.count else np.zeros_like(image)

    row: list[NDArray[np.uint16]] = []
    if photo is not None:
        each = (across - gap * (len(strips) - 1)) // len(strips)
        tall = round(photo.shape[0] * each / photo.shape[1])
        row = [_resized(photo, tall, each)] * len(strips)
    sheets = []
    for film in range(films):
        parts = []
        for title, plan in strips:
            # The headings are inked on every film, so they print as paper white.
            head = _heading(title, heading, across, dpi)
            parts += [head, through(scale, plan, film), np.zeros((gap, across), dtype=np.uint16)]
        if row:
            foot = np.zeros((heading + row[0].shape[0], across), dtype=np.uint16)
            for k, (title, plan) in enumerate(strips):
                cell = slice(k * (row[k].shape[1] + gap), k * (row[k].shape[1] + gap) + each)
                foot[:heading, cell] = _heading(title.split(":")[0], heading, each, dpi)
                foot[heading:, cell] = through(row[k], plan, film)
            parts += [foot, np.zeros((gap, across), dtype=np.uint16)]
        sheets.append(np.concatenate(parts, axis=0))
    return sheets


def _compact_scale(steps: int, dpi: float) -> NDArray[np.uint16]:
    """The numbered step test, narrower and cut short so several fit on a Letter sheet."""
    size = 0.9 * dpi
    full = step_test(steps, size)
    frame, tall = (max(1, round(h * size)) for h in (TEST_FRAME, TEST_STEPS))
    patches, ramp = round(TEST_PATCHES * dpi), round(TEST_RAMP * dpi)
    line = np.zeros((max(1, round(0.04 * dpi)), full.shape[1]), dtype=np.uint16)
    top = 2 * frame + tall
    return np.concatenate([full[frame : frame + patches], line, full[top : top + ramp]], axis=0)


def stack_label(text: str, width: int, dpi: float) -> NDArray[np.uint16]:
    """A line naming one film of a test. Each film's goes on its own line, where the others are
    clear, so it reads on the film and (held back by that film alone) in the print."""
    return _heading(text, round(TEST_HEADING * dpi), width, dpi)


def _heading(title: str, height: int, width: int, dpi: float) -> NDArray[np.uint16]:
    from PIL import Image, ImageDraw, ImageFont

    strip = Image.new("L", (width, height), 0)
    font = ImageFont.load_default(size=max(6, round(0.11 * dpi)))
    ImageDraw.Draw(strip).text(
        (round(TEST_GAP * dpi), height // 2), title, fill=255, font=font, anchor="lm"
    )
    return np.asarray(strip, dtype=np.uint16) * 257


def _resized(photo: NDArray[np.uint16], height: int, width: int) -> NDArray[np.uint16]:
    from PIL import Image

    small = Image.fromarray(photo.astype(np.float32)).resize(
        (width, height), Image.Resampling.LANCZOS
    )
    result: NDArray[np.uint16] = np.rint(np.clip(np.asarray(small), 0, MAX_VALUE)).astype(np.uint16)
    return result
