"""Behavior of OCR number parsing: capture.normalize_number and capture._extract_numbers.

Where the expected values come from:
- CONFIRMED: docs/superpowers/specs/2026-05-12-peak-view-detector-design.md (line 49) and README "Format yang didukung".
- CHARACTERIZATION: formats the docs do not settle. They record what the code does today so a change is noticed.
  They are not product decisions. Ambiguous cases are listed in the Phase 2C report.
- REGRESSION: cases that failed before a fix (D1 float truncation, D2 a following word read as a suffix).
"""

import pytest

from capture import _extract_numbers, normalize_number

CONFIRMED = [
    pytest.param("1234", 1234, id="plain-integer"),
    pytest.param("1,234", 1234, id="comma-thousands"),
    pytest.param("1.2K", 1200, id="K-suffix"),
    pytest.param("1.5M", 1_500_000, id="M-suffix"),
    pytest.param("2 jt", 2_000_000, id="jt-suffix-with-space"),
    pytest.param("2jt", 2_000_000, id="jt-suffix-no-space"),
    pytest.param("850 rb", 850_000, id="rb-suffix"),
    pytest.param("1.2k", 1200, id="lowercase-k"),
    pytest.param("2 JT", 2_000_000, id="uppercase-jt"),
    pytest.param("1K", 1000, id="whole-K"),
    pytest.param("  1234  ", 1234, id="surrounding-whitespace"),
]


@pytest.mark.parametrize(("text", "expected"), CONFIRMED)
def test_documented_formats_parse_to_the_documented_value(text, expected):
    assert normalize_number(text) == expected


@pytest.mark.parametrize(
    "text",
    ["", "   ", None, "abc", "K", "jt", "12K5", "1..2K", "1.2.3K", "-5", "1e3"],
)
def test_text_that_is_not_a_viewer_count_gives_none(text):
    assert normalize_number(text) is None


@pytest.mark.parametrize("text", ["1O34", "l234", "I234"])
def test_letters_that_look_like_digits_are_not_guessed(text):
    """CHARACTERIZATION: the parser never repairs letter-for-digit confusion. It reports no reading."""
    assert normalize_number(text) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("1.234", 1234, id="dot-thousands"),
        pytest.param("1.234.567", 1_234_567, id="two-dot-groups"),
        pytest.param("1,234,567", 1_234_567, id="two-comma-groups"),
        pytest.param("1 234", 1234, id="space-inside-number"),
        pytest.param("1,5M", 1_500_000, id="comma-decimal-with-suffix"),
    ],
)
def test_separator_handling_characterization(text, expected):
    """CHARACTERIZATION: without a suffix a dot or comma is a thousands separator, with one it is a decimal point."""
    assert normalize_number(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [("32.3K", 32_300), ("64.1K", 64_100), ("4.1M", 4_100_000)],
)
def test_one_decimal_suffix_value_is_exact(text, expected):
    assert normalize_number(text) == expected


def test_extract_reads_the_count_out_of_surrounding_text():
    assert list(_extract_numbers("1,234 viewers")) == [1234]
    assert list(_extract_numbers("1.2K watching")) == [1200]
    assert list(_extract_numbers("850 rb penonton")) == [850_000]


def test_extract_returns_every_number_in_text_order():
    assert list(_extract_numbers("1,234 1,235")) == [1234, 1235]
    assert list(_extract_numbers("2 jt 3 rb")) == [2_000_000, 3000]


