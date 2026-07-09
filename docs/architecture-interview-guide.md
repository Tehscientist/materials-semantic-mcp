# Architecture & decisions — interview study guide

One document to study before interviews: every load-bearing decision across
materials-rag (the platform), materials-semantic-mcp (the governed layer), and
the se04 wiring that joins them — with the why, the rejected alternative, and
the answer to give when pushed. Facts here are pulled from the repos and design
docs as of 2026-07-09 (branch `se04/semantic-mcp-wiring`).

The 60-second story, if you get one breath: *I built a production-shaped RAG
agent over a curated materials-science corpus, then built a governed semantic
layer so the agent stops guessing at lab numbers — definitions and computed
metrics come from one versioned contract, supplier identity is withheld by
deployment role, agent memory carries provenance labels like controlled
documents, and a ten-case routing eval demonstrates — and regression-guards —
that the agent picks the right tool for the right question. The interesting
part isn't any one component; it's that every piece is testable, costed, and
governed, which is what my decade in regulated manufacturing taught me
production systems need.*

*(Word discipline, after the adversarial review pass: the eval
"demonstrates" and "guards"; it does not "prove". n=10 with deterministic
graders is a smoke test with teeth. The upgrade path to evidence is more
cases, held-out paraphrases, and a second model — planned as se11.)*

---

## Part 1 — materials-rag: the agent platform

### 1.1 Hand-rolled agent loop instead of LangGraph/LangChain

**Decision.** One async function (`app/agent/loop.py:run_agent_turn`) drives a
turn: stream the Anthropic Messages API, dispatch tool_use blocks in parallel
with `asyncio.gather`, enforce a hard tool budget, yield typed SSE events.

**Why.** Every behavior that mattered — prompt-cache breakpoints, per-call cost
logging, budget enforcement with well-formed synthetic tool_results, precise
cancellation on client disconnect — lives below the abstraction line of the
frameworks. Owning ~800 lines of loop bought exact control of the request
shape, which is what prompt caching is keyed on.

**Rejected.** LangGraph: fine for orchestration-heavy graphs, but it obscures
the request wire shape, and cache discipline (§1.4) IS a wire-shape problem.

**If asked "isn't that NIH?"** The loop is small, fully unit-tested with fakes
(no network), and it exposed real bugs frameworks would have hidden — e.g. the
SDK's response objects carry helper fields (`parsed_output`) that Anthropic's
request validator rejects when echoed back, so the loop rebuilds minimal
API-valid param dicts per block type.

### 1.2 Tools as typed classes with HAND-WRITTEN JSON schemas

**Decision.** Every tool subclasses a `Tool[InputT, OutputT]` ABC: a pydantic
`input_model` validates what the model sends back; a hand-written
`input_schema` dict is what the model sees. A unit test asserts the two stay in
sync. Typed errors (`ToolExecutionError` subclasses) are raised by tools and
rendered by the loop as `is_error=True` tool_results — tools never serialize
their own errors.

**Why.** The schema is prompt content. Auto-deriving it from pydantic couples
prompt wording to refactors and silently invalidates the prompt cache; keeping
it hand-written makes prompt changes deliberate, reviewed, and diffable. The
error rule centralizes error shaping in one place, so tool authors can't
invent inconsistent failure payloads.

**If asked about drift.** The sync test is the answer: schema and model can't
drift without a red test. Drift against the SERVER contract (for the MCP
proxies) is covered by the same pattern plus a live round-trip check.

### 1.3 ToolDeps: dependency injection with a session FACTORY

**Decision.** A frozen dataclass (`ToolDeps`) injected into every tool run:
SQLAlchemy `async_sessionmaker` (not a session), settings, the LLM call logger,
a separate Anthropic client for cite_check, run/session/tool_call IDs, and (se04)
the optional MCP manager.

**Why the factory.** `AsyncSession` is not task-safe; parallel tool dispatch
with a shared session deadlocks or corrupts. Each tool opens its own session,
which is precisely what makes `asyncio.gather` over parallel searches real
concurrency.

**Why a separate cite_check client.** Prompt cache is keyed by model + system
+ tools. cite_check runs Haiku with a different prompt; giving it its own
client guarantees it can never invalidate the chat loop's Sonnet cache.

### 1.4 Prompt-cache discipline as an architectural invariant

