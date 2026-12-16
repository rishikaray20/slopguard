"""Neutralise untrusted text before it reaches a terminal, log, SARIF or Markdown file.

Registry metadata and model output are attacker-controllable. ANSI escape sequences can
rewrite terminal output, bidirectional overrides can disguise text (Trojan Source), and
control characters can forge log lines.
"""

import re
import unicodedata

_ANSI = re.compile(
    r"""
    \x1b\[[0-?]*[ -/]*[@-~]             # CSI sequences
    | \x1b\][^\x07\x1b]*(?:\x07|\x1b\\)  # OSC sequences (terminated by BEL or ST)
    | \x1b[PX^_][^\x1b]*\x1b\\           # DCS / SOS / PM / APC strings
    | \x1b[@-Z\\-_]                      # two-character escapes
    """,
    re.VERBOSE,
)
# Every format character (Cf: zero-width, bidi controls including U+061C, Unicode tags
# U+E0001-E007F, interlinear annotations, U+180E), controls, surrogates, private-use and
# unassigned code points, and line/paragraph separators are stripped by category. These
# letters render as blank space and are listed by hand (Hangul fillers).
_UNSAFE_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})
_INVISIBLE = frozenset(chr(code) for code in (0x115F, 0x1160, 0x3164, 0xFFA0))
_KEEP_MULTILINE = frozenset("\n\t")
DEFAULT_MAX_LENGTH = 2000


def _is_unsafe(char: str, keep: frozenset[str]) -> bool:
    if char in keep:
        return False
    return char in _INVISIBLE or unicodedata.category(char) in _UNSAFE_CATEGORIES


def _clean(text: str, keep: frozenset[str], max_length: int) -> str:
    if text.isascii() and text.isprintable():
        # Fast path: printable ASCII cannot hold escapes, controls, bidi or zero-width characters.
        return text if len(text) <= max_length else text[: max_length - 1] + "…"
    without_escapes = _ANSI.sub("", text)
    cleaned = "".join(c for c in without_escapes if not _is_unsafe(c, keep))
    if len(cleaned) > max_length:
        return cleaned[: max_length - 1] + "…"
    return cleaned


def sanitize_line(text: str, max_length: int = DEFAULT_MAX_LENGTH) -> str:
    """Return a single line with escapes, controls and invisible characters removed."""
    return _clean(text, frozenset(), max_length)


def sanitize_block(text: str, max_length: int = DEFAULT_MAX_LENGTH) -> str:
    """Like :func:`sanitize_line` but keeps newlines and tabs."""
    return _clean(text, _KEEP_MULTILINE, max_length)


def has_unsafe_characters(text: str) -> bool:
    """Return True when ``text`` contains anything :func:`sanitize_line` would strip."""
    return sanitize_line(text, max_length=len(text) + 1) != text
