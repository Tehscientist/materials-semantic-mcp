# Codex adversarial portfolio review — 2026-07-09

Prompt: `docs/prompts/2026-07-09-codex-adversarial-portfolio-review.md`.
Scope: this repo in full + materials-rag branch `se04/semantic-mcp-wiring`
(commits 9ecf626, e3cbb3d, 60f48db). Verbatim findings below; disposition
column added by the owner-side fix round the same day.

## Verdict (verbatim)

Not portfolio-ready today. The semantic-layer thesis is defensible against
text-to-SQL, but the artifact currently overclaims governance and proof.
Shortest path: fix the MCP human-gate breach, remove supplier masking side
channels, harden routing graders against failed/tool-free passes, and
rewrite the READMEs/docs so the thesis lands in 60 seconds without
contradictions. The 10-case eval is a useful smoke/demo, not proof. The QMS
memory idea is real, but the current MCP surface lets an agent forge the
"human" gate.

Tests run: materials_rag `uv run pytest tests/unit -q` → 486 passed;
materials-semantic-mcp (via the materials_rag venv) → 33 passed. Live
routing eval not run.

## Findings + disposition

| ID | Sev | Finding (condensed) | Disposition (2026-07-09 fix round) |
|---|---|---|---|
| F01 | P1 | `ToolCall.is_error` ignored — errored `query_metric` satisfies route shape | **Fixed**: only non-error calls satisfy any route; regression tests added |
| F02 | P1 | `confirm_memory`/`deprecate_memory` exposed as MCP tools; `actor="human"` forgeable by any caller | **Fixed**: removed from MCP surface (wire-level test asserts exactly 5 tools); operator CLI `src/memory_admin.py` is the gate; `confirmed_by` recorded and required |
| F03 | P1 | Public 'MASKED' rows group/order by real supplier — distribution + ordering side channel | **Fixed**: gated dimensions aggregated away for insufficient roles (one row, no shape); tests assert equivalence with never-asked; k-anonymity across allowed dims documented as out of scope |
| F04 | P1 | materials-rag README contradicts thesis; names tools that don't exist | **Fixed**: first viewport rewritten (routing thesis, real tool surface, semantic flag demo path, eval status); owner to review voice |
| F05 | P2 | Design doc still routes predictions to PolyPredict | **Fixed**: dated amendment records honest-decline-as-built + revert condition |
| F06 | P2 | "Proves" vs n=10 reality | **Fixed**: proof language replaced across docs; upgrade path (se11) stated |
| F07 | P2 | Memory scoring counts labels, ignores content; `ordered=None` passes | **Fixed**: content must name the metric or quote its ground-truth value per expecting case; `ordered is True` required; threshold proportional to cases run. NOT adopted: tying memories to `tool_use` IDs — the agent never sees its own call IDs, so that source format is unwritable |
| F08 | P2 | Grounding = any number; citations = any bracket | **Fixed**: value-context stems (numbers must appear in case-framed sentences); cited labels must ⊆ labels the trace actually returned. Documented-not-chased: prose-only numerics ("one in fourteen") fail by design — the system prompt mandates numeric answers |
| F09 | P2 | YAML SQL fragments trusted at face value | **Fixed** (cheaper end of suggestion): load-time token-whitelist validator (known columns, short function list, no subqueries/comments/PRAGMA); hostile-fragment tests. Full AST rejected as dependency-for-nothing on reviewed config |
| F10 | P2 | Docs claim live round trip; tests stub it | **Fixed**: `tests/integration/test_semantic_mcp_roundtrip.py` spawns the real server against a temp seeded DB, exercises all five proxies + wire-level F02 check |
| F11 | P2 | Crash mid-run loses summary; ceiling skips unrecorded | **Fixed**: `results.partial.json` after every run; planned-vs-completed accounting; skipped rows explicit |
| F12 | P2 | No pyproject/CI in this repo | **Fixed**: pyproject.toml (uv), GitHub Actions running pytest + ruff |
| F13 | P3 | `evals/` vs `eval/` path drift | **Fixed** in the amendment |

## Gameability appendix — status

Every construction in the appendix now has a regression test or a
documented-by-design note: errored-call route pass (test), inverted-framing
number match (test), fabricated-citation bracket (test), masking-acknowledged-
but-trend-asserted (public gate now fails any supplier trend claim),
decline-phrasing false negatives (regex broadened + test), garbage-memory
count pass (content matching).

## Outcome

Post-fix: materials-semantic-mcp 55 tests; materials-rag 490 unit + 3
integration (sandbox). Both suites green. Live routing eval still pending —
its results table remains the last open deliverable for blog 5.
