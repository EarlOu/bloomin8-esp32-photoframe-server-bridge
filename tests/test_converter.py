"""Unit tests for EL285TW2 4-bit Spectra 6 converter."""

from __future__ import annotations

import gzip
from io import BytesIO

import pytest
from PIL import Image

from custom_components.bloomin8_esp32_photoframe_server_bridge.converter import (
    SPECTRA6_RGB_TO_NIBBLE,
    epdgz_to_el285tw2,
    image_to_el285tw2,
    is_epdgz,
    pack_4bit_nibbles,
    png_to_el285tw2,
)

# epdgz palette index of each Spectra 6 colour, as esp32-photoframe-server emits them
EPDGZ_INDEX = {
    (0, 0, 0): 0,
    (255, 255, 255): 1,
    (255, 255, 0): 2,
    (255, 0, 0): 3,
    (0, 0, 255): 5,
    (0, 255, 0): 6,
}


def _make_png(width: int, height: int, pixels: list[tuple[int, int, int]]) -> bytes:
    img = Image.new("RGB", (width, height))
    img.putdata(pixels)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_epdgz(width: int, height: int, indices: list[int]) -> bytes:
    """Pack palette indices the way esp32-photoframe-server's epdgz does."""
    assert len(indices) == width * height
    raw = bytearray()
    for y in range(height):
        row = indices[y * width : (y + 1) * width]
        if width % 2:
            row = row + [1]  # white pad nibble
        for left, right in zip(row[0::2], row[1::2]):
            raw.append((left << 4) | right)
    return gzip.compress(bytes(raw))


def test_all_six_spectra_colors_map_to_exact_el285tw2_nibbles() -> None:
    """Verify Black, White, Yellow, Red, Blue, Green map to 0x1,0x2,0x3,0x4,0x6,0x7."""
    # Row of 6 pixels: Black, White, Yellow, Red, Blue, Green -> 3 packed bytes: 0x12, 0x34, 0x67
    row = [
        (0, 0, 0),  # 0x1
        (255, 255, 255),  # 0x2
        (255, 255, 0),  # 0x3
        (255, 0, 0),  # 0x4
        (0, 0, 255),  # 0x6
        (0, 255, 0),  # 0x7
    ]
    png = _make_png(6, 1, row)
    raw = png_to_el285tw2(png, width=6, height=1)
    assert raw == bytes([0x12, 0x34, 0x67])


def test_numpy_and_pure_python_packers_are_identical() -> None:
    """Ensure numpy and pure-Python fallback paths produce bit-for-bit identical output."""
    colors = list(SPECTRA6_RGB_TO_NIBBLE.keys())
    pixels = [colors[(x + y) % len(colors)] for y in range(10) for x in range(12)]
    png = _make_png(12, 10, pixels)

    raw_np = png_to_el285tw2(png, width=12, height=10, use_numpy=True)
    raw_py = png_to_el285tw2(png, width=12, height=10, use_numpy=False)
    assert len(raw_np) == (12 * 10) // 2
    assert raw_np == raw_py


def test_landscape_input_rotates_90_ccw_to_portrait() -> None:
    """Landscape (H x W) input should rotate 90 deg CCW to (W x H) portrait."""
    # Input is 4x2 (landscape): top row Red, bottom row Blue.
    # After 90 deg CCW rotation to 2x4 (portrait):
    # left col Red (0x4), right col Blue (0x6) -> 0x46 per row.
    pixels = [(255, 0, 0)] * 4 + [(0, 0, 255)] * 4
    png = _make_png(4, 2, pixels)
    raw = png_to_el285tw2(png, width=2, height=4)
    assert raw == bytes([0x46] * 4)


def test_mismatched_dimensions_resizes_nearest() -> None:
    """Unexpected input dimensions resize cleanly with NEAREST without introducing gray."""
    png = _make_png(2, 2, [(255, 255, 0)] * 4)  # Yellow -> 0x3
    raw = png_to_el285tw2(png, width=4, height=4)
    assert raw == bytes([0x33] * 8)


def test_pack_4bit_nibbles_validation_errors() -> None:
    with pytest.raises(ValueError, match="Width must be even"):
        pack_4bit_nibbles(bytes([1, 2, 3]), width=3, height=1)

    with pytest.raises(ValueError, match="Expected 4 pixels"):
        pack_4bit_nibbles(bytes([1, 2]), width=2, height=2)


def test_corrupt_png_raises() -> None:
    with pytest.raises(Exception):
        png_to_el285tw2(b"not a png", width=4, height=4)


def test_epdgz_six_spectra_indices_map_to_el285tw2_nibbles() -> None:
    """epdgz indices 0,1,2,3,5,6 become EL285TW2 nibbles 0x1,0x2,0x3,0x4,0x6,0x7."""
    epdgz = _make_epdgz(6, 1, [0, 1, 2, 3, 5, 6])
    assert epdgz_to_el285tw2(epdgz, width=6, height=1) == bytes([0x12, 0x34, 0x67])


def test_epdgz_matches_png_path_for_the_same_picture() -> None:
    """The server's two formats of one dithered picture pack to identical raw bytes."""
    colors = list(EPDGZ_INDEX.keys())
    pixels = [colors[(x * 7 + y * 3) % len(colors)] for y in range(10) for x in range(12)]
    png = _make_png(12, 10, pixels)
    epdgz = _make_epdgz(12, 10, [EPDGZ_INDEX[c] for c in pixels])

    from_epdgz = epdgz_to_el285tw2(epdgz, width=12, height=10)
    assert len(from_epdgz) == (12 * 10) // 2
    assert from_epdgz == png_to_el285tw2(png, width=12, height=10)


def test_epdgz_unexpected_nibbles_fall_back_to_black() -> None:
    """Index 4 (unassigned) and gray levels of other panels never leave a pixel unchanged (0x0)."""
    epdgz = _make_epdgz(4, 1, [4, 7, 15, 1])
    assert epdgz_to_el285tw2(epdgz, width=4, height=1) == bytes([0x11, 0x12])


def test_epdgz_size_mismatch_raises() -> None:
    epdgz = _make_epdgz(4, 2, [1] * 8)
    with pytest.raises(ValueError, match="Expected 8 bytes for 4x4 epdgz, got 4"):
        epdgz_to_el285tw2(epdgz, width=4, height=4)

    with pytest.raises(ValueError, match="Width must be even"):
        epdgz_to_el285tw2(_make_epdgz(3, 1, [1, 1, 1]), width=3, height=1)


def test_epdgz_corrupt_gzip_raises() -> None:
    with pytest.raises(Exception):
        epdgz_to_el285tw2(b"\x1f\x8bnot really gzip", width=4, height=4)


def test_image_to_el285tw2_dispatches_on_the_bytes() -> None:
    """A gzip body takes the epdgz path, a PNG body the decode-and-quantize path."""
    epdgz = _make_epdgz(2, 1, [3, 5])
    png = _make_png(2, 1, [(255, 0, 0), (0, 0, 255)])
    assert is_epdgz(epdgz) and not is_epdgz(png)
    assert image_to_el285tw2(epdgz, width=2, height=1) == bytes([0x46])
    assert image_to_el285tw2(png, width=2, height=1) == bytes([0x46])
    with pytest.raises(Exception):
        image_to_el285tw2(b"neither", width=2, height=1)
