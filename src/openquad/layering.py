"""Layered stacks: a photo in depth, nearer layers printed on films nearer the tissue.

Stacked negatives build up density, but the films further from the tissue print softer: the
light spreads through the films between. Layering uses that. The photo is the background; a
nearer layer is the same scene's foreground, cut out (transparent everywhere else), same size.
Each layer is printed on two films next to each other, so every part of the picture gets two
films' density, and nearer layers go on the films nearest the tissue:

    film 1: the foreground                  (on the tissue: sharpest)
    film 2: the foreground over the background
    film 3: the background                  (furthest: softest)

With two foreground layers there are four films. Where a nearer layer covers it, a layer
behind is left off (clear film), and a layer's soft edges blend with the one behind.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from openquad.colour import linear_to_srgb, luminance, srgb_to_linear
from openquad.imageio import ImageFormatError
from openquad.photo import GREY_TOLERANCE, _read
from openquad.quadfile import MAX_VALUE

MAX_FRONT = 2  # nearer layers, in front of the photo (so up to 4 films)


@dataclass(frozen=True, eq=False)
class Layer:
    """A cut-out layer: greyscale (0 black .. 65535 white) and how opaque it is (0 .. 65535),
    the whole canvas, nothing cropped."""

    grey: NDArray[np.uint16]
    alpha: NDArray[np.uint16]
    name: str = ""

    @property
    def size(self) -> tuple[int, int]:
        return (int(self.grey.shape[1]), int(self.grey.shape[0]))


def load_layer(path: str | Path) -> Layer:
    """A cut-out from an image with transparency (PNG, TIFF), kept at its full canvas size."""
    path = Path(path)
    pixels, premultiplied, min_is_white, _, _ = _read(path)
    channels = pixels.shape[-1]
    if channels not in (2, 4):
        raise ImageFormatError(
            f"{path.name} has no transparency: save the layer with everything but it transparent"
        )
    colour, alpha = pixels[..., : channels - 1], pixels[..., -1]
    if (alpha >= 1.0).all():
        raise ImageFormatError(
            f"{path.name} has no transparency: save the layer with everything but it transparent"
        )
    if not (alpha > 0).any():
        raise ImageFormatError(f"{path.name}: the layer is fully transparent")
    if colour.shape[-1] == 3:
        spread = colour.max(axis=-1) - colour.min(axis=-1)
        if spread.max() > GREY_TOLERANCE:
            grey = linear_to_srgb(luminance(srgb_to_linear(colour)))
        else:
            grey = colour.mean(axis=-1)
    else:
        grey = colour[..., 0]
    if premultiplied:  # undo it: the layer's own grey, however much of it shows
        grey = np.where(alpha > 0, grey / np.where(alpha > 0, alpha, 1.0), 0.0)
    if min_is_white:
        grey = 1.0 - grey
    return Layer(
        grey=np.rint(np.clip(grey, 0.0, 1.0) * MAX_VALUE).astype(np.uint16),
        alpha=np.rint(np.clip(alpha, 0.0, 1.0) * MAX_VALUE).astype(np.uint16),
        name=path.name,
    )


def film_count(fronts: int) -> int:
    """Films for the photo and `fronts` nearer layers: each layer on two, side by side."""
    return fronts + 2


def layered_image(
    background: NDArray[np.uint16], fronts: Sequence[Layer], film: int
) -> NDArray[np.uint16]:
    """The greyscale image film `film` is made from (light where it carries ink, black where
    clear): the layers it carries, each where it shows (nearer ones cover those behind)."""
    count = film_count(len(fronts))
    if not 0 <= film < count:
        raise ValueError(f"there is no film {film + 1} of {count}")
    for front in fronts:
        if front.grey.shape != background.shape:
            raise ValueError(
                f"{front.name or 'a layer'} is {front.size[0]} x {front.size[1]} px; "
                f"the photo is {background.shape[1]} x {background.shape[0]}: they must match"
            )
    showing = np.ones(background.shape)  # how much of each pixel no nearer layer covers
    value = np.zeros(background.shape)
    for k in range(len(fronts) + 1):
        if k < len(fronts):
            alpha = fronts[k].alpha / MAX_VALUE
            grey = fronts[k].grey / MAX_VALUE
        else:
            alpha, grey = np.ones(background.shape), background / MAX_VALUE
        weight = alpha * showing
        if film in (k, k + 1):  # layer k is on films k and k + 1
            value = value + weight * grey
        showing = showing * (1.0 - alpha)
    result: NDArray[np.uint16] = np.rint(np.clip(value, 0.0, 1.0) * MAX_VALUE).astype(np.uint16)
    return result


def describe(fronts: Sequence[Layer], photo: str = "the photo") -> str:
    """e.g. "2 layers on 3 negatives: man.png on 1-2, the photo on 2-3"."""
    names = [f.name or f"layer {k + 1}" for k, f in enumerate(fronts)] + [photo]
    parts = [f"{name} on {k + 1}-{k + 2}" for k, name in enumerate(names)]
    return f"{len(names)} layers on {film_count(len(fronts))} negatives: {', '.join(parts)}"


def film_contents(fronts: Sequence[Layer], film: int, photo: str = "the photo") -> str:
    """What film `film` carries, e.g. "man.png and the photo"."""
    names = [f.name or f"layer {k + 1}" for k, f in enumerate(fronts)] + [photo]
    return " and ".join(names[k] for k in (film - 1, film) if 0 <= k < len(names))
