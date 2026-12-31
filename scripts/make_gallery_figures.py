"""Paint the picture the gallery's figures example is lettered over, and write its contract.

`examples/gallery/art/figures.png` is a station platform at night: three people under a
lamp and a timetable board. Two of them talk; the third waits. They are painted here, from
the constants below, rather than drawn by anyone or downloaded from anywhere, so the
picture's licence is the repository's -- 0BSD -- and its provenance is this file.

**Its artwork contract is written from the same constants**, to
`examples/gallery/art/figures.art.yaml`: each face's centre and radius, each mouth, each
body, and the board, which lettering should keep off. So the contract is right by
construction, and `tests/test_gallery_figures.py` checks it against the picture: the pixel
at every face's centre is a face, and the pixel at every mouth is a mouth. That is what a
contract measured by eye -- or proposed by a detector -- has to be checked against too, and
the debug overlay is how: `scenet build --debug` draws the contract over the panel.

As with `make_gallery_art.py`, running it again on another machine may give different PNG
bytes -- zlib's output is not promised across versions -- and the same pixels.

Run it with `uv run python scripts/make_gallery_figures.py`.
"""

import math
import struct
import zlib
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PICTURE = ROOT / "examples" / "gallery" / "art" / "figures.png"
CONTRACT = PICTURE.with_name("figures.art.yaml")

WIDTH, HEIGHT = 1800, 1200

#: How many points of a pixel are painted across and down, then averaged: smooth edges.
SAMPLES = 2

Colour = tuple[int, int, int]

SKY: Colour = (22, 26, 48)
WALL: Colour = (52, 50, 66)
PLATFORM: Colour = (88, 84, 92)
EDGE: Colour = (214, 186, 64)
LAMP: Colour = (255, 228, 168)
BOARD: Colour = (18, 20, 24)
BOARD_TEXT: Colour = (240, 170, 40)
SKIN: Colour = (232, 190, 160)
EYE: Colour = (30, 24, 24)
MOUTH: Colour = (150, 40, 50)
SHADE: Colour = (206, 158, 130)

#: Where the platform's floor starts, and where its yellow edge line runs.
FLOOR = 860
EDGE_Y = 1040

#: The timetable board, which lettering should keep off: left, top, right, bottom.
BOARD_BOX = (1120, 120, 1720, 400)

#: The lamp's light, as a centre and a reach.
LAMP_AT = (900, 80)
LAMP_REACH = 520
# Steps too fine to see keep the file small enough for the MCP server to embed it twice.
GLOW_STEPS = 70


@dataclass(frozen=True, slots=True)
class Person:
    """One person on the platform, by the measures the contract is written from.

    Attributes:
        name: Their name in the contract.
        head: The centre of their head, in pixels.
        radius: The head's radius.
        coat: Their coat's colour.
        trim: The colour of its collar, its opening and its buttons.
        hair: The colour of their hair, or of their cap.
        style: How they wear it: `bun`, `short` or `cap`.
        shoulders: Half the coat's width at the shoulders.
        hem: Half its width at the hem, which reaches the bottom of the picture.
    """

    name: str
    head: tuple[int, int]
    radius: int
    coat: Colour
    trim: Colour
    hair: Colour
    style: str
    shoulders: int
    hem: int

    @property
    def mouth(self) -> tuple[int, int]:
        """Where the mouth is drawn: below the centre of the head."""
        return self.head[0], self.head[1] + self.radius // 2

    @property
    def face(self) -> tuple[tuple[int, int], int]:
        """The disc the contract keeps lettering off: the head, with a margin."""
        return self.head, math.ceil(self.radius * 1.2)

    @property
    def body(self) -> list[tuple[int, int]]:
        """The coat, as a polygon: shoulders under the chin, hem at the picture's foot."""
        cx, cy = self.head
        top = cy + self.radius
        return [
            (cx - self.shoulders, top),
            (cx + self.shoulders, top),
            (cx + self.hem, HEIGHT),
            (cx - self.hem, HEIGHT),
        ]


