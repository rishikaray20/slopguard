# ADR 0010: Install-event integrity

- Status: accepted (2026-12-17). The live Docker check is deferred (DEFERRED D2). Facts behind the channel: docs/verification/event-channel.md (E1–E13).
- Amends: ADR 0003 (install log, shim logging, Consequences).

## Context

Under ADR 0003 the shim appended each install attempt to `/log/install.jsonl`, a tmpfs inside the container that the agent uid owns. Model commands run as that same uid, and `python` and `node` are allow-listed, so model-run code could add, rewrite or delete lines. Outcome, step, `is_retry` and requirements were therefore advisory only, and the install-attempt and self-correction metrics rested on them.

The underlying fact: inside the container, model-run code can do anything the shim can do (same uid, same interpreter). Forgery cannot be prevented there. The goal is narrower: model-written data must not be able to **add or erase install events without being detected**.

## Decision

1. **Host command record (authoritative for direct commands).** `ResolvingSession.run` records every proposed command, refused ones included, before it is sent into the container. The record is `HostCommand(run_id, seq, argv, tool, refused, answers)`:
   - `tool` is the installer an install parser recognised ("" otherwise; `install` is derived from it);
   - `answers` are the existence answers the host resolved and published to the oracle for this command.

   It is held by an application-layer `CommandLedger` (append-only, sequence-numbered, one per run), which the campaign creates and injects. The ledger also implements the `CommandWindow` port: which host command is executing right now, or none.
2. **Channel for shim events.**
   - **Collector.** A host-side collector (`adapters/sandbox/event_collector.py`) serves one AF_UNIX stream socket per run at `<host_dir>/events/shim.sock` (socket 0666, directory 0755).
   - **Mount.** The directory is bind-mounted **read-only** at `/events`, and `SLOPBENCH_EVENTS=/events/shim.sock` is set. The container can connect but cannot create, delete or rename anything there (E3, E5). `--network none` does not affect pathname unix sockets (E1), and no capability is needed (E4).
   - **What the shim sends.** One JSON event per invocation, unrecognised invocations included: tool, argv as the shim saw it, requirements, outcome and exit code. It sends no run id, step or retry flag. It half-closes and waits up to 2 s for a one-byte acknowledgement, so the event is recorded before the shim exits. A failed send is ignored and later shows up as *missing*.
   - **What the collector does.** It reads at most 64 KiB + 1 within 2 s per connection and serves at most 16 connections at once. It hands the bytes to a shared `EventRecorder` (`adapters/events/`), which stamps each payload with its own run id, a host sequence number, the receipt time (Clock port) and the host command executing (`CommandWindow`, or None between commands). An undecodable or oversized payload is kept as malformed (sanitised, at most 200 characters). At most 1,000 events are kept per run; the overflow is counted in one final malformed entry. Nothing in a payload is trusted to name the run.
   - **Host OS.** CPython has no `socket.AF_UNIX` and no asyncio unix server on Windows (E8). There, `DockerSandbox.open` raises `SandboxUnavailableError`: "the install-event collector needs a POSIX host: Linux, macOS or WSL2". Linux is VERIFIED; WSL2 and Docker Desktop for Mac are UNVERIFIED (E10, E11).
3. **No model-writable log.** The `/log` tmpfs and its reader are gone. The shim keeps no state and no longer reads earlier attempts. `InstallAttempt` stays as the derived, host-side record, so the metrics are unchanged:
   - attempts are the decodable events of recognised installs, in host receipt order;
   - `step` is their index;
   - `is_retry` means an earlier attempt of the run failed with not-found (`derive_attempts`).
