from __future__ import annotations

import sys
import time
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from pathlib import Path

from .core import process_job
from .formats import UnsupportedFormatError
from .models import ConvertOptions, Job, Result, RunReport

try:  # optional, but listed as a dependency
    from tqdm import tqdm
except ImportError:  # pragma: no cover - fallback for minimal installs
    tqdm = None


def _safe_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _describe(exc: BaseException) -> str:
    message = str(exc).strip()
    return f"{type(exc).__name__}: {message}" if message else type(exc).__name__


def _safe_process(job: Job, opts: ConvertOptions) -> Result:
    started = time.perf_counter()
    try:
        return process_job(job, opts)
    except UnsupportedFormatError as exc:
        return Result(
            src=job.src,
            dst=job.dst,
            status="skipped",
            in_bytes=_safe_size(job.src),
            duration=time.perf_counter() - started,
            reason=str(exc),
        )
    except Exception as exc:
        return Result(
            src=job.src,
            dst=job.dst,
            status="failed",
            in_bytes=_safe_size(job.src),
            duration=time.perf_counter() - started,
            error=_describe(exc),
        )


class _Progress:
    def __init__(self, total: int, enabled: bool) -> None:
        self.total = total
        self.count = 0
        self._bar = None
        self._plain = False
        if not enabled or total <= 0:
            return
        if tqdm is not None:
            self._bar = tqdm(
                total=total,
                desc="Converting",
                unit="file",
                file=sys.stderr,
                leave=False,
                dynamic_ncols=True,
            )
        elif sys.stderr.isatty():
            self._plain = True

    def update(self) -> None:
        self.count += 1
        if self._bar is not None:
            self._bar.update(1)
        elif self._plain:
            print(f"\rConverting {self.count}/{self.total}", end="", file=sys.stderr)
            sys.stderr.flush()

    def close(self) -> None:
        if self._bar is not None:
            self._bar.close()
        elif self._plain and self.count:
            print(file=sys.stderr)


def _notify(callback: Callable[[Result], None] | None, result: Result) -> None:
    if callback is None:
        return
    try:
        callback(result)
    except Exception:  # a logging callback must never break a run
        pass


def run_jobs(
    jobs: Sequence[Job],
    opts: ConvertOptions,
    *,
    workers: int,
    show_progress: bool = True,
    on_result: Callable[[Result], None] | None = None,
) -> RunReport:
    started = time.perf_counter()
    results: list[Result] = []

    if not jobs:
        return RunReport(results=results, interrupted=False, elapsed=0.0)

    workers = max(1, min(workers, len(jobs)))
    progress = _Progress(len(jobs), enabled=show_progress)
    processed: set[Future[Result]] = set()
    interrupted = False

    executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="webp-batch")
    futures = {executor.submit(_safe_process, job, opts): job for job in jobs}

    try:
        for future in as_completed(futures):
            result = future.result()
            processed.add(future)
            results.append(result)
            progress.update()
            _notify(on_result, result)
    except KeyboardInterrupt:
        interrupted = True
        for future in futures:
            future.cancel()
        executor.shutdown(wait=True, cancel_futures=True)

        for future, job in futures.items():
            if future in processed:
                continue
            if future.done() and not future.cancelled():
                try:
                    result = future.result()
                except Exception as exc:
                    result = Result(
                        src=job.src,
                        dst=job.dst,
                        status="failed",
                        in_bytes=_safe_size(job.src),
                        duration=time.perf_counter() - started,
                        error=_describe(exc),
                    )
                results.append(result)
                _notify(on_result, result)
                progress.update()
            else:
                results.append(
                    Result(
                        src=job.src,
                        dst=job.dst,
                        status="skipped",
                        in_bytes=_safe_size(job.src),
                        reason="interrupted",
                    )
                )
    except BaseException:
        executor.shutdown(wait=False, cancel_futures=True)
        raise
    else:
        executor.shutdown(wait=True)
    finally:
        progress.close()

    return RunReport(
        results=results,
        interrupted=interrupted,
        elapsed=time.perf_counter() - started,
    )
