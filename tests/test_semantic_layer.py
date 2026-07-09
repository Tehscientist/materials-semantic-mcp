"""The governed surface: definitions drive computation; violations reject."""

import sqlite3

import pytest

from semantic_layer import SemanticError


def test_list_metrics_carries_definitions(layer):
    metrics = layer.list_metrics()
    names = {m["name"] for m in metrics}
    assert "first_pass_yield" in names
    for m in metrics:
        assert m["definition"], f"{m['name']} has no definition"
        assert m["dimensions"], f"{m['name']} allows no dimensions"


def test_first_pass_yield_matches_manual_sql(layer, lab_db):
    """The semantic layer's answer must equal the hand-written ground truth."""
    got = layer.query_metric("first_pass_yield")["rows"][0]["value"]
    with sqlite3.connect(lab_db) as conn:
        expected = conn.execute(
            "SELECT CAST(SUM(first_pass) AS REAL) / COUNT(*) FROM test_runs"
        ).fetchone()[0]
    assert got == pytest.approx(expected, abs=1e-4)


def test_esc_failure_rate_population_is_esc_only(layer, lab_db):
    got = layer.query_metric("esc_failure_rate")["rows"][0]
    with sqlite3.connect(lab_db) as conn:
        expected = conn.execute(
            "SELECT CAST(SUM(CASE WHEN passed=0 THEN 1 ELSE 0 END) AS REAL)"
            " / COUNT(*) FROM test_runs WHERE test_type='ESC'"
        ).fetchone()[0]
    assert got["value"] == pytest.approx(expected, abs=1e-4)


def test_mean_time_to_crack_excludes_uncracked(layer, lab_db):
    got = layer.query_metric("mean_time_to_crack")["rows"][0]
    with sqlite3.connect(lab_db) as conn:
        expected = conn.execute(
            "SELECT AVG(time_to_crack_hours) FROM test_runs "
            "WHERE test_type='ESC' AND time_to_crack_hours IS NOT NULL"
        ).fetchone()[0]
    assert got["value"] == pytest.approx(expected, abs=1e-4)


def test_group_by_allowed_dimension(layer):
    out = layer.query_metric("first_pass_yield", dimensions=["test_type"])
    types = {r["test_type"] for r in out["rows"]}
    assert types == {"ESC", "wet_patch", "tensile"}
    # every group reports its sample size
    assert all(r["n"] > 0 for r in out["rows"])


def test_disallowed_dimension_rejected(layer):
    with pytest.raises(SemanticError, match="not allowed"):
        layer.query_metric("cert_compliance_rate", dimensions=["test_type"])


def test_unknown_metric_rejected(layer):
    with pytest.raises(SemanticError, match="Unknown metric"):
        layer.query_metric("profit_margin")


def test_gated_dimension_aggregated_away_for_public_role(layer):
    """F03: no per-group rows for gated dims — a 'MASKED' row per hidden
    supplier leaks the group count, per-group values, and hidden ordering.
    Public callers get the aggregate with the dimension withheld."""
    out = layer.query_metric("esc_failure_rate", dimensions=["supplier"], role="public")
    assert out["masked_dimensions"] == ["supplier"]
    assert len(out["rows"]) == 1
    assert "supplier" not in out["rows"][0]
    # identical to simply not asking for the dimension
    ungrouped = layer.query_metric("esc_failure_rate", role="public")
    assert out["rows"][0]["value"] == ungrouped["rows"][0]["value"]
    assert out["rows"][0]["n"] == ungrouped["rows"][0]["n"]


def test_public_mixed_grouping_keeps_only_ungated_dims(layer):
    """Grouping by [supplier, month] as public yields month rows only —
    no supplier key anywhere, no supplier-driven ordering."""
    out = layer.query_metric("esc_failure_rate", dimensions=["supplier", "month"], role="public")
    assert out["masked_dimensions"] == ["supplier"]
    assert all("supplier" not in r for r in out["rows"])
    months = [r["month"] for r in out["rows"]]
    assert months == sorted(months)  # ordering driven by visible dims only


