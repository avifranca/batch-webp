from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

Status = Literal["converted", "skipped", "kept_original", "failed", "planned"]


@dataclass(frozen=True)
class ResizeSpec:
    """How the output image should be resized.

    At most one mode is active: ``max_dim``, a width/height box, or ``scale``.
    """

    max_dim: int | None = None
    max_width: int | None = None
    max_height: int | None = None
    scale: float | None = None
    allow_upscale: bool = False

    @property
    def active(self) -> bool:
        return any(
            value is not None
            for value in (self.max_dim, self.max_width, self.max_height, self.scale)
        )


@dataclass(frozen=True)
class ConvertOptions:
    quality: int | None
    lossless: bool
    effort: int
    resize: ResizeSpec
    target_bytes: int | None
    skip_if_larger: bool
    keep_icc: bool
    keep_exif: bool
    delete_originals: bool


@dataclass(frozen=True)
class SourceFile:
    """A discovered input together with the directory it was found under."""

    path: Path
    root: Path


@dataclass(frozen=True)
class Job:
    src: Path
    dst: Path


@dataclass(frozen=True)
class PlannedSkip:
    src: Path
    dst: Path
    reason: str


@dataclass
class Result:
    src: Path
    dst: Path
    status: Status
    in_bytes: int = 0
    out_bytes: int | None = None
    quality_used: int | None = None
    target_met: bool | None = None
    duration: float = 0.0
    reason: str | None = None
    error: str | None = None

    @property
    def saved_bytes(self) -> int | None:
        if self.out_bytes is None:
            return None
        return self.in_bytes - self.out_bytes

    @property
    def savings_percent(self) -> float | None:
        if not self.in_bytes or self.out_bytes is None:
            return None
        return (self.in_bytes - self.out_bytes) / self.in_bytes * 100


@dataclass
class RunReport:
    results: list[Result] = field(default_factory=list)
    interrupted: bool = False
    elapsed: float = 0.0