PEOPLE = (
    Person(
        "ana",
        head=(460, 500),
        radius=92,
        coat=(150, 60, 70),
        trim=(104, 38, 50),
        hair=(74, 44, 36),
        style="bun",
        shoulders=124,
        hem=172,
    ),
    Person(
        "ben",
        head=(820, 472),
        radius=100,
        coat=(60, 90, 140),
        trim=(38, 58, 98),
        hair=(40, 34, 40),
        style="short",
        shoulders=140,
        hem=184,
    ),
    Person(
        "carl",
        head=(1440, 600),
        radius=76,
        coat=(80, 110, 80),
        trim=(52, 76, 56),
        hair=(196, 150, 60),
        style="cap",
        shoulders=104,
        hem=132,
    ),
)


def mix(one: Colour, other: Colour, t: float) -> Colour:
    """A blend of two colours, `t` of the way from the first to the second."""
    t = min(max(t, 0.0), 1.0)
    return (
        round(one[0] + (other[0] - one[0]) * t),
        round(one[1] + (other[1] - one[1]) * t),
        round(one[2] + (other[2] - one[2]) * t),
    )


def _inside(polygon: list[tuple[int, int]], x: float, y: float) -> bool:
    """Whether a point is inside a convex polygon listed clockwise."""
    for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1], strict=True):
        if (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1) < 0:
            return False
    return True


def _features(person: Person, u: float, v: float) -> Colour | None:
    """The colour of the mouth, an eye, a brow or the nose, or None where there is none."""
    # A mouth, a lens a little wider than it is high; its centre is the contract's mouth.
    if (u / 0.26) ** 2 + ((v - 0.5) / 0.085) ** 2 <= 1:
        return MOUTH
    aside = abs(abs(u) - 0.36)
    if math.hypot(aside, v + 0.12) <= 0.1:
        return EYE
    if aside <= 0.17 and abs(v + 0.36) <= 0.035:
        return person.hair if person.style != "cap" else EYE
    # A nose, one short shadow beside the middle of the face.
    return SHADE if 0.03 <= u <= 0.09 and 0.08 <= v <= 0.26 else None


def _under_hair(person: Person, u: float, v: float) -> bool:
    """Whether a point of a head is under its hair, or its cap."""
    reach = math.hypot(u, v)
    if person.style == "cap":
        return (reach <= 1.04 and v < -0.44) or (0 <= u <= 1.3 and -0.56 <= v <= -0.44)
    # The head's own disc a little larger, cut by a fringe that rises at one side.
    fringe = -0.5 - 0.16 * u if person.style == "short" else -0.42 - 0.5 * abs(u + 0.15)
    if reach <= 1.06 and (v < fringe or (abs(u) > 0.88 and v < 0)):
        return True
    return person.style == "bun" and math.hypot(u, v + 1.1) <= 0.32


def _face(person: Person, x: float, y: float) -> Colour | None:
    """The colour of one point of a head, by its distance from the head's centre in radii."""
    (cx, cy), r = person.head, person.radius
    u, v = (x - cx) / r, (y - cy) / r
    feature = _features(person, u, v)
    if feature is not None:
        return feature
    if _under_hair(person, u, v):
        return person.hair
    ear = person.style != "bun" and math.hypot(abs(u) - 1.0, v - 0.08) <= 0.16
    return SKIN if ear or math.hypot(u, v) <= 1 else None


def _coat(person: Person, x: float, y: float) -> Colour | None:
    """The colour of one point of a neck or a coat, or None where there is neither."""
    (cx, cy), r = person.head, person.radius
    top = cy + r
    u, below = abs(x - cx), y - top
    if u <= 0.3 * r and -0.2 * r <= below <= 0.24 * r - 0.4 * u:
        return SHADE
    # Rounded shoulders: nothing outside the circle set in each upper corner.
    curve = 0.42 * r
    half = person.shoulders + (person.hem - person.shoulders) * below / (HEIGHT - top)
    corner = half - curve
    rounded_off = below < curve and u > corner and math.hypot(u - corner, below - curve) > curve
    if rounded_off or not _inside(person.body, x, y):
        return None
    collar = 0.3 * r <= u + 0.45 * below <= 0.62 * r and below <= 0.62 * r
    opening = u <= 0.022 * r and below > 0.6 * r
    down = (below - r) % (0.7 * r) - 0.1 * r
    button = below > 0.9 * r and math.hypot(x - cx - 0.16 * r, down) <= 0.06 * r
    arm = abs(u - (person.shoulders - 0.36 * r + 0.1 * below)) <= 0.022 * r and below > 0.7 * r
    return person.trim if collar or opening or button or arm else person.coat


