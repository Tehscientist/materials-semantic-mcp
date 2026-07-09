"""MCP server: the governed surface agents actually touch.

Thin by design — all logic and all rules live in semantic_layer.py and
memory.py, where they are unit-tested. This file only wires them to MCP
tools and injects the caller's role.

Run (stdio):
    MCP_ROLE=engineering python src/server.py --db data/lab.db

The role comes from the environment, not the agent: an agent cannot ask
for a better role than its deployment gave it.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp.server.fastmcp import FastMCP

from memory import MemoryStore
from semantic_layer import DEFAULT_DEFS, SemanticLayer

parser = argparse.ArgumentParser()
parser.add_argument("--db", type=Path, default=Path("data/lab.db"))
parser.add_argument("--memory-db", type=Path, default=Path("data/memory.db"))
args, _ = parser.parse_known_args()

ROLE = os.environ.get("MCP_ROLE", "public")
# Codex final-pass N05: an invalid role must stop the server at startup,
# not surface as a per-tool-call surprise after deployment.
if ROLE not in ("public", "engineering"):
    msg = f"Invalid MCP_ROLE {ROLE!r}: expected 'public' or 'engineering'."
    raise SystemExit(msg)
layer = SemanticLayer(args.db)
store = MemoryStore(args.memory_db)

mcp = FastMCP(
    "materials-semantic-layer",
    instructions=(
        "Governed access to a materials test lab. You get definitions and "
        "computed metrics — never tables or SQL. Every metric answer carries "
        "its definition and version. Memory writes REQUIRE a provenance "
        "label; you may write 'observed' (you saw it) or 'inferred' (you "
        "concluded it). Promotion to user-confirmed/authoritative and "
        "deprecation happen OUTSIDE this server, via the owner's admin CLI "
        "— no tool here can raise a memory's authority."
    ),
)


@mcp.tool()
def list_metrics() -> list[dict]:
    """List every governed metric: name, definition, unit, grain, allowed
    dimensions, owner. Definitions are the contract — read them before
    querying."""
    return layer.list_metrics()


@mcp.tool()
def explain_metric(name: str) -> dict:
    """Full definition and lineage for one metric: formula fields, source
    table, reviewed join path, definitions version. Use when you need to
    know exactly what a number means."""
    return layer.explain_metric(name)


@mcp.tool()
def query_metric(
    name: str, dimensions: list[str] | None = None, filters: dict[str, str] | None = None
) -> dict:
    """Compute a metric, optionally grouped by allowed dimensions and
    filtered on allowed dimension values. Disallowed dimensions are
    rejected; identity-gated dimensions (supplier) come back masked unless
    the server runs with an elevated role."""
    return layer.query_metric(name, dimensions=dimensions, filters=filters, role=ROLE)


@mcp.tool()
def remember(
    content: str, kind: str, provenance: str, source: str, supersedes: int | None = None
) -> dict:
    """Persist something you learned, WITH provenance. kind: fact |
    preference | correction | definition. provenance you may write:
    'observed' (direct evidence in this session) or 'inferred' (your
    conclusion). source: what established it (tool call, message, doc).
    Unlabeled memory is rejected — an uncontrolled document doesn't enter
    the system. Memories inherit this session's access role: what an
    elevated role writes, a lower role can never recall."""
    return store.remember(
        content, kind, provenance, source, actor="agent", supersedes=supersedes, access_role=ROLE
    )


@mcp.tool()
def recall(
    query: str | None = None, kind: str | None = None, include_stale: bool = False, limit: int = 20
) -> list[dict]:
    """Retrieve memories, highest-authority first (authoritative >
    user-confirmed > observed > inferred), stale excluded by default.
    Only memories written at or below this session's role are visible —
    identity-gated data cannot round-trip through memory into a lower
    role. Weigh what you read by its provenance label: 'inferred' may be
    wrong."""
    return store.recall(query=query, kind=kind, include_stale=include_stale, limit=limit, role=ROLE)


# NOTE (Codex 2026-07-09, F02): confirm/deprecate are deliberately NOT MCP
# tools. An MCP tool that stamps actor="human" is a forgeable human gate —
# any connected agent could self-promote its own memories to authoritative.
# Promotion and deprecation live in src/memory_admin.py (operator CLI, runs
# as the human, records confirmed_by). The agent-facing surface is
# exactly: list_metrics, explain_metric, query_metric, remember, recall.


# -- resources: read-only views of the definitions --------------------------
# Tools execute; resources document. An agent browsing resources can read
# the governed definitions without calling a tool — no query, no role logic,
# no database access, just the contract text.


@mcp.resource(
    "semantic://metrics",
    description=(
        "The governed metric definitions — the full text of "
        "semantic/metrics.yaml, the single source of truth for what every "
        "metric means. Read-only; compute through the query_metric tool."
    ),
)
def metrics_definitions() -> str:
    """The whole definitions file, verbatim. Definitions are versioned in
    git; this resource is the same text agents would otherwise reconstruct
    by calling list_metrics."""
    return DEFAULT_DEFS.read_text(encoding="utf-8")


@mcp.resource(
    "semantic://metrics/{name}",
    description=(
        "One metric's governed definition block (title, formula fields, "
        "unit, grain, dimensions, access, owner), rendered from the loaded "
        "definitions. Unknown names return error text."
    ),
)
def metric_definition(name: str) -> str:
    """The YAML block for a single metric. Unknown names return error text
    rather than raising — browse safely, then call explain_metric for the
    full lineage."""
    if name not in layer.metrics:
        known = ", ".join(sorted(layer.metrics))
        return f"No governed metric named {name!r}. Known metrics: {known}."
    return yaml.safe_dump({name: layer.metrics[name]}, sort_keys=False, allow_unicode=True)


if __name__ == "__main__":
    mcp.run()
