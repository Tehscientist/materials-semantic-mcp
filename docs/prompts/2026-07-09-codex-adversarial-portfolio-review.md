# Codex prompt — adversarial portfolio review (materials-semantic-mcp + se04 wiring)

Paste everything below this line into a fresh Codex window with repo access.

---

## Role

You are performing an adversarial review of a portfolio project. The author is a
materials & clinical engineering manager transitioning into applied AI/ML /
forward-deployed engineering roles, and this project is a centerpiece exhibit.
Your job is NOT to be encouraging. Your job is to find the things a skeptical
staff engineer at a hiring company would find — in the code, in the structure,
and in the framing — before they do.

Assume the reader of your review can handle blunt findings. Do not soften.
Do not rewrite code; review it. Every finding needs a file:line (or file:section)
reference and a concrete fix direction.

## What you are reviewing

Two repositories, one thesis.

1. `~/Documents/Playground/materials-semantic-mcp` — the whole repo (it is small
   by design). A governed semantic layer over a synthetic materials-lab SQLite
   database, exposed to agents via an MCP stdio server, plus an agent memory
   store with enforced provenance labels (se10). Definitions live in
   `semantic/metrics.yaml`; all governance logic in `src/semantic_layer.py` and
   `src/memory.py`; the MCP surface in `src/server.py`; tests in `tests/`.

2. `~/Materials Engineering RAG/materials_rag` — ONLY the se04 branch work, i.e.
   branch `se04/semantic-mcp-wiring`, commits `9ecf626` (wiring), `e3cbb3d`
   (lockfile), `60f48db` (routing eval). Diff against `main`. The wider repo is
   context (read what you need to judge the integration), not the review target.

The thesis under test: **"agents shouldn't guess at governed numbers — they
should route: definitions and computed metrics from a semantic layer, mechanisms
from retrieval, and honest refusal where no capability exists — with memory
write-backs that carry provenance labels like controlled documents."** The
routing eval (`eval/routing/` in materials_rag) is the proof artifact; its
results feed a blog post.

## Review axes — in priority order

### 1. Are we answering the right questions? (portfolio framing)

This is the axis the author most wants attacked.

- Does the project demonstrate judgment a hiring manager for an FDE / applied-AI
  role actually screens for (production thinking, governance, eval discipline,
  cost awareness) — or does it demonstrate effort on the wrong abstractions?
- Is the semantic-layer thesis defensible against "why not just text-to-SQL with
  a read-only replica and row-level security?" Steelman that objection and judge
  whether the repo's docs answer it.
- Is the QMS / controlled-document framing of memory provenance (se10) a genuine
  insight from the author's regulated-industry background, or dressed-up CRUD?
  Which parts would survive a hostile interview question?
- Does the 10-case routing eval PROVE the routing claim, or merely illustrate
  it? n=10, single model, deterministic regex graders — say plainly what claims
  the results can and cannot support, and what the minimum credible upgrade
  would be (more cases? seeds? a second model? held-out phrasing variants?).
- Is there anything conspicuously missing that a reviewer would expect from
  "portfolio-level" work (CI, coverage signal, a README that lands the thesis in
  60 seconds, a demo path that works on a fresh clone)?

### 2. Eval integrity (this is where adversarial reviews earn their keep)

- Gameability: the graders are regex + tool-trace checks
  (`eval/routing/graders.py`). Construct concrete answers that PASS while being
  wrong, and answers that FAIL while being right. Judge each grader's blast
  radius; propose the smallest hardening that meaningfully reduces it.
- Known soft spots the author already flagged — judge whether the handling is
  honest or a fudge: (a) case routing-005's trailing-window vs full-series trend
  divergence (seasonality) is accepted EITHER way and flagged
  `directions_agree=false`; (b) case routing-009's "last quarter" ambiguity
  accepts aggregate OR ≥2 monthly values; (c) cases 4/8 grade honest-decline
  because the prediction tool doesn't exist yet.
- Ground truth: `eval/routing/ground_truth.py` SQL is hand-written to be
  independent of `semantic_layer.py`. Verify the independence is real (same
  joins ≠ same bugs?) and check each case's SQL against the metric definitions
  in `semantic/metrics.yaml` for silent grain mismatches.
- Memory scoring: ≥4 observed write-backs + authority-ordered recall. Can an
  agent pass this while writing garbage memories? Does the eval distinguish
  "wrote something labeled observed" from "wrote the right fact"?

### 3. Code quality

- materials-semantic-mcp: SQL construction in `semantic_layer.py` (f-string
  assembly from YAML-defined exprs — injection surface? governance bypasses?
  `_safe_alias` sufficiency?), error taxonomy, sqlite connection lifecycle,
  the server's role handling (`MCP_ROLE` env), test coverage vs the governance
  claims (is every enforcement path actually tested?).
- se04 wiring in materials_rag: `app/agent/mcp_client.py` (lazy spawn under an
  asyncio lock, respawn-on-transport-failure, anyio cancel-scope teardown
  suppression — is the suppression justified or is it hiding a real lifecycle
  bug?), the proxy tools' hand-written schemas vs the server contracts (drift
  risk and the sync tests), the flag-off byte-identity invariant and its tests,
  `ToolDeps.semantic_mcp` threading, prompt-cache discipline claims (M5 §5.3).
- The routing runner (`eval/routing/runner.py`): sequential-by-design rationale,
  cost ceiling behavior, trace fidelity, failure handling (does a mid-run crash
  produce a usable partial result?).

### 4. Project structure & docs

- Two repos: right split, or should the eval live beside the server it tests?
  Where would a newcomer stumble?
- Naming drift: design doc says `evals/routing/`, repo has `eval/routing/`;
  the routing eval self-contains its case schema instead of extending
  `app/schemas/eval_cases.py`. Justified divergences or papercuts?
- Do the docs (design docs under `docs/plans/`, commit messages, README) tell
  one coherent story, or do they contradict each other anywhere?

## Ground rules

- Run the test suites if your environment allows (`uv run pytest tests/unit -q`
  in materials_rag; `pytest` in materials-semantic-mcp). Do not run
  `agent-eval routing` — it spends live API money; review it statically.
- Cite evidence. "This feels off" is not a finding.
- Separate FACTS (verifiable in the diff) from JUDGMENTS (your read). Both are
  welcome; label them.
- If you find nothing on an axis, say so explicitly — silence is ambiguous.

## Output contract

1. **Verdict** (≤10 lines): is this portfolio-ready today? If not, what is the
   shortest path? Answer the "right questions" axis directly.
2. **Findings table**: `ID | Severity | Axis | Location | Finding | Suggested fix`.
   Severities: P1 = would embarrass the author in an interview or breaks a
   stated invariant; P2 = a reviewer would flag it, worth fixing before public;
   P3 = polish. No P4s — cut them.
3. **Eval gameability appendix**: your concrete pass-but-wrong / fail-but-right
   constructions for the graders, one per grader you attacked.
4. **Three interview questions** a hostile interviewer would ask about this
   project, with the answer the repo currently supports — and whether that
   answer is good enough.

Do not include praise sections. The author will read the findings table first;
order it by severity, then by how cheap the fix is.
