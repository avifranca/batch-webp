from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps

from .base import LoadedImage, UnsupportedFormatError

# EXIF orientation tag. Pixels are rotated during load, so the tag is reset.
_ORIENTATION = 0x0112


def _to_8bit_gray(frame: Image.Image) -> Image.Image:
    """Scale 16-bit/32-bit grayscale PNGs into the 8-bit range."""
    try:
        return frame.point(lambda value: value / 256.0).convert("L")
    except (ValueError, OSError):
        return frame.convert("L")


def _exif_bytes(raw: bytes | None) -> bytes | None:
    if not raw:
        return None
    try:
        exif = Image.Exif()
        exif.load(raw)
    except Exception:
        return None
    if not exif:
        return None
    exif[_ORIENTATION] = 1
    try:
        return exif.tobytes()
    except Exception:
        return None


def load(path: Path, *, keep_icc: bool = True, keep_exif: bool = False) -> LoadedImage:
    """Decode a PNG, apply EXIF orientation, and normalize to RGB/RGBA."""
    with Image.open(path) as opened:
        opened.load()

        if getattr(opened, "n_frames", 1) > 1:
            raise UnsupportedFormatError(
                "animated PNG is not supported; convert the frames separately"
            )

        info = dict(opened.info)
        icc_profile = info.get("icc_profile") if keep_icc else None
        raw_exif = info.get("exif")

        # P PNGs with transparency need RGBA; LA and PA already carry alpha.
        has_alpha = opened.mode in ("RGBA", "LA", "PA") or (
            opened.mode == "P" and "transparency" in opened.info
        )

        # Orientation is applied to pixels even when EXIF is not preserved.
        frame = ImageOps.exif_transpose(opened)
        exif = _exif_bytes(raw_exif) if keep_exif else None

        if frame.mode.startswith("I;16") or frame.mode == "I":
            frame = _to_8bit_gray(frame)
        target_mode = "RGBA" if has_alpha else "RGB"

        try:
            image = frame.convert(target_mode)
        except (ValueError, OSError):
            # Unusual PNG modes (16-bit, I, F) fall back through 8-bit L.
            image = frame.convert("L").convert(target_mode)

    return LoadedImage(image=image, icc_profile=icc_profile, exif=exif)
