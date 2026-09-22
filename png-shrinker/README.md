# png-shrinker

Shrink a PNG file down until it's under a target size (default 1 MB).

## Setup

```bash
cd png-shrinker
pip install -r requirements.txt
```

## Usage

```bash
python3 shrink_png.py photo.png
# -> writes photo.shrunk.png, under 1 MB

python3 shrink_png.py photo.png -o out.png --target-mb 0.5
```

Options:

- `-o/--output` — output path (default: `<input>.shrunk.png`)
- `--target-mb` — target max size in MB (default: `1.0`)
- `--min-dimension` — never downscale a side below this many pixels
  (default: `32`), so it won't shrink an image into an unusable sliver
  trying to hit an unrealistic target.

Exits non-zero (with a warning on stderr) if the target couldn't be
reached even at the minimum dimension — the smallest version it managed
is still written to the output path.

## How it works

Applied in escalating order, stopping as soon as the file is under
target:

1. **Lossless re-encode** — strips metadata and re-saves with PNG's
   strongest zlib compression (`optimize=True`, `compress_level=9`). No
   quality loss; often enough on its own for screenshots/UI images.
2. **Palette reduction** — quantizes down through a ladder of color
   counts (256 → 8), which is where most of the savings come from for
   photographic or noisy images.
3. **Downscaling** — if quantization alone isn't enough, shrinks the
   image in ~10% steps and re-runs the quantization ladder at each new
   size, until the target is hit or the size floor (`--min-dimension`)
   is reached.

Transparency is preserved throughout (RGBA/LA images use octree
quantization, since Pillow's median-cut quantizer is RGB-only).

## Tests

```bash
pip install pytest
python3 -m pytest tests/
```
