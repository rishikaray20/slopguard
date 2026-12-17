"""The specs an npm package.json asks npm to install: dependency sections and ``overrides``.

npm applies ``overrides`` to the whole tree (arborist ``override-set.js``, ``edge.js``): a
value replaces the spec of every package of that name, so ``{"express": "file:vendor/a"}``
installs a folder where the dependencies say express. Objects nest; a key is ``name`` or
``name@spec`` (npm-package-arg); ``"."`` in an object is the package itself, and an object
without one overrides with the key's own spec. A value ``$name`` copies a dependency's spec,
which is read where that dependency is declared.
"""

from collections.abc import Iterator, Mapping

DEPENDENCY_KEYS = (
    "dependencies",
    "devDependencies",
    "optionalDependencies",
    "peerDependencies",
)
MAX_OVERRIDE_DEPTH = 32
UNREADABLE_OVERRIDE = "npm override that slopguard cannot read"

# (name, spec) for a spec to read; (None, reason) for an entry that cannot be read.
type Declared = tuple[str, str] | tuple[None, str]


def _split_key(key: str) -> tuple[str, str | None]:
    """Split ``name@spec`` as npm-package-arg does (the ``@`` of a scope is not a separator)."""
    at = key.find("@", 1)
    return (key, None) if at < 0 else (key[:at], key[at + 1 :])


def dependency_specs(data: Mapping[str, object]) -> Iterator[tuple[str, str]]:
    """Yield ``(name, spec)`` from the dependency sections (string specs only)."""
    for key in DEPENDENCY_KEYS:
        section = data.get(key)
        if isinstance(section, dict):
            yield from ((str(n), s) for n, s in section.items() if isinstance(s, str))


def override_specs(data: Mapping[str, object]) -> Iterator[Declared]:
    """Yield every spec ``overrides`` can install, or why an entry cannot be read."""
    overrides = data.get("overrides")
    if overrides is None:
        return
    if not isinstance(overrides, dict):
        yield None, UNREADABLE_OVERRIDE
        return
    yield from _children(overrides, 1)


def _children(overrides: dict[object, object], depth: int) -> Iterator[Declared]:
    if depth > MAX_OVERRIDE_DEPTH:
        yield None, UNREADABLE_OVERRIDE
        return
    for key, value in overrides.items():
        if key != ".":
            yield from _override(str(key), value, depth)


def _override(key: str, value: object, depth: int) -> Iterator[Declared]:
    """One ``key: value`` pair; the key's own spec counts too (it selects or replaces)."""
    name, key_spec = _split_key(key)
    if not name:
        yield None, UNREADABLE_OVERRIDE
        return
    if key_spec:
        yield name, key_spec
    if isinstance(value, dict):
        yield from _value(name, value.get("."))
        yield from _children(value, depth + 1)
    else:
        yield from _value(name, value)


def _value(name: str, value: object) -> Iterator[Declared]:
    if value is None or (isinstance(value, str) and value.startswith("$")):
        return
    if not isinstance(value, str):
        yield None, UNREADABLE_OVERRIDE
    elif value:
        yield name, value