def test_supplier_visible_for_engineering_role(layer):
    out = layer.query_metric("esc_failure_rate", dimensions=["supplier"], role="engineering")
    names = {r["supplier"] for r in out["rows"]}
    assert "MASKED" not in names
    assert any(n.startswith("SUP-") for n in names)


def test_public_role_cannot_filter_on_gated_dimension(layer):
    with pytest.raises(SemanticError, match="requires role 'engineering'"):
        layer.query_metric("esc_failure_rate", filters={"supplier": "SUP-003"}, role="public")


def test_filters_parameterized_no_injection(layer):
    """A hostile filter value must be treated as data, never as SQL."""
    out = layer.query_metric(
        "first_pass_yield",
        filters={"test_type": "ESC' OR '1'='1"},
    )
    assert out["rows"][0]["n"] == 0 or out["rows"][0]["value"] is None


def test_answers_carry_definition_and_version(layer):
    out = layer.query_metric("batch_acceptance_rate")
    assert out["definitions_version"] == 1
    assert "accepted" in out["definition"]


def test_generator_is_deterministic(tmp_path):
    from generate_dataset import generate

    a = generate(tmp_path / "a.db", seed=7, scale=0.3)
    b = generate(tmp_path / "b.db", seed=7, scale=0.3)
    assert a == b
    with sqlite3.connect(tmp_path / "a.db") as ca, sqlite3.connect(tmp_path / "b.db") as cb:
        ra = ca.execute("SELECT * FROM test_runs ORDER BY id LIMIT 20").fetchall()
        rb = cb.execute("SELECT * FROM test_runs ORDER BY id LIMIT 20").fetchall()
    assert ra == rb


def test_temporal_shaping_is_seed_deterministic(tmp_path):
    """The two temporal effects must reproduce bit-for-bit for (seed, scale)."""
    from generate_dataset import generate

    a = generate(tmp_path / "a.db", seed=42, scale=1.0)
    b = generate(tmp_path / "b.db", seed=42, scale=1.0)
    assert a == b
    with sqlite3.connect(tmp_path / "a.db") as ca, sqlite3.connect(tmp_path / "b.db") as cb:
        ra = ca.execute("SELECT * FROM test_runs ORDER BY id").fetchall()
        rb = cb.execute("SELECT * FROM test_runs ORDER BY id").fetchall()
    assert ra == rb


def test_summer_esc_failure_rate_exceeds_winter(tmp_path):
    """Seasonal effect: pooled Jun–Aug ESC failure rate > pooled Dec–Feb."""
    from generate_dataset import generate
    from semantic_layer import SemanticLayer

    db = tmp_path / "lab.db"
    generate(db, seed=42, scale=1.0)
    layer = SemanticLayer(db)
    rows = layer.query_metric("esc_failure_rate", dimensions=["month"])["rows"]

    summer_months = {"06", "07", "08"}
    winter_months = {"12", "01", "02"}

    def pooled(mm):
        fails = sum(r["value"] * r["n"] for r in rows if r["month"][5:7] in mm)
        n = sum(r["n"] for r in rows if r["month"][5:7] in mm)
        return fails / n if n else 0.0

    assert pooled(summer_months) > pooled(winter_months)


def test_sup003_esc_rate_improves_over_time(tmp_path):
    """Improvement trend: SUP-003's last-6-month ESC failure rate < first 6."""
    from generate_dataset import generate
    from semantic_layer import SemanticLayer

    db = tmp_path / "lab.db"
    generate(db, seed=42, scale=1.0)
    layer = SemanticLayer(db)
    rows = layer.query_metric(
        "esc_failure_rate",
        dimensions=["month"],
        filters={"supplier": "SUP-003"},
        role="engineering",
    )["rows"]

    def pooled(early):
        fails = sum(r["value"] * r["n"] for r in rows if early(r["month"]))
        n = sum(r["n"] for r in rows if early(r["month"]))
        return fails / n if n else 0.0

    def first_6(m):
        return m <= "2025-06"

    def last_6(m):
        return m >= "2026-01"

    assert pooled(last_6) < pooled(first_6)