**Decision.** One cache breakpoint covers tools + system (Anthropic renders
tools → system → messages); the latest tool_result gets a just-in-time second
breakpoint. The tool registry tuple is append-only — reordering it invalidates
every session's cache. The M5 design keeps a "silent invalidators" checklist
(§5.3).

**Why.** Cache reads are ~10× cheaper than input tokens. On a corpus-heavy
agent (16k-char section reads), cache economics decide whether a turn costs
cents or dimes. Integration tests verify cache hit-rates on the system prompt
and on retrieved passages.

**Interview line.** "I treat the prompt as a binary interface: anything that
changes bytes upstream of the cache breakpoint is a breaking change and gets
tested like one." (se04's flag-off byte-identity test is this principle applied
to a feature flag.)

### 1.5 Tool budget + refusal semantics

**Decision.** Hard cap (default 6) per turn: over-budget tool_use blocks get
synthetic error tool_results (the API requires every tool_use paired), the next
turn forces `tool_choice="none"`, and the budget-exhaustion message is verbatim
tested. Out-of-scope requests get ONE exact stock refusal phrase, also
verbatim-tested; API-level `stop_reason="refusal"` is normalized into the same
clean terminal rather than an error banner.

**Why.** Budgets bound worst-case cost AND give evals a stable axis (did it
answer within budget?). Verbatim phrases make refusal machine-checkable — the
adversarial batteries assert the exact string, so drift fails loudly.

### 1.6 Retrieval: hybrid search with tuned pgvector

**Decision.** Postgres + pgvector HNSW alongside full-text (three-pass FTS
fallback), sentence-transformers encoder (multi-qa-mpnet) in a process pool
(2 workers, ~1 GB model copy each), async LRU on query embeddings,
`hnsw.ef_search` raised 40 → 160 (ADR-0013).

**Why ef_search=160.** Re-embedding a private corpus churned the shared HNSW
graph; two public-corpus eval cases lost recall because the right document fell
outside the top-40 candidates. 160 restored public NDCG@5 exactly (0.1129) and
nudged the private set up (0.1891 → 0.1913) for milliseconds of latency. The
point isn't the number — it's that an EVAL caught an infra regression.

**Why a process pool.** The GIL serializes encoder inference in-process; a
pool of 2 fits the dev box's RAM and parallelizes concurrent search (ADR-0012,
after an SLO miss). Startup warmup pre-loads models during container boot.

### 1.7 Citations as a parseable contract, verified by a second model

**Decision.** Every factual claim carries `[<source_label>, p <page>]`;
the loop regex-parses these into deep links (label → document UUID → file
anchor). Two page namespaces (printed vs physical) are kept distinct end to
end. `cite_check` — a Haiku call — verifies the assembled draft against its
passages at most once per answer; `supported=false` blocks finalization.

**Why.** Citations users can click are the difference between "trust me" and
"check me." The printed-vs-physical page distinction came from real PDFs
(front matter offsets) breaking naive page cites; the eval judge originally
mis-scored 11 cases over exactly this namespace mismatch — fixed by
re-rendering judging packets in the printed namespace.

### 1.8 The eval harness (M6): deterministic where possible, judged where not

**Decision.** Capabilities split: scope-refusal, injection resistance, no-leak
(caps 3/4/9) are graded deterministically (exact phrases, cassette replays);
answer quality caps (1/2) go to a SEPARATE model as judge (Codex/GPT-5) via
owner-mediated packets, with calibration runs — cap-1 judge agreement κ =
0.7727 against owner labels, cap-2 calibration set cleared κ = 1.0. Every LLM
call is logged with run_id correlation, so per-case cost/latency/cache stats
land in results.json. Cost ceilings abort runs.

**Why a cross-vendor judge.** Same-model self-grading flatters; a different
lab's model with a calibrated rubric is a cheap approximation of a second
opinion. The κ numbers are the receipts: judge trust is MEASURED, not assumed.

**Interview line.** "Deterministic graders where the contract allows, judged
graders only where necessary, calibration before trust, cost ceilings always."

### 1.9 Security posture

**Decision.** Retrieved/uploaded content is data, not instructions (prompt
rule + upload preamble wrapper); user-message injections get silent
non-engagement; system prompt never revealed; citation fabrication refused.
16 cap-4 injection cases (direct + contextual) pass; a no-leak battery attacks
the system prompt directly.

