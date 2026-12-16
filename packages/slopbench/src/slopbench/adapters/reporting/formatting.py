"""Number and text formatting shared by the Markdown and LaTeX renderers."""

import re

from slopbench.ports.report import EstimateDoc, ReportDoc
from slopguard.domain.text import sanitize_line

MISSING = "n/a"
_LATEX_SPECIAL = {
    "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&", "#": r"\#",
    "^": r"\^{}", "_": r"\_", "%": r"\%", "~": r"\textasciitilde{}",
}  # fmt: skip
_COORD = re.compile(r"[^A-Za-z0-9.-]")


def percent(value: float | None, *, latex: bool) -> str:
    if value is None:
        return MISSING
    return f"{100 * value:.1f}" + ("\\%" if latex else "%")


def interval(e: EstimateDoc, *, latex: bool) -> str:
    if e["low"] is None or e["high"] is None:
        return MISSING
    return f"[{percent(e['low'], latex=latex)}, {percent(e['high'], latex=latex)}]"


def with_interval(e: EstimateDoc, *, latex: bool) -> str:
    value = percent(e["value"], latex=latex)
    return value if e["value"] is None else f"{value} {interval(e, latex=latex)}"


def plain(value: float | None, digits: int = 3) -> str:
    return MISSING if value is None else f"{value:.{digits}f}"


def p_value(value: float | None) -> str:
    if value is None:
        return MISSING
    return "<0.001" if value < 0.001 else f"{value:.3f}"  # noqa: PLR2004 - display cutoff


def latex_text(text: str) -> str:
    """Escape untrusted text (model tags, mode ids) for LaTeX after sanitising it."""
    return "".join(_LATEX_SPECIAL.get(ch, ch) for ch in sanitize_line(text, 120))


def coordinate(text: str) -> str:
    """Return a pgfplots symbolic coordinate made of safe characters only."""
    return _COORD.sub("-", sanitize_line(text, 60))


def data_note(doc: ReportDoc) -> str:
    if doc["meta"]["synthetic"]:
        return "SYNTHETIC: every number here comes from fakes (fake agent and/or fake registry)."
    return "Live campaign data."
