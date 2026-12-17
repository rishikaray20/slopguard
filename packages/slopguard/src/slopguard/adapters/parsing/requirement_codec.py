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
        encoded: dict[str, str | None] = {
            "kind": "registry",
            "ecosystem": str(requirement.name.ecosystem),
            "name": requirement.name.value,
            "spec": str(requirement.spec) if requirement.spec else None,
            "source": requirement.source.value,
        }
        if requirement.extras:  # only when present: older records stay byte-identical
            encoded["extras"] = ",".join(requirement.extras)
        if requirement.marker:
            encoded["marker"] = requirement.marker
        return encoded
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
        spec, extras, marker = data.get("spec"), data.get("extras"), data.get("marker")
        return PackageRef(
            name,
            VersionSpec(spec) if isinstance(spec, str) else None,
            source,
            tuple(extras.split(",")) if isinstance(extras, str) and extras else (),
            marker if isinstance(marker, str) else None,
        )
    kind = DirectKind(_text(data, "kind"))
    return DirectReference(ecosystem, kind, _text(data, "target"), source, name)
