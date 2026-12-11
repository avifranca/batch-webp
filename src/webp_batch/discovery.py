from __future__ import annotations

import fnmatch
import os
from collections.abc import Iterable, Sequence
from pathlib import Path

from .formats import is_supported, supported_extensions
from .models import SourceFile


class DiscoveryError(Exception):
    """Raised when the requested inputs are invalid."""


def _norm(path: Path | str) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _pattern_variants(pattern: str) -> tuple[str, ...]:
    variants = [pattern]
    # Make "**/name/**" also match a top-level "name" folder.
    if pattern.startswith("**/"):
        variants.append(pattern[3:])
    return tuple(variants)


def _matches(relative: Path, pattern: str) -> bool:
    posix = relative.as_posix()
    for variant in _pattern_variants(pattern):
        if fnmatch.fnmatch(posix, variant):
            return True
        # Let "thumbs/**" also match the directory "thumbs" itself while walking.
        if fnmatch.fnmatch(posix + "/", variant):
            return True
    return False


def _is_excluded(relative: Path, patterns: Sequence[str]) -> bool:
    return any(_matches(relative, pattern) for pattern in patterns)


def scan(
    inputs: Iterable[str | Path],
    *,
    recursive: bool = True,
    excludes: Sequence[str] = (),
    exclude_dirs: Iterable[Path] = (),
) -> list[SourceFile]:
    """Collect supported input files from files and directories.

    Symlinks are not followed, and ``exclude_dirs`` subtrees (such as an output
    folder nested inside the input tree) are pruned.
    """
    errors: list[str] = []
    roots: list[tuple[Path, bool]] = []
    excluded = {_norm(path) for path in exclude_dirs}

    for raw in inputs:
        path = Path(os.path.abspath(str(raw)))
        if not path.exists():
            errors.append(f"input not found: {raw}")
        elif path.is_file():
            if is_supported(path):
                roots.append((path, True))
            else:
                errors.append(
                    f"unsupported input file: {raw} (supported: "
                    + ", ".join(supported_extensions())
                    + ")"
                )
        elif path.is_dir():
            roots.append((path, False))
        else:
            errors.append(f"not a file or directory: {raw}")

    if errors:
        raise DiscoveryError("\n".join(errors))

    found: dict[str, SourceFile] = {}

    for root, is_file in roots:
        if is_file:
            found.setdefault(_norm(root), SourceFile(root, root.parent))
            continue

        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            current = Path(dirpath)
            kept_dirs: list[str] = []
            for name in sorted(dirnames):
                child = current / name
                if child.is_symlink():
                    continue
                if _norm(child) in excluded:
                    continue
                relative_dir = child.relative_to(root)
                if _is_excluded(relative_dir, excludes):
                    continue
                kept_dirs.append(name)
            dirnames[:] = kept_dirs if recursive else []

            for name in sorted(filenames):
                file_path = current / name
                if file_path.is_symlink() or not is_supported(file_path):
                    continue
                relative = file_path.relative_to(root)
                if _is_excluded(relative, excludes):
                    continue
                found.setdefault(_norm(file_path), SourceFile(file_path, root))

    return sorted(found.values(), key=lambda source: _norm(source.path))
