"""The semantic layer: governed metric computation from versioned definitions.

Agents (via the MCP server) never write SQL and never see tables. They ask
for a metric by name, optionally grouped by ALLOWED dimensions and filtered
on ALLOWED dimension values. Everything else is rejected. The definitions in
semantic/metrics.yaml are the single source of truth — this module is just
their interpreter.

Access control: dimensions carry an access level. A caller with role
"public" asking for a gated dimension (supplier) gets the AGGREGATE with
that dimension withheld — reported in ``masked_dimensions`` — never
per-group rows. (Per-group 'MASKED' rows leak the group count, the
per-group values, and the hidden sort order; masking labels is not access
control. Codex adversarial review 2026-07-09, F03.) Role "engineering"
sees real values. Filters on gated dimensions are rejected outright for
insufficient roles — you cannot probe what you cannot see.

Definition trust boundary: metric formula fragments and dimension
expressions in metrics.yaml ARE SQL, by design — reviewed configuration,
versioned in git. Defense in depth (F09): every fragment is validated at
load time against a conservative token whitelist (known columns, a short
function list, literals, comparison/boolean operators). A definitions file
that smuggles a subquery, PRAGMA, or unknown identifier fails to LOAD,
loudly, before any query runs. User-supplied filter VALUES are always
bound parameters, never interpolated.
"""

from __future__ import annotations

import re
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

# ─── Definition validation (F09) ─────────────────────────────────────────
# The columns a definition fragment may reference, qualified or bare.
ALLOWED_COLUMNS = {
    "test_runs.id",
    "test_runs.batch_id",
    "test_runs.test_type",
    "test_runs.started_date",
    "test_runs.passed",
    "test_runs.first_pass",
    "test_runs.time_to_crack_hours",
    "test_runs.severity",
    "test_runs.operator",
    "batches.id",
    "batches.material_id",
    "batches.received_date",
    "batches.lot_size",
    "batches.coa_received",
    "batches.accepted",
    "materials.id",
    "materials.name",
    "materials.polymer_family",
    "materials.supplier_id",
    "suppliers.id",
    "suppliers.name",
    "suppliers.region",
    "suppliers.qualified",
}
_BARE_COLUMNS = {c.split(".", 1)[1] for c in ALLOWED_COLUMNS}
_SQL_KEYWORDS = {
    "and",
    "or",
    "not",
    "is",
    "null",
    "in",
    "like",
    "case",
    "when",
    "then",
    "else",
    "end",
    "as",
    "real",
    "integer",
}
_SQL_FUNCTIONS = {
    "strftime",
    "coalesce",
    "nullif",
    "cast",
    "avg",
    "sum",
    "count",
    "min",
    "max",
    "round",
    "abs",
}
_FRAGMENT_TOKEN_RE = re.compile(
    r"""\s+
      | '(?:[^']|'')*'                                   # string literal
      | \d+(?:\.\d+)?                                    # number
      | [A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?  # identifier
      | \{date_col\}                                     # month-dimension placeholder
      | [=<>!]=? | <> | [(),*+/-]
    """,
    re.VERBOSE,
)
_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?$")


class SemanticError(ValueError):
    """A request that violates the governed surface."""


class DefinitionError(ValueError):
    """A definitions file that violates the fragment whitelist (F09).

    Raised at LOAD time, not query time: a bad definition should stop the
    server from starting, not surface as a per-query surprise.
    """


def validate_fragment(fragment: str, *, context: str) -> None:
    """Whitelist-validate one SQL fragment from the definitions file.

    Permits: known columns (bare or table-qualified), a short function
    list, string/number literals, comparison + boolean operators, and the
    ``{date_col}`` placeholder. Rejects everything else — semicolons,
    comments, quoted identifiers, subqueries (``select`` is not an allowed
    identifier), PRAGMA, and any column not in the schema.
    """
    if ";" in fragment or "--" in fragment or "/*" in fragment:
        raise DefinitionError(f"{context}: statement separators/comments not allowed")
    pos = 0
    while pos < len(fragment):
        match = _FRAGMENT_TOKEN_RE.match(fragment, pos)
        if match is None:
            raise DefinitionError(
                f"{context}: unexpected character {fragment[pos]!r} at offset {pos}"
            )
        token = match.group(0)
        if _IDENTIFIER_RE.match(token):
            lowered = token.lower()
            allowed = (
                lowered in _SQL_KEYWORDS
                or lowered in _SQL_FUNCTIONS
                or lowered in ALLOWED_COLUMNS
                or lowered in _BARE_COLUMNS
            )
            if not allowed:
                raise DefinitionError(
                    f"{context}: identifier {token!r} is not a known column, function, or keyword"
                )
        pos = match.end()


class SemanticLayer:
    def __init__(self, db_path: Path, defs_path: Path = DEFAULT_DEFS):
        self.db_path = Path(db_path)
        raw = yaml.safe_load(Path(defs_path).read_text(encoding="utf-8"))
        self.version = raw["version"]
        self.metrics = raw["metrics"]
        self.dimensions = raw["dimensions"]
        self._validate_definitions()

    def _validate_definitions(self) -> None:
        """F09: whitelist-check every SQL fragment at load time."""
        for name, m in self.metrics.items():
            validate_fragment(m["numerator"], context=f"metric {name!r} numerator")
            if m.get("denominator"):
                validate_fragment(m["denominator"], context=f"metric {name!r} denominator")
            if m.get("where"):
                validate_fragment(m["where"], context=f"metric {name!r} where")
            if m["table"] not in JOINS:
                raise DefinitionError(f"metric {name!r}: unknown table {m['table']!r}")
        for dim, spec in self.dimensions.items():
            validate_fragment(spec["expr"], context=f"dimension {dim!r} expr")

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
            expr = self._dim_expr(d, m["table"])  # validates availability first
            if self._gated(d, role):
                # F03: gated dimensions are AGGREGATED AWAY for
                # insufficient roles — no per-group rows at all. Per-group
                # 'MASKED' rows leaked the group count, each group's value,
                # and the hidden ORDER BY. The caller learns the dimension
                # was withheld via masked_dimensions and receives the
                # aggregate as if it had not been requested.
                masked.append(d)
                continue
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
            raise SemanticError(f"Unknown metric: {name!r}. Known: {sorted(self.metrics)}")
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
