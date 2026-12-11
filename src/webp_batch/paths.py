from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

from .models import Job, PlannedSkip, SourceFile

SAME = "same"
OVERWRITE_MODES = ("skip", "overwrite", "newer")


def _key(path: Path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _unique_destination(base: Path, reserved: set[str]) -> Path:
    candidate = base
    counter = 1
    while _key(candidate) in reserved:
        candidate = base.with_name(f"{base.stem} ({counter}){base.suffix}")
        counter += 1
    return candidate


def build_plan(
    sources: Sequence[SourceFile],
    output: str | Path,
    overwrite: str = "skip",
) -> tuple[list[Job], list[PlannedSkip], list[str]]:
    """Map sources to destinations and apply collision/overwrite policy.

    Destinations are reserved in a single pass so scheduling stays
    deterministic even before any worker starts.
    """
    if overwrite not in OVERWRITE_MODES:
        raise ValueError(f"overwrite must be one of {OVERWRITE_MODES}")

    use_same_folder = output == SAME
    output_dir = None if use_same_folder else Path(os.path.abspath(str(output)))

    jobs: list[Job] = []
    skipped: list[PlannedSkip] = []
    warnings: list[str] = []
    reserved: set[str] = set()

    for source in sources:
        if use_same_folder:
            base = source.path.with_suffix(".webp")
        else:
            assert output_dir is not None
            relative = source.path.relative_to(source.root)
            base = output_dir / relative.with_suffix(".webp")

        destination = _unique_destination(base, reserved)
        if destination != base:
            warnings.append(
                f"destination collision: {source.path} maps to {base.name}, "
                f"writing {destination.name} instead"
            )

        if destination.exists():
            if overwrite == "skip":
                reserved.add(_key(destination))
                skipped.append(
                    PlannedSkip(source.path, destination, "destination exists")
                )
                continue
            if overwrite == "newer":
                try:
                    if destination.stat().st_mtime >= source.path.stat().st_mtime:
                        reserved.add(_key(destination))
                        skipped.append(
                            PlannedSkip(
                                source.path,
                                destination,
                                "destination is up to date",
                            )
                        )
                        continue
                except OSError:
                    pass

        reserved.add(_key(destination))
        jobs.append(Job(src=source.path, dst=destination))

    return jobs, skipped, warnings
