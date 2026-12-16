"""Neutralise untrusted text before it reaches a terminal, log, SARIF or Markdown file.

Registry metadata and model output are attacker-controllable. ANSI escape sequences can
rewrite terminal output, bidirectional overrides can disguise text (Trojan Source), and
control characters can forge log lines.
"""

import re
import unicodedata
from collections.abc import Iterable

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
# code points render as nothing or blank space and are listed by hand: Hangul fillers,
# variation selectors (Mn), the combining grapheme joiner, Mongolian free variation
# selectors, Khmer inherent vowels, the braille blank and the object replacement character.
_UNSAFE_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})
_INVISIBLE_RANGES = (
    (0x115F, 0x1160), (0x3164, 0x3164), (0xFFA0, 0xFFA0), (0xFE00, 0xFE0F),
    (0xE0100, 0xE01EF), (0x034F, 0x034F), (0x180B, 0x180D), (0x180F, 0x180F),
    (0x17B4, 0x17B5), (0x2800, 0x2800), (0xFFFC, 0xFFFC),
)  # fmt: skip
_INVISIBLE = frozenset(chr(c) for low, high in _INVISIBLE_RANGES for c in range(low, high + 1))
# Variation selectors are stripped for display but are legitimate in text (emoji presentation,
# e.g. a folder named with a heart emoji), so validation does not reject them.
_VARIATION = frozenset(
    chr(c) for low, high in ((0xFE00, 0xFE0F), (0xE0100, 0xE01EF)) for c in range(low, high + 1)
)
_COMBINING = frozenset({"Mn", "Me"})
# Cantillated Hebrew, Quranic Arabic and Tibetan stacks reach 4-6 marks on one letter; zalgo
# floods use dozens. Display keeps at most this many in a row; validation ignores the cap.
MAX_COMBINING_RUN = 8
_KEEP_MULTILINE = frozenset("\n\t")
DEFAULT_MAX_LENGTH = 2000


def _is_unsafe(char: str, keep: frozenset[str]) -> bool:
    if char in keep:
        return False
    return char in _INVISIBLE or unicodedata.category(char) in _UNSAFE_CATEGORIES


def _cap_combining(chars: Iterable[str]) -> str:
    """Keep at most MAX_COMBINING_RUN combining marks in a row; drop the rest."""
    kept: list[str] = []
    run = 0
    for char in chars:
        run = run + 1 if unicodedata.category(char) in _COMBINING else 0
        if run <= MAX_COMBINING_RUN:
            kept.append(char)
    return "".join(kept)


def _clean(text: str, keep: frozenset[str], max_length: int) -> str:
    if text.isascii() and text.isprintable():
        # Fast path: printable ASCII cannot hold escapes, controls, bidi or zero-width characters.
        return text if len(text) <= max_length else text[: max_length - 1] + "…"
    without_escapes = _ANSI.sub("", text)
    cleaned = _cap_combining(c for c in without_escapes if not _is_unsafe(c, keep))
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
    """Return True for escapes, controls, bidi/format and blank-rendering characters.

    This is the validator for argv requirements, paths and versions. It is narrower than what
    :func:`sanitize_line` strips for display: variation selectors and long combining runs are
    allowed here.
    """
    if text.isascii() and text.isprintable():
        return False
    if _ANSI.search(text):
        return True
    return any(_is_unsafe(c, frozenset()) and c not in _VARIATION for c in text)
