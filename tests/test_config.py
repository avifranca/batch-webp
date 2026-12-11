from __future__ import annotations

from pathlib import Path

import pytest

from webp_batch.config import ConfigError, load_config
from webp_batch.parsing import parse_size


def test_parse_size_units():
    assert parse_size("200KB") == 200 * 1024
    assert parse_size("1.5MB") == int(1.5 * 1024**2)
    assert parse_size("2 GiB") == 2 * 1024**3
    assert parse_size("1234") == 1234
    assert parse_size(4096) == 4096


@pytest.mark.parametrize("value", ["", "abc", "0", "-5", "1.5", "10XB"])
def test_parse_size_rejects_invalid(value):
    with pytest.raises(ValueError):
        parse_size(value)


def test_config_round_trip(tmp_path: Path):
    config_file = tmp_path / "custom.toml"
    config_file.write_text(
        "\n".join(
            [
                "[webp_batch]",
                "quality = 55",
                "target_size = \"100KB\"",
                "exclude = [\"**/tmp/**\"]",
                "keep_icc = false",
                "output = \"out\"",
            ]
        ),
        encoding="utf-8",
    )

    config = load_config(config_file)

    assert config["quality"] == 55
    assert config["target_size"] == 100 * 1024
    assert config["exclude"] == ["**/tmp/**"]
    assert config["keep_icc"] is False
    assert config["output"] == "out"


def test_auto_discovers_config_in_cwd(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "webp_batch.toml").write_text(
        "[webp_batch]\nquality = 30\n", encoding="utf-8"
    )
    assert load_config() == {"quality": 30}


def test_absent_auto_config_is_empty(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert load_config() == {}


def test_unknown_keys_rejected(tmp_path: Path):
    config_file = tmp_path / "bad.toml"
    config_file.write_text("[webp_batch]\nquailty = 80\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="unknown config key"):
        load_config(config_file)


def test_invalid_types_rejected(tmp_path: Path):
    config_file = tmp_path / "bad.toml"
    config_file.write_text('[webp_batch]\nquality = "high"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="'quality' must be an integer"):
        load_config(config_file)


def test_missing_table_rejected(tmp_path: Path):
    config_file = tmp_path / "bad.toml"
    config_file.write_text("quality = 80\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"\[webp_batch\]"):
        load_config(config_file)
