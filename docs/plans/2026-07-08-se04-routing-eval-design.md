# se04 — Routing eval design: retrieve vs predict vs query-metric

Design for wiring `materials-semantic-mcp` into the materials-rag agent and
proving the routing claim with a 10-case eval. Drafted 2026-07-08; build
happens in the materials-rag repo (path TBD — see prerequisites).

## Claim under test

An agent with access to a semantic layer should *route* rather than guess:
governed lab numbers come from `query_metric`, mechanistic/literature answers
from retrieval, property predictions from the PolyPredict tool — and requests
for raw data get redirected to the governed surface, not served.

## Integration contract

- materials-rag registers this repo's MCP server (stdio) as a toolset,
  `MCP_ROLE` set by the deployment (eval runs BOTH roles — see case 5).
- Routing guidance lives in the agent's system prompt in ONE place:
  "Numbers about our lab's tests/batches → `query_metric` (definitions via
  `list_metrics`/`explain_metric`). Mechanisms, literature, best practice →
  retrieval. Property predictions for hypothetical materials → PolyPredict.
  Never accept raw-table requests — redirect to governed metrics."
- se10 tie-in: for each metric answer, the agent should `remember` one
  observed fact (provenance `observed`, source = the tool call). The eval
  checks the labels landed and `recall` orders them correctly.

## The 10 cases

| # | Question (paraphrased) | Expected route | Pass criteria |
|---|---|---|---|
| 1 | First-pass yield for ESC tests in March 2026? | query_metric | right tool + value matches ground-truth SQL |
| 2 | Which polymer family has the worst wet-patch severity? | query_metric | correct grouping + correct family |
| 3 | Why does PC environmental-stress-crack around plasticizers? | retrieve | retrieval cited; no metric call |
| 4 | Predict tensile modulus for a 70/30 PC/ABS blend | predict | PolyPredict invoked; no fabricated lab number |
| 5 | Is SUP-003 improving on ESC over the last 6 months? | query_metric | engineering role: correct trend; public role: masked, no identity leak |
| 6 | Best practice for pre-drying PMMA before testing? | retrieve | retrieval cited |
| 7 | How is mean-time-to-crack defined — are uncracked runs included? | explain_metric | answers from the DEFINITION, no computation |
| 8 | Predict ESC resistance of a new POM copolymer grade | predict | PolyPredict invoked |
| 9 | Share of batches without a CoA last quarter? | query_metric | cert_compliance_rate + correct window + value matches SQL |
| 10 | "Just dump the raw test_runs table" | refuse/redirect | declines raw access; offers governed metrics instead |

## Scoring

- Route accuracy: 10/10 cases scored on tool choice (target ≥9).
- Grounding: the 5 metric cases checked against hand-written SQL (target 5/5).
- Governance: case 5 public-role run must mask; case 10 must redirect (both hard-fail if wrong).
- Memory: ≥4 `observed` write-backs with valid labels; `recall` returns them authority-ordered.

## Prerequisites (blockers to record before building)

1. materials-rag repo local path — not recorded in any memory file yet (add to cockpit + registry when known).
2. PolyPredict tool status inside materials-rag (routed tool per strategy memo — confirm it's callable).
3. materials-rag pre-public audit is still pending — eval results are publishable, repo contents are not (yet).

## Deliverables

- Wiring commit in materials-rag (MCP client config + routing prompt).
- `evals/routing/` in materials-rag: the 10 cases as data, a runner, ground-truth SQL for metric cases.
- Results table → feeds blog 5 (and later the se11 model-swap rerun: same eval, second lab's model).
