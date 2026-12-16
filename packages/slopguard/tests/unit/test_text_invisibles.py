"""Second review round: invisible characters outside category Cf, and combining floods."""

import pytest

from slopguard.domain.text import MAX_COMBINING_RUN, has_unsafe_characters, sanitize_line

HIDDEN = [
    0xFE0F,
    0xFE00,
    0xE0100,
    0xE01EF,
    0x034F,
    0x180B,
    0x180D,
    0x180F,
    0x17B4,
    0x17B5,
    0x2800,
    0xFFFC,
]


VARIATION = {0xFE0F, 0xFE00, 0xE0100, 0xE01EF}


@pytest.mark.parametrize("code", HIDDEN, ids=hex)
def test_invisible_code_points_are_stripped(code: int) -> None:
    text = "req" + chr(code) + "uests"
    assert sanitize_line(text) == "requests"
    # variation selectors are display noise but legitimate input (emoji presentation)
    assert has_unsafe_characters(text) is (code not in VARIATION)


def test_an_emoji_path_is_valid_input() -> None:
    assert not has_unsafe_characters("./my" + chr(0x2764) + chr(0xFE0F) + "pkg")


def test_real_scripts_keep_their_marks() -> None:
    shin = chr(0x05E9) + "".join(map(chr, (0x05BC, 0x05C1, 0x05B8, 0x05A3)))  # 4 marks
    assert sanitize_line(shin) == shin
    assert not has_unsafe_characters(shin)
    assert has_unsafe_characters("a" + chr(0x202E) + "b")  # bidi override still rejected


def test_combining_floods_are_capped_but_accents_survive() -> None:
    accented = "caf" + "e" + chr(0x0301)
    assert sanitize_line(accented) == accented
    flood = "a" + chr(0x0336) * 30 + "b"
    assert not has_unsafe_characters(flood)  # displayed capped, not an input error
    assert sanitize_line(flood) == "a" + chr(0x0336) * MAX_COMBINING_RUN + "b"