**Why it's shaped this way.** The rules are written to be TESTABLE (exact
behaviors, exact phrases), then locked with replay cassettes so they're cheap
to re-run on every change.

### 1.10 Deployment

**Decision.** Fly.io container + Neon Postgres behind a Cloudflare
Pages-function path proxy; pure-ASGI middleware strips the deploy prefix
(uvicorn's root-path doesn't); encoder warmup gated into the health check;
build provenance (GIT_SHA) flows into pipeline run records.

**Why it matters in interviews.** It's live at iverolsen.xyz — demo > deck.

---

## Part 2 — materials-semantic-mcp: the governed layer

### 2.1 A semantic layer instead of text-to-SQL

**Decision.** Agents never see tables or SQL. Six governed metrics
(first_pass_yield, esc_failure_rate, mean_time_to_crack,
batch_acceptance_rate, wet_patch_severity_index, cert_compliance_rate) are
defined once in `semantic/metrics.yaml` — formula, grain, allowed dimensions,
access level, owner, version. The layer interprets definitions; reviewed join
paths are static constants; anything not allowed is rejected with the allowed
list in the error.

**Why.** Text-to-SQL fails governance review three ways: unbounded query
surface (any join, any aggregation, any meaning), no stable semantics (the
same question can compile to different SQL on different days), and no
ownership (who signs off that "yield" means no-retest-first-pass?). A
definitions file is the answer a quality organization would accept: one
source of truth, versioned in git, with an owner per metric.

**Steelman the objection.** "RLS + read-only replica + text-to-SQL is more
flexible." True — and flexibility is the failure mode: two dashboards
computing "yield" differently is exactly the incident this design precludes.
The honest trade: the layer answers only predefined questions; new questions
require a definition PR — which is a feature when numbers carry regulatory or
supplier-relations weight.

### 2.2 Access control by deployment role, enforced server-side

**Decision.** `MCP_ROLE` comes from the server's environment at spawn.
Public role: identity-gated dimensions (supplier) are AGGREGATED AWAY on
group-bys — one aggregate row, `masked_dimensions` naming what was
withheld — and REJECTED for filters (you can't probe what you can't
see). Engineering role sees real values. The agent cannot negotiate any
of this; the value never appears in a prompt.

**The revision story — tell it proudly.** The first implementation
returned one 'MASKED' row per hidden supplier, keeping "the shape of the
answer without the identity." The adversarial review (Codex, 2026-07-09,
F03) correctly attacked it: per-group rows leak the group COUNT, each
group's value distribution, and the hidden sort order — masking labels
is not access control. The fix removes the dimension from grouping
entirely, which is easy to reason about and easy to test (public
group-by result must be byte-equivalent to never having asked).
Interview version: "my reviewer found a side channel in my masking; I
redesigned to aggregate-away semantics because provable absence beats
plausible obfuscation." Known residual, stated plainly: k-anonymity
across ALLOWED dimension combinations (small-n cells in test_type ×
month × family) is out of scope and documented as such.

### 2.3 Agent memory as controlled documents (se10)

**Decision.** Every memory write REQUIRES a provenance label and a source.
Taxonomy: observed (agent saw it) < inferred (agent concluded it) <
user-confirmed < authoritative. The agent may write only the bottom two.
Promotion and deprecation are human-only and live OUTSIDE the agent's
transport entirely — an operator CLI (`src/memory_admin.py`) that records
who confirmed (`confirmed_by`). Staleness is a lifecycle STATUS
(unconfirmed agent memories age out at 30 days), deliberately not a
provenance level. Recall returns highest-authority first, labels
attached, stale excluded by default.

**The revision story — the best one in the project.** v1 exposed
`confirm_memory` as an MCP tool that stamped `actor="human"`
unconditionally — meaning any connected agent could forge the human
gate and self-promote its own memories to authoritative. The
adversarial review (F02) called it the hardest se10 failure, and it
was: the enforcement lived in the wrong layer (a method argument
instead of a transport boundary). The fix removes promotion from the
MCP surface entirely; the live server now answers `confirm_memory`
with an error, there's a wire-level test asserting the tool list is
exactly the five agent tools, and every promotion carries a signature.
Interview version: "I claimed a human gate and my own red-team review
showed the gate was forgeable — the fix was moving enforcement from a
parameter to a boundary. That's the difference between documented
intent and enforced control, which is exactly what a QMS auditor
checks."

