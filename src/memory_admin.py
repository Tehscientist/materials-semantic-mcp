"""Operator CLI for the memory store — the human gate (se10 / F02).

Promotion (confirm) and retirement (deprecate) are deliberately not MCP
tools: a tool that stamps ``actor="human"`` is a forgeable gate — any
connected agent could self-promote its memories to authoritative. This CLI
runs as the operator, outside any agent transport, and every promotion
records WHO confirmed (``--by``), same as a disposition signature in a QMS.

TRUST BOUNDARY (Codex final-pass N01, stated plainly): the enforced
boundary is the AGENT TRANSPORT — no agent-facing surface can reach
promotion, and that held under wire-level bypass attempts. This CLI does
NOT authenticate its caller: ``--by`` is audit metadata, not proof of
identity. Anything that can invoke this CLI can also open the SQLite
file directly, so in-CLI credentials would be theater; on this
single-operator deployment, the OS user IS the principal. If the memory
store ever serves multiple users or runs on shared infrastructure, that
assumption breaks and promotion needs a real authorization boundary
(separate OS user / DB permissions / audited service) — tracked as a
deployment precondition, not a code TODO.

Usage:
    python src/memory_admin.py --memory-db data/memory.db list [--all]
    python src/memory_admin.py --memory-db data/memory.db show 12
    python src/memory_admin.py --memory-db data/memory.db confirm 12 \
        --by "Iver Olsen" [--level authoritative]
    python src/memory_admin.py --memory-db data/memory.db deprecate 12 \
        --reason "superseded by 2026-Q3 requalification"
    python src/memory_admin.py --memory-db data/memory.db sweep-stale [--days 30]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

from memory import MemoryStore


def _print(obj: object) -> None:
    print(json.dumps(obj, indent=2, default=str))


def _list(store: MemoryStore, *, include_all: bool) -> None:
    with sqlite3.connect(store.db_path) as conn:
        conn.row_factory = sqlite3.Row
        # access_role included per Codex final-pass N03: the reviewer is
        # looking at controlled content and must see its classification.
        sql = (
            "SELECT id, provenance, access_role, status, kind, content, "
            "source, confirmed_by FROM memories"
        )
        if not include_all:
            sql += " WHERE status='active' AND provenance IN ('observed','inferred')"
        sql += " ORDER BY id"
        _print([dict(r) for r in conn.execute(sql).fetchall()])


def _show(store: MemoryStore, memory_id: int) -> None:
    with sqlite3.connect(store.db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
    _print(dict(row) if row else {"error": f"memory {memory_id} not found"})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--memory-db", type=Path, default=Path("data/memory.db"))
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list").add_argument(
        "--all", action="store_true", help="Include confirmed/stale/deprecated."
    )
    sub.add_parser("show").add_argument("memory_id", type=int)

    p_confirm = sub.add_parser("confirm")
    p_confirm.add_argument("memory_id", type=int)
    p_confirm.add_argument("--by", required=True, help="Who is confirming (audit trail).")
    p_confirm.add_argument(
        "--level", default="user-confirmed", choices=["user-confirmed", "authoritative"]
    )

    p_dep = sub.add_parser("deprecate")
    p_dep.add_argument("memory_id", type=int)
    p_dep.add_argument("--reason", required=True)

    p_sweep = sub.add_parser("sweep-stale")
    p_sweep.add_argument("--days", type=int, default=30)

    args = parser.parse_args(argv)
    store = MemoryStore(args.memory_db)

    if args.command == "list":
        _list(store, include_all=args.all)
    elif args.command == "show":
        _show(store, args.memory_id)
    elif args.command == "confirm":
        _print(store.confirm(args.memory_id, actor="human", level=args.level, confirmed_by=args.by))
    elif args.command == "deprecate":
        _print(store.deprecate(args.memory_id, args.reason))
    elif args.command == "sweep-stale":
        _print({"swept_ids": store.sweep_stale(max_age_days=args.days)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
