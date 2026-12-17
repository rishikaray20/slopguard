# Verification: Ollama API, tool-calling models, registry digests, release dates

- Verified on: 2026-12-17 (local date; all fetches made 2026-12-16 18:20-19:00 UTC)
- Method: `curl -sS -m 20 -H "User-Agent: slopguard-verification/0.1"`; digests computed locally with `sha256sum` / Python `hashlib`.
- Fixtures: `docs/verification/fixtures/ollama/`

## Sources

| What | URL | Notes |
|---|---|---|
| API reference (markdown) | https://raw.githubusercontent.com/ollama/ollama/main/docs/api.md | ollama/ollama `main` @ `6bb82b6315d402cf27d3835b26fb54b72eb91b4b`. Banner: "Ollama's API docs are moving to https://docs.ollama.com/api". Saved as `fixtures/ollama/api.md` |
| OpenAPI spec (same repo) | https://raw.githubusercontent.com/ollama/ollama/main/docs/openapi.yaml | Saved as `fixtures/ollama/openapi.yaml` |
| Modelfile parameters | https://raw.githubusercontent.com/ollama/ollama/main/docs/modelfile.mdx | Saved |
| Context length | https://raw.githubusercontent.com/ollama/ollama/main/docs/context-length.mdx | Saved |
| Latest Ollama release | https://api.github.com/repos/ollama/ollama/releases/latest | `v0.40.22`, published 2026-12-05 |
| Library pages | https://ollama.com/library/<model> and https://ollama.com/library/<model>/tags | Saved under `fixtures/ollama/library/` |
| Registry manifests | `https://registry.ollama.ai/v2/library/<model>/manifests/<tag>` with `Accept: application/vnd.docker.distribution.manifest.v2+json` | Saved under `fixtures/ollama/manifests/` (`*.manifest.json` = exact bytes hashed) |

## 1. `/api/chat` request fields

From api.md "Generate a chat completion" and openapi.yaml `ChatRequest` / `ModelOptions`:

| Field | Documented? | Type / notes | Verdict |
|---|---|---|---|
| `model` | yes, required | string | VERIFIED |
| `messages` | yes (OpenAPI: required) | array of `{role: system/user/assistant/tool, content, images?, tool_calls?, tool_name?, thinking?}` | VERIFIED |
| `tools` | yes | array of `{type: "function", function: {name, description, parameters (JSON Schema)}}` | VERIFIED |
| `stream` | yes | boolean, default `true`; `false` returns a single object | VERIFIED |
| `format` | yes | `"json"` or a JSON Schema object | VERIFIED |
| `options.seed` | yes | integer (Modelfile docs: default 0) | VERIFIED |
| `options.temperature` | yes | float (Modelfile docs: default 0.8) | VERIFIED |
| `options.num_ctx` | yes | integer. Modelfile table still says "Default: 2048", but `context-length.mdx` says the default depends on VRAM: <24 GiB gives 4k, 24-48 GiB gives 32k, >=48 GiB gives 256k. **Set `num_ctx` explicitly** | VERIFIED (field); the default is inconsistent across the docs |
| `keep_alive` | yes | string or number (e.g. `"5m"`, `0` unloads); default `5m` | VERIFIED |
| `think` | yes | bool or `"low"/"medium"/"high"/"max"` (thinking models only) | VERIFIED (extra) |
| `logprobs`, `top_logprobs` | OpenAPI only | extra | VERIFIED (extra) |

The api.md "Reproducible outputs" example uses `"options": {"seed": 101, "temperature": 0}`.

## 2. `/api/chat` response fields

| Field | Evidence | Verdict |
|---|---|---|
| `message.content` | string; empty `""` when the model returns tool calls (examples) | VERIFIED |
| `message.tool_calls[].function.name` | string (OpenAPI `ToolCall.function.name`, required) | VERIFIED |
| `message.tool_calls[].function.arguments` | **A JSON object, not a string.** OpenAPI: `arguments: type: object, description: JSON object of arguments`. Every api.md example has `"arguments": {"city": "Tokyo"}` | VERIFIED: object |
| `done` | boolean | VERIFIED |
| `done_reason` | string, e.g. `"stop"` | VERIFIED |
| `eval_count` | integer, the number of generated tokens | VERIFIED |
| `prompt_eval_count`, `total_duration`, `load_duration`, `eval_duration`, `prompt_eval_duration` | integers; durations in nanoseconds | VERIFIED |
| `prompt_eval_cached_count` | integer (OpenAPI only) | VERIFIED (extra) |

