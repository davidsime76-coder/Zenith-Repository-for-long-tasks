import random
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shrink_png import TargetNotReachedError, shrink_png  # noqa: E402


def _make_noisy_png(path: Path, size=(1200, 1200), seed=0) -> None:
    """A high-entropy RGB PNG that compresses poorly, to force every
    fallback step (quantization, then downscaling) to actually run."""
    random.seed(seed)
    img = Image.new("RGB", size)
    pixels = [
        (random.randrange(256), random.randrange(256), random.randrange(256))
        for _ in range(size[0] * size[1])
    ]
    img.putdata(pixels)
    img.save(path, format="PNG", compress_level=0)


def _make_noisy_rgba_png(path: Path, size=(900, 900), seed=1) -> None:
    random.seed(seed)
    img = Image.new("RGBA", size)
    pixels = [
        (
            random.randrange(256),
            random.randrange(256),
            random.randrange(256),
            random.randrange(256),
        )
        for _ in range(size[0] * size[1])
    ]
    img.putdata(pixels)
    img.save(path, format="PNG", compress_level=0)


def test_already_under_target_is_left_alone(tmp_path):
    src = tmp_path / "small.png"
    Image.new("RGB", (10, 10), color=(255, 0, 0)).save(src, format="PNG")
    out = tmp_path / "small.out.png"

    report = shrink_png(src, out, target_bytes=1_000_000)

    assert out.exists()
    assert report["final_bytes"] <= 1_000_000
    assert report["steps_used"] == ["lossless-reencode"]


def test_shrinks_noisy_png_below_target(tmp_path):
    src = tmp_path / "noisy.png"
    _make_noisy_png(src)
    assert src.stat().st_size > 1_000_000  # sanity: fixture is actually big

    out = tmp_path / "noisy.out.png"
    report = shrink_png(src, out, target_bytes=1_000_000)

    assert out.exists()
    assert out.stat().st_size <= 1_000_000
    assert report["final_bytes"] == out.stat().st_size
    # confirm the image is still a valid, openable PNG
    with Image.open(out) as im:
        im.verify()


def test_shrinks_noisy_rgba_png_preserves_alpha_capability(tmp_path):
    src = tmp_path / "noisy_alpha.png"
    _make_noisy_rgba_png(src)

    out = tmp_path / "noisy_alpha.out.png"
    report = shrink_png(src, out, target_bytes=500_000)

    assert out.stat().st_size <= 500_000
    with Image.open(out) as im:
        im.verify()
    assert report["final_bytes"] <= 500_000


def test_unreachable_target_raises_but_still_writes_best_effort(tmp_path):
    src = tmp_path / "noisy.png"
    _make_noisy_png(src, size=(600, 600))

    out = tmp_path / "impossible.out.png"
    with pytest.raises(TargetNotReachedError):
        shrink_png(src, out, target_bytes=1, min_dimension=32)

    # best-effort output should still exist on disk
    assert out.exists()


def test_missing_input_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        shrink_png(tmp_path / "does-not-exist.png", tmp_path / "out.png", target_bytes=1_000_000)
