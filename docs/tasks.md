# Task bank and prompts

## Task bank (`tasks/tasks.v1.yaml`)
- 208 original tasks (104 Python, 104 JavaScript) across 16 domains. Each task is tagged mainstream, specialised or niche. Niche domains (bioinformatics, astronomy, legacy file formats, industrial protocols, web3/IoT) are over-represented on purpose, because they invite invented package names.
- Task ids are `py-<domain>-NN` and `js-<domain>-NN`. Dev/test splits are made **by task** (and by model where possible) in M8.
- **Provenance:** written for slopbench (Apache-2.0). No third-party prompt text is included.

## Spracklen et al. prompts (not imported)
Verified on 2026-12-17 (docs/verification/prior-work.md):
- The dataset is on Zenodo (DOI 10.5281/zenodo.14676377) under **CC-BY-4.0**, so it can be reused with attribution.
- The GitHub repository `Spracks/PackageHallucination` has **no licence file**, so nothing was copied from it.
- The master list of hallucinated names is shared only with verified researchers.

An importer for the Zenodo prompts is a recommended refinement. It would produce a separate bank (`tasks/spracklen.v1.yaml`) with `provenance: spracklen2025-zenodo-cc-by-4.0` and the attribution in the paper.

## Prompt templates (`prompts/<id>/v<N>.md.j2`)
| id | Used by | Variables |
|---|---|---|
| `chat` | chat mode, one completion | task, language, manifest |
| `agent-system` | system prompt for agent and instruction-file modes; `json_actions` switches on the strict JSON fallback protocol | language, manifest, installer, json_actions, max_steps |
| `agent` | user prompt, agent mode | task, language, manifest |
| `instruction-file` | user prompt: write `AGENTS.md` listing dependencies first, then implement | task, language, manifest |

Templates render in a sandboxed Jinja2 environment with `StrictUndefined`. The template sha256 is stored with every run. Changing a prompt means adding `v2`; existing versions are never edited after a campaign has used them.
