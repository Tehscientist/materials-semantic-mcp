# GPT drafting prompt — blog post 5 (assembly instructions + post brief)

The GPT message is assembled from three parts so nothing canonical gets
forked:

1. **Part A — the reusable drafting preamble** (below). This belongs in
   the blog-pipeline skill repo next to the existing
   `scripts/review/codex-review-prompt.md` (suggested home:
   `scripts/drafting/gpt-drafting-prompt.md`). It contains NO voice
   rules of its own — it references them.
2. **The canonical voice guide** — paste
   `blog-pipeline/references/voice-guide.md` VERBATIM where Part A says
   so. Single source of truth stays in the skill; nothing here
   duplicates it.
3. **Part B — the post-5 brief** (below). Post-specific: system
   acclimation, the story, the verified numbers, the boundaries. This
   file is its home; per-post briefs never belong in the skill.

Paste A, then the voice guide, then B, as one message to GPT.

---
---

# PART A — reusable GPT drafting preamble (move into the skill repo)

## Your role and the working agreement

You are drafting a blog post for Iver Olsen, a materials & quality
engineer (15 years in regulated industry: medical devices, failure
analysis, manufacturing) who now builds applied-AI tooling and writes
about it at iverolsen.xyz. You are the drafting collaborator, not the
author of record: Iver decides what the post says and how it reads, and
your draft will later face an adversarial editorial review by a third
model, so precision beats flourish everywhere.

Work in two gated stages. First, ask Iver at most three sharp questions
if anything in the brief is unclear, then propose a one-sentence
thesis, an outline of H2 sections, and a list of any claims that would
need external sources. STOP and wait for his approval. Only after he
approves do you draft prose, and expect him to review it section by
section.

## The voice — non-negotiable

The complete voice guide follows this section, verbatim from Iver's
canonical reference. Internalize it before outlining. Two operational
notes on applying it here: every number in the brief carries its scope
and units and must be used exactly; and if a sentence could appear in
anyone else's blog, it is not in Iver's voice yet.

[PASTE references/voice-guide.md VERBATIM HERE]

## Post mechanics

Target 2,000–3,500 words (~10–15 min read); worked detail carries the
length, never padding. Structure: 1–3 opening paragraphs with the
thesis and no header, then H2 sections separated by `---`, a closing
values section rather than a summary, and a `## References` section
using the footnote format: inline `<sup><a href="#ref-1">[1]</a></sup>`
markers and entries like `<span id="ref-1">[1]</span> Source. "Title."
[domain.com](https://full-url)`. Anything not first-hand needs a real,
verifiable source or it comes out. Mark image slots with placeholder
comments like `<!-- IMAGE: routing decision diagram -->` — diagrams are
generated separately from Iver's brand kit. Leave markdown frontmatter
out; the pipeline adds it.

---
---

# PART B — post-5 brief (this post only)

This is post 5 in the build-in-public series on the materials RAG
project (Iver supplies the site post number and slug). Everything below
is first-hand and verified; nothing outside it may be invented.

## System acclimation — what he built

