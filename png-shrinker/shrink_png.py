#!/usr/bin/env python3
"""Shrink a PNG file until it is below a target size.

Strategy, applied in escalating order (stops as soon as the target is met):

1. Re-encode losslessly: strip metadata, use PNG's strongest zlib
   compression and Pillow's optimize pass. Free size reduction, no
   quality loss.
2. Reduce the palette: quantize to progressively fewer colors (256 down
   to 16). Lossy, but usually invisible for most images and very
   effective on PNGs with more colors than they need.
3. Downscale dimensions: if quantization alone isn't enough, shrink the
   image (in ~10% steps down to a floor) and re-run the quantization
   ladder at each new size.

Each step only proceeds if the previous one left the file over target.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image

# Colors tried, largest first, when palette-quantizing.
_QUANTIZE_LADDER = (256, 192, 128, 96, 64, 48, 32, 24, 16, 8)

# Dimensions are shrunk by this factor per downscale iteration.
_DOWNSCALE_FACTOR = 0.9

# Never shrink the shorter side below this many pixels.
_MIN_DIMENSION = 32

# Safety cap so a pathological input can't loop forever.
_MAX_DOWNSCALE_ITERATIONS = 60


class TargetNotReachedError(RuntimeError):
    """Raised when the target size couldn't be hit even at the size floor."""


def _save(img: Image.Image, path: Path) -> int:
    img.save(path, format="PNG", optimize=True, compress_level=9)
    return path.stat().st_size


def _has_alpha(img: Image.Image) -> bool:
    if img.mode in ("RGBA", "LA"):
        return True
    if img.mode == "P" and "transparency" in img.info:
        return True
    return False


def _quantize(img: Image.Image, colors: int) -> Image.Image:
    """Quantize to `colors`, preserving transparency if present.

    RGBA source images only support FASTOCTREE/LIBIMAGEQUANT quantization
    in Pillow (MEDIANCUT/MAXCOVERAGE are RGB-only), so alpha and opaque
    images take different paths.
    """
    if _has_alpha(img):
        rgba = img.convert("RGBA")
        return rgba.quantize(colors=colors, method=Image.FASTOCTREE)
    return img.convert("RGB").quantize(colors=colors, method=Image.MEDIANCUT)


def shrink_png(
    input_path: str | Path,
    output_path: str | Path,
    target_bytes: int = 1_000_000,
    min_dimension: int = _MIN_DIMENSION,
) -> dict:
    """Write a copy of `input_path` to `output_path` that is <= target_bytes.

    Returns a report dict describing the original/final size, dimensions,
    and which technique(s) were used. Raises TargetNotReachedError if the
    target could not be met (the smallest achieved file is still written
    to output_path so the caller has a usable, if imperfect, result).
    """
    input_path = Path(input_path)
    output_path = Path(output_path)
    original_bytes = input_path.stat().st_size

    with Image.open(input_path) as src:
        src.load()
        img = src.copy()  # drop file handle / exif so re-saves don't carry it

    original_size_px = img.size
    steps_used = []

    # Step 1: lossless re-encode.
    size = _save(img, output_path)
    steps_used.append("lossless-reencode")
    if size <= target_bytes:
        return _report(
            input_path, output_path, original_bytes, size, original_size_px, img.size, steps_used
        )

    # Step 2: palette quantization ladder at original dimensions.
    best_img = img
    for colors in _QUANTIZE_LADDER:
        quantized = _quantize(img, colors)
        size = _save(quantized, output_path)
        best_img = quantized
        if size <= target_bytes:
            steps_used.append(f"quantize-{colors}colors")
            return _report(
                input_path,
                output_path,
                original_bytes,
                size,
                original_size_px,
                quantized.size,
                steps_used,
            )
    steps_used.append(f"quantize-{_QUANTIZE_LADDER[-1]}colors")

    # Step 3: progressively downscale, re-running the quantization ladder
    # at each new size (starting from the original, full-quality image so
    # each resize starts from the best possible source).
    width, height = img.size
    for _ in range(_MAX_DOWNSCALE_ITERATIONS):
        if min(width, height) <= min_dimension:
            break
        width = max(min_dimension, round(width * _DOWNSCALE_FACTOR))
        height = max(min_dimension, round(height * _DOWNSCALE_FACTOR))
        resized = img.resize((width, height), Image.LANCZOS)

        size = _save(resized, output_path)
        if size <= target_bytes:
            steps_used.append(f"downscale-{width}x{height}")
            return _report(
                input_path,
                output_path,
                original_bytes,
                size,
                original_size_px,
                resized.size,
                steps_used,
            )

        best_img = resized
        for colors in _QUANTIZE_LADDER:
            quantized = _quantize(resized, colors)
            size = _save(quantized, output_path)
            best_img = quantized
            if size <= target_bytes:
                steps_used.append(f"downscale-{width}x{height}+quantize-{colors}colors")
                return _report(
                    input_path,
                    output_path,
                    original_bytes,
                    size,
                    original_size_px,
                    quantized.size,
                    steps_used,
                )

    # Couldn't hit the target even at the size floor; leave the smallest
    # version we found on disk and tell the caller.
    final_size = _save(best_img, output_path)
    report = _report(
        input_path,
        output_path,
        original_bytes,
        final_size,
        original_size_px,
        best_img.size,
        steps_used,
    )
    raise TargetNotReachedError(
        f"Could not shrink {input_path} below {target_bytes} bytes without going under "
        f"the {min_dimension}px floor. Smallest achieved: {final_size} bytes, "
        f"written to {output_path}. Report: {report}"
    )


def _report(input_path, output_path, original_bytes, final_bytes, original_px, final_px, steps):
    return {
        "input": str(input_path),
        "output": str(output_path),
        "original_bytes": original_bytes,
        "final_bytes": final_bytes,
        "original_dimensions": original_px,
        "final_dimensions": final_px,
        "steps_used": steps,
    }


def _parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("input", help="Path to the source PNG")
    parser.add_argument(
        "-o",
        "--output",
        help="Path to write the shrunk PNG (default: <input>.shrunk.png)",
    )
    parser.add_argument(
        "--target-mb",
        type=float,
        default=1.0,
        help="Target maximum size in MB (default: 1.0)",
    )
    parser.add_argument(
        "--min-dimension",
        type=int,
        default=_MIN_DIMENSION,
        help=f"Never downscale a side below this many pixels (default: {_MIN_DIMENSION})",
    )
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = _parse_args(argv)
    input_path = Path(args.input)
    output_path = Path(args.output) if args.output else input_path.with_suffix(".shrunk.png")
    target_bytes = int(args.target_mb * 1_000_000)

    try:
        report = shrink_png(input_path, output_path, target_bytes, args.min_dimension)
    except TargetNotReachedError as exc:
        print(f"Warning: {exc}", file=sys.stderr)
        return 1
    except FileNotFoundError:
        print(f"Error: no such file: {input_path}", file=sys.stderr)
        return 2

    print(
        f"{report['input']} ({report['original_bytes']:,} bytes, "
        f"{report['original_dimensions'][0]}x{report['original_dimensions'][1]}) -> "
        f"{report['output']} ({report['final_bytes']:,} bytes, "
        f"{report['final_dimensions'][0]}x{report['final_dimensions'][1]})"
    )
    print(f"steps used: {', '.join(report['steps_used'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