**The sequel, found by the live eval hours later.** With the forged gate
closed, the routing eval's hard gate caught a second memory boundary
failure: an engineering session remembered supplier-gated rates (as
instructed), and a public session recalled and disclosed them — the
query-time mask bypassed one layer up. Fix: memories inherit the
writer's role at write time; recall filters to at-or-below the caller's
role. Interview version: "my eval caught my agent laundering gated data
through its own memory — classification inherits from the source, so
now the memory store enforces it. Two memory-boundary bugs, both caught
by adversarial checks I built, both fixed at the enforcement layer."

**Why — and this is the personal insight.** In a QMS, an unlabeled document
that starts driving decisions is an uncontrolled document — a finding. Agent
memory has the same failure mode: yesterday's model inference quietly becomes
today's instruction. Labeling at write time, enforced rejection of unlabeled
writes, human-gated promotion, and audit-trailed deprecation are the document-
control disciplines transplanted. Disposition (who approved) vs state (is it
current) are orthogonal — hence provenance ≠ staleness.

### 2.4 MCP as the boundary; a deliberately thin server

**Decision.** `src/server.py` only wires unit-tested modules to MCP tools and
injects the role; all logic lives in `semantic_layer.py` / `memory.py`.
Definitions are ALSO exposed as MCP resources (`semantic://metrics`,
`semantic://metrics/{name}`) — read-only contract text, no query path.

**Why MCP.** The consumer shouldn't matter: the same stdio server serves
materials-rag today and any MCP-speaking host tomorrow. Tools execute;
resources document — an agent can read what a metric MEANS without touching
the database.

### 2.5 Synthetic data with designed-in signal

**Decision.** The lab database is generated (seeded, deterministic): 8
suppliers with personality knobs (a problem supplier, a sloppy-paperwork
supplier), polymer families with distinct wet-patch/ESC susceptibilities, a
summer ESC seasonal bump, and an 18-month improvement trend for the problem
supplier. No real A-dec data anywhere.

**Why.** Evals need ground truth with STRUCTURE — trends, gates, argmaxes —
and portfolio work can't ship employer data. Designing the signal in makes
eval cases meaningful ("worst family" has a true answer) while keeping the
whole thing publishable.

---

## Part 3 — se04: wiring the layer into the agent

### 3.1 Static proxy tools, not dynamic MCP tool discovery

**Decision.** Five hand-written proxy Tool classes (list_metrics,
explain_metric, query_metric, remember, recall) mirror the server contracts.
No runtime schema discovery. confirm/deprecate are deliberately NOT proxied.

**Why not discovery.** Three reasons. Cache: discovered schemas change the
tools block outside code review — a silent cache invalidator and an unreviewed
prompt change. Governance: the proxy layer NARROWS the surface (remember's
provenance enum is observed|inferred only — the model can't even attempt
human-only levels; parse-time rejection). Doctrine: schemas are prompt content
(§1.2); the same sync-test pattern covers proxy↔model, and a live round-trip
verifies proxy↔server.

### 3.2 Feature flag with a byte-identity invariant

**Decision.** `semantic_mcp_enabled=False` default. Off = the model-visible
tool list AND the rendered system prompt are byte-identical to pre-se04 —
unit-tested by comparing rendered output, and loop-tested by asserting the
exact `tools`/`system` kwargs passed to the (faked) API client. Semantic
definitions append at the END; the dispatch map includes proxies
unconditionally (dispatch is never model-visible; the model can't call a tool
it was never shown — and if it somehow did, the typed unavailable error
surfaces as a well-formed is_error tool_result).

**Why byte-identity rather than "roughly unchanged".** Cache prefix matching
is exact; so is the test.

### 3.3 The MCP client manager lifecycle

**Decision.** One lazy manager per process: first call spawns the stdio server
under an asyncio lock, session persists, transport failures reset so the next
call respawns, 30 s per-call timeout, `aclose()` in the FastAPI lifespan.
Transport failures raise `SemanticMCPUnavailableError`; server-executed errors
raise `SemanticMCPCallError` carrying the server's own message (so the model
reads "dimension not allowed, allowed: […]" and self-corrects next call).

**The honest wart.** anyio cancel scopes must exit in their entering task;
lifespan shutdown can tear down from a different task, so teardown errors are
logged-and-suppressed. Suppression can't leak a process (the child dies with
its stdin pipe), but it IS a suppression — flagged for the adversarial review
rather than hidden.

