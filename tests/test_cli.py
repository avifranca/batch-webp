from __future__ import annotations

import csv
import json
from pathlib import Path

from PIL import Image

from support import make_png
from webp_batch.cli import main


def test_nested_conversion_with_resize_and_json_report(tmp_path: Path):
    source = tmp_path / "in"
    make_png(source / "a.png", size=(160, 120), noise=True)
    make_png(source / "nested" / "b.png", size=(64, 48))
    output = tmp_path / "out"
    report = tmp_path / "report.json"

    code = main(
        [
            str(source),
            "-o",
            str(output),
            "--max-dim",
            "32",
            "-q",
            "70",
            "--report",
            str(report),
            "--quiet",
        ]
    )

    assert code == 0
    for relative in ("a.webp", "nested/b.webp"):
        destination = output / relative
        assert destination.exists()
        with Image.open(destination) as image:
            assert max(image.size) <= 32

    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["summary"]["converted"] == 2
    assert payload["summary"]["failed"] == 0
    assert payload["options"]["resize"]["max_dim"] == 32
    assert all(
        entry["quality_used"] == 70
        for entry in payload["files"]
        if entry["status"] == "converted"
    )


def test_dry_run_writes_no_images(tmp_path: Path):
    source = tmp_path / "in"
    make_png(source / "a.png")
    output = tmp_path / "out"

    code = main([str(source), "-o", str(output), "--dry-run", "--quiet"])

    assert code == 0
    assert not output.exists()


def test_delete_originals_requires_yes(tmp_path: Path):
    source = make_png(tmp_path / "pic.png")

    code = main([str(source), "--delete-originals", "--quiet"])

    assert code == 2
    assert source.exists()
    assert not source.with_suffix(".webp").exists()


def test_delete_originals_after_success(tmp_path: Path):
    source = make_png(tmp_path / "pic.png")

    code = main(
        [str(source), "--delete-originals", "--yes", "--quiet"]
    )

    assert code == 0
    assert not source.exists()
    assert source.with_suffix(".webp").exists()


def test_failure_does_not_stop_other_files(tmp_path: Path):
    source = tmp_path / "in"
    make_png(source / "good.png")
    (source / "bad.png").write_text("this is not a PNG", encoding="utf-8")
    output = tmp_path / "out"

    code = main([str(source), "-o", str(output), "--quiet"])

    assert code == 1
    assert (output / "good.webp").exists()
    assert not (output / "bad.webp").exists()


def test_target_size_end_to_end(tmp_path: Path):
    source = make_png(
        tmp_path / "in" / "noise.png",
        size=(200, 200),
        noise=True,
    )
    output = tmp_path / "out"
    report = tmp_path / "report.json"

    code = main(
        [
            str(source),
            "-o",
            str(output),
            "--target-size",
            "15KB",
            "--report",
            str(report),
            "--quiet",
        ]
    )

    assert code == 0
    destination = output / "noise.webp"
    assert destination.stat().st_size <= 15 * 1024

    payload = json.loads(report.read_text(encoding="utf-8"))
    entry = payload["files"][0]
    assert entry["target_met"] is True
    assert entry["quality_used"] is not None


def test_default_writes_beside_original(tmp_path: Path):
    source = make_png(tmp_path / "pic.png")

    code = main([str(source), "--quiet"])

    assert code == 0
    assert source.with_suffix(".webp").exists()
    assert source.exists()


def test_existing_output_is_skipped(tmp_path: Path):
    source = make_png(tmp_path / "pic.png")

    assert main([str(source), "--quiet"]) == 0
    destination = source.with_suffix(".webp")
    first_mtime = destination.stat().st_mtime_ns

    assert main([str(source), "--quiet"]) == 0
    assert destination.stat().st_mtime_ns == first_mtime


def test_csv_report(tmp_path: Path):
    source = tmp_path / "in"
    make_png(source / "pic.png")
    report = tmp_path / "report.csv"

    code = main([str(source), "-o", str(tmp_path / "out"), "--report", str(report), "--quiet"])

    assert code == 0
    with report.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["status"] == "converted"
    assert rows[0]["quality_used"] == "80"
    assert "saved_bytes" in rows[0]


def test_config_file_defaults(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "src"
    make_png(source / "pic.png", size=(100, 100), noise=True)
    (tmp_path / "webp_batch.toml").write_text(
        "\n".join(
            [
                "[webp_batch]",
                "quality = 40",
                "max_dim = 24",
                'output = "cfg-out"',
            ]
        ),
        encoding="utf-8",
    )

    code = main([str(source), "--quiet"])

    assert code == 0
    destination = tmp_path / "cfg-out" / "pic.webp"
    assert destination.exists()
    with Image.open(destination) as image:
        assert image.size == (24, 24)


def test_missing_explicit_config_returns_2(tmp_path: Path):
    source = make_png(tmp_path / "pic.png")
    code = main(
        [
            str(source),
            "--config",
            str(tmp_path / "nope.toml"),
            "--quiet",
        ]
    )
    assert code == 2


def test_invalid_report_extension_returns_2(tmp_path: Path):
    source = make_png(tmp_path / "pic.png")
    code = main([str(source), "--report", str(tmp_path / "report.txt"), "--quiet"])
    assert code == 2


def test_no_images_returns_0(tmp_path: Path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main([str(empty), "--quiet"]) == 0


def test_nested_output_folder_is_not_scanned(tmp_path: Path):
    source = tmp_path / "in"
    make_png(source / "a.png")
    output = source / "generated"
    make_png(output / "old.png")

    code = main([str(source), "-o", str(output), "--quiet"])

    assert code == 0
    assert (output / "a.webp").exists()
    assert not (output / "old.webp").exists()


def test_quiet_hides_summary(tmp_path: Path, capsys):
    source = make_png(tmp_path / "pic.png")
    assert main([str(source), "--quiet"]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_help_command(capsys):
    assert main(["help"]) == 0
    output = capsys.readouterr().out
    assert "usage: webp-batch" in output
    assert "--target-size" in output


def test_question_mark_command(capsys):
    assert main(["?"]) == 0
    assert "usage: webp-batch" in capsys.readouterr().out


def test_help_command_ignores_broken_config(tmp_path: Path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "webp_batch.toml").write_text("[webp_batch]\nbad_key = 1\n")
    assert main(["help"]) == 0
    assert "usage: webp-batch" in capsys.readouterr().out
