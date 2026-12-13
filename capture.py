"""Screenshot regions and OCR them into integer peak viewer counts (RapidOCR backend)."""
import re
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import mss
import numpy as np
from PIL import Image
from rapidocr_onnxruntime import RapidOCR


# Lazy global engine: first init loads ONNX models (~1-2s). A lock guards init
# AND inference — onnxruntime sessions are generally thread-safe but RapidOCR
# wraps internal state, so we serialize calls for correctness over throughput.
_ENGINE_LOCK = threading.Lock()
_ENGINE: RapidOCR | None = None


def _engine() -> RapidOCR:
    """Init RapidOCR with detection + angle-classifier disabled. The calibrated
    regions are already tight digit crops, so running detection is just a 1+ s
    overhead per frame; rec-only on the whole crop completes in ~6-10 ms.
    """
    global _ENGINE
    if _ENGINE is None:
        with _ENGINE_LOCK:
            if _ENGINE is None:
                _ENGINE = RapidOCR(use_text_det=False, use_angle_cls=False)
    return _ENGINE


# Match number tokens like: 1234, 1,234, 1.2K, 1.5M, 2 jt, 850 rb
_NUMBER_PATTERN = re.compile(r"(?P<number>\d+(?:[.,]\d+)*)(?P<gap>\s*)(?P<suffix>[KMkm]|[Jj][Tt]|[Rr][Bb])?")
_SHORT_DECIMAL = re.compile(r"\d+[.,]\d{1,2}")
# 1.234 or 1,234,567: one separator used throughout. Anything else with a separator is not a plain count.
_GROUPED_THOUSANDS = re.compile(r"[1-9]\d{0,2}([.,])\d{3}(?:\1\d{3})*")
# Words that follow a viewer count. OCR often drops the space before them, so "5Mmenonton" is 5M + menonton
# and "45menonton" is 45 + menonton.
_VIEWER_LABEL = re.compile(r"(?:(?:sedang\s*)?menonton|penonton|watching(?:\s*now)?|viewers?)(?![A-Za-z])", re.IGNORECASE)
_LATIN_LETTER = re.compile(r"[A-Za-z]")
_SUFFIX_MULT = {"k": 1_000, "rb": 1_000, "m": 1_000_000, "jt": 1_000_000}


def normalize_number(text: str):
    """Parse OCR output like '1.2K', '1,234', '1.5M', '2 jt', '850 rb' into int."""
    if not text:
        return None
    s = text.strip().lower().replace(" ", "")
    if not s:
        return None

    mult = 1
    for suffix in ("jt", "rb"):
        if s.endswith(suffix):
            mult = _SUFFIX_MULT[suffix]
            s = s[: -len(suffix)]
            break
    else:
        if s.endswith("k"):
            mult = _SUFFIX_MULT["k"]
            s = s[:-1]
        elif s.endswith("m"):
            mult = _SUFFIX_MULT["m"]
            s = s[:-1]

    if mult > 1:
        s = s.replace(",", ".")
        try:
            # Nearest integer: float products such as 32.3 * 1000 fall just below the exact value.
            return round(float(s) * mult)
        except ValueError:
            return None
    else:
        # No suffix: "," or "." is only a thousands separator. "1.5" is rejected, never read as 15.
        if "." in s or "," in s:
            if not _GROUPED_THOUSANDS.fullmatch(s):
                return None
            s = s.replace(".", "").replace(",", "")
        if not s.isdigit():
            return None
        try:
            return int(s)
        except ValueError:
            return None


def _count_token(match: re.Match):
    """The part of a match to parse, or None when the size of the count cannot be known.

    A single K or M may be a multiplier or the first letter of a word. rb and jt need no such check because
    no counter label starts with them.
    """
    number, gap, suffix = match.group("number", "gap", "suffix")
    if not suffix or len(suffix) != 1:
        return match.group(0)
    text = match.string
    if _VIEWER_LABEL.match(text, match.start("suffix")):
        return number  # the letter starts a label: "45menonton"
    if not _LATIN_LETTER.match(text, match.end()):
        return match.group(0)  # a suffix on its own
    if _VIEWER_LABEL.match(text, match.end()):
        # "5Kpenonton". No counter shows three decimals, so "1,234mmenonton" is not trusted.
        return match.group(0) if number.isdigit() or _SHORT_DECIMAL.fullmatch(number) else None
    if _SHORT_DECIMAL.fullmatch(number):
        # Only a suffix makes sense of "1.2K..." glued to a word. Spaced from it, the size is unknown.
        return None if gap else match.group(0)
    if gap or _GROUPED_THOUSANDS.fullmatch(number):
        return number
    return None  # an unknown word glued to a whole number: "45m..." may be 45 or 45 million


