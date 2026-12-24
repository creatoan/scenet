"""Pictures for tests, built from their bytes: the headers a size is read from, and EXIF.

`png` writes a picture whose image data is as long as its size says, all zeros, which the
compiler counts; `jpeg` only the markers before the image data, which is all it reads.
`tiny_png` is a mid grey one, for the tests that check a picture survives into the SVG.

Built with `struct` and `zlib` only, as the compiler reads them: a test that needed an
imaging library to make its fixtures would be testing that library's writer too.
"""

import hashlib
import struct
import zlib
from collections.abc import Mapping, Sequence

PNG_SIGNATURE = bytes.fromhex("89504e470d0a1a0a")
SOI = bytes([0xFF, 0xD8])
EOI = bytes([0xFF, 0xD9])

#: Baseline and progressive start-of-frame markers: the two a camera or an editor writes.
BASELINE = 0xC0
PROGRESSIVE = 0xC2


def chunk(kind: bytes, payload: bytes) -> bytes:
    """One PNG chunk: length, type, payload, and the CRC of type and payload."""
    crc = zlib.crc32(kind + payload)
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)


def exif(orientation: int, *, big_endian: bool = False) -> bytes:
    """A TIFF structure holding one tag, Orientation, as EXIF stores it."""
    order, mark = (">", b"MM") if big_endian else ("<", b"II")
    header = mark + struct.pack(order + "HI", 42, 8)
    entry = struct.pack(order + "HHIHH", 0x0112, 3, 1, orientation, 0)
    return header + struct.pack(order + "H", 1) + entry + struct.pack(order + "I", 0)


#: What `zeros` repeats.
_BLOCK = 2**20


def zeros(length: int) -> bytes:
    """A zlib stream of `length` zero bytes, built without ever holding them.

    One mebibyte is compressed and flushed whole, which leaves nothing for what follows to
    refer back to, so its bytes are repeated: a picture of thousands of pixels a side costs
    a few kilobytes of work.
    """
    packer = zlib.compressobj(wbits=-zlib.MAX_WBITS)
    block = packer.compress(bytes(_BLOCK)) + packer.flush(zlib.Z_FULL_FLUSH)
    whole, rest = divmod(length, _BLOCK)
    tail = packer.compress(bytes(rest)) + packer.flush()
    # Adler-32 of nothing but zeros: the low sum stays 1, the high one counts them.
    checksum = (length % 65521) << 16 | 1
    return b"\x78\x9c" + block * whole + tail + struct.pack(">I", checksum)


def png(width: int, height: int, *, orientation: int | None = None) -> bytes:
    """An 8-bit RGB PNG, every pixel black.

    Its image data is no longer than the compiler counts, so a header of billions of pixels
    stays cheap to build.
    """
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    chunks = chunk(b"IHDR", header)
    if orientation is not None:
        chunks += chunk(b"eXIf", exif(orientation, big_endian=True))
    chunks += chunk(b"IDAT", zeros(min(height * (1 + 3 * width), 160 * 2**20)))
    return PNG_SIGNATURE + chunks + chunk(b"IEND", b"")


