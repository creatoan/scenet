"""Between the boxes and circles a Core stores and the ones the solver computes with.

A :class:`Box <scenet.core.Box>` and a :class:`Disc <scenet.core.Disc>` are Panel Core's: plain
numbers, rounded. A :class:`BBox <scenet.geom.BBox>` and a :class:`Circle <scenet.geom.Circle>`
are the solver's, with the questions it asks of them. The Core's types are public and the
solver's are not, so what goes from one to the other is here, and not a method of either.
"""

from scenet.core import Box, Disc
from scenet.geom import BBox, Circle, rounded

__all__ = ["bbox_of", "box_of", "circle_of", "disc_of"]


def box_of(bbox: BBox) -> Box:
    """The box a Core stores for a computed one, all four values rounded."""
    return Box(
        x=rounded(bbox.x),
        y=rounded(bbox.y),
        width=rounded(bbox.width),
        height=rounded(bbox.height),
    )


def bbox_of(box: Box) -> BBox:
    """A stored box, to compute with."""
    return BBox(box.x, box.y, box.width, box.height)


def disc_of(circle: Circle) -> Disc:
    """The disc a Core stores for a computed circle, all three values rounded."""
    return Disc(cx=rounded(circle.cx), cy=rounded(circle.cy), r=rounded(circle.r))


def circle_of(disc: Disc) -> Circle:
    """A stored disc, to compute with."""
    return Circle(disc.cx, disc.cy, disc.r)
