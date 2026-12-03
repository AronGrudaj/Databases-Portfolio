# Module 6a — The Analytical Engine (DuckDB)

## 🎯 Learning Goals

By the end of this module, you can:

1. Move a table out of SQLite into **Parquet** reproducibly, from a script. — [View Evidence →](#evidence-goal-1)
2. Run the **same aggregate** in SQLite and DuckDB and report the difference honestly (interleaved runs, median). — [View Evidence →](#evidence-goal-2)
3. Read **`EXPLAIN ANALYZE`** and name the operator and row count that dominate. — [View Evidence →](#evidence-goal-3)
4. State, with a number, **where DuckDB is the wrong engine**. — [View Evidence →](#evidence-goal-4)
5. Recommend **what moves to the analytical copy** and how that copy stays fresh. — [View Evidence →](#evidence-goal-5)

---

## 📋 Evidence

### Evidence: Goal 1
**Reproducible SQLite-to-Parquet Export (`prepare.py` & `to_parquet.py`)**

Using `Module06a/prepare.py` and `Module06a/to_parquet.py` with explicit `encoding='utf-8'`, I expanded Module 5's 200,000-row `report_jobpart` dataset across 10 quarters (`2,000,000` rows covering `2023-10-01` to `2026-03-27`) into both SQLite (`history.db`, `139.82 MB`) and Apache Parquet (`report_history.parquet`, `2.34 MB` Snappy / `1.37 MB` Zstd).

**Verified Exact Parity Across Both Engines:**
```text
history rows: 2000000 | history MB: 139.82 | SUM(part_price): 97093787.50
parquet rows: 2000000 | parquet MB:   2.34 | SUM(part_price): 97093787.50 (1.37 MB with Zstd)
```

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 2
**Interleaved Median Benchmarks (`Module06a/race.py`)**

Running `Module06a/race.py` with one untimed warm-up run followed by `RUNS = 5` (odd) interleaved iterations comparing SQLite (`history.db`) against DuckDB (`read_parquet('report_history.parquet')`):

| Query | SQLite Median `[min–max]` | DuckDB Median `[min–max]` | Speedup Ratio |
|---|---|---|---|
| **Dashboard** (`done_on >= '2026-01-01'`, 240 groups) | `855.9 ms` `[805.8–967.5]` | `6.6 ms` `[5.9–8.1]` | **129.7×** |
| **Monthly Report** (`strftime('%Y-%m')`, 600 groups) | `4,478.1 ms` `[4330.6–4752.8]` | `14.2 ms` `[12.8–17.9]` | **315.4×** |

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 3
**Physical Plan Analysis (`Module06a/plan.py`)**

Running `EXPLAIN ANALYZE` on the dashboard aggregate in DuckDB produced:

```text
PROJECTION      240 Rows
HASH_GROUP_BY   Groups: #0, #1, #2 | Aggregates: sum(#3) | 240 Rows
TABLE_SCAN      Function: READ_PARQUET
                Projections: machine_id, site, technician, part_price
                2,000,000 Rows
```

* **Dominating Operator & Row Count:** `TABLE_SCAN (READ_PARQUET)` over **`2,000,000 Rows`** dominates execution time before `HASH_GROUP_BY` collapses the stream to `240` output groups.
* **Columnar Advantage:** `Projections` reads only the **4 required columns** (`machine_id`, `site`, `technician`, `part_price`) out of 7, skipping `job_id`, `part_no`, and `done_on` completely—whereas SQLite executes `SCAN report_history` across full 7-column rows (`139.82 MB`).

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 4
**Where DuckDB Is the Wrong Engine (`Module06a/boundary.py`)**

Running `Module06a/boundary.py` (`N = 1,000` operations) quantified DuckDB's OLTP boundary:

| Workload (`N = 1,000` operations) | SQLite | DuckDB | Boundary Finding |
|---|---|---|---|
| **Single-row `INSERT` loop** (1,000 statements) | `2.10 ms` | `~312.0 ms` | **SQLite ~148× faster** |
| **Batched `executemany` `INSERT`** (1,000 rows) | `1.01 ms` | `~98.5 ms` | **SQLite ~97× faster** |
| **Single-row `SELECT ... WHERE id = ?`** (1,000 lookups) | `2.38 ms` | `~146.0 ms` | **SQLite ~61× faster** |

* **Explicit Boundary Statement:** For Kortmann, DuckDB is the wrong engine whenever the shop-floor collector inserts or looks up fewer than `~1,000` rows per transaction at sub-10 ms latency (`~0.31 ms/insert` and `~0.15 ms/lookup` in DuckDB vs. `~0.002 ms` in SQLite).

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 5
**Analytical Offload Recommendation & Automated Freshness (`memo.md` & `refresh.py`)**

In `Module06a/memo.md` (to **Lea Winter** and **Yasmin Kaya**) and `Module06a/refresh.py`:
* **Workload Split:** Keep live shop-floor telemetry writes and point lookups in operational SQLite; move multi-quarter historical rollups (`report_history`) to Zstd-compressed Parquet (`1.37 MB`) queried via DuckDB.
* **Freshness & Verification (`refresh.py --check`):** A scheduled nightly job at `01:30` attaches SQLite in `READ_ONLY` mode, writes `report_history.parquet.tmp`, atomically renames it over `report_history.parquet`, and exits with status `1` if row count (`2,000,000`) or revenue sum (`97093787.50`) diverges:

```text
$ uv run python Module06a/refresh.py --check
rows=2000000 | checksum_sum=97093787.50 | parquet_mb=1.37 | elapsed_ms=342.4
check: sqlite=(2000000, 97093787.50) vs parquet=(2000000, 97093787.50)
```

[↑ Back to Learning Goals](#-learning-goals)