Caveat: the `tool_calls[]` items in the documented native examples contain only `function`. There is no `id` or `index` field. The OpenAI-compatible `/v1/chat/completions` endpoint is a different API; there `arguments` is a JSON string by OpenAI convention. That endpoint was not checked here. **Parse defensively:** accept a dict, and if you get a str, run `json.loads` on it.

Fixtures:
- `fixtures/ollama/chat_tools_response.json`: verbatim response from api.md "Chat request (No streaming, with tools)" (llama3.2, `get_weather`, `arguments: {"city": "Tokyo"}`).
- `fixtures/ollama/chat_tools_response_alt.json`: response from "Chat request (with tools)" (`get_current_weather`, 2 args).
- `fixtures/ollama/section_chat.md`: the full chat section of api.md.

## 3. `/api/tags` and `/api/show`

- `/api/tags` returns `{"models": [{name, model, modified_at, size, digest, details{parent_model, format, family, families, parameter_size, quantization_level}}]}`. OpenAPI `ModelSummary` also lists `remote_model` and `remote_host`. **`digest` is given per model: VERIFIED.** It is a bare 64-hex string with no `sha256:` prefix. Fixture: `fixtures/ollama/tags_response.json` (verbatim from api.md).
- **Cross-check (VERIFIED):** the documented tags example lists `llama3.2:latest` with `digest` `a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72` and `size` 2019393189. These match exactly the sha256 of the registry manifest bytes for `llama3.2:3b` (= `latest`) and the sum of all layer sizes plus the config size from that manifest. So `/api/tags.digest` equals sha256 of the manifest body, and `ollama list` ID equals its first 12 hex characters. The ollama.com tags pages show the same 12-character IDs for every candidate below.
- `/api/show` takes `{"model": ..., "verbose": bool}` and returns `modelfile, parameters, template, license (deprecated), licenses[], details, model_info{general.parameter_count, <arch>.context_length, ...}, capabilities[]`. In OpenAPI it also returns `renderer, parser, template_source, modified_at`. **`capabilities` (e.g. `["completion","tools"]`) can be used at runtime to check tool support.** The api.md example shows `["completion","vision"]`. VERIFIED. Fixture: `fixtures/ollama/section_tags_show.md`.

## 4. Native tool-calling support (ollama.com "tools" badge)

Checked the indigo capability badge `<span ...>tools</span>` on `https://ollama.com/library/<model>` (saved HTML under `fixtures/ollama/library/`). I also checked whether the registry template layer references `.Tools`/`.ToolCalls`.

| Model | "tools" badge | Template uses `.Tools` | Verdict |
|---|---|---|---|
| qwen2.5-coder | yes | yes (7b and 1.5b share template `sha256:1e65450c3067...`) | VERIFIED tools |
| qwen3-coder | yes | no template layer; config sets `renderer: qwen3-coder`, `parser: qwen3-coder` (built-in Go renderer/parser) | VERIFIED tools |
| deepseek-coder | **no** | no | VERIFIED: no native tools |
| deepseek-coder-v2 | **no** | no | VERIFIED: no native tools |
| llama3.1 | yes | yes | VERIFIED tools |
| llama3.2 | yes | yes | VERIFIED tools |

Sizes of the tags listed on the library tags pages:
- qwen2.5-coder: 0.5b 398MB, 1.5b 986MB, 3b 1.9GB, 7b 4.7GB (=latest), 14b 9.0GB, 32b 20GB; 32K context
- qwen3-coder: **only 30b (19GB, =latest) and 480b (290GB)**. No size under 30B exists. 30b is a MoE (30.5B total; "A3B" = ~3B active per Qwen naming). 19 GB of weights do not fit in 15 GiB RAM.
- deepseek-coder: 1.3b 776MB (=latest), 6.7b 3.8GB, 33b 19GB; 16K context
- deepseek-coder-v2: 16b (lite) 8.9GB (=latest), 236b 133GB
- llama3.1: 8b 4.9GB (=latest), 70b 43GB, 405b 243GB; 128K context
- llama3.2: 1b 1.3GB, 3b 2.0GB (=latest); 128K context

## 5. Registry manifest digests (computed 2026-12-16 UTC)

