r"""The npm configuration that changes where packages come from (docs/verification/resolvers.md).

One list serves both the ``.npmrc`` scan of the fast parse and the resolver's check of
``npm config ls --json``. ``.npmrc`` files are read the way ini 6 and @npmcli/config 10 read
them: lines split on ``[\r\n]+``, keys and values trimmed (a BOM is whitespace to
JavaScript), quoted keys JSON-decoded, ``;``/``#`` comments cut, ``key[]`` arrays, and
``${VAR}`` / ``${VAR?}`` replaced from the environment in keys and values. A key that still
holds ``${`` after replacement could become any setting, so it counts as a source too.
"""

import json
import os
import re
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

SOURCE_KEYS = frozenset(
    {
        "registry", "proxy", "https-proxy", "http-proxy", "noproxy", "strict-ssl", "ca",
        "cafile", "cert", "key", "userconfig", "globalconfig", "cache", "offline",
        "prefer-offline",
    }
)  # fmt: skip
DEFAULT_REGISTRIES = frozenset({"https://registry.npmjs.org", "https://registry.yarnpkg.com"})
_UNSET = (None, False, "", "null", "false")
_LINE = re.compile(r"^\[([^\]]*)\]\s*$|^([^=]+)(=(.*))?$")
_ENV = re.compile(r"(?<!\\)(\\*)\$\{([^${}?]+)(\?)?\}")
# JavaScript's String.prototype.trim also removes these (and a BOM, U+FEFF).
_SPACE = " \t\n\v\f\r\u00a0\u1680\u2028\u2029\u202f\u205f\u3000\ufeff" + "".join(
    chr(c) for c in range(0x2000, 0x200B)
)

SECTION = "[section]"


def env_replace(text: str, env: Mapping[str, str]) -> str:
    """Replace ``${VAR}`` as env-replace.js does: unset, it stays; ``${VAR?}`` becomes ''."""

    def one(match: re.Match[str]) -> str:
        escapes, name, optional = match.group(1), match.group(2), match.group(3)
        if len(escapes) % 2:
            return match.group(0)[(len(escapes) + 1) // 2 :]
        value = env.get(name, "" if optional else f"${{{name}}}")
        return escapes[len(escapes) // 2 :] + value

    return _ENV.sub(one, text)


def _unescape(text: str) -> str:
    """Read an unquoted part as ini ``unsafe`` does: cut at the first unescaped ``;``/``#``."""
    out, escaped = [], False
    for char in text:
        if escaped:
            out.append(char if char in "\\;#" else "\\" + char)
            escaped = False
        elif char in ";#":
            break
        elif char == "\\":
            escaped = True
        else:
            out.append(char)
    return ("".join(out) + ("\\" if escaped else "")).strip(_SPACE)


def _unsafe(text: str) -> object:
    text = text.strip(_SPACE)
    if len(text) < 2 or text[0] not in "\"'" or text[-1] != text[0]:  # noqa: PLR2004
        return _unescape(text)
    inner = text[1:-1] if text[0] == "'" else text
    try:
        return json.loads(inner)
    except ValueError:
        return inner


def _value(raw: object, env: Mapping[str, str]) -> str | bool | None:
    """Decode a value: ini makes ``true``/``false``/``null`` JSON, npm replaces ``${VAR}``."""
    if raw is None or isinstance(raw, bool):
        return raw
    if raw in ("true", "false", "null"):
        return {"true": True, "false": False}.get(str(raw))
    return env_replace(raw, env) if isinstance(raw, str) else str(raw)


def _settings(match: re.Match[str], env: Mapping[str, str]) -> list[tuple[str, object]]:
    if match.group(1) is not None:
        # A [section] becomes a key holding an object (dotted names nest under the first part);
        # its value is never one of npm's defaults.
        name = env_replace(str(_unsafe(match.group(1))), env)
        return [(name, SECTION), (name.split(".", 1)[0], SECTION)]
    key = str(_unsafe(match.group(2)))
    if len(key) > 2:  # noqa: PLR2004  (ini: "key[]" appends to an array named "key")
        key = key.removesuffix("[]")
    value = _value(_unsafe(match.group(4)), env) if match.group(3) else True
    return [(env_replace(key, env), value)]


def npmrc_settings(text: str, env: Mapping[str, str]) -> Iterator[tuple[str, object]]:
    """Yield each ``(key, value)`` an ``.npmrc`` sets, as npm would read it."""
    for line in re.split(r"[\r\n]+", text):
        if not line.strip(_SPACE) or re.match(r"^\s*[;#]", line):
            continue
        if (match := _LINE.match(line)) is not None:
            yield from _settings(match, env)


def _same_path(value: object, default: str | None) -> bool:
    if default is None or not isinstance(value, str):
        return False
    return os.path.normcase(os.path.normpath(value)) == os.path.normcase(os.path.normpath(default))


def _registry_default(value: object, _: str | None) -> bool:
    return isinstance(value, str) and value.strip().rstrip("/") in DEFAULT_REGISTRIES


def _strict_ssl_default(value: object, _: str | None) -> bool:
    return value in (True, "true", "")  # "strict-ssl" alone, or empty, is true


def _off_default(value: object, _: str | None) -> bool:
    return value in (False, None, "false", "null")  # empty is true for a Boolean


def _unset(value: object, _: str | None) -> bool:
    return value in _UNSET


_DEFAULT: dict[str, Callable[[object, str | None], bool]] = {
    "registry": _registry_default,
    "strict-ssl": _strict_ssl_default,
    "offline": _off_default,
    "prefer-offline": _off_default,
    "userconfig": _same_path,
    "globalconfig": _same_path,
    "cache": _same_path,
}


def is_source_setting(key: str, value: object, defaults: Mapping[str, str] | None = None) -> bool:
    """Tell whether a setting can change where packages come from (``@s:registry`` included).

    ``defaults`` gives the default paths for userconfig, globalconfig and cache; without one,
    any value for them is a source (an ``.npmrc`` that sets them redirects npm).
    """
    if "${" in key:
        return True
    base = key.lower().rsplit(":", 1)[-1]
    if base not in SOURCE_KEYS:
        return False
    is_default, default = _DEFAULT.get(base, _unset), (defaults or {}).get(base)
    values = value if isinstance(value, list) else [value]
    return not all(is_default(v, default) for v in values)


def default_paths(
    config: Mapping[str, object], env: Mapping[str, str], home: Path | None = None
) -> dict[str, str]:
    """Return npm's own default paths (definitions.js, @npmcli/config ``loadDefaults``).

    The global config file defaults to ``<prefix>/etc/npmrc`` for whatever prefix is in effect.
    """
    user = Path(env.get("HOME") or home or Path.home())
    windows = os.name == "nt"
    cache_root = Path(env.get("LOCALAPPDATA") or user) if windows else user
    paths = {
        "userconfig": str(user / ".npmrc"),
        "cache": str(cache_root / ("npm-cache" if windows else ".npm")),
    }
    prefix = config.get("prefix")
    if isinstance(prefix, str) and prefix:
        paths["globalconfig"] = str(Path(prefix) / "etc" / "npmrc")
    return paths


def env_settings(env: Mapping[str, str]) -> Iterator[tuple[str, str, str]]:
    """Yield ``(variable, key, value)`` for ``npm_config_*`` as @npmcli/config ``loadEnv`` does."""
    for variable, value in env.items():
        if not variable.lower().startswith("npm_config_") or value == "":
            continue
        key = variable[len("npm_config_") :]
        if not key.startswith("//"):
            key = key[:1] + key[1:].replace("_", "-")
        yield variable, key.lower() if not key.startswith("//") else key, value