def point(px: float, py: float) -> Colour:
    """The colour of one point of the platform, in pixels from the top left."""
    if py < FLOOR:
        colour = mix(SKY, WALL, math.floor(py / 20) * 20 / FLOOR) if py < 420 else WALL
    else:
        colour = EDGE if EDGE_Y <= py < EDGE_Y + 16 else mix(PLATFORM, WALL, 0.2)
    glow = 1 - math.hypot(px - LAMP_AT[0], py - LAMP_AT[1]) / LAMP_REACH
    if glow > 0:
        colour = mix(colour, LAMP, math.ceil(glow**2 * GLOW_STEPS) / GLOW_STEPS * 0.6)
    left, top, right, bottom = BOARD_BOX
    if left <= px < right and top <= py < bottom:
        line = int((py - top - 36) // 56)
        lit = 0 <= line < 4 and (py - top - 36) % 56 < 24 and (px - left - 40) % 80 < 60
        colour = BOARD_TEXT if lit and left + 40 <= px < right - 40 else BOARD
    # Back to front: the farther figure first, so the nearer one paints over it.
    for person in sorted(PEOPLE, key=lambda p: p.radius):
        painted = _face(person, px, py) or _coat(person, px, py)
        if painted is not None:
            colour = painted
    return colour


def pixel(x: int, y: int) -> Colour:
    """The colour of one pixel of the platform: the mean of the points painted in it."""
    steps = [(step + 0.5) / SAMPLES for step in range(SAMPLES)]
    points = [point(x + i, y + j) for j in steps for i in steps]
    red, green, blue = (round(sum(each) / len(points)) for each in zip(*points, strict=True))
    return red, green, blue


def row(y: int) -> bytes:
    """One row of the picture, as RGB bytes."""
    return bytes(channel for x in range(WIDTH) for channel in pixel(x, y))


def _chunk(kind: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(kind + payload)
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)


def encode(rows: list[bytes]) -> bytes:
    """An 8-bit RGB PNG of the rows, each filtered by "Up"."""
    stride = WIDTH * 3
    previous = bytes(stride)
    filtered = bytearray()
    for line in rows:
        filtered.append(2)
        filtered.extend((value - above) & 0xFF for value, above in zip(line, previous, strict=True))
        previous = line
    header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)
    return (
        bytes.fromhex("89504e470d0a1a0a")
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(bytes(filtered), 9))
        + _chunk(b"IEND", b"")
    )


def contract() -> str:
    """The picture's artwork contract, written from the constants it was painted from."""
    lines = [
        "# The artwork contract for figures.png, written by scripts/make_gallery_figures.py",
        "# from the same constants the picture is painted from. Pixels, from the top left.",
        f"size: [{WIDTH}, {HEIGHT}]",
        "figures:",
    ]
    for person in PEOPLE:
        (cx, cy), radius = person.face
        body = ", ".join(f"[{x}, {y}]" for x, y in person.body)
        lines += [
            f"  {person.name}:",
            f"    face: {{center: [{cx}, {cy}], radius: {radius}}}",
            f"    mouth: [{person.mouth[0]}, {person.mouth[1]}]",
            f"    body: [{body}]",
        ]
    left, top, right, bottom = BOARD_BOX
    lines += [
        "keep_out:",
        "  # The timetable board.",
        f"  - [[{left}, {top}], [{right}, {top}], [{right}, {bottom}], [{left}, {bottom}]]",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    """Paint the platform, and write it and its contract beside the gallery's documents."""
    with ProcessPoolExecutor() as pool:
        rows = list(pool.map(row, range(HEIGHT), chunksize=16))
    PICTURE.parent.mkdir(parents=True, exist_ok=True)
    PICTURE.write_bytes(encode(rows))
    CONTRACT.write_text(contract(), encoding="utf-8", newline="\n")
    for path in (PICTURE, CONTRACT):
        print(f"wrote {path.relative_to(ROOT).as_posix()}, {path.stat().st_size} bytes")


if __name__ == "__main__":
    main()
