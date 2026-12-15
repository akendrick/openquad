"""Stacked negatives: where each prints on the density scale, and the films they make."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import tifffile

from openquad.chart import ProcessCurve, save_process
from openquad.cli import main
from openquad.colour_separations import ColourSeparation
from openquad.imageio import GreyImage, save_grey
from openquad.quadfile import MAX_VALUE
from openquad.separations import SeparationPlan
from openquad.session import PrintSession
from openquad.stacking import (
    ARRANGEMENTS,
    StackedNegative,
    StackPlan,
    arranged_steps,
    ink,
    stack_image,
    stack_lut,
    stack_test,
    total_ink,
)

TONES = np.linspace(0, 1, 301)


def ramp() -> np.ndarray:
    return np.tile(np.rint(np.linspace(MAX_VALUE, 0, 300)).astype(np.uint16), (60, 1))


def session(tmp_path: Path) -> PrintSession:
    save_grey(tmp_path / "ramp.tif", GreyImage(ramp(), dpi=(100.0, 100.0)))
    s = PrintSession()
    s.open(tmp_path / "ramp.tif")
    s.set_mode("negative")
    s.fit, s.ppi, s.registration = False, 100.0, True
    return s


def test_duplicates_are_the_photo_itself() -> None:
    plan = StackPlan.arranged("duplicates", 2, 30, 2.0)
    for k in range(2):
        assert np.array_equal(stack_lut(plan, k), np.arange(MAX_VALUE + 1))
    assert np.allclose(total_ink(plan, TONES), 2 * (1 - TONES))


def test_boost_doubles_only_the_light_tones() -> None:
    plan = StackPlan.arranged("boost", 2)
    assert np.allclose(ink(plan, 0, TONES), 1 - TONES)
    second = ink(plan, 1, TONES)
    assert second[0] == 1.0 and np.all(second[TONES >= 0.5] == 0)
    assert total_ink(plan, TONES)[0] == 2.0


def test_split_climbs_in_one_straight_line() -> None:
    for count in (2, 3, 4):
        for blend in (0.0, 2.0):
            plan = StackPlan.arranged("split", count, 60, blend)
            assert np.allclose(total_ink(plan, TONES), count * (1 - TONES))


def test_arranged_steps() -> None:
    assert arranged_steps("duplicates", 3, 30) == [(0, 30)] * 3
    assert arranged_steps("boost", 3, 30) == [(0, 30), (0, 20), (0, 10)]
    assert arranged_steps("split", 2, 21) == [(0, 11), (11, 21)]


@pytest.mark.parametrize("blend", [0.0, 1.0, 5.0, 30.0])
def test_paper_white_and_black_hold_and_tones_never_turn_back(blend: float) -> None:
    for ranges in ([(0, 30), (0, 15)], [(2, 29), (10, 14)], [(0, 30), (0, 3, 0.4)]):
        plan = StackPlan.from_steps(ranges, 30, blend)
        for k, negative in enumerate(plan.negatives):
            film = ink(plan, k, TONES)
            assert np.allclose(film[[0, -1]], [negative.strength, 0.0], atol=1e-12)
            assert np.all(np.diff(film) <= 1e-12)


def test_blend_rounds_the_corner() -> None:
    sharp = StackPlan.from_steps([(0, 30), (0, 15)], 30)
    soft = StackPlan.from_steps([(0, 30), (0, 15)], 30, 4)
    bend = [np.abs(np.diff(ink(p, 1, TONES), 2)).max() for p in (sharp, soft)]
    assert bend[1] < 0.2 * bend[0]
    far = np.abs(TONES - 0.5) > 2.1 / 30  # only the corner moves
    assert np.allclose(ink(sharp, 1, TONES)[far], ink(soft, 1, TONES)[far])


def test_descriptions_and_bad_plans() -> None:
    plan = StackPlan.from_steps([(0, 30), (0, 15, 0.8)], 30, 2)
    assert plan.describe() == "2 negatives: steps 0-30, 0-15 at 80% (of 30), blend 2 steps"
    with pytest.raises(ValueError, match="lighter tone to a darker"):
        StackedNegative(0.5, 0.5)
    with pytest.raises(ValueError, match="strength"):
        StackedNegative(0, 1, 0)
    with pytest.raises(ValueError, match="2-4 negatives"):
        StackPlan((StackedNegative(),))
    with pytest.raises(ValueError, match="unknown stack"):
        StackPlan.arranged("sandwich")
    with pytest.raises(TypeError):
        stack_image(np.zeros((2, 2)), plan, 0)  # type: ignore[arg-type]


def test_session_makes_the_films_in_register(tmp_path: Path) -> None:
    s = session(tmp_path)
    single = s.render(s._photo().pixels)
    s.set_stack(StackPlan.arranged("boost", 2, 30, 2))
    assert s.negative_count == 2 and s.separated
    films = [s.render_layer(s._photo().pixels, k) for k in range(2)]
    assert all(f.shape == single.shape for f in films)
    # The targets are cut clear in the same places on both films.
    right = [
        (f[:10, f.shape[1] // 2 :] == MAX_VALUE).all(-1) for f in films
    ]  # the numbers are left
    assert right[0].sum() > 20 and np.array_equal(right[0], right[1])
    s.set_layer(1)
    lines = s.summary()
    assert "Stack: 2 negatives: steps 0-30, 0-15 (of 30), blend 2 steps" in lines
    assert "This negative: 2 of 2 (full density up to step 0, clear from step 15)" in lines
    assert "Stack curve: none" in lines
    assert [p.name for p in s.write_separations(tmp_path)] == ["ramp-1of2.tif", "ramp-2of2.tif"]


def test_stack_curve_comes_before_the_split(tmp_path: Path) -> None:
    s = session(tmp_path)
    s.set_stack(StackPlan.arranged("duplicates"))
    plain = s.render_layer(s._photo().pixels, 0)
    levels = np.rint(np.linspace(0, MAX_VALUE, 257)).astype(np.uint16)
    curve = np.rint((levels / MAX_VALUE) ** 2 * MAX_VALUE).astype(np.uint16)
    path = tmp_path / "stack.oqproc"
    save_process(ProcessCurve(levels, curve, colour="black"), path)
    s.set_coats_curve(path)
    assert not np.array_equal(s.render_layer(s._photo().pixels, 0), plain)


def test_one_way_of_splitting_at_a_time(tmp_path: Path) -> None:
    s = session(tmp_path)
    s.set_stack(StackPlan.arranged("duplicates", 3))
    s.set_layer(2)
    s.set_separation(SeparationPlan.even(2))
    assert s.stack is None and s.negative_count == 2 and s.layer == 1
    s.set_stack(StackPlan.arranged("duplicates"))
    assert s.separation is None
    s.set_colour_separation(ColourSeparation.default())
    assert s.stack is None
    s.set_stack(StackPlan.arranged("duplicates"))
    assert s.colour_separation is None
    s.set_stack(None)
    assert s.negative_count == 1 and s.layer == 0


def test_negative_command_stack(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    session(tmp_path)
    photo, out = str(tmp_path / "ramp.tif"), tmp_path / "neg.tif"
    assert main(["negative", photo, "-o", str(out), "--stack", "0-30,0-15@80"]) == 0
    assert "0-15 at 80%" in capsys.readouterr().out
    first, second = (tifffile.imread(tmp_path / f"neg-{k}of2.tif") for k in (1, 2))
    assert first.shape == second.shape and not np.array_equal(first, second)
    assert main(["negative", photo, "-o", str(out), "--stack", "split", "--separations", "3"]) == 0
    assert (tmp_path / "neg-3of3.tif").exists()
    assert main(["negative", photo, "-o", str(out), "--stack", "0:30"]) != 0
    assert "ranges like 0-30,0-15" in capsys.readouterr().err
    assert main(["negative", photo, "-o", str(out), "--stack", "boost", "--splits", "10"]) != 0


def test_face_to_face_mirrors_film_2(tmp_path: Path) -> None:
    s = session(tmp_path)
    s.set_stack(StackPlan.arranged("boost"))
    photo = s._photo().pixels
    plain = [s.render_layer(photo, k) for k in range(2)]
    s.set_face_to_face(True)
    assert s.sandwiched and not s.reversed_film(0) and s.reversed_film(1)
    turned = [s.render_layer(photo, k) for k in range(2)]
    assert np.array_equal(turned[0], plain[0])
    assert np.array_equal(turned[1], plain[1][:, ::-1])  # image, targets and F all turned
    s.set_layer(1)
    assert any(line.startswith("Face to face: film 2 reversed.") for line in s.summary())
    # Only a stack of two: three films stay as they are.
    s.set_stack(StackPlan.arranged("duplicates", 3))
    assert not s.sandwiched and not s.reversed_film(1)
    assert not any(line.startswith("Face to face") for line in s.summary())


def test_negative_command_face_to_face(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    session(tmp_path)
    photo, out = str(tmp_path / "ramp.tif"), tmp_path / "neg.tif"
    assert main(["negative", photo, "-o", str(out), "--stack", "duplicates"]) == 0
    plain = tifffile.imread(tmp_path / "neg-2of2.tif")
    args = ["negative", photo, "-o", str(out), "--stack", "duplicates", "--face-to-face"]
    assert main(args) == 0
    assert "film 2 on the tissue ink side up" in capsys.readouterr().out
    assert np.array_equal(tifffile.imread(tmp_path / "neg-2of2.tif"), plain[:, ::-1])
    assert main(["negative", photo, "-o", str(out), "--face-to-face"]) != 0
    three = ["--stack", "duplicates", "--separations", "3", "--face-to-face"]
    assert main(["negative", photo, "-o", str(out), *three]) != 0
    assert "stack of 2 films" in capsys.readouterr().err


def test_stack_test_compares_on_one_sheet(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plans = [(name, StackPlan.arranged(name, 2, 30, 2)) for name in ARRANGEMENTS]
    films = stack_test([("single", None), *plans], 100.0)
    assert len(films) == 2 and films[0].shape == films[1].shape
    quarter = films[0].shape[0] // 4
    assert films[1][quarter // 2 : quarter].max() == 0  # clear film over the single negative
    second = slice(quarter, 2 * quarter)
    assert np.array_equal(films[0][second], films[1][second])  # duplicates: the same film twice
    session(tmp_path)
    out = tmp_path / "stack.tif"
    command = ["stack-test", "-o", str(out), "--dpi", "150", "--colour", "orange"]
    assert main([*command, "--photo", str(tmp_path / "ramp.tif")]) == 0
    assert "A  single negative" in capsys.readouterr().out
    sheets = [tifffile.imread(tmp_path / f"stack-{k}of2.tif") for k in (1, 2)]
    assert sheets[0].shape == sheets[1].shape
    assert sheets[0].shape[1] / 150 <= 7.5 and sheets[0].shape[0] / 150 <= 10
    # Two stacks alone, larger, keeping their letters.
    larger = [*command, "--no-single", "--width", "8.66", "--stack", "duplicates"]
    assert main([*larger, "--stack", "boost"]) == 0
    printed = capsys.readouterr().out
    assert "A  single" not in printed and "B  duplicates" in printed and "C  boost" in printed
    assert abs(tifffile.imread(tmp_path / "stack-1of2.tif").shape[1] / 150 - 8.66) < 0.05
