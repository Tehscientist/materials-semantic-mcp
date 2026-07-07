"""The semantic layer: governed metric computation from versioned definitions.

Agents (via the MCP server) never write SQL and never see tables. They ask
for a metric by name, optionally grouped by ALLOWED dimensions and filtered
on ALLOWED dimension values. Everything else is rejected. The definitions in
semantic/metrics.yaml are the single source of truth — this module is just
their interpreter.

Access control: dimensions carry an access level. A caller with role
"public" asking for a gated dimension (supplier) gets masked values, not an
error — the shape of the answer without the identity. Role "engineering"
sees real values.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DEFS = REPO_ROOT / "semantic" / "metrics.yaml"

# Which date column anchors the `month` dimension, per fact table.
DATE_COL = {"test_runs": "test_runs.started_date", "batches": "batches.received_date"}

# Static, reviewed join paths. Part of the governed surface — callers can't
# invent joins, so they can't invent meanings.
JOINS = {
    "test_runs": (
        "test_runs "
        "JOIN batches ON batches.id = test_runs.batch_id "
        "JOIN materials ON materials.id = batches.material_id "
        "JOIN suppliers ON suppliers.id = materials.supplier_id"
    ),
    "batches": (
        "batches "
        "JOIN materials ON materials.id = batches.material_id "
        "JOIN suppliers ON suppliers.id = materials.supplier_id"
    ),
}

VALID_ROLES = ("public", "engineering")


class SemanticError(ValueError):
    """A request that violates the governed surface."""


class SemanticLayer:
    def __init__(self, db_path: Path, defs_path: Path = DEFAULT_DEFS):
        self.db_path = Path(db_path)
        raw = yaml.safe_load(Path(defs_path).read_text(encoding="utf-8"))
        self.version = raw["version"]
        self.metrics = raw["metrics"]
        self.dimensions = raw["dimensions"]

    # -- read side of the semantic surface ---------------------------------

    def list_metrics(self) -> list[dict]:
        return [
            {
                "name": name,
                "title": m["title"],
                "definition": m["definition"].strip(),
                "unit": m["unit"],
                "grain": m["grain"],
                "dimensions": m["dimensions"],
                "access": m["access"],
                "owner": m["owner"],
            }
            for name, m in self.metrics.items()
        ]

    def explain_metric(self, name: str) -> dict:
        m = self._metric(name)
        return {
            "name": name,
            **{k: (v.strip() if isinstance(v, str) else v) for k, v in m.items()},
            "lineage": {
                "table": m["table"],
                "joins": JOINS[m["table"]],
                "definitions_version": self.version,
            },
        }

    # -- query side ---------------------------------------------------------

    def query_metric(
        self,
        name: str,
        dimensions: list[str] | None = None,
        filters: dict[str, str] | None = None,
        role: str = "public",
    ) -> dict:
        """Compute a metric, optionally grouped and filtered.

        Governance checks, in order:
        1. metric must exist;
        2. role must be valid;
        3. every group-by and filter dimension must be in the metric's
           allowed list — no exceptions, no raw SQL anywhere;
        4. gated dimensions are masked for insufficient roles.
        """
        m = self._metric(name)
        if role not in VALID_ROLES:
            raise SemanticError(f"Unknown role: {role!r}. Valid: {VALID_ROLES}")
        dimensions = dimensions or []
        filters = filters or {}

        for d in [*dimensions, *filters]:
            if d not in m["dimensions"]:
                raise SemanticError(
                    f"Dimension {d!r} is not allowed for metric {name!r}. "
                    f"Allowed: {m['dimensions']}"
                )

        select_dims, group_exprs, masked = [], [], []
        for d in dimensions:
            expr = self._dim_expr(d, m["table"])
            if self._gated(d, role):
                select_dims.append(f"'MASKED' AS {self._safe_alias(d)}")
                masked.append(d)
                # still group by the real expr so aggregates stay correct
                group_exprs.append(expr)
            else:
                select_dims.append(f"{expr} AS {self._safe_alias(d)}")
                group_exprs.append(expr)

        agg = self._agg_expr(m)
        select = ", ".join([*select_dims, f"{agg} AS value", "COUNT(*) AS n"])
        sql = f"SELECT {select} FROM {JOINS[m['table']]}"

        where_parts, params = [], []
        if m.get("where"):
            where_parts.append(f"({m['where']})")
        for d, v in filters.items():
            if self._gated(d, role):
                raise SemanticError(
                    f"Filtering on {d!r} requires role 'engineering' — "
                    "identity-gated dimensions cannot be probed from role "
                    f"{role!r}."
                )
            where_parts.append(f"{self._dim_expr(d, m['table'])} = ?")
            params.append(v)
        if where_parts:
            sql += " WHERE " + " AND ".join(where_parts)
        if group_exprs:
            sql += " GROUP BY " + ", ".join(group_exprs)
            sql += " ORDER BY " + ", ".join(group_exprs)

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

        for r in rows:
            if r["value"] is not None:
                r["value"] = round(r["value"], 4)
        return {
            "metric": name,
            "unit": m["unit"],
            "definition": m["definition"].strip(),
            "definitions_version": self.version,
            "role": role,
            "masked_dimensions": masked,
            "rows": rows,
        }

    # -- internals -----------------------------------------------------------

    def _metric(self, name: str) -> dict:
        if name not in self.metrics:
            raise SemanticError(
                f"Unknown metric: {name!r}. Known: {sorted(self.metrics)}"
            )
        return self.metrics[name]

    def _agg_expr(self, m: dict) -> str:
        if m["kind"] == "ratio":
            return (
                f"CAST(SUM(CASE WHEN {m['numerator']} THEN 1 ELSE 0 END) AS REAL)"
                f" / NULLIF(SUM(CASE WHEN {m['denominator']} THEN 1 ELSE 0 END), 0)"
            )
        if m["kind"] == "mean":
            return f"AVG({m['numerator']})"
        raise SemanticError(f"Unknown metric kind: {m['kind']!r}")

    def _dim_expr(self, d: str, table: str) -> str:
        spec = self.dimensions[d]
        if table not in spec["tables"]:
            raise SemanticError(f"Dimension {d!r} unavailable on table {table!r}")
        expr = spec["expr"]
        if "{date_col}" in expr:
            expr = expr.replace("{date_col}", DATE_COL[table])
        return expr

    def _gated(self, d: str, role: str) -> bool:
        return self.dimensions[d]["access"] == "engineering" and role != "engineering"

    @staticmethod
    def _safe_alias(d: str) -> str:
        return "".join(c for c in d if c.isalnum() or c == "_")
