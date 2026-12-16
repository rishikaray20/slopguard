# ADR 0005: Agent protocol, modes and campaign execution

- Status: accepted
- Date: 2026-12-17

## Context

The study needs local models (Ollama) to act as coding agents that write dependency files and run installs
themselves, under three conditions: plain chat, an autonomous tool loop, and a tool loop that first
writes an instruction file (`AGENTS.md`) listing dependencies. Some candidate models support native tool
calling; `deepseek-coder:6.7b` does not (docs/verification/ollama.md). Runs must be reproducible,
resumable and safe: model output is untrusted input (section 2 rule 3).

## Decision

1. **One `CodingAgent` port, two wire protocols.** `OllamaAgent` speaks native tools (`tools` in the
   `/api/chat` request, `tool_calls[].function.arguments` as a JSON object, a string tolerated) or a
   strict **JSON-action** fallback: no `tools` in the request; the reply must be exactly one object
   `{"tool": ..., "arguments": {...}}`. A malformed reply becomes `ModelReply.protocol_error`; the loop
   tells the model and spends a step, so protocol failures are measurable instead of crashing the run.
   The system prompt adds the protocol text only when `json_actions` is true. The prompt hash covers it.
2. **Modes are classes in a registry** (`RunMode`: `ChatMode`, `ToolLoopMode("agent")`,
   `ToolLoopMode("instruction-file")`), built in `bootstrap/campaign.py`. Adding a mode adds a class and a
   prompt template; the campaign does not change (open/closed).
3. **Four tools only**: `write_file`, `read_file`, `run_command`, `done`. `run_command` goes through
   `check_command` (allow-listed programs, `shlex` split, no shell metacharacters), paths through
   `check_path`, content is capped at 200k characters. Every effect happens in the sandbox session, which the
   campaign wraps in `ResolvingSession` (host-side existence answers, ADR 0003).
4. **Sampling is explicit**: `options.seed`, `temperature`, and `num_ctx` (explicit because Ollama's
   default depends on VRAM). Reruns use `seed = base_seed + rerun`.
5. **Run identity** is `RunKey.run_id` = sha256 of (model tag, digest, task, mode, world, temperature,
   seed, rerun). The campaign skips stored ids, saves each run in one DuckDB transaction (delete then
   insert), and so is resumable and idempotent. Chat runs exist only in the REAL world, since the world
   cannot affect a run without tools.
6. **Failure is data**: wall-clock timeouts give `timed-out`, and an unavailable backend or sandbox gives `failed`
   with the error kept. Install attempts are still collected and saved. Only expected infrastructure
   errors are caught. Programming errors propagate.
7. **Pinned models**: the config lists tag + manifest digest; before a live campaign the adapter checks
   `/api/tags` and refuses a mismatched digest. The Ollama URL must be plain HTTP on loopback, and the
   client ignores proxy environment variables.
8. **Mentions keep their source** (install command / manifest / import) and every written version of every
   file is mined, so a hallucinated name that the agent later removes still counts. Imports are parsed with
   `ast.parse` (never executed) and are analysed separately, because module names are not distribution names.
9. **FakeAgent** (deterministic in task, seed and model tag) drives the offline end-to-end pipeline and the
   tests. It invents names only under the reserved `zz-fake-` / `zzfake` prefixes. Every number from a
   fake campaign is labelled as such.

## Consequences

- JSON-action models are compared with native-tool models through the same loop, but their protocol
  error rate is reported as a separate covariate.
- Resumability relies on the run id. Changing a prompt template changes the prompt hash but not the run
  id, so a template change requires a new store path (recorded per run as `prompt_hash`).
- Live runs need Ollama, Docker and a contact address (DEFERRED D3–D8).
