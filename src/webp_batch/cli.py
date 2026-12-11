from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .config import ConfigError, load_config
from .discovery import DiscoveryError, scan
from .models import ConvertOptions, ResizeSpec, Result, RunReport
from .parsing import parse_size
from .paths import OVERWRITE_MODES, SAME, build_plan
from .report import (
    format_summary,
    human_bytes,
    summarize,
    write_report,
)
from .runner import run_jobs

DEFAULT_QUALITY = 80
DEFAULT_EFFORT = 4

EXAMPLES = """\
examples:
  webp-batch help
      Show this help text (also: webp-batch ?).

  webp-batch photos
      Convert every PNG under photos/ to WebP beside the originals.

  webp-batch photos -o webp --max-dim 1920 --quality 82
      Mirror the folder tree into webp/, capping the longest side at 1920px.

  webp-batch hero.png -o out --target-size 150KB --report out/report.json
      Resize/encode hero.png to fit a 150 KB budget.

  webp-batch assets -o assets/webp --overwrite newer --jobs 8 --exclude "**/raw/**"
      Re-encode only changed files, skipping the raw/ subtree.
"""


class CliError(Exception):
    """A validation problem that should exit with status 2."""


@dataclass(frozen=True)
class Settings:
    inputs: list[str]
    output: str | Path
    overwrite: str
    options: ConvertOptions
    jobs: int
    dry_run: bool
    recursive: bool
    excludes: list[str]
    report: str | None
    verbose: bool
    quiet: bool
    warnings: list[str]


