from hypothesis import given
from hypothesis import strategies as st

from slopguard.domain.text import has_unsafe_characters, sanitize_block, sanitize_line


@given(st.text(max_size=300))
def test_sanitized_lines_contain_no_escape_or_control(text: str) -> None:
    clean = sanitize_line(text)
    assert "\x1b" not in clean
    assert "\n" not in clean
    assert not has_unsafe_characters(clean)


@given(st.text(max_size=300))
def test_sanitize_is_idempotent(text: str) -> None:
    once = sanitize_line(text)
    assert sanitize_line(once) == once


@given(st.text(max_size=300), st.integers(min_value=2, max_value=50))
def test_sanitize_respects_max_length(text: str, limit: int) -> None:
    assert len(sanitize_line(text, limit)) <= limit


@given(st.text(alphabet="abc\n\t", max_size=40))
def test_block_keeps_newlines_and_tabs(text: str) -> None:
    assert sanitize_block(text) == text


def test_known_attacks_are_neutralised() -> None:
    assert sanitize_line("\x1b[31mred\x1b[0m") == "red"
    assert sanitize_line("a\x1b]8;;http://evil\x07link\x1b]8;;\x07b") == "alinkb"
    assert sanitize_line("abc\N{RIGHT-TO-LEFT OVERRIDE}dcba") == "abcdcba"
    assert sanitize_line("line1\r\nFAKE LOG") == "line1FAKE LOG"


INVISIBLE = [
    chr(code)
    for code in (
        0x061C,  # ARABIC LETTER MARK (Trojan Source bidi control)
        0x180E,  # MONGOLIAN VOWEL SEPARATOR
        0xFFF9, 0xFFFA, 0xFFFB,  # interlinear annotation controls
        0xE0001, 0xE0041, 0xE007F,  # Unicode tags (invisible prompt injection)
        0x2066, 0x202E, 0x200B, 0x200D, 0xFEFF, 0x00AD,  # bidi, zero-width, soft hyphen
        0x2028, 0x2029, 0x3164, 0xFFFE,  # separators, Hangul filler, noncharacter
    )
]  # fmt: skip


def test_every_invisible_or_format_character_is_removed() -> None:
    for char in INVISIBLE:
        assert sanitize_line(f"a{char}b") == "ab", f"U+{ord(char):04X} survived"
        assert has_unsafe_characters(char)


@given(st.text(alphabet=st.characters(categories=["Cf", "Cc", "Co", "Zl", "Zp"]), max_size=40))
def test_format_and_control_categories_never_survive(text: str) -> None:
    assert sanitize_line(text) == ""


def test_ordinary_unicode_is_kept() -> None:
    kept = "na" + chr(0xEF) + "ve caf" + chr(0xE9) + " " + chr(0x65E5) + chr(0x672C)
    assert sanitize_line(kept) == kept
