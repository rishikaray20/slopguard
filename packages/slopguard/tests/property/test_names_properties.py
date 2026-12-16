"""Property-based tests for name normalisation and validation."""

import re

from hypothesis import given
from hypothesis import strategies as st

from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.errors import InvalidPackageNameError
from slopguard.domain.names import PackageName

PYPI = PyPIEcosystem()
NPM = NpmEcosystem()

pypi_names = st.from_regex(r"\A[A-Za-z0-9](?:[A-Za-z0-9._-]{0,40}[A-Za-z0-9])?\Z")
npm_parts = st.from_regex(r"\A[a-z0-9-][a-z0-9._-]{0,30}\Z")
hostile = st.text(min_size=1, max_size=60)


@given(pypi_names)
def test_pypi_normalisation_is_idempotent(raw: str) -> None:
    once = PYPI.normalise(raw)
    assert PYPI.normalise(once) == once


@given(pypi_names)
def test_pypi_normalised_names_are_pep503_canonical(raw: str) -> None:
    value = PYPI.name(raw).value
    assert value == value.lower()
    assert not re.search(r"[-_.]{2,}|[_.]", value)


@given(pypi_names, st.sampled_from(["-", "_", "."]))
def test_pypi_separator_variants_collide(raw: str, sep: str) -> None:
    variant = re.sub(r"[-_.]", sep, raw).upper()
    assert PYPI.name(variant) == PYPI.name(raw)


@given(npm_parts, npm_parts)
def test_npm_scoped_names_round_trip_and_encode_slash(scope: str, name: str) -> None:
    package = NPM.name(f"@{scope}/{name}")
    assert package.is_scoped
    assert package.url_component() == f"@{scope}%2F{name}"


@given(hostile)
def test_any_accepted_name_is_url_and_path_safe(raw: str) -> None:
    for ecosystem in (PYPI, NPM):
        if not ecosystem.is_valid(raw):
            continue
        value = ecosystem.name(raw).value
        assert "\\" not in value
        assert ".." not in value.split("/")
        assert all(c.isascii() and c.isprintable() for c in value)


@given(st.text(alphabet=st.characters(categories=["Cc"]), min_size=1, max_size=5), pypi_names)
def test_control_characters_are_always_rejected(controls: str, raw: str) -> None:
    for ecosystem in (PYPI, NPM):
        assert not ecosystem.is_valid(raw + controls)
        assert not ecosystem.is_valid(controls + raw)


@given(st.sampled_from(["../etc/passwd", "a/../b", "..", ".hidden", "/abs", "a\\b", "x y"]))
def test_path_traversal_shapes_are_rejected(raw: str) -> None:
    assert not PYPI.is_valid(raw)
    assert not NPM.is_valid(raw)


@given(hostile)
def test_package_name_constructor_never_accepts_unsafe_values(raw: str) -> None:
    try:
        name = PackageName(PYPI.id, raw)
    except InvalidPackageNameError:
        return
    assert re.fullmatch(r"(?:@[A-Za-z0-9._-]+/)?[A-Za-z0-9._-]+", name.value)
