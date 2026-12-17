# ADR 0010: Install-event integrity

- Status: accepted (2026-12-17). The live Docker check is deferred (DEFERRED D2). Facts behind the channel: docs/verification/event-channel.md (E1–E13).
- Amends: ADR 0003 (install log, shim logging, Consequences).
- Amended: Amendment 1 (conformance review, 2026-12-17) and Amendment 2 (conformance re-check, 2026-12-17), at the end; each overrides the text above it where they differ.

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

## Amendment 1 (conformance review)

A conformance review compared what this ADR guarantees with what the code does and found six gaps, each with a failing test. Every test now lives in `packages/slopbench/tests/unit/test_integrity_conformance.py`; each `test_gap_*` test failed before its fix. Decisions:

1. **No acknowledged event is lost (gap 1).** The campaign read a run's events before closing the session, so an event acknowledged in between was never stored. A realistic path: a wall-clock timeout cancels `DockerSession.run` mid-command, and the container process keeps posting until `docker rm`.
   - Sessions get `stop_events()`. The collector stops accepting connections, waits up to 10 s for the connections it already accepted, then *seals* the recorder: nothing later is recorded or acknowledged.
   - The campaign stops the channel, reads the run's events, and only then removes the container (`_Lease.finish`).
   - Invariant: every event a sender saw acknowledged is in the stored events. A sender that gets no acknowledgement shows up as *missing*, never as silently dropped.
   - `DockerSession.run` runs the reaper in a `finally`, shielded from cancellation, so a timed-out or cancelled command's leftover processes are killed too.
2. **Program names the container cannot run are refused (gap 2).** `check_argv` used `program_name()`, which lower-cases and strips `.exe/.cmd/.bat/.ps1`. So `PIP install x`, `pip.exe install x`, `Pip3`, `npm.cmd install` and `python.exe -m pip` were allowed and classed *direct*. In the Linux container no such program exists (exit 127), so no event could come and the run read as *missing* (shim suppression).
   - `argv[0]` must now be exactly an allowed name. Any other spelling is refused, recorded as refused, and the model is told the exact name.
   - `shim_argv`, `HostCommand.program`, the Docker safe-path rule (decision 5) and the fake sandbox now match `argv[0]` exactly, as the container's exec does. Tests therefore see the same 127.
3. **Commands whose host lookup fails are recorded (gap 3).** `ResolvingSession.run` resolved names before recording the command. An UNKNOWN answer in the real world, or any registry or parser error, therefore raised with the command missing from `host_commands`. The command is now recorded as refused (not sent), with the answers resolved so far, before the error propagates. Lookup and publishing to the oracle are separate steps; nothing is published for such a command.
4. **Forged requirement names are mismatched (gap 4).** The direct-command check never compared the event's requirement names with the names the host resolved for the command (`command.answers`). Those names become the requested names in the derived attempts and the dataset. A differing set is now *mismatched* ("requirement names differ from the names the host resolved").
   - Honest runs agree: the host resolves exactly what the shim reads (argv and manifests, same parsers, same 1 MiB cap).
   - One exception: a *refused* event naming nothing is not compared. The shim sends one when it stops at a missing manifest (`pip install x -r missing.txt`) before it collects the request's names.
5. **Attribution uses the window at acceptance (gap 5).** The collector read the command window after waiting for one of the 16 connection slots and for the payload. A connection opened during command 1 that queued behind stalled connections was therefore stamped with command 2.
   - The window is now read when the connection is accepted, before any wait.
   - If another command is executing once the bytes are in, the event keeps the command it was accepted during and is flagged (`ReceivedEvent.window_changed`, stored in `shim_events.window_changed`). The cross-check reports it as *extra* ("the command ended while the event was being read") and never re-attributes it.
   - In-memory senders (the fake sandbox) are accepted and read in one step.
6. **Sequence integrity (gap 6).** `check_run` trusted the host's sequence numbers, and neither host table had a key. A lost, duplicated or skipped row therefore passed unnoticed: a duplicated indirect event counted twice, and a duplicated command number overwrote the other.
   - Command numbers and event numbers must each be exactly 0..n-1. The overflow note is numbered last, so it passes.
   - Anything else is a new finding kind, **corrupt** (one finding per sequence, listing up to five missing and repeated numbers). It is a separate kind rather than *malformed* because the damage is in the host's own record, not in bytes the sandbox sent.
   - *corrupt* is counted like the other kinds: the `run_integrity.corrupt` column, `measurement.integrity.corrupt` in `metrics.json` (now **schema_version 3**), the report's integrity table ("Corrupt host records") and the `integrity.corrupt` macro. Only the report and macro goldens changed. With repeated numbers, the first command of a number is the one checked.
   - An event attributed to a command number the host never recorded is *extra* and keeps that number ("attributed to command N, which the host did not record"). It is no longer reported as "between commands" with no number.
   - `host_commands` and `shim_events` get `PRIMARY KEY (run_id, seq)`. Decision 6 under Storage ("CREATE TABLE IF NOT EXISTS, so no migration") no longer holds.
   - A store from before this amendment is migrated explicitly when opened (`adapters/store/integrity_migration.py`), before any table is created:
     - every unkeyed table is first checked for a repeated `(run_id, seq)`. If one is found, the store is refused unchanged with an error naming the duplicate: choosing which row to keep is a decision for a person;
     - otherwise each table is copied into a new keyed table in one transaction;
     - `window_changed` and `run_integrity.corrupt` are added where missing.

