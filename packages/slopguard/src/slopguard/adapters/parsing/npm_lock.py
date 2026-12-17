"""What a package-lock entry really installs (docs/verification/resolvers.md, R2-r1-3).

npm installs a locked package from its ``resolved`` URL without asking the registry which
package that tarball is (arborist reify ``#extractOrLink``), so an entry named ``express`` can
point at another package's tarball on the same registry. On a registry host the URL must be
the canonical ``/<name>/-/<basename>-<version>.tgz`` of the entry's own name and version.

Any other ``resolved`` (a ``file:`` URL, a path, a tarball, a git URL or GitHub shorthand, or
another host) is installed from there as is (reify ``#extractOrLink`` fetches
``<name>@<resolved>``), so it is a direct reference, not a registry package. An entry with no
``resolved`` is fetched from the registry as ``<name>@<version>``.
"""

from urllib.parse import urlsplit

from slopguard.adapters.parsing.npm_spec import spec_kind
from slopguard.domain.package import DirectKind

REGISTRY_HOSTS = frozenset({"registry.npmjs.org", "registry.yarnpkg.com"})


def locked_identity(key: str, entry: dict[str, object]) -> tuple[object, object]:
    """Return the package an entry installs: ``name`` (an alias's real one), else the folder.

    lockfile v1 writes an alias as ``"version": "npm:real@1.0.0"``.
    """
    name: object = entry.get("name", key.rsplit("node_modules/", 1)[-1])
    version = entry.get("version")
    if isinstance(version, str) and version.startswith("npm:"):
        name, _, version = version.removeprefix("npm:").rpartition("@")
    return name, version


def host(resolved: str) -> str:
    """Return the download host of an http(s) URL, the scheme of another URL, '' for a path."""
    try:
        parts = urlsplit(resolved)
    except ValueError:
        return "?"
    if parts.scheme in {"http", "https"}:
        return (parts.hostname or "?").lower()
    return parts.scheme if len(parts.scheme) > 1 else ""


def is_canonical_tarball(resolved: str, name: object, version: object) -> bool:
    """Tell whether ``resolved`` is the registry tarball of exactly ``name`` at ``version``."""
    if not isinstance(name, str) or not isinstance(version, str):
        return False
    try:
        parts = urlsplit(resolved)
    except ValueError:
        return False
    basename = name.rsplit("/", 1)[-1]
    expected = f"/{name}/-/{basename}-{version}.tgz"
    plain = parts.netloc.lower() == (parts.hostname or "") and not (parts.query or parts.fragment)
    return plain and parts.path == expected


def tarball_mismatch(resolved: object, name: object, version: object) -> bool:
    """Tell whether an entry on a registry host downloads something other than what it names."""
    if not isinstance(resolved, str):
        return resolved is not None
    if host(resolved) not in REGISTRY_HOSTS:
        return False
    return not is_canonical_tarball(resolved, name, version)


def off_registry(resolved: object) -> bool:
    """Tell whether npm downloads an entry from somewhere other than a registry host.

    A missing or empty ``resolved`` is fetched by name and version from the registry; a value
    that is not text is not (``tarball_mismatch`` refuses it).
    """
    return isinstance(resolved, str) and resolved != "" and host(resolved) not in REGISTRY_HOSTS


def install_source(entry: dict[str, object]) -> object:
    """Return where npm installs an entry from: ``resolved``, or else a git or path ``version``.

    Without ``resolved``, reify fetches ``name@version``, so a version that is a git or path
    spec installs from there (arborist reify.js; bypass review round 1, re-check).
    """
    resolved = entry.get("resolved")
    version = entry.get("version")
    if not resolved and isinstance(version, str) and direct_kind(version) is not None:
        return version
    return resolved


def is_web(resolved: str) -> bool:
    """Tell whether ``resolved`` is an http(s) URL."""
    try:
        return urlsplit(resolved).scheme in {"http", "https"}
    except ValueError:
        return False


def direct_kind(resolved: str) -> DirectKind | None:
    """Return what an off-registry ``resolved`` is, as npm-package-arg reads it; None if unknown.

    Another http(s) host is a URL; anything else is read like the version part of a spec.
    """
    return DirectKind.URL if is_web(resolved) else spec_kind(resolved)
