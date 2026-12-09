"""Unit tests for EL285TW2 4-bit Spectra 6 converter."""

from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image

from custom_components.bloomin8_esp32_photoframe_server_bridge.converter import (
    SPECTRA6_RGB_TO_NIBBLE,
    pack_4bit_nibbles,
    png_to_el285tw2,
)


def _make_png(width: int, height: int, pixels: list[tuple[int, int, int]]) -> bytes:
    img = Image.new("RGB", (width, height))
    img.putdata(pixels)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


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
