"""Codex 2026-07-09 hardening: F02 (human gate), F09 (definition trust).

Three enforcement boundaries, each with its own failure mode:

- the MCP tool surface is EXACTLY the five agent tools — promotion and
  deprecation are not reachable through any transport an agent holds;
- the admin CLI is the human gate and records who signed;
- a definitions file that smuggles SQL beyond the whitelist fails to
  LOAD, before any query runs.
"""

import asyncio
import json

import pytest
import yaml

import memory_admin
import server
from semantic_layer import DEFAULT_DEFS, DefinitionError, SemanticLayer, validate_fragment

AGENT_TOOLS = {"list_metrics", "explain_metric", "query_metric", "remember", "recall"}


# ─── F02: the MCP surface has no human-gate tools ──────────────────────


def test_mcp_tool_surface_is_exactly_the_five_agent_tools():
    tools = asyncio.run(server.mcp.list_tools())
    assert {t.name for t in tools} == AGENT_TOOLS


def test_confirm_and_deprecate_are_not_mcp_tools():
    tools = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert "confirm_memory" not in tools
    assert "deprecate_memory" not in tools


# ─── F02: the admin CLI is the gate and signs its promotions ───────────


def test_admin_cli_confirms_with_identity(tmp_path, capsys):
    from memory import MemoryStore

    db = tmp_path / "memory.db"
    m = MemoryStore(db).remember("ESC dwell is 48h", "definition", "observed", "sop")

    rc = memory_admin.main(["--memory-db", str(db), "confirm", str(m["id"]), "--by", "Iver Olsen"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["provenance"] == "user-confirmed"
    assert out["confirmed_by"] == "Iver Olsen"


def test_admin_cli_deprecates_with_reason(tmp_path, capsys):
    from memory import MemoryStore

    db = tmp_path / "memory.db"
    m = MemoryStore(db).remember("wrong", "fact", "inferred", "s")

    rc = memory_admin.main(
        ["--memory-db", str(db), "deprecate", str(m["id"]), "--reason", "incorrect"]
    )
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "deprecated"
    assert out["deprecated_reason"] == "incorrect"


def test_admin_cli_confirm_requires_by_flag(tmp_path):
    with pytest.raises(SystemExit):
        memory_admin.main(["--memory-db", str(tmp_path / "m.db"), "confirm", "1"])


def test_admin_cli_list_shows_classification(tmp_path, capsys):
    """Codex final-pass N03: the operator reviews controlled content and
    must see each record's access_role while doing it."""
    from memory import MemoryStore

    store = MemoryStore(tmp_path / "memory.db")
    store.remember("gated", "fact", "observed", "s", access_role="engineering")
    rc = memory_admin.main(["--memory-db", str(tmp_path / "memory.db"), "list"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out[0]["access_role"] == "engineering"


def test_migration_reraises_non_duplicate_errors(tmp_path):
    """Codex final-pass N04: only duplicate-column is an expected
    migration outcome; a real failure must not be swallowed."""
    import sqlite3

    from memory import MemoryStore

    db = tmp_path / "memory.db"
    # A conflicting non-table object named `memories` makes CREATE TABLE
    # IF NOT EXISTS / ALTER fail with something other than dup-column.
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE VIEW memories AS SELECT 1 AS id")
    with pytest.raises(sqlite3.OperationalError):
        MemoryStore(db)


# ─── F09: definition fragments are whitelist-validated at load ─────────


@pytest.mark.parametrize(
    "fragment",
    [
        "first_pass = 1; DROP TABLE test_runs",
        "passed = 0 -- comment smuggle",
        "(SELECT secret FROM sqlite_master)",
        "pragma_table_info('suppliers')",
        "load_extension('evil')",
        "operator = 'x' /* block */",
        "unknown_column = 1",
    ],
)
def test_hostile_fragments_rejected(fragment):
    with pytest.raises(DefinitionError):
        validate_fragment(fragment, context="test")


@pytest.mark.parametrize(
    "fragment",
    [
        "first_pass = 1",
        "1 = 1",
        "test_type = 'ESC' AND time_to_crack_hours IS NOT NULL",
        "strftime('%Y-%m', {date_col})",
        "materials.polymer_family",
        "severity",
    ],
)
def test_legitimate_fragments_accepted(fragment):
    validate_fragment(fragment, context="test")  # must not raise


def test_shipping_definitions_pass_validation(tmp_path):
    """The real metrics.yaml must load — the whitelist can't be so tight
    it rejects the shipped definitions."""
    SemanticLayer(tmp_path / "unused.db")  # loads DEFAULT_DEFS + validates


def test_malicious_definitions_file_fails_to_load(tmp_path):
    raw = yaml.safe_load(DEFAULT_DEFS.read_text(encoding="utf-8"))
    raw["metrics"]["first_pass_yield"]["numerator"] = (
        "(SELECT name FROM sqlite_master LIMIT 1) IS NOT NULL"
    )
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(DefinitionError, match="(?i)select"):
        SemanticLayer(tmp_path / "unused.db", defs_path=bad)
