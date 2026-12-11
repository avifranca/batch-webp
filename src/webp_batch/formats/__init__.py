from __future__ import annotations

from pathlib import Path

from . import png
from .base import LoadedImage, UnsupportedFormatError

# Extension -> decoder. Adding JPEG later is one module plus one line here.
_HANDLERS = {
    ".png": png.load,
}


def supported_extensions() -> tuple[str, ...]:
    return tuple(sorted(_HANDLERS))


def is_supported(path: Path) -> bool:
    return path.suffix.lower() in _HANDLERS


def load_image(
    path: Path,
    *,
    keep_icc: bool = True,
    keep_exif: bool = False,
) -> LoadedImage:
    handler = _HANDLERS.get(path.suffix.lower())
    if handler is None:
        raise UnsupportedFormatError(
            f"unsupported format {path.suffix or '(none)'}; supported: "
            + ", ".join(supported_extensions())
        )
    return handler(path, keep_icc=keep_icc, keep_exif=keep_exif)


__all__ = [
    "LoadedImage",
    "UnsupportedFormatError",
    "is_supported",
    "load_image",
    "supported_extensions",
]
