from typing import TypeGuard

import pytest

from slopguard.adapters.commands.npm_command import NpmCommandParser
from slopguard.adapters.commands.options import OptionKind, Role, parse_options
from slopguard.adapters.commands.pip_command import PipCommandParser
from slopguard.adapters.commands.tables.pip import PIP_INSTALL
from slopguard.adapters.parsing.argv import program_name
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.names import NPM, PYPI
from slopguard.domain.package import DirectKind, DirectReference, PackageRef
from slopguard.ports.parsing import InstallRequest, IssueKind

PY, JS = PyPIEcosystem(), NpmEcosystem()
PIP = PipCommandParser(PY)
NPMP = NpmCommandParser(JS, PY)


def names(request: InstallRequest | None) -> list[str]:
    assert request is not None
    return [r.name.value for r in request.requirements if isinstance(r, PackageRef)]


def directs(request: InstallRequest | None) -> list[DirectKind]:
    assert request is not None
    return [r.kind for r in request.requirements if isinstance(r, DirectReference)]


@pytest.mark.parametrize(
    "argv",
    [
        ["pip", "install", "Requests[socks]>=2", "numpy"],
        ["pip3", "install", "-U", "requests", "numpy"],
        ["pip3.12", "install", "--no-deps", "requests", "numpy"],
        ["python", "-m", "pip", "install", "requests", "numpy"],
        ["C:\\Py\\python.exe", "-m", "pip", "install", "requests", "numpy"],
        ["uv", "pip", "install", "requests", "numpy"],
        ["uv", "add", "--dev", "requests", "numpy==2.*"],
        ["pip", "install", "requests; python_version>'3.8'", "numpy"],
    ],
)
def test_pip_variants(argv: list[str]) -> None:
    assert names(PIP.parse(argv)) == ["requests", "numpy"]


def _is_vcs(requirement: object) -> TypeGuard[DirectReference]:
    return isinstance(requirement, DirectReference) and requirement.kind is DirectKind.VCS


def test_pip_manifests_editables_urls_and_index_warning() -> None:
    request = PIP.parse(
        ["pip", "install", "-r", "requirements.txt", "-rdev.txt", "-e", ".", "-e",
         "git+https://u:tok@host/r.git#egg=pkg",  # pragma: allowlist secret
         "./local.whl", "https://h/x.tar.gz",
         "--index-url", "https://mirror.example/simple", "demo @ https://h/demo.zip"]
    )  # fmt: skip
    assert request is not None
    assert request.manifest_files == ("requirements.txt", "dev.txt")
    assert sorted(directs(request)) == sorted(
        [DirectKind.PATH, DirectKind.URL, DirectKind.URL, DirectKind.PATH, DirectKind.VCS]
    )
    vcs = [r for r in request.requirements if _is_vcs(r)]
    assert vcs[0].target == "git+https://***@host/r.git#egg=pkg"
    assert vcs[0].name is not None
    assert any(i.kind is IssueKind.SOURCE for i in request.issues)


def test_pip_editable_bare_name_and_bad_requirements() -> None:
    request = PIP.parse(["pip", "install", "-e", "notapath", "bad name!!", "ok\x1b[2J"])
    assert request is not None
    assert directs(request) == [DirectKind.PATH]
    assert len(request.issues) == 2


@pytest.mark.parametrize(
    "argv", [[], ["pip"], ["pip", "list"], ["python", "script.py"], ["uv", "run", "x"], ["ls"]]
)
def test_pip_non_install_commands(argv: list[str]) -> None:
    assert PIP.parse(argv) is None


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["npm", "install", "left-pad", "@types/node@^20"], ["left-pad", "@types/node"]),
        (["npm", "i", "-D", "left-pad", "lodash"], ["left-pad", "lodash"]),
        (["npm", "isntall", "--save-exact", "left-pad"], ["left-pad"]),
        (["npm", "add", "my-alias@npm:real-pkg@1"], ["real-pkg"]),
        (["npm.cmd", "install", "--registry", "https://r.example", "x"], ["x"]),
        (["yarn", "add", "react", "react-dom@18"], ["react", "react-dom"]),
        (["pnpm", "add", "zod", "pypi:httpx"], ["zod", "httpx"]),
        (["npx", "create-vite@latest", "my-app", "--template", "react"], ["create-vite"]),
        (["npx", "-p", "typescript", "-p", "ts-node", "tsc", "--init"], ["typescript", "ts-node"]),
        (["npm", "exec", "--", "cowsay", "hi"], ["cowsay"]),
        (["npm", "install", "left-pad@^1.3.0"], ["left-pad"]),
        (["npx", "-y", "cowsay", "hi"], ["cowsay"]),
        (["npx", "--yes", "--loglevel", "warn", "cowsay@1", "-f", "tux"], ["cowsay"]),
        (["npx", "-yq", "cowsay", "hi"], ["cowsay"]),
        (["npx", "--no-install", "cowsay"], ["cowsay"]),
        (["npx", "--no", "--", "commitlint", "--edit"], ["commitlint"]),
        (["npm", "exec", "-n", "cowsay", "hi"], ["cowsay"]),  # -n is --no-yes to npm exec
        (["pnpm", "dlx", "degit", "user/repo"], ["degit"]),
    ],
)
def test_npm_variants(argv: list[str], expected: list[str]) -> None:
    assert names(NPMP.parse(argv)) == expected


