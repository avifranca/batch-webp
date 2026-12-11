from __future__ import annotations

from dataclasses import dataclass

from PIL import Image


class UnsupportedFormatError(Exception):
    """Raised when a file cannot be converted (e.g. animated PNG)."""


@dataclass
class LoadedImage:
    """A decoded image normalized to RGB or RGBA, plus preserved metadata."""

    image: Image.Image
    icc_profile: bytes | None = None
    exif: bytes | None = None

    @property
    def width(self) -> int:
        return self.image.width

    @property
    def height(self) -> int:
        return self.image.height
