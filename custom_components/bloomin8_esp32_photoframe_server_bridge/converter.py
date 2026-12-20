"""Pure image conversion from esp32-photoframe-server output to Bloomin8 EL285TW2 4-bit raw.

The server answers ``GET /image`` in one of two formats, both already dithered
to the Spectra 6 palette at the panel's native size:

* **epdgz** (what the ESP32 frames consume): gzip of 4-bit palette indices, two
  pixels per byte (high nibble = left pixel), each row padded to a whole byte.
  Indices: ``0`` Black, ``1`` White, ``2`` Yellow, ``3`` Red, ``5`` Blue,
  ``6`` Green. Served to a frame reporting firmware newer than 2.6.1.
* **PNG** in pure palette RGB, served otherwise.

The EL285TW2 raw upload is the same 4-bit packing with every nibble one higher
(``0x1`` Black ... ``0x7`` Green), so an epdgz converts with a byte lookup; a
PNG has to be decoded and quantized first.
"""

from __future__ import annotations

import gzip
from io import BytesIO

from PIL import Image

EL285TW2_WIDTH = 2160
EL285TW2_HEIGHT = 3060
EL285TW2_EXPECTED_BYTES = (EL285TW2_WIDTH * EL285TW2_HEIGHT) // 2  # 3,304,800

# Official EL285TW2 4-bit color nibbles for Spectra 6 primary colors:
#   0x1 = Black, 0x2 = White, 0x3 = Yellow, 0x4 = Red, 0x6 = Blue, 0x7 = Green
SPECTRA6_RGB_TO_NIBBLE: dict[tuple[int, int, int], int] = {
    (0, 0, 0): 0x1,  # Black
    (255, 255, 255): 0x2,  # White
    (255, 255, 0): 0x3,  # Yellow
    (255, 0, 0): 0x4,  # Red
    (0, 0, 255): 0x6,  # Blue
    (0, 255, 0): 0x7,  # Green
}

_SPECTRA6_PALETTE_FLAT: list[int] = [
    0,
    0,
    0,  # 0: Black  -> 0x1
    255,
    255,
    255,  # 1: White  -> 0x2
    255,
    255,
    0,  # 2: Yellow -> 0x3
    255,
    0,
    0,  # 3: Red    -> 0x4
    0,
    0,
    255,  # 4: Blue   -> 0x6
    0,
    255,
    0,  # 5: Green  -> 0x7
] + [0, 0, 0] * (256 - 6)

_INDEX_TO_NIBBLE = bytes([0x1, 0x2, 0x3, 0x4, 0x6, 0x7] + [0x1] * (256 - 6))

GZIP_MAGIC = b"\x1f\x8b"

# epdgz palette index -> EL285TW2 nibble: one higher for every Spectra 6 colour.
# Index 4 is unassigned and 7..15 are gray levels of other panels; like the
# PNG path's quantizer fallback above, anything unexpected becomes black.
_EPDGZ_INDEX_TO_NIBBLE = [0x1, 0x2, 0x3, 0x4, 0x1, 0x6, 0x7] + [0x1] * 9
_EPDGZ_BYTE_TO_EL285TW2 = bytes(
    (_EPDGZ_INDEX_TO_NIBBLE[b >> 4] << 4) | _EPDGZ_INDEX_TO_NIBBLE[b & 0x0F] for b in range(256)
)


def is_epdgz(data: bytes) -> bool:
    """Return True when the bytes are gzip (the server's epdgz), not a PNG."""
    return data[:2] == GZIP_MAGIC


def epdgz_to_el285tw2(
    epdgz_bytes: bytes, width: int = EL285TW2_WIDTH, height: int = EL285TW2_HEIGHT
) -> bytes:
    """Convert an esp32-photoframe-server epdgz to EL285TW2 4-bit packed raw bytes.

    Both formats pack two pixels per byte with the left pixel in the high
    nibble, so this only remaps the nibble values. The server renders at the
    requested width x height in native layout, so no rotation is needed.
    """
    if width % 2 != 0:
        raise ValueError(f"Width must be even for 4-bit packing, got {width}")
    raw = gzip.decompress(epdgz_bytes)
    expected_bytes = (width * height) // 2
    if len(raw) != expected_bytes:
        raise ValueError(
            f"Expected {expected_bytes} bytes for {width}x{height} epdgz, got {len(raw)}"
        )
    return raw.translate(_EPDGZ_BYTE_TO_EL285TW2)


def image_to_el285tw2(
    data: bytes,
    width: int = EL285TW2_WIDTH,
    height: int = EL285TW2_HEIGHT,
    *,
    use_numpy: bool = True,
) -> bytes:
    """Convert whichever format the server answered with (epdgz or PNG)."""
    if is_epdgz(data):
        return epdgz_to_el285tw2(data, width, height)
    return png_to_el285tw2(data, width, height, use_numpy=use_numpy)


def pack_4bit_nibbles(mapped: bytes, width: int, height: int, *, use_numpy: bool = True) -> bytes:
    """Pack 1-byte-per-pixel nibble values into 2-pixels-per-byte (high=left, low=right)."""
    if width % 2 != 0:
        raise ValueError(f"Width must be even for 4-bit packing, got {width}")
    expected_pixels = width * height
    if len(mapped) != expected_pixels:
        raise ValueError(f"Expected {expected_pixels} pixels, got {len(mapped)}")

    if use_numpy:
        try:
            import numpy as np  # type: ignore[import-not-found]

            arr = np.frombuffer(mapped, dtype=np.uint8).reshape(height, width)
            packed = ((arr[:, 0::2] << 4) | (arr[:, 1::2] & 0x0F)).astype(np.uint8)
            return packed.tobytes()
        except ImportError:
            pass

    hi = mapped[0::2]
    lo = mapped[1::2]
    return bytes(((h << 4) | (low & 0x0F)) for h, low in zip(hi, lo))


def png_to_el285tw2(
    png_bytes: bytes,
    width: int = EL285TW2_WIDTH,
    height: int = EL285TW2_HEIGHT,
    *,
    use_numpy: bool = True,
) -> bytes:
    """Convert a Spectra 6 dithered PNG to EL285TW2 4-bit packed raw bytes.

    The EL285TW2 panel always requires portrait dimensions (2160 x 3060).
    If the input PNG is landscape (height x width), it is rotated 90 deg CCW.
    """
    img = Image.open(BytesIO(png_bytes)).convert("RGB")
    if img.size != (width, height):
        if img.size == (height, width):
            img = img.rotate(90, expand=True)
        else:
            img = img.resize((width, height), Image.Resampling.NEAREST)

    pal_img = Image.new("P", (1, 1))
    pal_img.putpalette(_SPECTRA6_PALETTE_FLAT)
    indexed = img.quantize(colors=6, palette=pal_img, dither=Image.Dither.NONE)
    mapped = indexed.tobytes().translate(_INDEX_TO_NIBBLE)
    return pack_4bit_nibbles(mapped, width, height, use_numpy=use_numpy)