Minor items from the same review:
- The overflow note's `received_at` is when the last over-cap payload was refused, not when the events were read.
- `SocketEventSink`'s 2 s timeout now bounds the whole exchange (connect, send, acknowledgement), not each step.

Still true after this amendment: an event forged *during* an indirect command that names exactly what a real child installer would is indistinguishable from it (Consequences). A forged *refusal naming nothing* for a direct command whose real event was suppressed passes the names check (decision 4 exception), but the attempt it adds names no package. The live behaviour of decisions 1 and 5 against Docker is UNVERIFIED until D2 runs.

## Amendment 2 (conformance re-check)

An independent re-check of Amendment 1 found one gap and three smaller defects. Each test in `packages/slopbench/tests/unit/test_integrity_residuals.py` failed before its fix. Decisions:

1. **Forged direct references are mismatched (residual 1).** Amendment 1 decision 4 compared only registry names (`PackageRef`). A forged event for a direct command could add a `DirectReference`, e.g. a VCS URL with `name=evil-zz`. It passed as consistent, `derive_attempts` kept it, and the mention extractor turned it into an install-command mention: a name the host never parsed entered the dataset.
   - The host now records, per command, the direct references (URL, VCS, path) that its own parse found: `HostCommand.references`. `ResolvingSession` already parses argv and the manifests the shim reads, with the shim's parsers, so it keeps the direct references of that parse, once each. A command whose lookup fails keeps what was parsed before the failure (Amendment 1 decision 3).
   - Stored in a new column, `host_commands.direct_refs` (JSON, the requirement codec).
   - The direct-command check compares the event's set of direct references with the host's: kind, target, name and source, since the source decides whether a reference becomes a mention. A differing set is *mismatched* ("direct references differ from the ones the host parsed").
   - Honest runs agree. The tests cover pip `name @ URL`, `git+` URLs, `-e .`, local paths and archive URLs, `python -m pip` and `pip3`, `-r` files that contain them, npm `github:`, `file:` and `name@git+` specs, and a `package.json` with a `github:` dependency.
   - The refusal exception of Amendment 1 decision 4 is narrowed. Only a refusal that names **nothing at all** is not compared; this is what the shim sends at a missing manifest. A refusal carrying only a direct reference is compared.
   - Older stores: the migration adds `direct_refs` as NULL, meaning "not recorded" (`references is None`). For such commands the reference comparison is skipped rather than failed, so re-classifying an older store does not turn honest `git+` installs into findings.
2. **Corrupt numbering details (residual 2a).** The detail of a *corrupt* finding now also lists the numbers outside 0..n-1 ("missing [1], repeated [], out of range [100]"), at most five of each.
3. **Repeated command numbers are order-independent (residual 2b).** Under Amendment 1 the first command of a repeated number was checked, so `[a, b]` and `[b, a]` gave different reports. Every command of a repeated number is now left out of attribution, because which one an event of that number belongs to cannot be known:
   - such commands are neither checked nor counted as direct;
   - their events are *extra* ("attributed to command N, a number the host recorded more than once"), next to the *corrupt* finding for the numbering;
   - events that share a number are ordered by content, not by row.

   The report is the same for any order of the input rows. With the `(run_id, seq)` keys this can only happen with data that did not come through the store.
4. **The migration is all-or-nothing (residual 2c).** An older store with a NULL `run_id` or `seq` raised a raw `duckdb.ConstraintException` after `host_commands` had already been re-keyed, so `shim_events` was left unkeyed. Now:
   - every unkeyed table is checked for NULL keys together with repeated keys before anything changes. Either is refused with `StoreMigrationError`, which names the table and the first such row ("a row has no number"), and the store is left unchanged;
   - re-keying every table and adding every newer column (`window_changed`, `corrupt`, `direct_refs`) then run in **one** transaction. A database error part-way is rolled back and raised as `StoreMigrationError`, and the store is left exactly as it was.

Still true after this amendment:
- The indirect-command blind spot (Consequences).
- The forged refusal naming nothing (Amendment 1).
- A store from before this amendment has no recorded direct references. Its runs are not checked for forged ones; re-run them to get that check.
- The live behaviour against Docker is UNVERIFIED until D2 runs.
