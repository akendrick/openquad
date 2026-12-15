"""Layered stacks: cut-outs on the films nearest the tissue, each layer on two films."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import tifffile
from PIL import Image

from openquad.cli import main
from openquad.imageio import GreyImage, ImageFormatError, save_grey
from openquad.layering import Layer, describe, film_contents, layered_image, load_layer
from openquad.marks import target_offsets
from openquad.quadfile import MAX_VALUE
from openquad.session import PrintSession, SessionError
from openquad.stacking import StackPlan

W, H = 40, 30


def photo() -> np.ndarray:
    return np.tile(np.rint(np.linspace(MAX_VALUE, 0, W)).astype(np.uint16), (H, 1))


def cutout(tmp_path: Path, name: str = "man.png", value: int = 200) -> Path:
    """A grey square, opaque in the left half, half transparent along its right edge."""
    rgba = np.zeros((H, W, 4), dtype=np.uint8)
    rgba[5:25, 5:20] = (value, value, value, 255)
    rgba[5:25, 20] = (value, value, value, 128)
    Image.fromarray(rgba, "RGBA").save(tmp_path / name)
    return tmp_path / name


def test_each_layer_is_on_two_films(tmp_path: Path) -> None:
    front = load_layer(cutout(tmp_path))
    assert front.size == (W, H) and front.name == "man.png"
    assert front.grey[10, 10] == 200 * 257 and front.alpha[10, 10] == MAX_VALUE
    assert front.alpha[0, 0] == 0  # nothing cropped
    back = photo()
    films = [layered_image(back, [front], k) for k in range(3)]
    inside, outside = (10, 10), (0, 30)
    assert [f[inside] for f in films] == [200 * 257, 200 * 257, 0]  # the man on films 1 and 2
    assert [f[outside] for f in films] == [0, back[outside], back[outside]]  # behind on 2 and 3
    # Every part gets two films' worth; a soft edge shares it between the layers.
    edge = (10, 20)
    share = 128 / 255
    expected = share * 200 * 257 + (1 - share) * back[edge]
    assert abs(int(films[1][edge]) - expected) <= 1
    assert abs(int(films[0][edge]) + int(films[2][edge]) - expected) <= 1
    with pytest.raises(ValueError, match="no film 4"):
        layered_image(back, [front], 3)
    with pytest.raises(ValueError, match="must match"):
        layered_image(back[:, :10], [front], 0)


def test_two_layers_in_front_make_four_films(tmp_path: Path) -> None:
    near = load_layer(cutout(tmp_path, "near.png", 250))
    rgba = np.zeros((H, W, 4), dtype=np.uint8)
    rgba[:, 10:30] = (100, 100, 100, 255)
    Image.fromarray(rgba, "RGBA").save(tmp_path / "mid.png")
    mid = load_layer(tmp_path / "mid.png")
    back = photo()
    films = [layered_image(back, [near, mid], k) for k in range(4)]
    # Where the nearest covers the middle layer, the middle is left off.
    assert [f[10, 12] for f in films] == [250 * 257, 250 * 257, 0, 0]
    assert [f[28, 12] for f in films] == [0, 100 * 257, 100 * 257, 0]
    assert [f[28, 35] for f in films] == [0, 0, back[28, 35], back[28, 35]]
    assert describe([near, mid], "p.tif") == (
        "3 layers on 4 negatives: near.png on 1-2, mid.png on 2-3, p.tif on 3-4"
    )
    assert film_contents([near, mid], 0) == "near.png"
    assert film_contents([near, mid], 2) == "mid.png and the photo"


def test_a_layer_needs_transparency(tmp_path: Path) -> None:
    Image.fromarray(np.full((H, W), 90, dtype=np.uint8)).save(tmp_path / "flat.png")
    with pytest.raises(ImageFormatError, match="no transparency"):
        load_layer(tmp_path / "flat.png")
    Image.fromarray(np.zeros((H, W, 4), dtype=np.uint8), "RGBA").save(tmp_path / "empty.png")
    with pytest.raises(ImageFormatError, match="fully transparent"):
        load_layer(tmp_path / "empty.png")


def test_premultiplied_tiff_layers_keep_their_own_grey(tmp_path: Path) -> None:
    grey, alpha = 0.6, 0.5
    data = np.zeros((H, W, 2), dtype=np.uint16)
    data[..., 0] = round(grey * alpha * MAX_VALUE)
    data[..., 1] = round(alpha * MAX_VALUE)
    tifffile.imwrite(tmp_path / "pre.tif", data, photometric="minisblack",
                     extrasamples=["assocalpha"])  # fmt: skip
    layer = load_layer(tmp_path / "pre.tif")
    assert abs(int(layer.grey[3, 3]) - grey * MAX_VALUE) <= 2
    assert layer.alpha[3, 3] == round(alpha * MAX_VALUE)


def session(tmp_path: Path) -> PrintSession:
    save_grey(tmp_path / "scene.tif", GreyImage(photo(), dpi=(100.0, 100.0)))
    s = PrintSession()
    s.open(tmp_path / "scene.tif")
    s.set_mode("negative")
    s.fit = False
    s.registration = True
    return s


def test_session_layers_the_photo(tmp_path: Path) -> None:
    s = session(tmp_path)
    s.set_stack(StackPlan.arranged("duplicates"))
    s.set_layers([cutout(tmp_path)])
    assert s.stack is None and s.negative_count == 3 and s.separated
    films = [s.render_layer(s._photo().pixels, k) for k in range(3)]
    assert all(f.shape == films[0].shape for f in films)
    s.set_layer(1)
    lines = s.summary()
    assert "Layers: 2 layers on 3 negatives: man.png on 1-2, scene.tif on 2-3" in lines
    assert "This negative: 2 of 3 (man.png and scene.tif)" in lines
    assert "Stack curve: none" in lines
    assert len(s.preview(20)) > 0
    s.wedge = True  # a wedge is all background: clear on film 1
    assert s.render_layer(s._photo().pixels, 0).shape[0] > films[0].shape[0]
    s.wedge = False
    names = [p.name for p in s.write_separations(tmp_path)]
    assert names == ["scene-1of3.tif", "scene-2of3.tif", "scene-3of3.tif"]
    s.set_stack(StackPlan.arranged("duplicates"))
    assert s.layers == [] and s.negative_count == 2


def test_layers_must_match_the_photo(tmp_path: Path) -> None:
    s = session(tmp_path)
    rgba = np.zeros((10, 10, 4), dtype=np.uint8)
    rgba[2:5, 2:5, 3] = 255
    Image.fromarray(rgba, "RGBA").save(tmp_path / "small.png")
    with pytest.raises(SessionError, match="same size"):
        s.set_layers([tmp_path / "small.png"])
    with pytest.raises(SessionError, match="up to 2"):
        s.set_layers([cutout(tmp_path)] * 3)
    s.set_layers([cutout(tmp_path)])
    save_grey(tmp_path / "other.tif", GreyImage(np.zeros((5, 5), np.uint16), dpi=(100.0, 100.0)))
    s.open(tmp_path / "other.tif")  # another photo: the cut-outs were from the last one
    assert s.layers == [] and s.negative_count == 1


def test_negative_layer_writes_a_film_per_layer_edge(tmp_path: Path) -> None:
    session(tmp_path)
    out = tmp_path / "neg.tif"
    command = ["negative", str(tmp_path / "scene.tif"), "-o", str(out), "--colour", "orange"]
    assert main([*command, "--registration", "--layer", str(cutout(tmp_path))]) == 0
    films = [tifffile.imread(tmp_path / f"neg-{k}of3.tif") for k in (1, 2, 3)]
    assert all(f.shape == films[0].shape for f in films)
    # The targets are cut clear on every film.
    for film in films:
        x = target_offsets(film.shape[1], 25)[0]
        assert (film[5:20, x - 8 : x + 8] == MAX_VALUE).all(-1).sum() > 20
    assert main([*command, "--layer", str(cutout(tmp_path)), "--stack", "duplicates"]) == 1
    assert Layer  # exported
