"""Explicit JSON form of Requirement values (logs, results store). Never pickle."""

from collections.abc import Mapping

from slopguard.domain.errors import DomainError
from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.package import (
    DirectKind,
    DirectReference,
    PackageRef,
    Requirement,
    Source,
    VersionSpec,
)


def encode_requirement(requirement: Requirement) -> dict[str, str | None]:
    if isinstance(requirement, PackageRef):
        return {
            "kind": "registry",
            "ecosystem": str(requirement.name.ecosystem),
            "name": requirement.name.value,
            "spec": str(requirement.spec) if requirement.spec else None,
            "source": requirement.source.value,
        }
    return {
        "kind": requirement.kind.value,
        "ecosystem": str(requirement.ecosystem),
        "name": requirement.name.value if requirement.name else None,
        "target": requirement.target,
        "source": requirement.source.value,
    }


def _text(data: Mapping[str, object], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        msg = f"requirement field {key!r} missing"
        raise DomainError(msg)
    return value


def decode_requirement(data: Mapping[str, object]) -> Requirement:
    ecosystem = EcosystemId(_text(data, "ecosystem"))
    source = Source(_text(data, "source"))
    raw_name = data.get("name")
    name = PackageName(ecosystem, raw_name) if isinstance(raw_name, str) else None
    if data.get("kind") == "registry":
        if name is None:
            msg = "registry requirement without a name"
            raise DomainError(msg)
        spec = data.get("spec")
        return PackageRef(name, VersionSpec(spec) if isinstance(spec, str) else None, source)
    kind = DirectKind(_text(data, "kind"))
    return DirectReference(ecosystem, kind, _text(data, "target"), source, name)
