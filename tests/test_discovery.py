from __future__ import annotations

from pathlib import Path

import pytest

from support import make_png
from webp_batch.discovery import DiscoveryError, scan


def test_recursive_scan_includes_nested(tmp_path: Path):
    make_png(tmp_path / "a.png")
    make_png(tmp_path / "nested" / "b.png")
    make_png(tmp_path / "nested" / "deeper" / "c.PNG")
    (tmp_path / "nested" / "skip.txt").write_text("not an image")

    sources = scan([tmp_path])
    assert [source.path.name for source in sources] == ["a.png", "b.png", "c.PNG"]


def test_non_recursive(tmp_path: Path):
    make_png(tmp_path / "a.png")
    make_png(tmp_path / "nested" / "b.png")

    sources = scan([tmp_path], recursive=False)
    assert [source.path.name for source in sources] == ["a.png"]


def test_exclude_glob_prunes_directory(tmp_path: Path):
    make_png(tmp_path / "keep.png")
    make_png(tmp_path / "thumbs" / "skip.png")
    make_png(tmp_path / "other" / "thumbs" / "skip.png")

    sources = scan([tmp_path], excludes=["**/thumbs/**"])
    assert [source.path.name for source in sources] == ["keep.png"]


def test_exclude_dirs_prunes_output(tmp_path: Path):
    make_png(tmp_path / "src.png")
    output = tmp_path / "generated"
    make_png(output / "leftover.png")

    sources = scan([tmp_path], exclude_dirs=[output])
    assert [source.path.name for source in sources] == ["src.png"]


def test_explicit_file(tmp_path: Path):
    file_path = make_png(tmp_path / "pic.png")
    sources = scan([file_path])
    assert sources[0].path == file_path
    assert sources[0].root == tmp_path


def test_missing_input_raises(tmp_path: Path):
    with pytest.raises(DiscoveryError, match="input not found"):
        scan([tmp_path / "missing"])


def test_unsupported_explicit_file_raises(tmp_path: Path):
    file_path = tmp_path / "pic.jpg"
    file_path.write_bytes(b"jpeg")
    with pytest.raises(DiscoveryError, match="unsupported input file"):
        scan([file_path])