4. **Reaper.** After every command, `DockerSession.run` runs `docker exec <c> python -P -c "os.kill(-1, SIGKILL)"`. This runs without the `timeout` wrapper, which kill(-1) would also hit. kill(-1) skips the namespace's PID 1 and the caller (E6), so a background process cannot post into a later command's window. An event that still arrives between commands is flagged. PID 1 is now a Python loop that ignores SIGCHLD, so killed orphans are reaped by the kernel instead of piling up as zombies against `--pids-limit` (E12; replaces `sleep infinity`).
5. **`PYTHONSAFEPATH=1` only for `python -m pip`.** The brief asked for it in the container environment. Verification (E7) showed that container-wide it would also stop `python app.py` from importing modules next to the script. That would change what model programs do and confound the measurement: a broken local import invites `pip install <module>`. The Docker adapter therefore adds `--env PYTHONSAFEPATH=1` only to the `docker exec` of a direct `python[3] -m pip ...` command. A workspace `pip/` package cannot shadow the stub there. The wrappers already run the shim with `-P`. If shadowing happened anyway, the cross-check reports the command as *missing*.
6. **Cross-check** (`application/integrity.py`, run by `slopbench classify`). For each run, the host commands, the received events, the oracle answers and the world produce an `IntegrityReport`:
   - **direct** commands call the shim themselves: an installer wrapper (`pip`, `pip3`, `uv`, `npm`, `npx`, `yarn`, `pnpm`, `pnpx`) or `python[3] -m pip` exactly as the guard's parser recognises it;
   - **missing**: a direct command with no attributed event;
   - **extra**: an event attributed to a command that cannot launch an installer (`ls`, `cat`, `mkdir`, `echo`, `pwd`, a refused command), or arriving between commands;
   - **malformed**: undecodable or oversized;
   - **mismatched**, any of:
     - more than one event for a direct command;
     - tool or argv differ from the host record (argv as the wrapper passes it, e.g. `pip3 install x` becomes `pip install x`);
     - outcome and exit code disagree;
     - in the real world, SUCCEEDED although a name the host resolved for the command was NOT_FOUND, or FAILED_NOT_FOUND although every such name EXISTS;
     - in the squatted world, any FAILED_NOT_FOUND;
   - **indirect**: events from `python`, `python3`, `node`, `pytest` (and non-shim uses of an installer program). These are allowed and counted separately.

   Storage and reporting:
   - DuckDB gets three tables, all `CREATE TABLE IF NOT EXISTS`, so no migration: `host_commands`, `shim_events` and `run_integrity` (counts plus findings as JSON).
   - `metrics.json` (schema_version 2) gets `measurement.integrity`: sandbox runs checked, runs with any finding, and counts per kind. The figures are computed over the measured (non-failed) runs.
   - `report.md` gets an "Install-event integrity" section, and the LaTeX macros get `integrity.*`.
   - Runs with findings are kept and reported, never silently dropped.

## Consequences

- **What is now trusted:**
  - the run id, sequence numbers, receipt times and attribution of every event (host-stamped);
  - the command record and the oracle answers (host-only).
- **What is detected, not prevented:**
  - model code that posts its own events: *extra* or *indirect*, or *mismatched* when they contradict the host's answers;
  - model code that suppresses the shim: *missing*;
  - malformed bytes: *malformed*.
- **Model code can no longer erase or rewrite earlier events:** they live on the host.
- **Remaining blind spots:**
  - An event forged during an indirect command (e.g. `python forge.py` posting a plausible pip event) cannot be told from a real child installer. It is counted as indirect, and it does enter the derived attempts.
  - A shadowed shim inside a direct command could post an event that agrees with the host oracle. `PYTHONSAFEPATH` closes the known way to do this.
- **The campaign host must be POSIX.** Linux is verified. Docker Engine inside WSL2 and Docker Desktop for Mac are UNVERIFIED (E10, E11); run the D2 e2e test there first. Windows is refused with a clear error.
- **Unit tests run without Docker.** The fake sandbox has the same channel semantics: the in-process shim encodes events to bytes for an in-memory `EventRecorder` with the same stamping. Test-only model scripts and "background processes" play a forging and erasing agent: extra during `ls`, missing when the shim is silenced, mismatched for a forged success, nothing changed by erasing files, flagged between commands, malformed bytes. A channel contract test runs against the in-memory channel and, on POSIX, the real socket.
- The live behaviour (read-only socket mount, reaper, safe path, forged-event visibility) is UNVERIFIED until D2 runs `tests/e2e/test_docker_sandbox.py`.
