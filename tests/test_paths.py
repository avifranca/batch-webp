from __future__ import annotations

import os
import time
from pathlib import Path

from webp_batch.models import SourceFile
from webp_batch.paths import SAME, build_plan


def _source(path: Path, root: Path) -> SourceFile:
    return SourceFile(path=path, root=root)


def test_same_folder_mapping(tmp_path: Path):
    source = tmp_path / "nested" / "photo.PNG"
    jobs, skipped, warnings = build_plan(
        [_source(source, source.parent)], SAME
    )
    assert [job.dst for job in jobs] == [source.with_suffix(".webp")]
    assert skipped == []
    assert warnings == []


def test_custom_output_mirrors_tree(tmp_path: Path):
    root = tmp_path / "in"
    source = root / "trip" / "day1" / "pic.png"
    jobs, _, _ = build_plan([_source(source, root)], tmp_path / "out")
    assert jobs[0].dst == tmp_path / "out" / "trip" / "day1" / "pic.webp"


def test_collision_gets_numbered(tmp_path: Path):
    one = SourceFile(tmp_path / "one" / "pic.png", tmp_path / "one")
    two = SourceFile(tmp_path / "two" / "pic.png", tmp_path / "two")
    jobs, skipped, warnings = build_plan([one, two], tmp_path / "out", "overwrite")
    assert [job.dst.name for job in jobs] == ["pic.webp", "pic (1).webp"]
    assert skipped == []
    assert len(warnings) == 1


def test_skip_existing(tmp_path: Path):
    source = tmp_path / "pic.png"
    source.write_bytes(b"png")
    destination = tmp_path / "pic.webp"
    destination.write_bytes(b"webp")

    jobs, skipped, _ = build_plan([_source(source, tmp_path)], SAME, "skip")
    assert jobs == []
    assert skipped[0].reason == "destination exists"


def test_overwrite_existing(tmp_path: Path):
    source = tmp_path / "pic.png"
    source.write_bytes(b"png")
    destination = tmp_path / "pic.webp"
    destination.write_bytes(b"webp")

    jobs, skipped, _ = build_plan([_source(source, tmp_path)], SAME, "overwrite")
    assert [job.dst for job in jobs] == [destination]
    assert skipped == []


def test_newer_policy(tmp_path: Path):
    source = tmp_path / "pic.png"
    source.write_bytes(b"png")
    destination = tmp_path / "pic.webp"
    destination.write_bytes(b"webp")

    now = time.time()
    os.utime(destination, (now + 100, now + 100))
    jobs, skipped, _ = build_plan([_source(source, tmp_path)], SAME, "newer")
    assert jobs == []
    assert skipped[0].reason == "destination is up to date"

    os.utime(destination, (now - 100, now - 100))
    os.utime(source, (now, now))
    jobs, skipped, _ = build_plan([_source(source, tmp_path)], SAME, "newer")
    assert len(jobs) == 1
    assert skipped == []


def test_collision_still_avoids_existing_when_skipping(tmp_path: Path):
    one = tmp_path / "one" / "pic.png"
    two = tmp_path / "two" / "pic.png"
    one.parent.mkdir()
    two.parent.mkdir()
    one.write_bytes(b"one")
    two.write_bytes(b"two")
    destination = tmp_path / "out" / "pic.webp"
    destination.parent.mkdir()
    destination.write_bytes(b"existing")

    jobs, skipped, _ = build_plan(
        [_source(one, one.parent), _source(two, two.parent)],
        tmp_path / "out",
        "skip",
    )
    assert skipped[0].dst == destination
    assert [job.dst.name for job in jobs] == ["pic (1).webp"]