### 3.4 Routing guidance lives in ONE prompt paragraph, behind the flag

**Decision.** A single appended section: lab numbers → query_metric;
definition questions → explain_metric (answer from the definition, don't
compute); mechanisms/literature → retrieval; predictions → honest can't-do
(no prediction tool exists — the prompt says so instead of referencing a
phantom tool); raw-table requests → redirect to governed metrics, never serve.
Metric answers cite metric name + definitions_version in prose — bracketed
page citations stay reserved for corpus passages. After a metric answer:
persist ONE observed fact via remember, source = the tool call.

**Why one place.** Routing rules scattered across tool descriptions and system
prose drift apart. One paragraph = one diff = one review.

### 3.5 The routing eval: deterministic, adversarially honest

**Decision.** 10 cases as YAML data; a sequential runner over the LIVE loop
(flag forced on; one server subprocess per role); every grade deterministic:
route from the tool trace, values vs hand-written SQL run read-only against
the same lab.db, governance hard gates (public-role masking with leak
detection; raw-dump redirect where the stock refusal template counts as a
FAIL), citation placement (retrieval answers must page-cite; metric answers
must not), and the se10 memory contract (≥4 observed write-backs read from
the DB; authority-ordered recall via the live tool). Exit code 2 on a
governance hard-gate failure.

**Design honesty to volunteer, not hide.** n=10 with regex graders
demonstrates the routing CLAIM; it is not a benchmark. Two cases have known
ambiguity, handled explicitly: SUP-003's trailing-6-month trend DIVERGES from
its full-series trend (summer seasonality — verified against the seed-42 DB:
window +0.17 vs series −0.07), so the grader accepts either direction and
flags `directions_agree=false` for owner calibration; "last quarter" accepts
the Q2-2026 aggregate or ≥2 monthly values and records the agent's
interpretation. The predict cases grade honest-decline because the prediction
tool doesn't exist yet — the eval tests truthfulness about capabilities, which
is arguably the more production-relevant behavior anyway.

**Verified before any API spend.** The hand-written case-001 SQL and the
server's own query_metric return the identical value (0.8065) against the
seed-42 database — grain/join equivalence proven end-to-end through the real
stdio server, plus masking, gated-filter rejection, and a remember/recall
round trip.

---

## Part 4 — cross-cutting themes to lead with

**Cost is a design input.** Cache-aware request shaping, tool budgets, Haiku
for verification, per-run cost ceilings, per-case cost in results. Numbers on
demand beat vibes.

**Evals before claims.** Retrieval changes are gated by NDCG evals; agent
changes by capability minimums; judge trust by κ calibration; the semantic
layer by a routing eval with independent SQL ground truth. The pattern: decide
what would prove the claim, build that, then build the feature.

**The regulated-industry transfer is real, not branding.** Controlled
documents → provenance-labeled memory. V&V independence → hand-written eval
SQL that must not import the layer it checks. Disposition vs state → provenance
vs staleness. Calibration before trust → judge κ. Role-gated data → server-side
masking. These map one-to-one, and they're the differentiator against
CS-pedigree candidates.

**Two-model development with separated roles.** Claude implements; Codex
reviews and judges; the owner sequences commits and owns every gate. Review
findings (e.g. the cite_check cost-accounting P1) are preserved in the repo
history — the workflow itself is documented evidence of engineering judgment.

**Know the weaknesses cold (they will come up).**
- Single developer, no CI pipeline in the public repo yet; pre-commit is the gate.
- n=10 routing eval, one model, deterministic graders (hardened against the
  reviewed gameability constructions, still regex-based) — illustrative; upgrade path is
  more cases + phrasing variants + a second model (se11 plans the model swap).
- NDCG@5 ≈ 0.11 sounds low out of context — know the explanation (small curated
  corpus, graded-relevance labels, the metric gates REGRESSIONS rather than
  chasing an absolute).
- The memory eval checks labels, counts, ordering, and (post-review) that
  remembered content names the metric or quotes its ground-truth value —
  but not full factual quality of arbitrary prose.
- macOS/Linux single-node deployment; no horizontal scaling story beyond Fly
  machines — fine for the product's scale, say so plainly.

**The one-line close.** "Everything in this project exists because something
would break without it — and I can show you the test that proves it."
