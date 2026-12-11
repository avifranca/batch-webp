from __future__ import annotations

import re

_SIZE_RE = re.compile(
    r"^\s*(?P<number>\d+(?:\.\d+)?)\s*(?P<unit>B|KB|KIB|MB|MIB|GB|GIB)?\s*$",
    re.IGNORECASE,
)

_MULTIPLIERS = {
    "B": 1,
    "KB": 1024,
    "KIB": 1024,
    "MB": 1024**2,
    "MIB": 1024**2,
    "GB": 1024**3,
    "GIB": 1024**3,
}


def parse_size(value: str | int) -> int:
    """Parse a byte size such as ``200KB``, ``1.5MB`` or ``1048576``.

    Bare numbers are treated as bytes. Units are binary (1 KB = 1024 B).
    """
    if isinstance(value, bool):
        raise ValueError("size must be a number or a string such as 200KB")
    if isinstance(value, int):
        if value <= 0:
            raise ValueError("size must be greater than zero")
        return value

    match = _SIZE_RE.match(str(value))
    if not match:
        raise ValueError(f"invalid size {value!r}; use e.g. 200KB, 1.5MB, or raw bytes")

    if "." in match.group("number") and not match.group("unit"):
        raise ValueError(f"invalid size {value!r}; add a unit such as KB or MB")

    number = float(match.group("number"))
    unit = (match.group("unit") or "B").upper()
    size = int(round(number * _MULTIPLIERS[unit]))
    if size <= 0:
        raise ValueError("size must be greater than zero")
    return size
