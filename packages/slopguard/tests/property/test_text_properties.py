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
