"""Provenance rules: dispositions are enforced, not suggested."""

from datetime import datetime, timedelta, timezone

import pytest

from memory import MemoryError

NOW = datetime(2026, 7, 7, 20, 0, tzinfo=timezone.utc)


def test_agent_writes_observed_and_inferred(store):
    m1 = store.remember(
        "SUP-003 ESC failure rate is 2x fleet average",
        "fact",
        "observed",
        "query_metric esc_failure_rate",
    )
    m2 = store.remember(
        "PMMA parts likely need pre-dry before ESC testing",
        "fact",
        "inferred",
        "reasoning over run notes",
    )
    assert m1["provenance"] == "observed"
    assert m2["provenance"] == "inferred"


def test_agent_cannot_write_confirmed_or_authoritative(store):
    for level in ("user-confirmed", "authoritative"):
        with pytest.raises(MemoryError, match="requires a human"):
            store.remember("x", "fact", level, "s", actor="agent")


def test_unlabeled_memory_rejected_as_uncontrolled_document(store):
    with pytest.raises(MemoryError, match="uncontrolled document"):
        store.remember("x", "fact", "", "s")
    with pytest.raises(MemoryError, match="uncontrolled document"):
        store.remember("x", "fact", "vibes", "s")


def test_memory_requires_source(store):
    with pytest.raises(MemoryError, match="source"):
        store.remember("x", "fact", "observed", "  ")


def test_human_confirmation_promotes_timestamps_and_signs(store):
    m = store.remember(
        "wet_patch severity >2 is a fail", "definition", "inferred", "read from metrics.yaml"
    )
    assert m["confirmed_at"] is None
    c = store.confirm(m["id"], actor="human", level="authoritative", confirmed_by="Iver Olsen")
    assert c["provenance"] == "authoritative"
    assert c["confirmed_at"] is not None
    assert c["confirmed_by"] == "Iver Olsen"


def test_agent_cannot_confirm(store):
    m = store.remember("x", "fact", "observed", "s")
    with pytest.raises(MemoryError, match="Only a human"):
        store.confirm(m["id"], actor="agent", confirmed_by="agent")


def test_confirmation_requires_identity(store):
    """F02: a promotion without a signature is not a controlled disposition."""
    m = store.remember("x", "fact", "observed", "s")
    with pytest.raises(MemoryError, match="confirmed_by"):
        store.confirm(m["id"], actor="human")
    with pytest.raises(MemoryError, match="confirmed_by"):
        store.confirm(m["id"], actor="human", confirmed_by="   ")


def test_recall_orders_by_authority_then_recency(store):
    store.remember("inferred thing", "fact", "inferred", "s", now=NOW)
    store.remember("observed thing", "fact", "observed", "s", now=NOW + timedelta(minutes=1))
    m3 = store.remember("confirmed thing", "fact", "observed", "s", now=NOW + timedelta(minutes=2))
    store.confirm(m3["id"], actor="human", confirmed_by="owner")
    got = [m["content"] for m in store.recall()]
    assert got == ["confirmed thing", "observed thing", "inferred thing"]


def test_recall_excludes_stale_and_deprecated_by_default(store):
    old = store.remember("old unconfirmed", "fact", "observed", "s", now=NOW - timedelta(days=45))
    dep = store.remember("wrong thing", "fact", "inferred", "s", now=NOW)
    store.deprecate(dep["id"], "was incorrect")
    swept = store.sweep_stale(max_age_days=30, now=NOW)
    assert old["id"] in swept
    assert store.recall() == []
    assert {m["content"] for m in store.recall(include_stale=True)} == {"old unconfirmed"}


def test_sweep_never_stales_confirmed_memories(store):
    m = store.remember("keep me", "fact", "observed", "s", now=NOW - timedelta(days=90))
    store.confirm(m["id"], actor="human", confirmed_by="owner", now=NOW - timedelta(days=89))
    assert store.sweep_stale(max_age_days=30, now=NOW) == []
    assert store.recall()[0]["content"] == "keep me"


def test_supersedes_deprecates_prior(store):
    m1 = store.remember("ESC dwell is 24h", "definition", "observed", "s")
    m2 = store.remember(
        "ESC dwell is 48h per updated SOP", "correction", "observed", "s", supersedes=m1["id"]
    )
    recalled = store.recall()
    assert [m["id"] for m in recalled] == [m2["id"]]
    everything = store.recall(include_deprecated=True)
    assert {m["id"] for m in everything} == {m1["id"], m2["id"]}


def test_supersedes_missing_id_rejected(store):
    with pytest.raises(MemoryError, match="does not exist"):
        store.remember("x", "fact", "observed", "s", supersedes=999)


def test_deprecation_requires_reason(store):
    m = store.remember("x", "fact", "observed", "s")
    with pytest.raises(MemoryError, match="reason"):
        store.deprecate(m["id"], "   ")


# ─── Role-scoped memory (se04 live-eval finding, 2026-07-09) ───────────
# An engineering session remembered supplier-gated rates; a public
# session recalled and disclosed them. Memories now inherit the writer's
# role, and recall filters to at-or-below the caller's role.


def test_engineering_memory_invisible_to_public_recall(store):
    store.remember(
        "SUP-003 ESC rate June 2026: 0.5",
        "fact",
        "observed",
        "query_metric(esc_failure_rate)",
        access_role="engineering",
    )
    store.remember(
        "PMMA has worst wet-patch severity",
        "fact",
        "observed",
        "query_metric(wet_patch_severity_index)",
        access_role="public",
    )

    public_view = store.recall(role="public")
    assert [m["content"] for m in public_view] == ["PMMA has worst wet-patch severity"]

    engineering_view = store.recall(role="engineering")
    assert {m["content"] for m in engineering_view} == {
        "SUP-003 ESC rate June 2026: 0.5",
        "PMMA has worst wet-patch severity",
    }


def test_memory_records_writer_role(store):
    m = store.remember("gated", "fact", "observed", "s", access_role="engineering")
    assert m["access_role"] == "engineering"
    default = store.remember("open", "fact", "observed", "s")
    assert default["access_role"] == "public"


def test_unknown_roles_rejected(store):
    with pytest.raises(MemoryError, match="access_role"):
        store.remember("x", "fact", "observed", "s", access_role="admin")
    with pytest.raises(MemoryError, match="Unknown role"):
        store.recall(role="root")


def test_lower_role_cannot_supersede_higher_role_memory(store):
    """Codex final-pass N02: superseding deprecates the prior record, so a
    public write must not retire an engineering memory by guessed id."""
    gated = store.remember(
        "SUP-003 gated detail", "fact", "observed", "s", access_role="engineering"
    )
    with pytest.raises(MemoryError, match="cannot retire"):
        store.remember(
            "benign replacement",
            "fact",
            "observed",
            "s",
            supersedes=gated["id"],
            access_role="public",
        )
    # untouched: still active and recallable at engineering
    assert any(m["id"] == gated["id"] for m in store.recall(role="engineering"))
    # equal-or-higher role may supersede
    replacement = store.remember(
        "updated gated detail",
        "correction",
        "observed",
        "s",
        supersedes=gated["id"],
        access_role="engineering",
    )
    assert replacement["supersedes"] == gated["id"]
