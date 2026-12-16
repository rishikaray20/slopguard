<!--
DRAFT. Do not publish (publishing is a HARD STOP; DEFERRED.md D17).
Every [[key]] placeholder is a value from paper/generated/macros.tex (\sgval{key}) after the
live campaign (D8, D13). Do not fill them from the synthetic fake run.
-->

# Your coding agent will install a package that doesn't exist. Someone may be waiting for it.

Ask a language model for code and sometimes it imports a package that was never published,
with a name that sounds exactly like something that should exist. (We give no examples here on
purpose: any example is a name someone could register.) In 2025, Spracklen and
colleagues found that 19.7% of the packages recommended by 16 code models were hallucinations,
205,474 unique names in all. Many came back on every rerun.

A repeated hallucination is an opportunity. Register the name, put code in it, and wait. This
is called *slopsquatting*. A 2026 replication on five frontier models still finds 3.6–5.0% of
package mentions hallucinated, and reports one hallucinated name that was registered with
malware after the study's runs.

Those studies looked at chat: a model suggests, a human decides. Coding agents skip the human.
They edit `requirements.txt`, run `pip install`, read the error and try again. We wanted to know
what that changes.

## What we measured

We ran [[meta.models]] local models on [[meta.tasks]] programming tasks, in three ways:

- as a chat assistant;
- as a tool-using agent in a sandbox with no network;
- as an agent following a project instruction file.

Each package name was checked against the registry *as it was on the model's release day*. A
name someone registered later still counts as a hallucination.

We also ran every agent task in two simulated worlds:

- **Real:** hallucinated names fail to install, as they do today.
- **Squatted:** every name installs, which is what an attacker who registered them would see.
  Nothing is actually registered; the sandbox intercepts the installer.

## What we found

- Agents hallucinated at least one package in **[[rate.agentic.per_task]]** of tasks, and
  **[[rate.agentic.per_attempt]]** of install commands contained a hallucinated name.
- In the squatted world, **[[rate.agentic.exploitability]]** of agent runs would have installed
  attacker-controlled code.
- When the install failed, agents usually fixed it themselves
  (**[[rate.agentic.self_correction]]**). That only helps while the name is still free; once
  it is registered, nothing fails.
- At temperature 0, **[[persist.t0.all]]** of hallucinated names came back in every rerun.
  Those are the names worth registering.

## A guard at the install step

slopguard runs before the installer, either as `slopguard pip install ...`, as a CI action that
reports to code scanning, or as a pre-commit hook. It:

- blocks names that don't exist or carry a malicious-package advisory;
- scores the rest on typosquat distance, cross-ecosystem confusion, project history,
  downloads, age and release history;
- never downloads package code.

On our held-out set it caught **[[guard.slopguard.recall]]** of hallucinated and malicious
names, with **[[guard.slopguard.precision]]** precision and a
**[[guard.slopguard.false_block_long_tail]]** false-block rate on real long-tail packages. A
warm check of a 50-dependency project takes under 50 ms.

## What we didn't publish

We are releasing aggregate statistics, the harness and the guard. We are **not** releasing the
list of names that models hallucinate persistently and that nobody has registered yet: that
list is an attacker's shopping list. Hallucinated names that were already registered, or that
models recommended despite a malware advisory, went to the registries' security teams first.

## Try it

```sh
uv tool install slopguard   # after the first release
slopguard check requirements.txt package-lock.json
```

The paper, code and data are at [repository URL, D3].
