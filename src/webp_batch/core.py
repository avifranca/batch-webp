from __future__ import annotations

import io
import os
import tempfile
import time
from pathlib import Path

from PIL import Image

from .formats import load_image
from .models import ConvertOptions, Job, ResizeSpec, Result


def target_dimensions(size: tuple[int, int], spec: ResizeSpec) -> tuple[int, int]:
    """Compute the output size for a resize spec, preserving aspect ratio."""
    width, height = size
    if width <= 0 or height <= 0:
        raise ValueError(f"invalid image size: {width}x{height}")

    if spec.scale is not None:
        factor = float(spec.scale)
    elif spec.max_dim is not None:
        factor = spec.max_dim / max(width, height)
    elif spec.max_width is not None or spec.max_height is not None:
        limits: list[float] = []
        if spec.max_width is not None:
            limits.append(spec.max_width / width)
        if spec.max_height is not None:
            limits.append(spec.max_height / height)
        factor = min(limits)
    else:
        return width, height

    if factor <= 0:
        raise ValueError("resize factor must be greater than zero")
    if not spec.allow_upscale:
        factor = min(factor, 1.0)

    new_width = max(1, int(round(width * factor)))
    new_height = max(1, int(round(height * factor)))

    if not spec.allow_upscale:
        new_width = min(new_width, width)
        new_height = min(new_height, height)

    return new_width, new_height


def resize_image(image: Image.Image, spec: ResizeSpec) -> Image.Image:
    new_size = target_dimensions(image.size, spec)
    if new_size == image.size:
        return image
    return image.resize(new_size, Image.Resampling.LANCZOS, reducing_gap=3.0)


def _save_webp(
    image: Image.Image,
    *,
    quality: int | None,
    lossless: bool,
    effort: int,
    icc_profile: bytes | None,
    exif: bytes | None,
) -> bytes:
    buffer = io.BytesIO()
    kwargs: dict[str, object] = {
        "format": "WEBP",
        "method": effort,
        "lossless": lossless,
    }
    if not lossless:
        kwargs["quality"] = quality
        kwargs["alpha_quality"] = quality
    if icc_profile:
        kwargs["icc_profile"] = icc_profile
    if exif:
        kwargs["exif"] = exif
    image.save(buffer, **kwargs)
    return buffer.getvalue()


def encode_webp(
    image: Image.Image,
    opts: ConvertOptions,
    *,
    icc_profile: bytes | None,
    exif: bytes | None,
) -> tuple[bytes, int | None, bool | None]:
    """Encode to WebP bytes.

    Returns ``(data, quality_used, target_met)``. ``target_met`` is ``None``
    when no size budget was requested.
    """
    if opts.target_bytes is None:
        quality = None if opts.lossless else opts.quality
        data = _save_webp(
            image,
            quality=quality,
            lossless=opts.lossless,
            effort=opts.effort,
            icc_profile=icc_profile,
            exif=exif,
        )
        return data, quality, None

    budget = opts.target_bytes

    def attempt(quality: int) -> bytes:
        return _save_webp(
            image,
            quality=quality,
            lossless=False,
            effort=opts.effort,
            icc_profile=icc_profile,
            exif=exif,
        )

    low, high = 1, 100
    best_data: bytes | None = None
    best_quality: int | None = None

    while low <= high:
        mid = (low + high) // 2
        data = attempt(mid)
        if len(data) <= budget:
            best_data, best_quality = data, mid
            low = mid + 1
        else:
            high = mid - 1

    if best_data is not None:
        return best_data, best_quality, True

    # Even quality 1 is over budget; keep the smallest result and flag the miss.
    return attempt(1), 1, False


def atomic_write(destination: Path, data: bytes) -> None:
    """Write bytes to a temp file in the target directory, then replace."""
    destination.parent.mkdir(parents=True, exist_ok=True)

    fd, temp_name = tempfile.mkstemp(
        dir=destination.parent,
        prefix=f".{destination.name}.",
        suffix=".tmp",
    )
    temp_path = Path(temp_name)
    try:
        if os.name != "nt":
            try:
                os.fchmod(fd, 0o644)
            except OSError:
                pass
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, destination)
    finally:
        temp_path.unlink(missing_ok=True)


def process_job(job: Job, opts: ConvertOptions) -> Result:
    """Convert one PNG. Raises on failure; the runner turns errors into results."""
    started = time.perf_counter()
    in_bytes = job.src.stat().st_size

    loaded = load_image(
        job.src,
        keep_icc=opts.keep_icc,
        keep_exif=opts.keep_exif,
    )
    try:
        resized = resize_image(loaded.image, opts.resize)
        data, quality_used, target_met = encode_webp(
            resized,
            opts,
            icc_profile=loaded.icc_profile,
            exif=loaded.exif,
        )
    finally:
        loaded.image.close()

    duration = time.perf_counter() - started

    if opts.skip_if_larger and len(data) >= in_bytes:
        return Result(
            src=job.src,
            dst=job.dst,
            status="kept_original",
            in_bytes=in_bytes,
            out_bytes=len(data),
            quality_used=quality_used,
            target_met=target_met,
            duration=duration,
            reason="WebP was not smaller than the original",
        )

    atomic_write(job.dst, data)

    delete_error: str | None = None
    if opts.delete_originals and job.src != job.dst:
        try:
            job.src.unlink()
        except OSError as exc:
            delete_error = f"could not delete original: {exc}"

    return Result(
        src=job.src,
        dst=job.dst,
        status="converted",
        in_bytes=in_bytes,
        out_bytes=len(data),
        quality_used=quality_used,
        target_met=target_met,
        duration=duration,
        reason=delete_error,
    )
