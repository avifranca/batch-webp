from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from .parsing import parse_size
from .paths import OVERWRITE_MODES

CONFIG_FILENAME = "webp_batch.toml"

BOOL_KEYS = {
    "lossless",
    "allow_upscale",
    "skip_if_larger",
    "delete_originals",
    "dry_run",
    "recursive",
    "keep_exif",
    "keep_icc",
    "quiet",
    "verbose",
}
INT_KEYS = {
    "quality": (0, 100),
    "effort": (0, 6),
    "max_dim": (1, None),
    "max_width": (1, None),
    "max_height": (1, None),
    "jobs": (1, None),
}
STR_KEYS = {"output", "report"}
KNOWN_KEYS = (
    BOOL_KEYS
    | set(INT_KEYS)
    | STR_KEYS
    | {"scale", "target_size", "overwrite", "exclude"}
)


class ConfigError(Exception):
    """Raised for unreadable or invalid config files."""


def _as_bool(key: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"'{key}' must be true or false")
    return value


def _as_int(key: str, value: Any, minimum: int, maximum: int | None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"'{key}' must be an integer")
    if value < minimum or (maximum is not None and value > maximum):
        bound = f"between {minimum} and {maximum}" if maximum is not None else f">= {minimum}"
        raise ConfigError(f"'{key}' must be {bound}")
    return value


def _as_str(key: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"'{key}' must be a non-empty string")
    return value


def _normalize(table: dict[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(table) - KNOWN_KEYS)
    if unknown:
        raise ConfigError(
            "unknown config key(s): " + ", ".join(unknown)
        )

    config: dict[str, Any] = {}

    for key in BOOL_KEYS:
        if key in table:
            config[key] = _as_bool(key, table[key])

    for key, (minimum, maximum) in INT_KEYS.items():
        if key in table:
            config[key] = _as_int(key, table[key], minimum, maximum)

    for key in STR_KEYS:
        if key in table:
            config[key] = _as_str(key, table[key])

    if "scale" in table:
        value = table["scale"]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError("'scale' must be a number")
        if value <= 0:
            raise ConfigError("'scale' must be greater than zero")
        config["scale"] = float(value)

    if "target_size" in table:
        try:
            config["target_size"] = parse_size(table["target_size"])
        except ValueError as exc:
            raise ConfigError(f"'target_size': {exc}") from exc

    if "overwrite" in table:
        value = _as_str("overwrite", table["overwrite"])
        if value not in OVERWRITE_MODES:
            raise ConfigError(
                "'overwrite' must be one of " + ", ".join(OVERWRITE_MODES)
            )
        config["overwrite"] = value

    if "exclude" in table:
        value = table["exclude"]
        if isinstance(value, str):
            config["exclude"] = [value]
        elif isinstance(value, list) and all(
            isinstance(item, str) and item for item in value
        ):
            config["exclude"] = list(value)
        else:
            raise ConfigError("'exclude' must be a string or a list of strings")

    return config


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Load ``[webp_batch]`` from an explicit file or ``webp_batch.toml``.

    When no path is given, the current directory is checked and an absent file
    simply yields an empty config.
    """
    if path is None:
        candidate = Path.cwd() / CONFIG_FILENAME
        if not candidate.is_file():
            return {}
        config_path = candidate
    else:
        config_path = Path(path)
        if not config_path.is_file():
            raise ConfigError(f"config file not found: {config_path}")

    try:
        with config_path.open("rb") as handle:
            data = tomllib.load(handle)
    except OSError as exc:
        raise ConfigError(f"could not read {config_path}: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in {config_path}: {exc}") from exc

    table = data.get("webp_batch")
    if table is None:
        if data:
            raise ConfigError(
                f"{config_path} must contain a [webp_batch] table"
            )
        return {}
    if not isinstance(table, dict):
        raise ConfigError(f"[webp_batch] in {config_path} must be a table")

    return _normalize(table)
