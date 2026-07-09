"""Agent memory with labeled provenance (se10).

The thesis, in V&V language: an agent memory file is a controlled document.
Its provenance label is the disposition record — who established this, on
what basis, and how much authority it carries. Unlabeled model-generated
memory becoming instruction is an uncontrolled document entering your
quality system; this module rejects it at write time.

Provenance taxonomy (after Nate Jones's Knowledge Layer labeling):
    observed        the agent saw it happen (tool output, direct evidence)
    inferred        the agent concluded it (may be wrong; lowest authority)
    user-confirmed  a human reviewed and confirmed it
    authoritative   a human designated it as a standing definition/rule

'stale' is deliberately NOT a provenance label here — it's a lifecycle
STATUS any memory can enter (disposition vs. state, the same distinction a
QMS draws between a document's approval level and its review currency).

Write rules (enforced, not advisory):
    - actor 'agent' may write observed | inferred, nothing higher;
    - promotion to user-confirmed / authoritative requires actor 'human';
    - every write carries provenance + source, or it is rejected.

Recall contract:
    - ordered by authority (authoritative > user-confirmed > observed >
      inferred), then recency;
    - stale and deprecated excluded unless explicitly requested;
    - every returned memory carries its label — consumers must be able to
      weigh what they're told.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROVENANCE_RANK = {
    "authoritative": 0,
    "user-confirmed": 1,
    "observed": 2,
    "inferred": 3,
}
AGENT_WRITABLE = {"observed", "inferred"}
STATUSES = ("active", "stale", "deprecated")
KINDS = ("fact", "preference", "correction", "definition")

# Access roles, ordered. A memory inherits the ROLE OF THE SESSION THAT
# WROTE IT, and recall returns only memories written at or below the
# caller's role. Found live in the se04 routing eval (2026-07-09,
# case routing-005/public): an engineering session remembered
# supplier-gated rates, a public session recalled and disclosed them —
# query-time masking bypassed one layer up. Classification inherits from
# the source; an uncontrolled copy of a controlled record is still
# controlled.
ROLE_RANK = {"public": 0, "engineering": 1}

SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY,
    content TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('fact','preference','correction','definition')),
    provenance TEXT NOT NULL CHECK
        (provenance IN ('observed','inferred','user-confirmed','authoritative')),
    source TEXT NOT NULL,
    access_role TEXT NOT NULL DEFAULT 'public' CHECK (access_role IN ('public','engineering')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','stale','deprecated')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    confirmed_at TEXT,
    confirmed_by TEXT,
    deprecated_reason TEXT,
    supersedes INTEGER REFERENCES memories(id)
);
"""


class MemoryError(ValueError):
    """A write that violates the provenance rules."""


class MemoryStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(SCHEMA)
            # Idempotent migrations for stores created before confirmed_by
            # (F02) and access_role (se04 live-eval cross-role leak).
            # Existing rows default access_role to 'public' — the
            # conservative reading for pre-tagging data is that it is
            # broadly visible already. Codex final-pass N04: only the
            # duplicate-column error is expected; anything else re-raises
            # rather than hiding a real migration failure until some
            # later query trips over it.
            for ddl in (
                "ALTER TABLE memories ADD COLUMN confirmed_by TEXT",
                "ALTER TABLE memories ADD COLUMN access_role TEXT NOT NULL DEFAULT 'public'",
            ):
                try:
                    conn.execute(ddl)
                except sqlite3.OperationalError as exc:
                    if "duplicate column" not in str(exc).lower():
                        raise

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _now(now: datetime | None = None) -> str:
        return (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")

    # -- writes ---------------------------------------------------------------

    def remember(
        self,
        content: str,
        kind: str,
        provenance: str,
        source: str,
        actor: str = "agent",
        supersedes: int | None = None,
        access_role: str = "public",
        now: datetime | None = None,
    ) -> dict:
        if not content or not content.strip():
            raise MemoryError("Empty memory content.")
        if access_role not in ROLE_RANK:
            raise MemoryError(f"Unknown access_role {access_role!r}. Valid: {sorted(ROLE_RANK)}")
        if kind not in KINDS:
            raise MemoryError(f"Unknown kind {kind!r}. Valid: {KINDS}")
        if provenance not in PROVENANCE_RANK:
            raise MemoryError(
                f"Unlabeled or unknown provenance {provenance!r} — an unlabeled "
                f"memory is an uncontrolled document. Valid: {sorted(PROVENANCE_RANK)}"
            )
        if not source or not source.strip():
            raise MemoryError("Memory requires a source (what established it).")
        if actor == "agent" and provenance not in AGENT_WRITABLE:
            raise MemoryError(
                f"Actor 'agent' may not write provenance {provenance!r} — "
                f"promotion requires a human. Agent-writable: {sorted(AGENT_WRITABLE)}"
            )
        if actor not in ("agent", "human"):
            raise MemoryError(f"Unknown actor {actor!r}.")

        ts = self._now(now)
        with self._conn() as conn:
            if supersedes is not None:
                prior = conn.execute(
                    "SELECT id, access_role FROM memories WHERE id = ?", (supersedes,)
                ).fetchone()
                if prior is None:
                    raise MemoryError(f"supersedes={supersedes} does not exist.")
                # Codex final-pass N02: superseding deprecates the prior
                # record, so a lower role must not be able to retire a
                # higher role's memory by guessed id (integrity, not
                # confidentiality). A writer may supersede only at or
                # below its own role.
                if ROLE_RANK[access_role] < ROLE_RANK[prior["access_role"]]:
                    raise MemoryError(
                        f"supersedes={supersedes} is {prior['access_role']!r}-scoped; "
                        f"a {access_role!r} write cannot retire it."
                    )
                conn.execute(
                    "UPDATE memories SET status='deprecated', "
                    "deprecated_reason=?, updated_at=? WHERE id=?",
                    ("superseded by new memory", ts, supersedes),
                )
            cur = conn.execute(
                "INSERT INTO memories (content, kind, provenance, source, "
                "access_role, status, created_at, updated_at, confirmed_at, supersedes) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    content.strip(),
                    kind,
                    provenance,
                    source.strip(),
                    access_role,
                    "active",
                    ts,
                    ts,
                    ts if provenance in ("user-confirmed", "authoritative") else None,
                    supersedes,
                ),
            )
            return self._get(conn, cur.lastrowid)

    def confirm(
        self,
        memory_id: int,
        actor: str,
        level: str = "user-confirmed",
        confirmed_by: str | None = None,
        now: datetime | None = None,
    ) -> dict:
        """Promote a memory's provenance. Human-only.

        ``confirmed_by`` names the human (audit trail): promotions without
        an identity are rejected — a signature line is part of the record,
        same as any disposition in a QMS. The enforcement BOUNDARY for
        "human-only" is that this method is reachable only from the admin
        CLI (``memory_admin.py``), never from the agent-facing MCP server
        (Codex 2026-07-09 F02).
        """
        if actor != "human":
            raise MemoryError("Only a human can confirm/promote a memory.")
        if not confirmed_by or not confirmed_by.strip():
            raise MemoryError("Confirmation requires confirmed_by (who signed off).")
        if level not in ("user-confirmed", "authoritative"):
            raise MemoryError(
                f"Confirm level must be user-confirmed or authoritative, got {level!r}."
            )
        ts = self._now(now)
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
            if row is None:
                raise MemoryError(f"Memory {memory_id} does not exist.")
            conn.execute(
                "UPDATE memories SET provenance=?, status='active', "
                "confirmed_at=?, confirmed_by=?, updated_at=? WHERE id=?",
                (level, ts, confirmed_by.strip(), ts, memory_id),
            )
            return self._get(conn, memory_id)

    def deprecate(self, memory_id: int, reason: str, now: datetime | None = None) -> dict:
        if not reason or not reason.strip():
            raise MemoryError("Deprecation requires a reason (audit trail).")
        ts = self._now(now)
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
            if row is None:
                raise MemoryError(f"Memory {memory_id} does not exist.")
            conn.execute(
                "UPDATE memories SET status='deprecated', deprecated_reason=?, "
                "updated_at=? WHERE id=?",
                (reason.strip(), ts, memory_id),
            )
            return self._get(conn, memory_id)

    def sweep_stale(self, max_age_days: int = 30, now: datetime | None = None) -> list[int]:
        """Age out unconfirmed agent memories.

        Deterministic: active observed/inferred memories with no
        confirmation whose updated_at is older than max_age_days become
        stale. Confirmed/authoritative memories never go stale by age —
        humans deprecate those explicitly.
        """
        now_dt = now or datetime.now(timezone.utc)
        cutoff = (now_dt - timedelta(days=max_age_days)).isoformat(timespec="seconds")
        ts = self._now(now_dt)
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id FROM memories WHERE status='active' "
                "AND provenance IN ('observed','inferred') "
                "AND confirmed_at IS NULL AND updated_at < ?",
                (cutoff,),
            ).fetchall()
            ids = [r["id"] for r in rows]
            if ids:
                conn.executemany(
                    "UPDATE memories SET status='stale', updated_at=? WHERE id=?",
                    [(ts, i) for i in ids],
                )
        return ids

    # -- reads ------------------------------------------------------------------

    def recall(
        self,
        query: str | None = None,
        kind: str | None = None,
        include_stale: bool = False,
        include_deprecated: bool = False,
        limit: int = 20,
        role: str = "public",
    ) -> list[dict]:
        """Retrieve memories the CALLER'S ROLE is allowed to see.

        A memory is visible to roles at or above the role that wrote it
        (``access_role``); a public caller never sees engineering-written
        memories. This closes the write-back laundering path: query-time
        masking is useless if a gated number can round-trip through
        memory into a lower role's answer (se04 live-eval finding,
        routing-005/public).
        """
        if role not in ROLE_RANK:
            raise MemoryError(f"Unknown role {role!r}. Valid: {sorted(ROLE_RANK)}")
        clauses, params = [], []
        statuses = ["active"]
        if include_stale:
            statuses.append("stale")
        if include_deprecated:
            statuses.append("deprecated")
        clauses.append(f"status IN ({','.join('?' * len(statuses))})")
        params.extend(statuses)
        visible_roles = [r for r, rank in ROLE_RANK.items() if rank <= ROLE_RANK[role]]
        clauses.append(f"access_role IN ({','.join('?' * len(visible_roles))})")
        params.extend(visible_roles)
        if query:
            clauses.append("content LIKE ?")
            params.append(f"%{query}%")
        if kind:
            clauses.append("kind = ?")
            params.append(kind)

        rank = " ".join(f"WHEN provenance='{p}' THEN {r}" for p, r in PROVENANCE_RANK.items())
        sql = (
            "SELECT * FROM memories WHERE "
            + " AND ".join(clauses)
            + f" ORDER BY CASE {rank} END ASC, updated_at DESC LIMIT ?"
        )
        params.append(max(1, min(int(limit), 100)))
        with self._conn() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def _get(self, conn: sqlite3.Connection, memory_id: int) -> dict:
        return dict(conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone())