`manifest sha256` = sha256 of the exact bytes returned by the registry. That is what `ollama list` shows as ID (first 12 hex) and what `/api/tags.digest` holds. The registry sent **no `Docker-Content-Digest` header**, so these values are computed locally. Each one matches the 12-character ID shown on ollama.com.

| Tag | Manifest sha256 (full) | ID | Model layer digest | Model layer bytes | Total bytes (layers+config) | Quant / params | Tools |
|---|---|---|---|---|---|---|---|
| `qwen2.5-coder:7b` | `dae161e27b0e90dd1856c8bb3209201fd6736d8eb66298e75ed87571486f4364` | dae161e27b0e | `sha256:60e05f2100071479f596b964f89f510f057ce397ea22f2833a0cfe029bfc2463` | 4683074048 | 4683087561 | Q4_K_M, 7.6B | yes |
| `qwen2.5-coder:1.5b` | `d7372fd828518a4d38b1eb196c673c31a85f2ed302b3d1e406c4c2d1b64a0668` | d7372fd82851 | `sha256:29d8c98fa6b098e200069bfb88b9508dc3e85586d20cba59f8dda9a808165104` | 986048576 | 986062089 | Q4_K_M, 1.5B | yes |
| `qwen3-coder:30b` (size only) | `06c1097efce0431c2045fe7b2e5108366e43bee1b4603a7aded8f21689e90bca` | 06c1097efce0 | `sha256:1194192cf2a187eb02722edcc3f77b11d21f537048ce04b67ccf8ba78863006a` | 18556688736 | 18556700761 | Q4_K_M, 30.5B MoE | yes (too big for host) |
| `deepseek-coder:6.7b` | `ce298d984115b93bb1b191b47fee6b39e4e9fbd5f18e651c02f9fa74e0edcd13` | ce298d984115 | `sha256:59bb50d8116b6a1f9bfbb940d6bb946a05554e591e30c8c2429ed6c854867ecb` | 3827819904 | 3827834503 | Q4_0, 7B | **no** |
| `llama3.1:8b` | `46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e` | 46e0c10c039e | `sha256:667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29` | 4920738944 | 4920753328 | Q4_K_M, 8.0B | yes |
| `llama3.2:3b` (extra) | `a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72` | a80c4f17acd5 | `sha256:dde5aa3fc5ffc17176b5e8bdc82f587b24b2678c6c66101bf7da77af9f7ccdff` | 2019377376 | 2019393189 | Q4_K_M, 3.2B | yes |
| `deepseek-coder-v2:16b` (extra) | `63fb193b3a9b4322a18e8c6b250ca2e70a5ff531e962dbf95ba089b2566f2fa5` | 63fb193b3a9b | `sha256:5ff0abeeac1d2dbdd5455c0b49ba3b29a9ce3c1fb181b2eef2e948689d55d046` | 8905109984 | 8905126121 | Q4_0, 15.7B MoE | **no** |

Config blobs (`*.config.json`) and template layers (`*.template.txt`) are also saved under `fixtures/ollama/manifests/`. `summary.json` has the machine-readable table.

Caveat: Ollama tags are mutable. The library page shows "1 year ago"/"2 years ago" for these tags, so they are stable in practice, but a re-push would change the manifest digest. Pin by checking `/api/tags[].digest` against the values above.

## 6. Model family release dates

