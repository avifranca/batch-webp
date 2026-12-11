# webp-batch

Batch-convert PNG images to WebP from the command line. Designed for photo
libraries and asset folders: recursive by default, output can sit beside the
originals or mirror the tree into a destination folder, and encoding is
parallel.

## Features

- Recursive folder scanning with glob exclusions and optional non-recursive mode.
- Quality control (0-100), lossless mode, and encoder effort (0-6).
- Resize by longest side, a width/height box, or a scale factor; aspect ratio is
  preserved and images are never enlarged unless you ask.
- Optional target file size (e.g. `150KB`) that picks the highest quality that
  fits.
- Parallel workers with a progress bar, per-file error isolation, and a summary.
- Atomic writes: an interrupted run never leaves a half-written `.webp`.
- Skips existing outputs, or re-encodes only when the source is newer.
- Keeps ICC color profiles by default; strips EXIF unless requested.
- JSON or CSV reports with per-file sizes, savings, chosen quality, and errors.
- TOML config file for per-project defaults.

PNG is the only input format for now. Decoders live in
`src/webp_batch/formats/`; adding JPEG later means one new module and one
registry entry.

## Install

```powershell
python -m pip install -e .
```

This installs the `webp-batch` command. Without installing, run it as a module:

```powershell
$env:PYTHONPATH = "src"
python -m webp_batch --help
```

Requires Python 3.11+, Pillow, and tqdm.

## Quick start

Show all options with the `help` command (or `?`):

```powershell
webp-batch help
webp-batch ?
```

Convert every PNG in `photos/` to WebP beside the originals, keeping the PNGs:

```powershell
webp-batch photos
```

Mirror the folder tree into `webp/`, cap the longest side at 1920px:

```powershell
webp-batch photos -o webp --max-dim 1920 --quality 82
```

Fit a single image under 150 KB and write a report:

```powershell
webp-batch hero.png -o out --target-size 150KB --report out/report.json
```

Replace the PNGs after a successful conversion (note the required `--yes`):

```powershell
webp-batch photos -o photos/webp --delete-originals --yes
```

Re-run a job and only touch files whose source changed:

```powershell
webp-batch assets -o assets/webp --overwrite newer --jobs 8 --exclude "**/raw/**"
```

## Options

| Option | Description |
| --- | --- |
| `INPUT...` | PNG files or directories. Directories are scanned recursively by default. |
| `-o, --output SAME\|DIR` | `same` writes next to each PNG (default); a folder mirrors the relative tree. |
| `-q, --quality 0-100` | Lossy WebP quality (default `80`). |
| `--lossless` | Lossless WebP. Cannot be combined with `--target-size`; quality is ignored. |
| `--effort 0-6` | Encoder effort (default `4`). Higher is slower and usually smaller. |
| `--target-size SIZE` | Fit each image under a budget: `150KB`, `1.5MB`, or raw bytes. Binary units. |
| `--max-dim N` | Cap the longest side at `N` pixels. |
| `--max-width N` / `--max-height N` | Cap one or both dimensions; combine for a bounding box. |
| `--scale FACTOR` | Scale by a factor, e.g. `0.5`. Values above 1 require `--allow-upscale`. |
| `--allow-upscale` | Permit outputs larger than the source dimensions. |
| `--overwrite skip\|overwrite\|newer` | Existing outputs: skip (default), always replace, or re-encode only if the source is newer. |
| `--skip-if-larger` | Keep the PNG when the WebP would not be smaller. |
| `--delete-originals` | Delete each PNG after a successful write. Requires `--yes`. |
| `--yes` | Confirms `--delete-originals`. |
| `--jobs N` | Parallel workers (default: CPU count). |
| `--dry-run` | Report what would happen without writing images. |
| `--recursive` / `--no-recursive` | Toggle subdirectory scanning. |
| `--exclude GLOB` | Skip matching paths; repeatable. `**/thumbs/**` works at any depth. |
| `--keep-exif` / `--no-keep-exif` | Preserve EXIF metadata (default: stripped). Orientation is always applied to pixels. |
| `--keep-icc` / `--no-keep-icc` | Preserve the ICC profile (default: kept). |
| `--report PATH.json\|.csv` | Write a machine-readable report. |
| `--config FILE` | Load defaults from TOML (default: `./webp_batch.toml`, if present). |
| `-v, --verbose` | Log every file. Disables the progress bar. |
| `--quiet` | Hide progress, warnings, and the summary. Errors are still printed. |
| `--version` | Print the version. |

Every boolean option listed with a `/` form has a `--no-...` counterpart, which
is useful for overriding a value from a config file.

## How output is chosen

- `foo/bar/photo.png` with `--output same` → `foo/bar/photo.webp`.
- `foo/bar/photo.png` with `--output webp` → `webp/foo/bar/photo.webp`
  (relative to the input folder).
- If two inputs map to the same destination, the later one gets a numbered name
  such as `photo (1).webp` rather than being silently lost.
- With `--overwrite skip`, an existing destination is left alone. `newer` uses
  modification times; `overwrite` replaces it.
- An output folder nested inside an input folder is excluded from the scan, so
  generated files are never picked up as inputs.

Resizing always preserves the aspect ratio. The tool does not crop or force
exact dimensions.

## Target size mode

`--target-size` resizes first, then binary-searches quality from 1 to 100 and
keeps the best attempt that fits the budget. The search runs in memory; only the
final result is written. If even quality 1 is too large, the smallest result is
kept and flagged as a target miss in the summary and report.

`--quality` is ignored in target mode, and `--lossless` cannot be combined with
it because lossless output cannot trade quality for size.

## Reports

JSON reports include run options, a summary (counts, bytes, savings, target
misses), and every file with its destination, status, chosen quality, and error.
CSV reports use the same per-file fields, one row per file. Reports are written
even when some files fail. `--dry-run --report report.json` records the plan
without creating any images.

## Config file

Create `webp_batch.toml` in the current directory, or pass `--config FILE`:

```toml
[webp_batch]
quality = 82
max_dim = 1920
output = "webp"
overwrite = "newer"
exclude = ["**/raw/**", "**/thumbs/**"]
keep_icc = true
keep_exif = false
jobs = 8
report = "webp-report.json"
```

Keys mirror the long option names (underscores instead of dashes). Command-line
values override config values; repeated `--exclude` flags add to the config
list. Invalid or unknown keys stop the run before any file is touched.

Relative `output` and `report` paths in a config file are resolved from the
current working directory.

## Safety

- Writes go to a temp file in the destination folder and are atomically
  replaced only after encoding succeeds.
- `--delete-originals` is refused without `--yes`, and originals are removed
  only after their WebP write succeeds.
- A failed image is reported and the batch continues. Exit code `1` signals that
  at least one file failed.
- Animated PNGs are skipped with a clear reason instead of being flattened.

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Everything requested succeeded (or nothing needed doing). |
| `1` | The run completed, but at least one file failed or the report could not be written. |
| `2` | Invalid arguments, config, or inputs. |
| `130` | Interrupted with Ctrl+C. Completed files remain valid. |

## Development

```powershell
python -m pip install -e ".[dev]"
python -m pytest
```

Tests cover resize math, destination/collision planning, discovery and
exclusions, metadata/alpha handling, target-size search, and end-to-end CLI
behavior in temporary directories.
