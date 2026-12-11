from __future__ import annotations

import csv
import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .models import Result

_FILE_UNITS = ("KB", "MB", "GB", "TB", "PB")


def human_bytes(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    value = float(size)
    for unit in _FILE_UNITS:
        value /= 1024
        if value < 1024:
            if value >= 100:
                return f"{value:.0f} {unit}"
            if value >= 10:
                return f"{value:.1f} {unit}"
            return f"{value:.2f} {unit}"
    return f"{value:.1f} PB"


@dataclass
class Summary:
    converted: int = 0
    skipped: int = 0
    kept_original: int = 0
    failed: int = 0
    planned: int = 0
    total_in: int = 0
    total_out: int = 0
    best: Result | None = None
    skipped_reasons: Counter[str] = field(default_factory=Counter)
    target_misses: int = 0

    @property
    def saved_bytes(self) -> int:
        return self.total_in - self.total_out

    @property
    def savings_percent(self) -> float | None:
        if not self.total_in:
            return None
        return self.saved_bytes / self.total_in * 100

    def to_dict(self, *, interrupted: bool, elapsed: float) -> dict[str, Any]:
        return {
            "converted": self.converted,
            "skipped": self.skipped,
            "kept_original": self.kept_original,
            "failed": self.failed,
            "planned": self.planned,
            "target_misses": self.target_misses,
            "input_bytes": self.total_in,
            "output_bytes": self.total_out,
            "saved_bytes": self.saved_bytes,
            "savings_percent": (
                round(self.savings_percent, 2)
                if self.savings_percent is not None
                else None
            ),
            "skipped_reasons": dict(self.skipped_reasons),
            "interrupted": interrupted,
            "elapsed_seconds": round(elapsed, 3),
        }


def summarize(results: list[Result]) -> Summary:
    summary = Summary()
    best: Result | None = None

    for result in results:
        if result.status == "converted":
            summary.converted += 1
            summary.total_in += result.in_bytes
            summary.total_out += result.out_bytes or 0
            if result.target_met is False:
                summary.target_misses += 1
            if best is None or (result.saved_bytes or 0) > (best.saved_bytes or 0):
                best = result
        elif result.status == "skipped":
            summary.skipped += 1
            summary.skipped_reasons[result.reason or "unknown"] += 1
        elif result.status == "kept_original":
            summary.kept_original += 1
        elif result.status == "failed":
            summary.failed += 1
        elif result.status == "planned":
            summary.planned += 1

    summary.best = best
    return summary


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def format_summary(summary: Summary, *, elapsed: float, interrupted: bool) -> str:
    lines: list[str] = []

    if interrupted:
        lines.append("Interrupted; completed files were kept.")

    if summary.planned:
        lines.append(
            f"Dry run: {_plural(summary.planned, 'file')} would be converted."
        )
        if summary.skipped:
            reasons = ", ".join(
                f"{reason}: {count}"
                for reason, count in summary.skipped_reasons.most_common()
            )
            lines.append(f"Skipped {_plural(summary.skipped, 'file')} ({reasons}).")
        return "\n".join(lines)

    if summary.converted:
        lines.append(
            f"Converted {_plural(summary.converted, 'file')} in {elapsed:.1f}s"
        )
        savings = summary.savings_percent
        if savings is None:
            lines.append(
                f"Size: {human_bytes(summary.total_in)} -> "
                f"{human_bytes(summary.total_out)}"
            )
        else:
            lines.append(
                f"Size: {human_bytes(summary.total_in)} -> "
                f"{human_bytes(summary.total_out)} ({savings:.1f}% smaller)"
            )
        if summary.best is not None:
            best = summary.best
            percent = best.savings_percent
            detail = f"{human_bytes(best.in_bytes)} -> {human_bytes(best.out_bytes or 0)}"
            if percent is not None:
                detail += f", {percent:.1f}% smaller"
            lines.append(f"Best: {best.src} ({detail})")
        if summary.target_misses:
            lines.append(
                f"Target missed for {_plural(summary.target_misses, 'file')} "
                "(quality 1 was still over budget)."
            )
    else:
        lines.append(f"Nothing converted in {elapsed:.1f}s.")

    if summary.skipped:
        reasons = ", ".join(
            f"{reason}: {count}"
            for reason, count in summary.skipped_reasons.most_common()
        )
        lines.append(f"Skipped {_plural(summary.skipped, 'file')} ({reasons}).")
    if summary.kept_original:
        lines.append(
            f"Kept {_plural(summary.kept_original, 'original')} "
            "because the WebP was not smaller."
        )
    if summary.failed:
        lines.append(f"Failed: {_plural(summary.failed, 'file')}.")

    return "\n".join(lines)


def _result_dict(result: Result) -> dict[str, Any]:
    return {
        "source": str(result.src),
        "destination": str(result.dst),
        "status": result.status,
        "reason": result.reason,
        "error": result.error,
        "input_bytes": result.in_bytes,
        "output_bytes": result.out_bytes,
        "saved_bytes": result.saved_bytes,
        "savings_percent": (
            round(result.savings_percent, 2)
            if result.savings_percent is not None
            else None
        ),
        "quality_used": result.quality_used,
        "target_met": result.target_met,
        "duration_ms": round(result.duration * 1000, 1),
    }


def write_report(
    path: str | Path,
    results: list[Result],
    *,
    summary: Summary,
    options: dict[str, Any],
    interrupted: bool,
    elapsed: float,
) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(results, key=lambda item: str(item.src).lower())
    generated_at = datetime.now(timezone.utc).isoformat()

    if destination.suffix.lower() == ".json":
        payload = {
            "tool": {"name": "webp-batch", "version": __version__},
            "generated_at": generated_at,
            "options": options,
            "summary": summary.to_dict(interrupted=interrupted, elapsed=elapsed),
            "files": [_result_dict(result) for result in ordered],
        }
        destination.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return destination

    fieldnames = [
        "source",
        "destination",
        "status",
        "reason",
        "error",
        "input_bytes",
        "output_bytes",
        "saved_bytes",
        "savings_percent",
        "quality_used",
        "target_met",
        "duration_ms",
    ]
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for result in ordered:
            writer.writerow(_result_dict(result))
    return destination
