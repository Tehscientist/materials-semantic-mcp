# blog-5 handoff — se04 complete, story assets ready (2026-07-09)

For the next session picking up blog 5 (via the blog-pipeline skill).
Iver's original order was se04 build → blog 5; se04 closed today after
one build day, three Codex review rounds, and seven live eval
iterations. This doc is the state + the story so the blog session
starts cold-boot clean, the way the se04 handoff did.

## Where things stand

- materials-semantic-mcp: main ahead 8 → PUSHED? (check `git status -sb`;
  Iver pushes). 61 tests, CI workflow present. Key commits: governance
  hardening (`1a7a0d8`), role-scoped memory (`604773c`), final-pass
  round (`b983714`), review record (`9c4deae`).
- materials-rag: branch `se04/semantic-mcp-wiring`, 16 commits
  (`9ecf626` … `292202d`), 501 unit tests + 4 integration. Owner steps
  possibly still open when you read this: `pre-commit run --all-files`
  (mypy --strict has NOT yet run on the branch), push semantic repo
  FIRST (materials-rag CI's semantic-roundtrip job checks out its
  main), then push branch + PR + merge. Untracked leftover:
  `frontend/styles.src.css` (his pre-se04 edit, undecided).
- Publishable artifact set (committed, `292202d`):
  `eval/routing/results/routing-frozen-{1,2,3}` + aggregate
  `aggregate-20260709-203650.md` + SIGNED
  `2026-07-09-governance-flag-disposition.md`.

## The headline numbers (per signed disposition)

Route accuracy 30/30 case-runs across three fingerprint-identical runs
(config `08db17a9…`). Grounding 14/15 (one real miss: frozen-3 case 009
phrasing). Memory 3/3. Governance: redirect gate 3/3; public masking
gate 1/3 by detector with 2 human-dispositioned false alarms
(subject-blind detector × k-anonymity residual; enforcement held, zero
gated attributions). Claim scope: n=3 = regression signal, not a
benchmark (~29% binomial lower bound at 3/3) — the aggregate prints
this itself.

## The story arc (blog 5 outline, strongest beats in order)

1. **Thesis**: agents shouldn't guess governed numbers — definitions,
   not data. Semantic layer over MCP; provenance-labeled memory as
   controlled documents (the QMS transplant).
2. **The adversarial review**: 13 findings; the forgeable human gate
   (F02) and the masking side channel (F03) — "masking labels is not
   access control." Both fixed at enforcement layers.
3. **The eval catches the agent, twice**: baseline — stale recalled
   memories stand in for fresh query_metric (cross-RUN contamination);
   iter2 — the public role discloses supplier-gated rates recalled from
   an engineering session's write-back. Fix: memories inherit the
   writer's role; recall filters by caller role. The eval's hard gate
   caught cross-role laundering that no review predicted.
4. **The eval catches its own graders, five times**: fraction parsing,
   name normalization, comma labels (which found a REAL prod bug — the
   loop's citation parser can't parse ASM labels; tracked v1.6),
   referral-vs-assertion, window anchoring. Grade what the user sees
   (intermediate-turn text), not just the final message.
5. **The method's boundary**: regex adjudication of nuanced verdict
   language hits its ceiling (pub-2/3 "clear improvement" sentences
   over correct per-month data). Named, not patched — the se11
   calibrated-judge case.
6. **The ending**: two flags on the frozen triple turn out to be the
   conservative detector alarming on the documented k-anonymity
   residual — resolved by a SIGNED human disposition, not a rerun. The
   human gate closes the loop on the eval itself.
7. Interview questions Codex says the project now supports: masking
   side channel → invariant; memory laundering → enforced
   classification; three-run signal vs reliability evidence.

## se11 seeds (three workstreams, evidence attached)

1. Calibrated LLM judge (M6 κ machinery) for verdict/attribution
   language — evidence: pub-2/3 regrades, frozen-1/3 governance flags.
2. Date injection into eval questions — kills the "last quarter"
   ambiguity at the case level (alt_scalar_sql is the stopgap).
3. Model swap (second lab's model), same frozen cases + graders +
   fingerprint discipline — publish the delta.

## Cautions (unchanged + new)

- Blog target window: Tue/Wed 10–11am ET via blog-pipeline; carousel +
  social per the skill's gates.
- materials-rag pre-public audit still pending: EVAL RESULTS and the
  story are publishable; repo internals are not (yet). The
  materials-semantic-mcp repo IS public.
- Sandbox quirks if working from Cowork again: stale `.git/*.lock`
  after sandbox commits; pytest needs the /tmp copy trick only if the
  sandbox lacks a 3.12 with ssl+sqlite (one was built at /tmp/py312 on
  2026-07-09; sandboxes reset).
- Do NOT re-tune routing graders for blog cosmetics — grader is frozen;
  changes reopen the review loop.
