from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from support import make_png, noise_image
from webp_batch.core import (
    atomic_write,
    encode_webp,
    process_job,
    resize_image,
    target_dimensions,
)
from webp_batch.models import ConvertOptions, Job, ResizeSpec


def options(**overrides) -> ConvertOptions:
    defaults = dict(
        quality=80,
        lossless=False,
        effort=4,
        resize=ResizeSpec(),
        target_bytes=None,
        skip_if_larger=False,
        keep_icc=True,
        keep_exif=False,
        delete_originals=False,
    )
    defaults.update(overrides)
    return ConvertOptions(**defaults)


def test_alpha_is_preserved(tmp_path: Path):
    source = make_png(
        tmp_path / "alpha.png",
        size=(48, 48),
        mode="RGBA",
        color=(255, 0, 0, 128),
    )
    destination = tmp_path / "out" / "alpha.webp"

    result = process_job(Job(source, destination), options())

    assert result.status == "converted"
    with Image.open(destination) as image:
        assert image.mode == "RGBA"
        assert 90 <= image.getpixel((10, 10))[3] <= 160


def test_palette_transparency_becomes_rgba(tmp_path: Path):
    source = tmp_path / "palette.png"
    image = Image.new("P", (32, 32), 0)
    image.putpalette([255, 0, 0, 0, 255, 0] + [0] * 762)
    image.save(source, format="PNG", transparency=0)

    destination = tmp_path / "palette.webp"
    process_job(Job(source, destination), options())

    with Image.open(destination) as output:
        assert output.mode == "RGBA"


def test_resize_and_encode(tmp_path: Path):
    source = make_png(tmp_path / "large.png", size=(200, 100), noise=True)
    destination = tmp_path / "small.webp"

    result = process_job(
        Job(source, destination),
        options(resize=ResizeSpec(max_dim=50)),
    )

    assert result.status == "converted"
    with Image.open(destination) as output:
        assert output.size == (50, 25)


def test_icc_profile_is_kept_by_default(tmp_path: Path):
    ImageCms = pytest.importorskip("PIL.ImageCms")
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    source = make_png(tmp_path / "icc.png", icc_profile=profile)
    destination = tmp_path / "icc.webp"

    process_job(Job(source, destination), options())

    with Image.open(destination) as output:
        assert output.info.get("icc_profile")


def test_icc_profile_can_be_stripped(tmp_path: Path):
    ImageCms = pytest.importorskip("PIL.ImageCms")
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    source = make_png(tmp_path / "icc.png", icc_profile=profile)
    destination = tmp_path / "icc.webp"

    process_job(Job(source, destination), options(keep_icc=False))

    with Image.open(destination) as output:
        assert not output.info.get("icc_profile")


def test_exif_orientation_is_applied(tmp_path: Path):
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90 degrees clockwise
    source = make_png(tmp_path / "rotated.png", size=(40, 20), exif=exif)
    destination = tmp_path / "rotated.webp"

    process_job(Job(source, destination), options())

    with Image.open(destination) as output:
        assert output.size == (20, 40)


def test_keep_exif_still_applies_orientation_once(tmp_path: Path):
    exif = Image.Exif()
    exif[0x0112] = 6
    exif[0x010F] = "TestCam"
    source = make_png(tmp_path / "rotated.png", size=(40, 20), exif=exif)
    destination = tmp_path / "rotated.webp"

    process_job(Job(source, destination), options(keep_exif=True))

    with Image.open(destination) as output:
        assert output.size == (20, 40)
        saved_exif = output.getexif()
        assert saved_exif.get(0x0112) == 1
        assert saved_exif.get(0x010F) == "TestCam"


def test_target_size_respected(tmp_path: Path):
    image = noise_image((200, 200))
    data, quality, met = encode_webp(
        image,
        options(quality=None, target_bytes=15 * 1024),
        icc_profile=None,
        exif=None,
    )

    assert len(data) <= 15 * 1024
    assert quality is not None
    assert met is True


def test_target_size_miss_falls_back_to_lowest_quality():
    data, quality, met = encode_webp(
        noise_image((64, 64)),
        options(quality=None, target_bytes=1),
        icc_profile=None,
        exif=None,
    )

    assert len(data) > 1
    assert quality == 1
    assert met is False


def test_lossless_encoding():
    data, quality, met = encode_webp(
        noise_image((32, 32)),
        options(quality=None, lossless=True),
        icc_profile=None,
        exif=None,
    )

    assert data.startswith(b"RIFF")
    assert quality is None
    assert met is None


def test_skip_if_larger_keeps_original(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "webp_batch.core.encode_webp",
        lambda *args, **kwargs: (b"x" * 5000, 80, None),
    )
    source = make_png(tmp_path / "tiny.png")
    destination = tmp_path / "tiny.webp"

    result = process_job(
        Job(source, destination),
        options(skip_if_larger=True),
    )

    assert result.status == "kept_original"
    assert not destination.exists()
    assert source.exists()


def test_atomic_write_creates_parents_and_leaves_no_temp(tmp_path: Path):
    destination = tmp_path / "a" / "b" / "file.webp"
    atomic_write(destination, b"data")

    assert destination.read_bytes() == b"data"
    assert list(destination.parent.glob("*.tmp")) == []


def test_delete_originals_after_success(tmp_path: Path):
    source = make_png(tmp_path / "pic.png")
    destination = tmp_path / "pic.webp"

    result = process_job(
        Job(source, destination),
        options(delete_originals=True),
    )

    assert result.status == "converted"
    assert not source.exists()
    assert destination.exists()


def test_resize_image_returns_same_object_when_unchanged():
    image = Image.new("RGB", (100, 50))
    assert resize_image(image, ResizeSpec(max_dim=500)) is image
    assert resize_image(image, ResizeSpec(max_dim=50)).size == (50, 25)


def test_target_dimensions_rejects_empty_image():
    with pytest.raises(ValueError):
        target_dimensions((0, 10), ResizeSpec(max_dim=5))
