# Codex prompt — final-pass review (post-fix regression + closure verdict)

Paste everything below into a fresh Codex window with repo access. Run this
AFTER the 3-run protocol completes (`agent-eval routing-aggregate` output
exists under `eval/routing/results/`).

---

## Role

You performed the adversarial portfolio review of this project on
2026-07-09 (your findings F01–F13 are recorded verbatim, with dispositions,
at `materials-semantic-mcp/docs/reviews/2026-07-09-codex-adversarial-portfolio-review.md`).
The author then ran a fix round, five live eval iterations, and two further
enforcement changes your review did not predict. This is your FINAL PASS:
verify closure, audit the new work with the same hostility, and issue a
publication verdict.

You are auditing the fixes, not re-litigating the design. Where a
disposition says "not adopted" with a rationale, judge the rationale — do
not simply repeat the original finding.

## What changed since your review

Read in this order:

1. The disposition table in the review record above.
2. materials-semantic-mcp commits since `19f3d9a` — governance hardening
   (F02/F03/F09), packaging/CI, and `604773c` **role-scoped memory**: a
   finding YOU did not make — the live eval caught the public role
   disclosing supplier-gated rates recalled from an engineering session's
   memory write-back. Verify the fix is enforcement, not decoration:
   `src/memory.py` (`access_role`, `ROLE_RANK`, recall filtering),
   `src/server.py` (role injection), migration idempotency, tests.
3. materials-rag branch `se04/semantic-mcp-wiring`, commits `b237e4a`
   through `5fadcd2` — eval hardening per your F01/F07/F08/F11, then FOUR
   live-run calibration commits. The run history under
   `eval/routing/results/` is complete and intentionally unpruned:
   baseline 6/10 → iter2 10/10-with-real-leak → iter3 grader
   false-positive → iter4 two grader bugs + one variance → 3-run final
   protocol with aggregate.
4. The aggregate output (`eval/routing/results/aggregate-*.md`) — the
   publishable table.

## Audit axes

### 1. Closure verification (your F01–F13)

For each P1/P2: is it CLOSED (enforced + tested), COSMETIC (renamed or
documented but the failure mode survives), or REGRESSED? Construct at
least one bypass attempt for F02 (human gate) and F03 (masking side
channels) against the current code — including the new one: can gated
data still reach a public caller through ANY path (memory supersede
chains? admin CLI list output? the `include_stale`/`include_deprecated`
recall flags? error messages)?

### 2. The two live-eval enforcement changes

- Role-scoped memory: attack it. Writer-role inheritance at write time,
  role filtering at recall — is the filter applied in SQL or in Python?
  Can `supersedes` cross roles (public memory superseding an engineering
  one, or vice versa — what happens)? What does the OPERATOR see via
  memory_admin list — and should that output carry access_role?
- Run memory isolation (`--shared-memory` opt-out): does the default
  actually isolate (check `_args_with_memory_db` edge cases: repeated
  flags, `--memory-db` as the LAST arg with no value)?

### 3. Grader calibration honesty

The calibration commits relaxed graders four times (decline phrasings,
mixed-trend verdicts, comma labels, referral sentences) and tightened
them twice (non-error routes, explicit raw-refusal). Audit direction:
has calibration drifted toward "grade whatever the agent happens to do"?
For each relaxation, construct a wrong answer that now passes. The
'mixed' verdict rule and the `_NON_ASSERTION_RE` exemptions deserve
particular suspicion.

### 4. The aggregate protocol

- Does `aggregate.py` compute what it claims? Check the honesty guard
  (excluded-runs listing) actually fires.
- Is 3 runs enough to publish "pass rates"? Say what the aggregate table
  can and cannot claim at n=3, and what wording the blog should use.
- The production citation-parser comma bug (found by the eval, flagged
  for v1.6, deliberately not fixed on this branch): right call or
  branch-scope timidity?

### 5. Publication verdict

Same bar as your first review: is this portfolio-ready NOW? The original
verdict was "not today" with four blockers. State plainly which blockers
are cleared, which remain, and what the single highest-leverage remaining
item is. Then: three interview questions this project now supports that
it did not support before your first review.

## Ground rules

Unchanged from the first pass: cite file:line, label FACT vs JUDGMENT,
run the suites (materials_rag `uv run pytest tests/unit -q`; semantic repo
`pytest`), do NOT run live evals (`agent-eval routing` spends money; the
run history is on disk). No praise sections.

## Output contract

1. **Closure table**: `F## | CLOSED/COSMETIC/REGRESSED | evidence`.
2. **New findings table**: same schema as before (`N01…`), severities
   P1–P3, ordered by severity then fix cost.
3. **Bypass appendix**: your attack attempts on the human gate, masking,
   and role-scoped memory — including the ones that FAILED to bypass
   (a defense that survives named attacks is evidence).
4. **Publication verdict** (≤10 lines) + the three interview questions.