def tiny_png(width: int = 3, height: int = 2) -> bytes:
    """A real PNG, every pixel a mid grey, that any viewer can open."""
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    rows = b"".join(bytes([0]) + bytes([128] * width) for _ in range(height))
    return (
        PNG_SIGNATURE
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


#: Each PNG colour type's channels, and the bit depths the specification gives it.
PNG_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
PNG_DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
#: Adam7's passes: where each starts, and its step, as (x, y, dx, dy).
ADAM7 = (
    (0, 0, 8, 8),
    (4, 0, 8, 8),
    (0, 4, 4, 8),
    (2, 0, 4, 4),
    (0, 2, 2, 4),
    (1, 0, 2, 2),
    (0, 1, 1, 2),
)


def drawn_bytes(seed: str, size: int) -> bytes:
    """`size` bytes that look drawn at random, the same for the same `seed` everywhere."""
    return hashlib.shake_256(seed.encode()).digest(size)


def sampled_png(
    width: int,
    height: int,
    depth: int,
    kind: int,
    *,
    interlaced: bool = False,
    extra: bytes = b"",
    data: bytes | None = None,
    seed: int = 0,
) -> bytes:
    """A whole PNG of any shape, its samples drawn from its shape and `seed`.

    Args:
        width: The picture's width.
        height: Its height.
        depth: Bits a sample.
        kind: The colour type.
        interlaced: Whether its rows are in Adam7's passes.
        extra: The chunks between `IHDR` and `IDAT`: a `PLTE`, a `tRNS`.
        data: The rows, filter bytes and all, in place of drawn ones with filter nought.
        seed: Which drawn samples.
    """
    if data is None:
        shape = f"{width}x{height}x{depth}x{kind}x{interlaced}x{seed}"
        bits = depth * PNG_CHANNELS[kind]
        data = b""
        for x0, y0, dx, dy in ADAM7 if interlaced else [(0, 0, 1, 1)]:
            across, down = (width - x0 + dx - 1) // dx, (height - y0 + dy - 1) // dy
            if across > 0 and down > 0:
                stride = (across * bits + 7) // 8
                data += b"".join(
                    bytes([0]) + drawn_bytes(f"{shape}/{x0},{y0}/{row}", stride)
                    for row in range(down)
                )
    header = struct.pack(">IIBBBBB", width, height, depth, kind, 0, 0, int(interlaced))
    return (
        PNG_SIGNATURE
        + chunk(b"IHDR", header)
        + extra
        + chunk(b"IDAT", zlib.compress(data))
        + chunk(b"IEND", b"")
    )


def segment(marker: int, payload: bytes) -> bytes:
    """One JPEG marker segment; its length counts itself and the payload."""
    return bytes([0xFF, marker]) + struct.pack(">H", len(payload) + 2) + payload


def jpeg(
    width: int,
    height: int,
    *,
    frame: int = BASELINE,
    orientation: int | None = None,
    before: bytes = b"",
) -> bytes:
    """A JPEG's markers up to its frame header, then the end of the image.

    Args:
        width: Written into the frame header.
        height: Likewise; zero is how a DNL marker defers it.
        frame: Which start-of-frame marker.
        orientation: An EXIF Orientation to put in an APP1 segment, if any.
        before: Segments to put ahead of the frame header, as encoders do with tables.
    """
    app0 = segment(0xE0, b"JFIF" + bytes([0, 1, 1, 0, 0, 1, 0, 1, 0, 0]))
    app1 = b"" if orientation is None else segment(0xE1, b"Exif" + bytes(2) + exif(orientation))
    sof = segment(frame, struct.pack(">BHHB", 8, height, width, 1) + bytes([1, 0x11, 0]))
    return SOI + app0 + app1 + before + sof + EOI


def contract(
    size: tuple[int, int],
    figures: Mapping[str, Mapping[str, object]] | None = None,
    keep_out: Sequence[Sequence[tuple[float, float]]] | None = None,
) -> bytes:
    """An artwork contract's bytes (#71), as an author would write one: flow-style YAML.

    Args:
        size: The picture's size it was measured on.
        figures: Each figure's `face`, `mouth` and `body`, by name, as the contract writes
            them.
        keep_out: Regions lettering should stay off.
    """
    lines = [f"size: [{size[0]}, {size[1]}]"]
    if figures:
        lines.append("figures:")
        for name, figure in figures.items():
            lines.append(f"  {name}:")
            lines.extend(f"    {key}: {_flow(value)}" for key, value in figure.items())
    if keep_out:
        lines.append("keep_out:")
        lines.extend(f"  - {_flow(region)}" for region in keep_out)
    return ("\n".join(lines) + "\n").encode("utf-8")


def _flow(value: object) -> str:
    """A value in YAML's flow style: `[x, y]`, `{center: [x, y], radius: r}`."""
    if isinstance(value, dict):
        return "{" + ", ".join(f"{key}: {_flow(item)}" for key, item in value.items()) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_flow(item) for item in value) + "]"
    return repr(value)