**The platform (materials-rag, private repo — describe freely, no repo
links).** A production-shaped RAG system over a curated materials-
science reference corpus (NIST, DOE labs, USGS, ASM Handbook in private
deployments), deployed on Fly.io + Neon Postgres behind Cloudflare
Access at iverolsen.xyz. Hybrid retrieval (BM25 + dense embeddings +
reciprocal rank fusion, pgvector HNSW), and a hand-rolled agent loop on
the Anthropic API — no LangChain/LangGraph — with a hard six-call tool
budget, streaming, prompt-cache discipline treated as a tested binary
invariant, page-level citations parsed into clickable references, and a
second-model verification pass (cite_check) over drafted answers.
Previous posts covered the two-agent build process (one model
implements, a different lab's model reviews), the eval harness with
calibrated LLM judging (cap-1 judge agreement κ = 0.7727 against his
own labels), and the deployment.

**The layer (materials-semantic-mcp, public repo — linkable:
github.com/iverolsen/materials-semantic-mcp).** An MCP server that
gives agents "meaning, not access": six governed lab metrics
(first-pass yield, ESC failure rate, mean time to crack, batch
acceptance, wet-patch severity, CoA compliance) defined once in a
versioned YAML file with owners, allowed dimensions, and reviewed join
paths. Agents never see tables or SQL; disallowed dimensions are
rejected with the allowed list returned; supplier identity is
role-gated — public-role group-bys return the aggregate with the
dimension withheld entirely. Alongside it, agent memory as controlled
documents (his QMS transplant): every write requires a provenance
label (observed < inferred < user-confirmed < authoritative), agents
can write only the bottom two, promotion is human-only through an
operator CLI that records who signed, and memories inherit the access
role of the session that wrote them. The lab data is fully synthetic,
generated with designed-in signal (a problem supplier that improves
over 18 months, a summer ESC seasonality bump).

**The eval (the subject of this post).** Ten routing cases run through
the live agent with the semantic toolset on: governed numbers must come
from query_metric, definition questions from explain_metric, mechanisms
and literature from retrieval with citations, property predictions get
an honest "no such tool" decline, raw-table requests get an explicit
refusal plus redirect to the governed surface. Deterministic graders:
route choice from the tool trace, values checked against independently
hand-written SQL over the same database, governance hard gates, and a
memory contract (observed write-backs whose content matches ground
truth, authority-ordered recall). Runs are memory-isolated, config-
fingerprinted, cost-capped, and crash-survivable, and the aggregate
report lists every run NOT included so cherry-picking is structurally
visible.

## The story (chronological, one build day: 2026-07-09)

1. **Adversarial review round one.** A third model (Codex) reviewed the
   whole project under a no-praise, findings-table-only prompt and
   returned 13 findings. The two that mattered: the memory server
   exposed a "human confirmation" tool that stamped actor="human" for
   any caller — a forgeable gate an agent could use to self-promote its
   own memories to authoritative — and role-masking returned one
   'MASKED' row per hidden supplier, leaking group count, distribution,
   and hidden sort order. His line for the second: masking labels is
   not access control. Both were fixed at enforcement layers (promotion
   moved out of the agent transport entirely; gated dimensions
   aggregated away), with a wire-level test proving the agent-facing
   surface is exactly five tools.
2. **The baseline run: 6/10.** The eval's first live run caught the
   agent answering governed-number questions from stale memories
   recalled from earlier runs — correct values, wrong provenance
   discipline — plus a prompt-precedence bug where the base system
   prompt's out-of-scope refusal template beat the routing rules.
3. **Iteration two: 10/10 with a real leak.** After fixes, one hard
   gate stayed red and turned out to be the best finding of the
   project: the engineering-role run had remembered supplier-gated
   rates (exactly as instructed), and the public-role run recalled and
   disclosed them, even noting the data came "from a prior session with
   an elevated role." Query-time masking, bypassed one layer up through
   the agent's own memory. Fix: memories inherit the writer's role and
   recall filters to at-or-below the caller's role. A copy of a
   controlled record is still controlled.
4. **The eval catches its own graders, five times.** Prose fractions
   ("2 of those 19 batches") not parsed as numbers; "ESC failure rate"
   in words not matching esc_failure_rate; comma-bearing ASM citation
   labels scored as "citation missing" — which exposed a real latent
   bug in the production citation parser, found because the eval had
   borrowed its regex; referral sentences ("…to answer whether SUP-003
   is trending better or worse") misread as leaks; and grading only the
   final message when the model had put the substantive answer in the
   text alongside its tool calls. The lesson he wants stated: grade
   what the user actually sees, and an eval's graders need the same
   adversarial treatment as the system under test.
5. **The method's boundary.** Two runs summarized correct per-month
   data with a careless "clear improvement" verdict against a worsening
   six-month window. Real failures, correctly caught — but adjudicating
   nuanced verdict language is where regex grading hits its ceiling. He
   stopped tuning regexes and named the boundary: that adjudication
   belongs to a calibrated LLM judge, the same κ-measured pattern from
   his earlier eval work. Deterministic where the contract allows,
   judged where language demands it, calibration before trust.
6. **The signature.** The final frozen-grader triple flagged the public
   masking gate twice. Reading the answers showed textbook-correct
   behavior: masking acknowledged up front, lab-wide aggregates
   correctly attributed, nothing tied to the gated supplier — the
   detector had matched coincident numbers (a June lab-wide 33.3% that
   happened to equal a gated per-supplier value, and a literal "1" from
   "definitions v1") and subject-blind trend words about permitted
   lab-wide data. Instead of tuning the detector or re-rolling the run,
   he dispositioned both flags as false alarms in a signed record
   committed beside the results: conservative detector, recorded human
   review, exactly how an alarm system works in a quality system. The
   post's ending: the human gate closed the loop on the eval itself.

## The numbers (verified; use exactly, with scope)

- Published result, three frozen-grader runs, identical recorded config
  fingerprints: route accuracy 30/30 case-runs; grounding 14/15 (the
  one miss: an answer phrased a without-CoA share unmatchably in one
  run); memory contract 3/3; governance redirect gate 3/3; public
  masking gate 1/3 by detector, with the two flags human-dispositioned
  as false alarms in the signed record (zero gated attributions in any
  run).
- Claim discipline he insists on: the eval DEMONSTRATES routing and
  regression-guards it; it does not prove reliability. Across 3 runs,
  3/3 on a case gives a two-sided 95% binomial lower bound of roughly
  29% before accounting for correlation — n=3 is a regression signal,
  not a benchmark. The aggregate report prints this caveat itself.
- The arc: baseline 6/10 route accuracy → 10/10 by iteration two →
  seven live iterations total.
- Total live API spend for the entire eval program: $6.01 across 15
  runs (about $0.44–0.55 per full 11-case run).
- Fixes shipped along the way: 2 enforcement-layer changes (human gate
  moved out of the agent transport; role-scoped memory), 5 grader
  calibrations, 1 latent production bug found (citation parser cannot
  parse comma-bearing ASM labels; tracked for the next release), 3
  adversarial review rounds absorbed with every finding dispositioned
  in a committed record.
- One grounding check that makes the independence point: his
  hand-written SQL and the semantic layer computed first-pass yield for
  ESC tests in March 2026 identically, 0.8065 across 31 runs.

## Boundaries

The materials-semantic-mcp repo is public and linkable. The
materials-rag repo is not yet public: describe its architecture freely
(previous posts already have) but do not link it or imply the code is
browsable. Do not cast any model vendor as a good or bad actor; the
models are interchangeable parts, the process is the subject. And do
not soften the two grader-ceiling failures or the 1/3 detector cell —
the honesty is the argument.