@pytest.mark.parametrize("text", ["", "no digits here", "0", "0 0", "00"])
def test_extract_skips_text_without_a_positive_number(text):
    assert list(_extract_numbers(text)) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [("1,234 menonton", [1234]), ("1.234 menonton", [1234]), ("3 menit", [3])],
)
def test_suffix_letter_is_not_taken_from_the_following_word(text, expected):
    assert list(_extract_numbers(text)) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("1,234menonton", [1234], id="word-glued-to-grouped-number"),
        pytest.param("1.234menonton", [1234], id="word-glued-to-dot-grouped-number"),
        pytest.param("5 kali", [5], id="word-starting-with-k"),
        pytest.param("1,234 Menonton", [1234], id="capitalized-word"),
        pytest.param("850 menonton 1.2K suka", [850, 1200], id="word-then-a-real-suffix"),
    ],
)
def test_a_word_after_a_number_is_not_a_multiplier(text, expected):
    assert list(_extract_numbers(text)) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("1.2k", [1200], id="k"),
        pytest.param("3M", [3_000_000], id="M"),
        pytest.param("3 m", [3_000_000], id="spaced-m-alone"),
        pytest.param("850 RB", [850_000], id="RB"),
        pytest.param("2 Jt", [2_000_000], id="Jt"),
        pytest.param("1,2 rb penonton", [1200], id="rb-before-a-word"),
        pytest.param("(1.2K)", [1200], id="punctuation-after"),
        pytest.param("2M+", [2_000_000], id="plus-after"),
        pytest.param("1.2Kwatching", [1200], id="decimal-K-glued-to-a-word"),
        pytest.param("850rbpenonton", [850_000], id="rb-glued-to-a-word"),
        pytest.param("2jtpenonton", [2_000_000], id="jt-glued-to-a-word"),
        pytest.param("1.2K人", [1200], id="non-latin-letter-after"),
    ],
)
def test_real_suffixes_are_still_recognized(text, expected):
    assert list(_extract_numbers(text)) == expected


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("45members", id="integer-glued-to-unknown-m-word"),
        pytest.param("5Kxyz", id="integer-glued-to-unknown-K-word"),
        pytest.param("45menontonx", id="label-with-extra-letters"),
        pytest.param("5Kpenontonton", id="longer-word-than-the-label"),
        pytest.param("1.5 menit", id="spaced-decimal-before-a-word"),
        pytest.param("1.5", id="unsuffixed-dot-decimal"),
        pytest.param("1,5", id="unsuffixed-comma-decimal"),
        pytest.param("1.5 penonton", id="unsuffixed-decimal-before-a-label"),
        pytest.param("1.2menonton", id="decimal-glued-to-a-label-starting-with-m"),
        pytest.param("32,30 viewers", id="two-decimals"),
        pytest.param("1,234.5", id="mixed-separators"),
        pytest.param("1.234,567", id="mixed-grouping-separators"),
        pytest.param("12,34", id="not-a-thousands-group"),
        pytest.param("0.500", id="leading-zero-group"),
        pytest.param("menonton penonton viewers", id="labels-without-a-number"),
        pytest.param("1,234mmenonton", id="doubled-m-after-a-grouped-number"),
        pytest.param("1.234Mpenonton", id="three-decimals-glued-to-a-label"),
        pytest.param("0.500mmenonton", id="leading-zero-three-decimals-glued-to-a-label"),
    ],
)
def test_a_count_whose_size_cannot_be_known_gives_no_reading(text):
    """No number is better than one that may be off by 1,000x: missing reads are held back by the filters."""
    assert list(_extract_numbers(text)) == []


# --- viewer labels: the contract approved after Phase 2C.1 ---------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("45menonton", [45]),
        ("45 menonton", [45]),
        ("5Kpenonton", [5000]),
        ("5K penonton", [5000]),
        ("1.2Kwatching", [1200]),
        ("850rbpenonton", [850_000]),
        ("5Mmenonton", [5_000_000]),
        ("1,234 menonton", [1234]),
        ("2 jt penonton", [2_000_000]),
        ("1200 viewers", [1200]),
        ("1200viewers", [1200]),
        ("1viewer", [1]),
        ("45MENONTON", [45]),
        ("45Menonton", [45]),
        ("5kPENONTON", [5000]),
        ("5KViewers", [5000]),
        ("5M menonton", [5_000_000]),
        ("5 Mpenonton", [5_000_000]),
        ("1,2Kwatching", [1200]),
        ("1.2 Kwatching", [1200]),
        ("45sedangmenonton", [45]),
        ("5Ksedang menonton", [5000]),
        ("5Ksedangmenonton", [5000]),
        ("1.2Kwatchingnow", [1200]),
        ("5Kwatching now", [5000]),
        ("45menonton.", [45]),
        ("45menonton 5Kpenonton", [45, 5000]),
        ("1.5 45menonton 1,5", [45]),
        ("1.234", [1234]),
        ("1,234", [1234]),
        ("1.234.567 penonton", [1_234_567]),
    ],
)
def test_viewer_labels_are_not_mistaken_for_multipliers(text, expected):
    assert list(_extract_numbers(text)) == expected