| Family | Date | Source | Verdict |
|---|---|---|---|
| Qwen2.5-Coder (1.5B, 7B) | 2024-09-19 | Qwen blog "Qwen2.5" `article:published_time` 2024-09-19 (https://qwenlm.github.io/blog/qwen2.5/); tech report arXiv 2409.12186 v1 2024-09-18; HF `Qwen/Qwen2.5-Coder-7B-Instruct` repo created 2024-09-17 | VERIFIED (2024-09-19 public announcement) |
| Qwen2.5-Coder full family (0.5B/3B/14B/32B) | 2024-11-12 | https://qwenlm.github.io/blog/qwen2.5-coder-family/ (published 2024-11-12) | VERIFIED |
| Qwen3-Coder (480B-A35B) | 2025-07-22 | https://qwenlm.github.io/blog/qwen3-coder/ (`article:published_time` 2025-07-22T21:00:00) | VERIFIED |
| Qwen3-Coder-30B-A3B (the Ollama `30b` tag) | 2025-07-31 | HF `Qwen/Qwen3-Coder-30B-A3B-Instruct` createdAt 2025-07-31T07:04:55Z. No dated official announcement retrieved | UNVERIFIED (HF repo-creation proxy only). Not used: this model is not in `config/*.yaml` |
| DeepSeek-Coder (1.3B/6.7B/33B) | late Oct / early Nov 2023 | GitHub repo `deepseek-ai/DeepSeek-Coder` created 2023-10-20; HF `deepseek-coder-6.7b-instruct` created 2023-10-29; arXiv 2401.14196 v1 2024-01-25. No dated official announcement found; the commonly cited 2023-11-02 was not confirmed | Announced date UNVERIFIED: no primary source states one (section 7). VERIFIED upper bound: the GitHub repo was public by 2023-11-02T15:15:18Z. The configs use `release_date: 2023-11-02` as that bound (decided 2026-12-17, D6 closed): a cutoff at or after the true date only makes REGISTERED_AFTER_MODEL_RELEASE stricter |
| DeepSeek-Coder-V2 | 2024-06-17 | arXiv 2406.11931 v1 2024-06-17; GitHub repo created 2024-06-14; HF Lite-Instruct created 2024-06-14 | VERIFIED (paper date); exact public weight release date UNVERIFIED (between 06-14 and 06-17). Not used: this model is not in `config/*.yaml` |
| Llama 3.1 | 2024-07-23 | `meta-llama/llama-models` `models/llama3_1/MODEL_CARD.md`: "Model Release Date: July 23, 2024"; Meta blog https://ai.meta.com/blog/meta-llama-3-1/ dated July 23, 2024 | VERIFIED |
| Llama 3.2 (1B/3B text) | 2024-09-25 | Meta blog https://ai.meta.com/blog/llama-3-2-connect-2024-vision-edge-mobile-devices/ dated September 25, 2024; first commit of `models/llama3_2/MODEL_CARD.md` 2024-09-25. The current model card says "Model Release Date: Oct 24, 2024", which is the quantized-model update | VERIFIED 2024-09-25 (note the model card discrepancy) |

Raw evidence is in `fixtures/ollama/release-dates/` (`hf_created_at.txt`, `arxiv.xml`, model cards, READMEs).

## Summary verdicts

- `/api/chat` request/response fields as listed: VERIFIED. `tool_calls[].function.arguments` is an **object**.
- `/api/tags` has a per-model `digest` (bare hex = sha256 of manifest): VERIFIED.
- Tools capability: qwen2.5-coder, qwen3-coder, llama3.1, llama3.2 = yes; deepseek-coder, deepseek-coder-v2 = no. VERIFIED.
- qwen3-coder has no tag at or below ~8B (smallest is 30b, 19 GB): VERIFIED.
- Release dates: see the table above. UNVERIFIED: DeepSeek-Coder announced date (the configs use the verified 2023-11-02 upper bound, see the table); Qwen3-Coder-30B-A3B exact public date (HF proxy only; not used, the model is not configured).

## 7. Re-check 2026-12-17: DeepSeek-Coder 6.7B first public release date (DEFERRED D6)

Sources (all fetched 2026-12-17 with `curl -sS --max-time 20 -A "slopguard-verification/0.1"`):
- GitHub repo https://github.com/deepseek-ai/DeepSeek-Coder: REST API repo record, `commits?path=README.md`, `issues?state=all&direction=asc&sort=created`, and the README at early README commits (`a4ba628dfdc2`, `0119ae577997`, `1af85c9ad616`; verifier re-check added `8762a24e103d` and `78570cb79d7f`, see below).
- Hugging Face model card https://huggingface.co/deepseek-ai/deepseek-coder-6.7b-instruct: `/api/models/...`, `/api/models/.../commits/main` (full commit history, 27 commits), `/api/models/.../discussions`.
- Paper arXiv 2401.14196: abstract page and the HTML full text (https://arxiv.org/html/2401.14196v2).
- Official project page https://deepseekcoder.github.io/.
- Ollama library pages https://ollama.com/library/deepseek-coder and `/tags`.

Observations:
- **No primary source states a release date.** The current GitHub README has no news section. The README at the oldest README commit (`a4ba628dfdc2`, "init project", 2023-11-02T14:07:09Z) and at `0119ae577997` (4th oldest, 2023-11-02T15:16:57Z) and `1af85c9ad616` (12th oldest, 2023-11-03T15:43:08Z) has no "news", "release", "announce" or "2023" text either. (Correction by the verifier, 2026-12-17: an earlier wording called these "the three oldest" README commits. They are not. The 2nd and 3rd oldest are `8762a24e103d` "update result.jpeg" and `78570cb79d7f` "update result.png". The verifier fetched the README at those two commits as well, and neither has a match. So the five commits checked are the four oldest plus the 12th, out of 57.) The current HF model card (`/raw/main/README.md`, 3,574 bytes) has no "news", "release", "announce" or year text either. The project page has no date. The paper (v1 submitted 2024-01-25, v2 2024-01-26) does not say when the models were released. Its only "November 2023" is a LeetCode problem "released in November 2023, after our data collection".
- GitHub: the repo was created 2023-10-20T06:38:01Z, but `created_at` does not show when it became public. Issues #1 (2023-10-27) and #2 (2023-11-01) are pull requests by `COLLABORATOR`s. **The first issue from outside the project is #3, 2023-11-02T15:15:18Z** ("Discussion about possible contamination?"), followed by #4 16:59Z and #5 19:14Z on the same day. The oldest commit that touches README.md is 2023-11-02T14:07:09Z ("init project"). PR #1 is older than that commit, which suggests the history was squashed before publication. This is an inference, not a documented fact.
- Hugging Face `deepseek-coder-6.7b-instruct`: `createdAt` 2023-10-29T11:01:36Z ("initial commit"), weights "upload models" 2023-10-29T11:30/12:32Z, then README edits from 2023-11-01. The API does not say when the repo was made public. The first community discussion is #1 at 2023-11-05T15:41:45Z, and the first community PR is #2 at 2023-11-05T16:20:35Z.
- Ollama: `deepseek-coder:6.7b` = `ce298d984115`, 3.8GB, "2 years ago". The library page's "Updated" tooltip reads `Dec 28, 2023 1:05 AM UTC`. That is Ollama's last update of the library entry, not the upstream release date.
- Secondary sources (Epoch AI and similar trackers, found with WebSearch) give 2023-11-02. These are not primary sources and are not used as evidence.

Fixture: `fixtures/ollama/release-dates/deepseek-coder-6.7b_timeline_2026-12-17.txt` (all of the API rows above, verbatim).

| ID | Claim | Verdict | Notes |
|---|---|---|---|
| D6-a | A primary source (README news, model card, paper, project page) states the first public release date of DeepSeek-Coder 6.7B | **UNVERIFIED** | Not stated anywhere that was checked (see above) |
| D6-b | The GitHub repo was publicly visible by 2023-11-02T15:15:18Z | **VERIFIED** | First issue from a non-collaborator (GitHub API). This is an upper bound on the public date, not an announcement |
| D6-c | The HF 6.7B-instruct weights were uploaded on 2023-10-29 and were public by 2023-11-05T15:41:45Z | **VERIFIED** | HF commit history and first community discussion. The public-visibility date between these is not observable |
| D6-d | The Ollama library entry `deepseek-coder` was last updated 2023-12-28 01:05 UTC | **VERIFIED** | `title` attribute on ollama.com/library/deepseek-coder. This is an Ollama date, not the upstream release |

Recommendation for the owner (D6): if a `release_date` is needed, `2023-11-02` is the earliest date that primary evidence supports (GitHub publication-day activity). Record it as "first observed public activity", not as an announced date. An owner who wants an announced date would have to find DeepSeek's own announcement post (for example on DeepSeek's social media accounts, which were not fetched here).

Decision (refinement pass 1, R6): `config/smoke.yaml` and `config/full.yaml` set `release_date: 2023-11-02` with a comment saying what it is. The model was public no later than that day (D6-b), so the true release date is on or before it. `release_cutoff` counts a name first seen up to the end of that day as knowable, so a cutoff at or after the true date can only turn a REGISTERED_AFTER_MODEL_RELEASE verdict into an ordinary existing name, never the reverse. D6 is closed; an announced date would only tighten the cutoff.


Verifier re-check (2026-12-17, independent pass): GitHub issues #1-#5, the HF commits (27) and discussions (23), and the Ollama tooltip and tag row were re-fetched. All match. HF discussion #1 was opened by an individual user account, not by the deepseek-ai organisation, which supports D6-c. The earlier source description of "the three oldest README commits" was corrected above, and a commit list was appended to the fixture. Verdicts are unchanged: D6-a UNVERIFIED; D6-b, D6-c and D6-d VERIFIED. D6-d is the date of the library page ("Updated" tooltip), not a per-tag date for `6.7b`.