def _quality(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("quality must be an integer") from exc
    if not 0 <= number <= 100:
        raise argparse.ArgumentTypeError("quality must be between 0 and 100")
    return number


def _effort(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("effort must be an integer") from exc
    if not 0 <= number <= 6:
        raise argparse.ArgumentTypeError("effort must be between 0 and 6")
    return number


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def _positive_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def _size(value: str) -> int:
    try:
        return parse_size(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="webp-batch",
        description=(
            "Batch-convert PNG images to WebP with recursive folder support, "
            "resizing, quality control, and optional size budgets."
        ),
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "inputs",
        nargs="+",
        metavar="INPUT",
        help="PNG file(s) or directories to scan recursively",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="same",
        metavar="SAME|DIR",
        help="'same' writes .webp beside each PNG; a directory mirrors the tree (default: same)",
    )
    parser.add_argument(
        "-q",
        "--quality",
        type=_quality,
        default=None,
        metavar="0-100",
        help=f"WebP quality (default: {DEFAULT_QUALITY})",
    )
    parser.add_argument(
        "--lossless",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="use lossless WebP (cannot be combined with --target-size)",
    )
    parser.add_argument(
        "--effort",
        type=_effort,
        default=DEFAULT_EFFORT,
        metavar="0-6",
        help=f"encoder effort, higher is slower and smaller (default: {DEFAULT_EFFORT})",
    )
    parser.add_argument(
        "--target-size",
        type=_size,
        default=None,
        metavar="SIZE",
        help="fit each image under a byte budget, e.g. 150KB or 1.5MB",
    )
    resize = parser.add_argument_group("resizing")
    resize.add_argument(
        "--max-dim",
        type=_positive_int,
        default=None,
        metavar="N",
        help="cap the longest side at N pixels",
    )
    resize.add_argument(
        "--max-width",
        type=_positive_int,
        default=None,
        metavar="N",
        help="cap the width at N pixels (may be combined with --max-height)",
    )
    resize.add_argument(
        "--max-height",
        type=_positive_int,
        default=None,
        metavar="N",
        help="cap the height at N pixels (may be combined with --max-width)",
    )
    resize.add_argument(
        "--scale",
        type=_positive_float,
        default=None,
        metavar="FACTOR",
        help="scale by a factor, e.g. 0.5 for half size",
    )
    resize.add_argument(
        "--allow-upscale",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="allow resizing above the original dimensions (default: never upscale)",
    )
    parser.add_argument(
        "--overwrite",
        choices=OVERWRITE_MODES,
        default="skip",
        help="existing outputs: skip, overwrite, or re-encode only if newer (default: skip)",
    )
    parser.add_argument(
        "--skip-if-larger",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="keep the PNG when the WebP would not be smaller",
    )
    parser.add_argument(
        "--delete-originals",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="delete each PNG after a successful write (requires --yes)",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="confirm --delete-originals",
    )
    parser.add_argument(
        "--jobs",
        type=_positive_int,
        default=os.cpu_count() or 1,
        metavar="N",
        help="parallel workers (default: CPU count)",
    )
    parser.add_argument(
        "--dry-run",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="show what would happen without writing images",
    )
    parser.add_argument(
        "--recursive",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="scan subdirectories (default: on)",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="skip paths matching a glob; repeatable (e.g. '**/thumbs/**')",
    )
    parser.add_argument(
        "--keep-exif",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="preserve EXIF metadata (default: stripped)",
    )
    parser.add_argument(
        "--keep-icc",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="preserve the ICC color profile (default: kept)",
    )
    parser.add_argument(
        "--report",
        default=None,
        metavar="PATH",
        help="write a .json or .csv report",
    )
    parser.add_argument(
        "--config",
        default=None,
        metavar="FILE",
        help="load defaults from a TOML file (default: ./webp_batch.toml)",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="log every file",
    )
    parser.add_argument(
        "--quiet",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="hide progress and summary",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def _extract_config_path(argv: list[str]) -> str | None:
    probe = argparse.ArgumentParser(add_help=False)
    probe.add_argument("--config")
    known, _ = probe.parse_known_args(argv)
    return known.config


def _resolve_output(value: str) -> str | Path:
    text = str(value).strip()
    if not text:
        raise CliError("--output cannot be empty")
    if text.lower() == SAME:
        return SAME
    output = Path(os.path.abspath(text))
    if output.exists() and not output.is_dir():
        raise CliError(f"--output is a file, not a directory: {output}")
    return output


def _make_resize(args: argparse.Namespace) -> ResizeSpec:
    box = args.max_width is not None or args.max_height is not None
    modes = sum(
        (
            args.max_dim is not None,
            box,
            args.scale is not None,
        )
    )
    if modes > 1:
        raise CliError(
            "choose one resize mode: --max-dim, --max-width/--max-height, or --scale"
        )
    if args.scale is not None and args.scale > 1 and not args.allow_upscale:
        raise CliError("--scale greater than 1 requires --allow-upscale")

    return ResizeSpec(
        max_dim=args.max_dim,
        max_width=args.max_width,
        max_height=args.max_height,
        scale=args.scale,
        allow_upscale=args.allow_upscale,
    )


def _validate(args: argparse.Namespace) -> Settings:
    warnings: list[str] = []

    if args.quiet and args.verbose:
        raise CliError("--quiet and --verbose cannot be used together")

    if args.target_size is not None and args.lossless:
        raise CliError("--target-size cannot be combined with --lossless")

    if args.delete_originals and not args.yes:
        raise CliError("--delete-originals requires --yes")

    report = args.report
    if report is not None:
        suffix = Path(report).suffix.lower()
        if suffix not in (".json", ".csv"):
            raise CliError("--report must end in .json or .csv")

    resize = _make_resize(args)

    quality = args.quality
    if args.target_size is not None:
        if quality is not None:
            warnings.append("--quality is ignored when --target-size is used")
        quality = None
    else:
        if quality is None:
            quality = DEFAULT_QUALITY
        elif args.lossless:
            warnings.append("--quality is ignored with --lossless")

    output = _resolve_output(args.output)

    return Settings(
        inputs=list(args.inputs),
        output=output,
        overwrite=args.overwrite,
        options=ConvertOptions(
            quality=quality,
            lossless=args.lossless,
            effort=args.effort,
            resize=resize,
            target_bytes=args.target_size,
            skip_if_larger=args.skip_if_larger,
            keep_icc=args.keep_icc,
            keep_exif=args.keep_exif,
            delete_originals=args.delete_originals,
        ),
        jobs=args.jobs,
        dry_run=args.dry_run,
        recursive=args.recursive,
        excludes=list(args.exclude),
        report=report,
        verbose=args.verbose,
        quiet=args.quiet,
        warnings=warnings,
    )


def _nested_output_dirs(
    inputs: list[str],
    output: str | Path,
) -> set[Path]:
    if output == SAME:
        return set()
    excluded: set[Path] = set()
    output_dir = Path(output)
    for raw in inputs:
        root = Path(os.path.abspath(str(raw)))
        if (
            root.is_dir()
            and output_dir != root
            and output_dir.is_relative_to(root)
        ):
            excluded.add(output_dir)
    return excluded


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _result_printer() -> Callable[[Result], None]:
    def printer(result: Result) -> None:
        if result.status == "converted":
            detail = f"{human_bytes(result.in_bytes)} -> {human_bytes(result.out_bytes or 0)}"
            percent = result.savings_percent
            if percent is not None:
                detail += f", {percent:.1f}% smaller"
            if result.quality_used is not None:
                detail += f", q{result.quality_used}"
            if result.error:
                detail += f", warning: {result.error}"
            print(f"ok      {result.src} ({detail})", file=sys.stderr)
        elif result.status == "kept_original":
            print(f"kept    {result.src} ({result.reason})", file=sys.stderr)
        elif result.status == "skipped":
            print(f"skip    {result.src} ({result.reason})", file=sys.stderr)
        # Failures are listed after the summary so they are easy to find.

    return printer


def _print_failures(results: list[Result]) -> None:
    failed = [result for result in results if result.status == "failed"]
    for result in failed:
        print(f"webp-batch: failed: {result.src}: {result.error}", file=sys.stderr)
        if result.dst.exists():
            print(
                f"webp-batch: note: an older output still exists at {result.dst}",
                file=sys.stderr,
            )
    if len(failed) > 50:
        print(
            f"webp-batch: ... and {len(failed) - 50} more failures",
            file=sys.stderr,
        )


def _report_options(settings: Settings) -> dict[str, object]:
    opts = settings.options
    return {
        "output": "same" if settings.output == SAME else str(settings.output),
        "overwrite": settings.overwrite,
        "quality": opts.quality,
        "lossless": opts.lossless,
        "effort": opts.effort,
        "target_bytes": opts.target_bytes,
        "resize": {
            "max_dim": opts.resize.max_dim,
            "max_width": opts.resize.max_width,
            "max_height": opts.resize.max_height,
            "scale": opts.resize.scale,
            "allow_upscale": opts.resize.allow_upscale,
        },
        "skip_if_larger": opts.skip_if_larger,
        "keep_icc": opts.keep_icc,
        "keep_exif": opts.keep_exif,
        "delete_originals": opts.delete_originals,
        "jobs": settings.jobs,
        "recursive": settings.recursive,
        "exclude": settings.excludes,
        "dry_run": settings.dry_run,
    }


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    started = time.perf_counter()

    if argv and argv[0].lower() in ("help", "?"):
        build_parser().print_help()
        return 0

    wants_help = any(item in ("-h", "--help", "--version") for item in argv)
    try:
        config_path = _extract_config_path(argv)
        config = {} if wants_help else load_config(config_path)
    except ConfigError as exc:
        print(f"webp-batch: error: {exc}", file=sys.stderr)
        return 2

    parser = build_parser()
    if config:
        parser.set_defaults(**config)
    args = parser.parse_args(argv)

    try:
        settings = _validate(args)
    except CliError as exc:
        print(f"webp-batch: error: {exc}", file=sys.stderr)
        return 2

    if not settings.quiet:
        for warning in settings.warnings:
            print(f"webp-batch: warning: {warning}", file=sys.stderr)

    try:
        sources = scan(
            settings.inputs,
            recursive=settings.recursive,
            excludes=settings.excludes,
            exclude_dirs=_nested_output_dirs(settings.inputs, settings.output),
        )
    except DiscoveryError as exc:
        print(f"webp-batch: error: {exc}", file=sys.stderr)
        return 2

    if not sources:
        if not settings.quiet:
            print("No PNG files found.")
        return 0

    jobs, skipped, plan_warnings = build_plan(
        sources, settings.output, settings.overwrite
    )
    if not settings.quiet:
        for warning in plan_warnings:
            print(f"webp-batch: warning: {warning}", file=sys.stderr)

    planned_results = [
        Result(
            src=entry.src,
            dst=entry.dst,
            status="skipped",
            in_bytes=_file_size(entry.src),
            reason=entry.reason,
        )
        for entry in skipped
    ]

    if settings.dry_run:
        results = planned_results + [
            Result(
                src=job.src,
                dst=job.dst,
                status="planned",
                in_bytes=_file_size(job.src),
            )
            for job in jobs
        ]
        run_report = RunReport(results=[], interrupted=False, elapsed=0.0)
        if settings.verbose and not settings.quiet:
            for job in jobs:
                print(f"would convert {job.src} -> {job.dst}", file=sys.stderr)
    else:
        callback = _result_printer() if settings.verbose and not settings.quiet else None
        run_report = run_jobs(
            jobs,
            settings.options,
            workers=settings.jobs,
            show_progress=not settings.quiet and not settings.verbose,
            on_result=callback,
        )
        results = planned_results + run_report.results

    summary = summarize(results)
    elapsed = time.perf_counter() - started

    if not settings.quiet:
        print(format_summary(summary, elapsed=elapsed, interrupted=run_report.interrupted))

    _print_failures(results)

    if settings.report:
        try:
            written = write_report(
                settings.report,
                results,
                summary=summary,
                options=_report_options(settings),
                interrupted=run_report.interrupted,
                elapsed=elapsed,
            )
        except OSError as exc:
            print(f"webp-batch: error: could not write report: {exc}", file=sys.stderr)
            return 1
        if not settings.quiet:
            print(f"Report: {written}")

    if run_report.interrupted:
        return 130
    return 1 if summary.failed else 0


__all__ = ["main", "build_parser"]