def _extract_numbers(text: str):
    for match in _NUMBER_PATTERN.finditer(text):
        token = _count_token(match)
        if token is None:
            continue
        val = normalize_number(token)
        if val is not None and val > 0:
            yield val


def _ocr_image_core(img: Image.Image):
    """Run RapidOCR on a PIL crop, parse numeric tokens from each detected line.
    Returns (final_value, votes_counter, confidence_sum, image_used).
    Multiple detected lines vote; ties broken by aggregate confidence.
    """
    arr = np.array(img.convert("RGB"))
    engine = _engine()  # init outside the inference lock; _engine() does its own DCL.
    try:
        with _ENGINE_LOCK:
            results, _elapsed = engine(arr)
    except Exception:
        results = None

    votes: Counter = Counter()
    confidence_sum: dict[int, float] = {}
    if results:
        for det in results:
            text = det[1]
            try:
                conf = float(det[2]) * 100.0  # RapidOCR returns 0..1 strings
            except (ValueError, TypeError):
                conf = 0.0
            for val in _extract_numbers(text):
                votes[val] += 1
                confidence_sum[val] = confidence_sum.get(val, 0.0) + conf

    if not votes:
        return None, votes, confidence_sum, img
    ranked = sorted(
        votes.items(),
        key=lambda kv: (kv[1], confidence_sum.get(kv[0], 0.0)),
        reverse=True,
    )
    return ranked[0][0], votes, confidence_sum, img


def _ocr_image(img: Image.Image):
    value, _, _, _ = _ocr_image_core(img)
    return value


def _grab(sct, region) -> Image.Image:
    x, y, w, h = region
    bbox = {"left": int(x), "top": int(y), "width": int(w), "height": int(h)}
    raw = sct.grab(bbox)
    return Image.frombytes("RGB", raw.size, raw.rgb)


def _grab_all(regions: dict) -> dict:
    """{label: crop, or None if that region could not be grabbed}. One bad region must not lose the others."""
    grabs = {}
    with mss.mss() as sct:
        for label, region in regions.items():
            try:
                grabs[label] = _grab(sct, region)
            except Exception:  # noqa: BLE001 - any grab failure is reported as "no reading" for that source
                grabs[label] = None
    return grabs


def capture_all(regions: dict) -> dict:
    """regions: {label: [x,y,w,h]} -> {label: int|None}.

    Screenshots are grabbed sequentially (mss isn't thread-safe), OCR runs in
    parallel — the per-call lock inside _ocr_image_core serializes ORT inference
    while allowing the rest of the pipeline (numpy conv, parsing) to overlap.
    """
    if not regions:
        return {}

    grabs = _grab_all(regions)

    def ocr_one(item):
        label, img = item
        if img is None:
            return label, None
        try:
            return label, _ocr_image(img)
        except Exception:
            return label, None

    result = {}
    with ThreadPoolExecutor(max_workers=min(len(grabs), 5)) as ex:
        for label, val in ex.map(ocr_one, grabs.items()):
            result[label] = val
    return result


def capture_all_with_debug(regions: dict) -> dict:
    """Same as capture_all, but returns the captured crop + vote tally per
    source so the debug UI can inspect what RapidOCR saw. Slower (carries PIL
    images back); only use when a debug window is open.

    regions: {label: [x,y,w,h]} ->
        {label: {"value": int|None,
                 "bin": PIL.Image | None,    # the actual color crop fed to OCR
                 "bin_inv": None,            # legacy slot, unused with RapidOCR
                 "votes": Counter,
                 "conf": {value: avg_confidence}}}
    """
    if not regions:
        return {}

    grabs = _grab_all(regions)

    def ocr_one(item):
        label, img = item
        empty = {"value": None, "bin": None, "bin_inv": None, "votes": Counter(), "conf": {}}
        if img is None:
            return label, empty
        try:
            value, votes, conf_sum, used_img = _ocr_image_core(img)
        except Exception:
            return label, empty
        avg_conf = {v: conf_sum[v] / votes[v] for v in votes}
        return label, {
            "value": value,
            "bin": used_img,
            "bin_inv": None,
            "votes": votes,
            "conf": avg_conf,
        }

    result = {}
    with ThreadPoolExecutor(max_workers=min(len(grabs), 5)) as ex:
        for label, payload in ex.map(ocr_one, grabs.items()):
            result[label] = payload
    return result
