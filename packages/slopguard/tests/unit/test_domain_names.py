import pytest

from slopguard.domain.ecosystem import (
    EcosystemRegistry,
    NpmEcosystem,
    PyPIEcosystem,
    builtin_ecosystems,
)
from slopguard.domain.errors import DomainError, InvalidPackageNameError, UnknownEcosystemError
from slopguard.domain.names import NPM, PYPI, EcosystemId, PackageName


def test_pypi_names_normalise_per_pep503() -> None:
    assert PyPIEcosystem().name("Foo.Bar__baz").value == "foo-bar-baz"


@pytest.mark.parametrize("raw", ["", "-lead", "trail-", "with space", "a" * 215, "é"])
def test_pypi_rejects_invalid_names(raw: str) -> None:
    with pytest.raises(InvalidPackageNameError):
        PyPIEcosystem().name(raw)


def test_npm_keeps_case_for_legacy_names() -> None:
    assert NpmEcosystem().name("JSONStream").value == "JSONStream"


@pytest.mark.parametrize(
    "raw", ["", "node_modules", "@scope", "@scope/", "@/x", "_under", ".dot", "a b", "@a/b/c"]
)
def test_npm_rejects_invalid_names(raw: str) -> None:
    assert not NpmEcosystem().is_valid(raw)


def test_npm_scope_rules_apply_to_both_parts() -> None:
    assert NpmEcosystem().is_valid("@types/node")
    assert not NpmEcosystem().is_valid("@ty pes/node")


def test_registry_lookup_and_unknown() -> None:
    registry = EcosystemRegistry(builtin_ecosystems())
    assert registry.by_text("npm").id == NPM
    assert {e.id for e in registry} == {PYPI, NPM}
    with pytest.raises(UnknownEcosystemError):
        registry.get(EcosystemId("cargo"))


def test_ecosystem_id_validation_and_str() -> None:
    assert str(EcosystemId("pypi")) == "pypi"
    with pytest.raises(DomainError):
        EcosystemId("PyPI")


def test_package_name_str_and_encoding() -> None:
    name = PackageName(NPM, "@scope/pkg")
    assert str(name) == "npm:@scope/pkg"
    assert name.url_component() == "@scope%2Fpkg"
    assert not PackageName(PYPI, "requests").is_scoped


def test_osv_names() -> None:
    assert PyPIEcosystem().osv_name == "PyPI"
    assert NpmEcosystem().osv_name == "npm"
