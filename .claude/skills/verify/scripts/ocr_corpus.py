"""Real RapidOCR on generated viewer-counter images: expected vs raw engine text vs parsed count.

No screen capture. Reports rates for this corpus only. --images DIR with a manifest.json
({"file.png": expected_count_or_null}) scores real platform screenshots separately.
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from _common import REPO, Results, evidence_dir, use_app

parser = argparse.ArgumentParser()
parser.add_argument("--out")
parser.add_argument("--images", help="score the screenshots listed in DIR/manifest.json instead")
args = parser.parse_args()
use_app(REPO)

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

import capture  # noqa: E402

OUT = evidence_dir("ocr", args.out)
R = Results("ocr", OUT)

TEXTS = {
    "plain": [("7", 7), ("45", 45), ("999", 999), ("1234", 1234), ("12345", 12345)],
    "thousands": [("1,234", 1234), ("1.234", 1234), ("12.345", 12345), ("1,234,567", 1234567)],
    "k-m": [("1.2K", 1200), ("1,2K", 1200), ("12.3K", 12300), ("850K", 850000), ("5M", 5000000), ("1.5M", 1500000)],
    "rb-jt": [("850 rb", 850000), ("1,2 rb", 1200), ("2 jt", 2000000), ("1,5 jt", 1500000)],
    "label": [
        ("1.234 menonton", 1234),
        ("1,2 rb sedang menonton", 1200),
        ("1,234 watching now", 1234),
        ("1.2K watching", 1200),
        ("45 penonton", 45),
        ("45 menonton", 45),
        ("1200 viewers", 1200),
        ("5 jt menonton", 5000000),
    ],
    "glued-label": [
        ("45menonton", 45),
        ("5Kpenonton", 5000),
        ("1.2Kwatching", 1200),
        ("850rbpenonton", 850000),
        ("5Mmenonton", 5000000),
    ],
    "invalid": [("", None), ("--", None), ("LIVE", None), ("menonton", None), ("1.5", None)],
}
# Observed, never counted in the rates: what the pipeline does with look-alikes.
PROBES = ["45mmenonton", "1,234mmenonton", "1 234", "1. 5", "12:34"]

DARK = ("#f1f1f1", "#0f0f0f")
LIGHT = ("#0f0f0f", "#ffffff")
BASE = {"colors": DARK, "font": "segoeui", "size": 18, "blur": 0.0, "rescale": 1.0, "pad": (6, 4)}
CONDITIONS = {
    f"{theme}-{size}px": {"colors": colors, "size": size}
    for theme, colors in (("dark", DARK), ("light", LIGHT))
    for size in (12, 14, 18, 28)
}
CONDITIONS |= {
    "arial": {"font": "arial"},
    "tahoma": {"font": "tahoma"},
    "muted-gray": {"colors": ("#aaaaaa", "#0f0f0f")},
    "low-contrast": {"colors": ("#808080", "#3a3a3a")},
    "blur": {"blur": 0.7},
    "rescaled-75": {"rescale": 0.75},
    "box-margin-small": {"pad": (14, 8)},
    "box-margin-medium": {"pad": (30, 14)},
    "loose-box": {"pad": (60, 24)},
}


def render(text: str, condition: dict) -> Image.Image:
    spec = BASE | condition
    font = ImageFont.truetype(f"C:/Windows/Fonts/{spec['font']}.ttf", spec["size"])
    left, top, right, bottom = font.getbbox(text or "000")
    pad_x, pad_y = spec["pad"]
    fg, bg = spec["colors"]
    image = Image.new("RGB", (right - left + 2 * pad_x, bottom - top + 2 * pad_y), bg)
    ImageDraw.Draw(image).text((pad_x - left, pad_y - top), text, font=font, fill=fg)
    if spec["rescale"] != 1.0:
        small = image.resize(
            (round(image.width * spec["rescale"]), round(image.height * spec["rescale"])), Image.BILINEAR
        )
        image = small.resize(image.size, Image.BILINEAR)
    if spec["blur"]:
        image = image.filter(ImageFilter.GaussianBlur(spec["blur"]))
    return image


def read(image: Image.Image):
    """(raw engine lines, count the app would report)."""
    results, _ = capture._engine()(np.array(image.convert("RGB")))
    raw = [det[1] for det in results or []]
    return raw, capture._ocr_image(image)


def verdict(expected, parsed) -> str:
    if parsed == expected:
        return "correct"
    return "missing" if parsed is None else "incorrect"


def rates(rows) -> str:
    counts, total = Counter(r["verdict"] for r in rows), len(rows)
    return ", ".join(
        f"{kind} {counts[kind]}/{total} ({100 * counts[kind] / total:.1f}%)"
        for kind in ("correct", "incorrect", "missing")
    )


def sample(category, text, expected, name, image):
    raw, parsed = read(image)
    return {
        "category": category,
        "text": text,
        "condition": name,
        "expected": expected,
        "raw": raw,
        "parsed": parsed,
        "verdict": verdict(expected, parsed),
        "image": image,
    }


def finish(rows, label):
    counted = [r for r in rows if r["category"] != "probe"]
    with_count = [r for r in counted if r["expected"] is not None]
    without = [r for r in counted if r["expected"] is None]
    R.note(f"{label}.samples-with-a-count", rates(with_count))
    if without:
        R.check(
            f"{label}.invalid-gives-no-reading",
            all(r["parsed"] is None for r in without),
            [(r["text"], r["condition"], r["raw"], r["parsed"]) for r in without if r["parsed"] is not None],
        )
    for key in ("category", "condition"):
        groups = defaultdict(list)
        for r in with_count:
            groups[r[key]].append(r)
        for group, members in groups.items():
            R.note(f"{label}.{key}.{group}", rates(members))
    bad = [r for r in counted if r["verdict"] != "correct"]
    for index, r in enumerate(bad):
        r["image"].save(OUT / f"{label}-bad-{index:03d}.png")
    wrong = Counter((r["text"], tuple(r["raw"]), r["parsed"], r["verdict"]) for r in bad)
    R.note(
        f"{label}.failures",
        [f"{t!r} raw={list(raw)} parsed={p} {v} x{n}" for (t, raw, p, v), n in wrong.most_common(60)],
    )
    (OUT / f"{label}-samples.json").write_text(
        json.dumps([{k: v for k, v in r.items() if k != "image"} for r in rows], indent=1), encoding="utf-8"
    )


if args.images:
    folder = Path(args.images)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    finish(
        [
            sample("screenshot", name, expected, name.rsplit("-", 1)[0], Image.open(folder / name))
            for name, expected in manifest.items()
        ],
        "screenshots",
    )
else:
    rows = [
        sample(category, text, expected, name, render(text, condition))
        for category, cases in TEXTS.items()
        for text, expected in cases
        for name, condition in CONDITIONS.items()
    ]
    finish(rows, "generated")
    for text in PROBES:
        seen = Counter()
        for condition in CONDITIONS.values():
            raw, parsed = read(render(text, condition))
            seen[(tuple(raw), parsed)] += 1
        R.note(f"probe.{text}", [f"raw={list(raw)} parsed={p} x{n}" for (raw, p), n in seen.most_common()])
sys.exit(R.finish())
