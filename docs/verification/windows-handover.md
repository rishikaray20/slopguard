# Handing an allowed install to the real tool on Windows

Checked 2026-12-17 on this build host (Windows 11, CPython 3.12). Fixture:
`fixtures/windows-handover/cmd_batch_argument_probe.txt`.

| ID | Claim | Verdict | Evidence |
|---|---|---|---|
| WH1 | `shutil.which("npm")` returns `npm.cmd` (also `npx.cmd`; corepack `yarn.cmd`/`pnpm.cmd`) | VERIFIED | `C:\Program Files\nodejs\npm.cmd` on this host |
| WH2 | `subprocess.run([x.cmd, ...])` without a shell still runs the batch file through `cmd.exe`, which interprets `&`, `^` and `%` in unquoted arguments | VERIFIED | probe: `--cache=zz&echo.INJECTED` ran a second command; `left-pad@^1.3.0` arrived as `left-pad@1.3.0`; `%PATH:~0,3%` expanded. Python quotes only arguments with spaces or tabs (`subprocess.list2cmdline`) |
| WH3 | `npm.cmd` and `npx.cmd` start `node <dir>\node_modules\npm\bin\npm-cli.js` / `npx-cli.js` | VERIFIED | the bundled `npm.cmd`; the resolver already runs npm this way (resolvers.md) |

Decision (refinement pass 1, close-out): `adapters/commands/handover.py` runs npm and npx as
`node <npm|npx>-cli.js` on Windows, so `cmd.exe` is never involved. Any other `.cmd`/`.bat`
installer is refused (exit 3) when an argument contains one of ``& | < > ^ % ! " ( )`` or a line
break; reliable escaping for `cmd.exe` is not attempted. Found by the main session during the
bypass review, not by a review round.
