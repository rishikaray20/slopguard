"""uv settings that change what uv resolves, builds or fetches (bypass review round 1, re-check).

The uv resolver runs ``uv pip compile --no-config`` in an empty directory, so no ``uv.toml`` or
``[tool.uv]`` setting reaches it, while the real ``uv pip install`` and ``uv add`` apply them.
A setting that would make uv pick other versions, add or drop dependencies, build from source
or take a package from a git, URL or local source is UNCHECKED (the install stops, exit 3); a
proxy, an insecure host or the PyTorch index is a package SOURCE, like an index URL. Settings
that only change output, caching, the target environment or the interface stay allowed, as
does a value equal to uv's documented default. docs/verification/option-tables.md ("Bypass
review round 1, re-check") lists every key and why.
"""

from collections.abc import Iterator, Mapping

from slopguard.ports.parsing import IssueKind

# Top level of uv.toml and [tool.uv]; the same names under [pip] (uv pip commands).
_UNSEEN = frozenset(
    {
        "no-binary", "no-binary-package",  # forced source builds (the resolver uses --no-build)
        "constraint-dependencies", "override-dependencies", "exclude-dependencies",
        "build-constraint-dependencies", "extra-build-dependencies", "dependency-metadata",
        "prerelease", "prerelease-package", "resolution", "exclude-newer",
        "exclude-newer-package", "fork-strategy", "index-strategy",
    }
)  # fmt: skip
# [pip] only: the resolver is asked for this interpreter's platform, and a group may name a
# pyproject.toml the fast parse never reads.
_PIP_UNSEEN = _UNSEEN | {"python-version", "python-platform", "group"}
_SOURCES = frozenset(
    {"http-proxy", "https-proxy", "proxy-index", "allow-insecure-host", "torch-backend"}
)
_DEFAULTS: Mapping[str, object] = {
    "prerelease": "if-necessary",
    "resolution": "highest",
    "fork-strategy": "requires-python",
    "index-strategy": "first-index",
}
_NEUTRAL: tuple[object, ...] = (False, None, "", [], {}, [":none:"])
# [tool.uv.sources] entries that take a package from elsewhere than an index. A workspace
# member is the project's own code and stays allowed (a known limit, ADR 0008 amendment 3).
_NOT_INDEX = frozenset({"git", "url", "path"})


def _changes(key: str, value: object) -> bool:
    return value not in _NEUTRAL and _DEFAULTS.get(key) != value


def _kinds(table: Mapping[str, object], unseen: frozenset[str]) -> Iterator[IssueKind]:
    for name, value in table.items():
        key = name.lower().replace("_", "-")  # uv knows kebab-case only; fail closed
        if key in unseen and _changes(key, value):
            yield IssueKind.UNCHECKED
        elif key in _SOURCES and _changes(key, value):
            yield IssueKind.SOURCE


def _direct_sources(sources: object) -> bool:
    """Tell whether ``[tool.uv.sources]`` takes a package from git, a URL or a path."""
    if not isinstance(sources, dict):
        return True  # unreadable: not what uv would read
    entries = [e for v in sources.values() for e in (v if isinstance(v, list) else [v])]
    return any(not isinstance(e, dict) or not _NOT_INDEX.isdisjoint(e) for e in entries)


def uv_settings_kind(table: object) -> IssueKind | None:
    """Return the issue a uv settings table raises (UNCHECKED first), or None."""
    if not isinstance(table, dict):
        return None
    pip = table.get("pip")
    kinds = {*_kinds(table, _UNSEEN), *(_kinds(pip, _PIP_UNSEEN) if isinstance(pip, dict) else ())}
    if "sources" in table and _direct_sources(table["sources"]):
        kinds.add(IssueKind.UNCHECKED)
    if IssueKind.UNCHECKED in kinds:
        return IssueKind.UNCHECKED
    return IssueKind.SOURCE if kinds else None