def test_npm_ecosystems_are_routed() -> None:
    request = NPMP.parse(["pnpm", "add", "zod", "pkg:pypi/httpx@0.28"])
    assert request is not None
    ecosystems = [r.name.ecosystem for r in request.requirements if isinstance(r, PackageRef)]
    assert ecosystems == [NPM, PYPI]


@pytest.mark.parametrize(
    ("argv", "required", "optional"),
    [
        (["npm", "install"], (), ("package.json", "npm-shrinkwrap.json", "package-lock.json")),
        (["npm", "ci"], (), ("package.json", "npm-shrinkwrap.json", "package-lock.json")),
        (["yarn"], (), ("package.json", "yarn.lock")),
        (["pnpm", "install", "--frozen-lockfile"], (), ("package.json", "pnpm-lock.yaml")),
        (
            ["npm", "--loglevel", "info", "install"],
            (),
            ("package.json", "npm-shrinkwrap.json", "package-lock.json"),
        ),
    ],
)
def test_npm_manifest_reads(
    argv: list[str], required: tuple[str, ...], optional: tuple[str, ...]
) -> None:
    request = NPMP.parse(argv)
    assert request is not None
    assert (request.manifest_files, request.optional_manifests) == (required, optional)


def test_npm_direct_specs_and_issues() -> None:
    request = NPMP.parse(
        ["npm", "install", "github:user/repo", "user/repo", "https://h/x.tgz", "./local",
         "file:../x", "pkg@git+https://h/r.git", "@bad scope/x", "--registry", "https://r"]
    )  # fmt: skip
    assert request is not None
    assert len(directs(request)) == 7  # npa reads "@bad scope/x" as a folder (hasSlashes)
    assert len(request.issues) == 1


@pytest.mark.parametrize(
    "argv", [[], ["npm"], ["npm", "run", "build"], ["npm", "test"], ["node", "x"]]
)
def test_npm_non_install_commands(argv: list[str]) -> None:
    assert NPMP.parse(argv) is None


def test_argv_helpers() -> None:
    assert program_name("/usr/bin/pip3") == "pip3"
    assert program_name("C:\\tools\\NPM.CMD") == "npm"
    split = parse_options(["-rreq.txt", "--index-url=https://x", "-q", "pkg", "-i"], PIP_INSTALL)
    assert split.values(Role.REQUIREMENTS) == ("req.txt",)
    sources = [o.value for o in split.occurrences if o.spec.kind is OptionKind.SOURCE]
    assert sources == ["https://x", None]
    assert split.positionals == ("pkg",)
    assert split.issues  # "-i" at the end has no value


@pytest.mark.parametrize("option", ["--n", "--npm", "--node-arg", "-npm", "--always-spawn"])
def test_npx_removed_options_stay_refused(option: str) -> None:
    """Refused before the npx pre-scan too (as unknown); now as options npx removed."""
    request = NPMP.parse(["npx", option, "a", "b"])
    assert request is not None
    assert IssueKind.FORBIDDEN_OPTION in {i.kind for i in request.issues}


def test_ordinary_python_installs_keep_working() -> None:
    for argv, expected in (
        (["pip", "install", "requests==2.32.3"], ["requests"]),
        (["uv", "add", "requests"], ["requests"]),
        (["pip", "install", "--only-deps", "requests"], ["requests"]),
    ):
        request = PIP.parse(argv)
        assert names(request) == expected
        assert request is not None
        assert not request.issues
        assert request.resolver_options == ()


def test_npm_ci_ignores_package_lock_false() -> None:
    request = NPMP.parse(["npm", "ci", "--no-package-lock"])  # ci.js:43 forces it on
    assert request is not None
    assert request.resolver_options == ()
