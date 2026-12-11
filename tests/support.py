from __future__ import annotations

import random
from pathlib import Path

from PIL import Image


def noise_image(size: tuple[int, int] = (160, 120), seed: int = 1) -> Image.Image:
    rng = random.Random(seed)
    data = bytes(rng.randrange(256) for _ in range(size[0] * size[1] * 3))
    return Image.frombytes("RGB", size, data)


def make_png(
    path: Path,
    *,
    size: tuple[int, int] = (64, 48),
    color: tuple[int, ...] = (200, 40, 40),
    mode: str = "RGB",
    noise: bool = False,
    **save_kwargs: object,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if noise:
        image = noise_image(size)
    else:
        image = Image.new(mode, size, color)
    image.save(path, format="PNG", **save_kwargs)
    return path
