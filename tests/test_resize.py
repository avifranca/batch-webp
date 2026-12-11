from __future__ import annotations

import pytest

from webp_batch.core import target_dimensions
from webp_batch.models import ResizeSpec


@pytest.mark.parametrize(
    ("size", "spec", "expected"),
    [
        ((4000, 2000), ResizeSpec(max_dim=1000), (1000, 500)),
        ((2000, 4000), ResizeSpec(max_dim=1000), (500, 1000)),
        ((1000, 1000), ResizeSpec(max_dim=250), (250, 250)),
        ((1920, 1080), ResizeSpec(max_width=800), (800, 450)),
        ((1080, 1920), ResizeSpec(max_height=800), (450, 800)),
        ((1920, 1080), ResizeSpec(max_width=800, max_height=800), (800, 450)),
        ((1920, 1080), ResizeSpec(max_width=800, max_height=400), (711, 400)),
        ((800, 600), ResizeSpec(scale=0.5), (400, 300)),
        ((800, 600), ResizeSpec(max_dim=1000), (800, 600)),
        ((800, 600), ResizeSpec(max_dim=1600, allow_upscale=True), (1600, 1200)),
        ((800, 600), ResizeSpec(scale=2.0, allow_upscale=True), (1600, 1200)),
        ((800, 600), ResizeSpec(), (800, 600)),
    ],
)
def test_target_dimensions(size, spec, expected):
    assert target_dimensions(size, spec) == expected


def test_extreme_ratio_keeps_one_pixel():
    assert target_dimensions((10000, 10), ResizeSpec(max_dim=100)) == (100, 1)
