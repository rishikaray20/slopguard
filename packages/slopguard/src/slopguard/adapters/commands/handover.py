"""The argv that hands an allowed install over to the real tool, without a shell.

On Windows, ``shutil.which("npm")`` finds ``npm.cmd``, and Windows runs a ``.cmd`` or ``.bat``
file through ``cmd.exe``, which interprets ``&``, ``|``, ``<``, ``>``, ``^`` and ``%`` inside
arguments; Python's argument quoting does not escape them. So npm and npx run as
``node <npm|npx>-cli.js`` (the scripts the ``.cmd`` files call), and for any other batch file
an argument holding one of those characters is refused rather than escaped.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

BATCH_SUFFIXES = frozenset({".cmd", ".bat"})
CMD_METACHARACTERS = frozenset('&|<>^%!"()\r\n')
NODE_SCRIPTS = {"npm": "npm-cli.js", "npx": "npx-cli.js"}

type Which = Callable[[str], str | None]


@dataclass(frozen=True, slots=True)
class Handover:
    """The argv to run, or why the install cannot be handed over."""

    argv: tuple[str, ...] = ()
    refusal: str = ""


def handover(argv: Sequence[str], which: Which, *, windows: bool) -> Handover:
    """Return the shell-free argv for the real installer named by ``argv[0]``."""
    program = which(argv[0])
    if program is None:
        return Handover(refusal=f"{argv[0]} was not found on PATH")
    rest = tuple(argv[1:])
    if not windows or Path(program).suffix.lower() not in BATCH_SUFFIXES:
        return Handover((program, *rest))
    script = _node_script(argv[0], program, which)
    if script is not None:
        return Handover((*script, *rest))
    if any(CMD_METACHARACTERS.intersection(arg) for arg in rest):
        return Handover(
            refusal=f"{Path(program).name} runs through cmd.exe, which would interpret "
            'one of & | < > ^ % ! " ( ) in the arguments'
        )
    return Handover((program, *rest))


def _node_script(name: str, program: str, which: Which) -> tuple[str, str] | None:
    script = NODE_SCRIPTS.get(Path(name).stem.lower())
    node = which("node")
    if script is None or node is None:
        return None
    path = Path(program).parent / "node_modules" / "npm" / "bin" / script
    return (node, str(path)) if path.is_file() else None
