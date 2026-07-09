"""Generate the synthetic materials-lab dataset.

Deterministic for a given seed. The distributions are invented but shaped
like a real polymer test lab: some suppliers run worse on ESC, some polymer
families take wet-patch exposure badly, and paperwork compliance is high
but not perfect. No real supplier, material, or A-dec data appears here.

Two temporal effects make month-grouped metrics move believably rather
than look like noise: (1) a seasonal bump — ESC failure probability rises
modestly in summer (Jun–Aug), a heat/humidity story; (2) an improvement
trend — the problem supplier SUP-003 gets gradually better over the
18-month window, its esc_fail_boost decaying linearly to ~half by the end.

Usage:
    python src/generate_dataset.py --db data/lab.db [--seed 42] [--scale 1.0]
"""

from __future__ import annotations

import argparse
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE suppliers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    region TEXT NOT NULL,
    qualified INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE materials (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    polymer_family TEXT NOT NULL,
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id)
);
CREATE TABLE batches (
    id INTEGER PRIMARY KEY,
    material_id INTEGER NOT NULL REFERENCES materials(id),
    received_date TEXT NOT NULL,
    lot_size INTEGER NOT NULL,
    coa_received INTEGER NOT NULL,
    accepted INTEGER NOT NULL
);
CREATE TABLE test_runs (
    id INTEGER PRIMARY KEY,
    batch_id INTEGER NOT NULL REFERENCES batches(id),
    test_type TEXT NOT NULL CHECK (test_type IN ('ESC', 'wet_patch', 'tensile')),
    started_date TEXT NOT NULL,
    passed INTEGER NOT NULL,
    first_pass INTEGER NOT NULL,
    time_to_crack_hours REAL,
    severity INTEGER,
    operator TEXT NOT NULL
);
"""

POLYMER_FAMILIES = ["PC", "ABS", "PC/ABS", "PP", "POM", "PMMA"]
REGIONS = ["NA", "EU", "APAC"]
OPERATORS = ["op-01", "op-02", "op-03", "op-04"]

# Personality knobs per supplier index: (esc_fail_boost, coa_slip, accept_penalty)
SUPPLIER_PROFILES = [
    (0.00, 0.02, 0.00),
    (0.02, 0.01, 0.01),
    (0.15, 0.05, 0.05),  # the problem supplier
    (0.01, 0.02, 0.00),
    (0.05, 0.10, 0.02),  # sloppy paperwork
    (0.00, 0.01, 0.00),
    (0.03, 0.03, 0.01),
    (0.08, 0.02, 0.03),
]

# Wet-patch sensitivity by family (mean severity 0-5)
WET_PATCH_BASE = {"PC": 1.2, "ABS": 2.1, "PC/ABS": 1.6, "PP": 0.6, "POM": 0.9, "PMMA": 2.8}
# ESC susceptibility by family (base failure prob)
ESC_BASE = {"PC": 0.18, "ABS": 0.12, "PC/ABS": 0.15, "PP": 0.05, "POM": 0.08, "PMMA": 0.22}

# Temporal shaping knobs.
# The 18-month window spans calendar month offsets 0..17 measured from 2025-01.
FINAL_MONTH_INDEX = 17
PROBLEM_SUPPLIER_INDEX = 2  # 0-based index into SUPPLIER_PROFILES → SUP-003
# Seasonal effect: ESC failure probability rises modestly in summer (Jun–Aug).
SUMMER_MONTHS = (6, 7, 8)
SUMMER_ESC_BOOST = 0.10


def generate(db_path: Path, seed: int = 42, scale: float = 1.0) -> dict:
    rng = random.Random(seed)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)

    # Suppliers
    suppliers = []
    for i, profile in enumerate(SUPPLIER_PROFILES, start=1):
        suppliers.append((i, f"SUP-{i:03d}", rng.choice(REGIONS), 1))
    conn.executemany("INSERT INTO suppliers VALUES (?,?,?,?)", suppliers)

    # Materials — ~20, spread across families and suppliers
    materials = []
    n_materials = max(6, int(20 * scale))
    for i in range(1, n_materials + 1):
        family = POLYMER_FAMILIES[(i - 1) % len(POLYMER_FAMILIES)]
        supplier_id = rng.randint(1, len(SUPPLIER_PROFILES))
        materials.append((i, f"RESIN-{family.replace('/', '')}-{i:03d}", family, supplier_id))
    conn.executemany("INSERT INTO materials VALUES (?,?,?,?)", materials)

    # Batches — ~200 across 18 months
    start = date(2025, 1, 6)
    batches = []
    n_batches = max(30, int(200 * scale))
    for i in range(1, n_batches + 1):
        mat = rng.choice(materials)
        supplier_profile = SUPPLIER_PROFILES[mat[3] - 1]
        received = start + timedelta(days=rng.randint(0, 540))
        coa = 0 if rng.random() < (0.03 + supplier_profile[1]) else 1
        accepted = 0 if rng.random() < (0.04 + supplier_profile[2]) else 1
        batches.append(
            (i, mat[0], received.isoformat(), rng.choice([25, 50, 100, 250]), coa, accepted)
        )
    conn.executemany("INSERT INTO batches VALUES (?,?,?,?,?,?)", batches)

    # Test runs — ~6 per accepted batch, mixed types
    runs = []
    run_id = 0
    for b in batches:
        if not b[5]:  # skip rejected batches
            continue
        mat = materials[b[1] - 1]
        family = mat[2]
        supplier_profile = SUPPLIER_PROFILES[mat[3] - 1]
        b_date = date.fromisoformat(b[2])
        for _ in range(rng.randint(4, 8)):
            run_id += 1
            test_type = rng.choices(["ESC", "wet_patch", "tensile"], weights=[4, 3, 3])[0]
            started = b_date + timedelta(days=rng.randint(1, 21))
            ttc = None
            severity = None
            if test_type == "ESC":
                esc_boost = supplier_profile[0]
                if (mat[3] - 1) == PROBLEM_SUPPLIER_INDEX:
                    # SUP-003 improves over the 18-month window: boost decays
                    # linearly to ~half by the final month.
                    run_month = (started.year - 2025) * 12 + (started.month - 1)
                    esc_boost *= 1 - 0.5 * (min(run_month, FINAL_MONTH_INDEX) / FINAL_MONTH_INDEX)
                # Seasonal effect: ESC failures rise modestly in summer.
                seasonal = SUMMER_ESC_BOOST if started.month in SUMMER_MONTHS else 0.0
                fail_p = min(0.95, ESC_BASE[family] + esc_boost + seasonal)
                passed = 0 if rng.random() < fail_p else 1
                if not passed:
                    ttc = round(rng.lognormvariate(3.2, 0.6), 1)  # ~25h median
            elif test_type == "wet_patch":
                severity = max(0, min(5, round(rng.gauss(WET_PATCH_BASE[family], 1.0))))
                passed = 1 if severity <= 2 else 0
            else:  # tensile
                passed = 0 if rng.random() < 0.07 else 1
            # first_pass: a pass that needed no retest; some passes are retests
            first_pass = passed if rng.random() > 0.12 else 0
            runs.append(
                (
                    run_id,
                    b[0],
                    test_type,
                    started.isoformat(),
                    passed,
                    first_pass,
                    ttc,
                    severity,
                    rng.choice(OPERATORS),
                )
            )
    conn.executemany("INSERT INTO test_runs VALUES (?,?,?,?,?,?,?,?,?)", runs)

    conn.commit()
    counts = {
        "suppliers": len(suppliers),
        "materials": len(materials),
        "batches": len(batches),
        "test_runs": len(runs),
    }
    conn.close()
    return counts


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, default=Path("data/lab.db"))
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--scale", type=float, default=1.0)
    args = p.parse_args()
    counts = generate(args.db, args.seed, args.scale)
    print(f"Generated {args.db}: {counts}")
