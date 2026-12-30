"""What a Core stores and what the solver computes with, one made from the other."""

from scenet.core import Box, Disc
from scenet.core_geometry import bbox_of, box_of, circle_of, disc_of
from scenet.geom import BBox, Circle


def test_a_stored_box_is_the_computed_one_rounded():
    assert box_of(BBox(1.234, 2.345, 30.456, 40.567)) == Box(
        x=1.23, y=2.35, width=30.46, height=40.57
    )


def test_a_stored_box_is_computed_with_as_it_is():
    assert bbox_of(Box(x=1.23, y=2.35, width=30.46, height=40.57)) == BBox(1.23, 2.35, 30.46, 40.57)


def test_a_stored_disc_is_the_computed_circle_rounded():
    assert disc_of(Circle(1.234, 2.346, 3.457)) == Disc(cx=1.23, cy=2.35, r=3.46)


def test_a_stored_disc_is_computed_with_as_it_is():
    assert circle_of(Disc(cx=1.23, cy=2.35, r=3.46)) == Circle(1.23, 2.35, 3.46)
