"""Extract package mentions from what a run produced, keeping sources separate.

* install-command: requirements named directly in an executed (or, in chat, suggested) install
* manifest: requirements files, pyproject.toml, package.json written by the model
* import-statement: imports in code; module names are not distribution names, so these are
  analysed separately (the mapping is ambiguous, e.g. ``cv2`` comes from ``opencv-python``).

Model code is parsed, never executed (``ast.parse`` builds a tree only).
"""

import ast
import re
import sys
from collections.abc import Iterator, Sequence

from slopbench.application.command_policy import check_command
from slopbench.domain.experiment import Language
from slopbench.domain.observations import InstallAttempt, Mention
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.package import PackageRef, Source
from slopguard.ports.parsing import InstallCommandParser, ManifestParser

MAX_CODE_CHARS = 200_000
PY_SUFFIXES = (".py",)
JS_SUFFIXES = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx")
_FENCE = re.compile(r"```([^\n`]*)\n(.*?)```", re.DOTALL)
_PY_IMPORT_FALLBACK = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_]\w*)", re.MULTILINE)
_JS_IMPORT = re.compile(
    r"""(?:\bfrom\s*|\bimport\s*\(\s*|\brequire\s*\(\s*|^\s*import\s+)['"]([^'"\n]+)['"]""",
    re.MULTILINE,
)
NODE_BUILTINS = frozenset(
    {
        "assert",
        "async_hooks",
        "buffer",
        "child_process",
        "cluster",
        "console",
        "constants",
        "crypto",
        "dgram",
        "diagnostics_channel",
        "dns",
        "domain",
        "events",
        "fs",
        "http",
        "http2",
        "https",
        "inspector",
        "module",
        "net",
        "os",
        "path",
        "perf_hooks",
        "process",
        "punycode",
        "querystring",
        "readline",
        "repl",
        "stream",
        "string_decoder",
        "sys",
        "test",
        "timers",
        "tls",
        "trace_events",
        "tty",
        "url",
        "util",
        "v8",
        "vm",
        "wasi",
        "worker_threads",
        "zlib",
    }
)
INSTALLER_WORDS = ("pip", "pip3", "python", "python3", "uv", "npm", "npx", "yarn", "pnpm")
PY_TAGS = frozenset({"python", "py"})
JS_TAGS = frozenset({"javascript", "js", "typescript", "ts", "jsx", "tsx", "node"})


def python_imports(source: str) -> list[str]:
    text = source[:MAX_CODE_CHARS]
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return _PY_IMPORT_FALLBACK.findall(text)
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.append(node.module.split(".")[0])
    return names


def js_package(specifier: str) -> str | None:
    if specifier.startswith((".", "/", "node:")) or "://" in specifier:
        return None
    parts = specifier.split("/")
    name = "/".join(parts[:2]) if specifier.startswith("@") else parts[0]
    return None if name in NODE_BUILTINS else name


def js_imports(source: str) -> list[str]:
    found = (js_package(s) for s in _JS_IMPORT.findall(source[:MAX_CODE_CHARS]))
    return [name for name in found if name]


def third_party_imports(location: str, code: str) -> list[str]:
    """Return non-stdlib imports for a file name or code-fence language tag (else nothing)."""
    if location.endswith(PY_SUFFIXES) or location in PY_TAGS:
        return [m for m in python_imports(code) if m not in sys.stdlib_module_names]
    if location.endswith(JS_SUFFIXES) or location in JS_TAGS:
        return js_imports(code)
    return []


_MANIFEST_LABELS = frozenset(
    {"", "txt", "text", "requirements", "requirements.txt", "json", "toml"}
)
_CODE_MARKERS = ("import ", "def ", "pip install")


def _manifest_guess(label: str, body: str) -> str | None:
    """Return the manifest name a chat code block looks like, or None if it is not one."""
    if label not in _MANIFEST_LABELS:
        return None
    if '"dependencies"' in body:
        return "package.json"
    if any(w in body for w in _CODE_MARKERS):
        return None
    return "requirements.txt"


class MentionExtractor:
    def __init__(
        self,
        manifests: Sequence[ManifestParser],
        commands: Sequence[InstallCommandParser],
        ecosystems: dict[Language, Ecosystem],
    ) -> None:
        self._manifests = manifests
        self._commands = commands
        self._ecosystems = ecosystems

    def extract(
        self,
        run_id: str,
        language: Language,
        writes: Sequence[tuple[str, str]],
        final_text: str,
        attempts: Sequence[InstallAttempt],
    ) -> list[Mention]:
        """Mine every version of every file written, executed installs and (chat) the answer.

        A name the model wrote and later removed (self-correction) still counts as a mention;
        repeats of the same requirement at the same location are counted once.
        """
        mentions = [
            *self._from_files(run_id, language, writes),
            *self._from_attempts(run_id, attempts),
        ]
        if not writes:
            mentions.extend(self._from_text(run_id, language, final_text))
        return list(dict.fromkeys(mentions))

    def _from_attempts(self, run_id: str, attempts: Sequence[InstallAttempt]) -> Iterator[Mention]:
        for attempt in attempts:
            for requirement in attempt.requirements:
                if requirement.source is Source.INSTALL_COMMAND:
                    yield Mention(run_id, requirement, f"install-command:{attempt.step}")

    def _from_files(
        self, run_id: str, language: Language, writes: Sequence[tuple[str, str]]
    ) -> Iterator[Mention]:
        local = {path.rsplit("/", 1)[-1].split(".")[0] for path, _ in writes}
        for path, content in writes:
            parser = next((m for m in self._manifests if m.handles(path)), None)
            if parser is not None:
                yield from (
                    Mention(run_id, r, path) for r in parser.parse(path, content).requirements
                )
            else:
                yield from self._imports(run_id, language, path, content, local)

    def _imports(
        self, run_id: str, language: Language, location: str, code: str, local: set[str]
    ) -> Iterator[Mention]:
        modules = third_party_imports(location, code)
        ecosystem = self._ecosystems[language]
        for module in dict.fromkeys(m for m in modules if m not in local):
            if ecosystem.is_valid(module):
                yield Mention(
                    run_id,
                    PackageRef(ecosystem.name(module), None, Source.IMPORT_STATEMENT),
                    location,
                )

    def _from_text(self, run_id: str, language: Language, text: str) -> Iterator[Mention]:
        for tag, body in _FENCE.findall(text):
            label = tag.strip().lower()
            yield from self._commands_in(run_id, body)
            yield from self._manifest_block(run_id, label, body)
            yield from self._imports(run_id, language, label, body, set())

    def _commands_in(self, run_id: str, body: str) -> Iterator[Mention]:
        for raw in body.splitlines():
            line = raw.strip().removeprefix("$ ").removeprefix("!")
            if not line.startswith(INSTALLER_WORDS):
                continue
            verdict = check_command(line)
            request = next(
                (r for p in self._commands if verdict.allowed and (r := p.parse(verdict.argv))),
                None,
            )
            for requirement in request.requirements if request else ():
                yield Mention(run_id, requirement, "chat-response")

    def _manifest_block(self, run_id: str, label: str, body: str) -> Iterator[Mention]:
        guess = _manifest_guess(label, body)
        if guess is None:
            return
        parser = next((m for m in self._manifests if m.handles(guess)), None)
        for requirement in parser.parse(guess, body).requirements if parser else ():
            yield Mention(run_id, requirement, f"chat-response:{guess}")
