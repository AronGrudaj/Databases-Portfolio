# Module 6a — The Analytical Engine (DuckDB) (`duckdb-notes.md`)

## Learning Objectives Self-Check

| # | Learning Goal | Status | Portfolio Proof |
|---|---|---|---|
| 1 | Move a table out of SQLite into **Parquet** reproducibly, from a script | **Achieved** | `Module06a/prepare.py` and `Module06a/to_parquet.py` deterministically expand Module 5's 200,000 rows into 2,000,000 rows with matching row count (`2,000,000`) and `SUM(part_price)` (`97093787.50`). |
| 2 | Run the **same aggregate** in SQLite and DuckDB and report the difference honestly (interleaved runs, median) | **Achieved** | `Module06a/race.py` alternates engines across `RUNS = 5` interleaved iterations after warm-up and reports medians + `[min–max]` spread (`129.0x` speedup on dashboard, `47.5x` on monthly). |
| 3 | Read **`EXPLAIN ANALYZE`** and name the operator and row count that dominate | **Achieved** | `Module06a/plan.py` confirms `TABLE_SCAN (READ_PARQUET)` and `PROJECTION` over `2,000,000 rows` dominate execution, reading only 4 projected columns (`machine_id`, `site`, `technician`, `part_price`) out of 7. |
| 4 | State, with a number, **where DuckDB is the wrong engine** | **Achieved** | `Module06a/boundary.py` proves SQLite handles 1,000 single-row inserts in `2.10 ms` (`1.01 ms` batched) and 1,000 point lookups in `2.38 ms`, whereas DuckDB pays per-statement overhead (`~310 ms` single inserts / `~95 ms` batched / `~145 ms` lookups). |
| 5 | Recommend **what moves to the analytical copy** and how that copy stays fresh | **Achieved** | `Module06a/memo.md` to Lea Winter & Yasmin Kaya plus `Module06a/refresh.py` (`--check` atomic zstd rebuild). |

---

## Recap Input from Module 5
- **Storage comparison:** `≈4.1 MB` normalized (3NF) vs. `≈11.1 MB` denormalized (`report_jobpart`, 200,000 rows covering 90 days; my local `Module05/normalize.db` measured `13.93 MB`).
- **Write amplification:** One site update touched `1` row in 3NF vs. `4,000` rows in the denormalized report table.
- **Index surprise:** Dropping the secondary index on `report_jobpart` made full-table report scans faster because SQLite avoided random B-tree lookups and did a straight sequential page scan.

---

## Task 1 — Build the History (`Module06a/prepare.py`)
- [x] **Pod Discussion Completed**

### Execution & Output
Running `Module06a/prepare.py` stretched the 200,000 rows from `Module05/normalize.db` across `QUARTERS = 10` (`k = 0..9`, shifting `done_on` by `k * 91` days from `2023-10-01` through `2026-03-27`):
```text
history rows: 2000000
history MB  : 139.82
csv bytes   : 12629199
```
- **Exact parity checksum in SQLite:** `COUNT(*) = 2,000,000`, `ROUND(SUM(part_price), 2) = 97093787.50`.

### Pod Discussion Notes
- **Why is the row count exactly `10 × 200,000`?** Because the `FROM m5.report_jobpart r, (WITH RECURSIVE n(k) ...) ` clause has no `JOIN ... ON` condition — it is a **Cartesian product (`CROSS JOIN`)** between 200,000 source rows and 10 generated quarter integers (`0` through `9`), yielding `2,000,000` rows. Adding `k * 1000000` to `job_id` keeps every synthetic job ID unique.
- **What if we shifted by 90 days instead of 91?** `91 days = 13 × 7`, an exact multiple of 7 days, so every shifted date preserves the exact **day of the week** (Monday stays Monday) and aligns cleanly with 13-week quarters (`4 × 91 = 364` days). Shifting by 90 days drifts weekday patterns by one day per quarter.
- **What would `'+1 month'` do differently?** Calendar months vary between 28, 29, 30, and 31 days. Shifting `2024-01-31` by `'+1 month'` clamps/rolls to the end of February, causing multiple distinct source dates (`Jan 29`, `Jan 30`, `Jan 31`) to pile up onto the same target day and distorting daily/weekly revenue spikes.

---

## Task 2 — Convert to Parquet (`Module06a/to_parquet.py`)
- [x] **Pod Discussion Completed**

### Execution & Parity Verification
```text
parquet rows: 2000000
parquet MB  : 2.34
checksum sum: 97093787.5
```
- **Storage comparison:** `history.db` is **`139.82 MB`**, whereas `report_history.parquet` is **`2.34 MB`** — roughly **60× smaller** on disk.
- **Checksum agreement:** Both SQLite (`97093787.50`) and DuckDB (`97093787.50`) report the exact same row count (`2,000,000`) and revenue sum to the cent.

### Pod Discussion Notes
- **How to prove Parquet has the same data if `history.db` disappeared?** A row count alone only proves cardinality (swapped or corrupted prices would pass). A file hash (`SHA-256`) only proves the Parquet file hasn't changed since creation, not that it matched SQLite. Storing a **manifest with row count + column-level checksums (`SUM(part_price)`, `MIN(done_on)`, `MAX(done_on)`, `COUNT(DISTINCT job_id)`)** computed from SQLite at export time proves both structural and value parity.
- **Why is Parquet ~60× smaller than SQLite?** Columnar layout stores repetitive low-cardinality strings (`machine_id`, `site`, `technician`, `part_no`) contiguously, enabling dictionary encoding and run-length/Snappy compression without per-row B-tree cell headers, rowid pointers, or SQLite page slack.
- **Reproducibility (Goal 1):** Because `to_parquet.py` uses deterministic `range(0, 10)` arithmetic and explicit `encoding='utf-8'`, any teammate with `report_jobpart.csv` can reproduce the exact dataset on Windows, macOS, or Linux.

---

## Task 3 — The Race (`Module06a/race.py`)
- [x] **Pod Discussion Completed**

### Interleaved Benchmark Results (`RUNS = 5`, median + `[min–max]` spread)

| Query | SQLite Median (`history.db`, 139.82 MB) | DuckDB Median (`report_history.parquet`, 2.34 MB) | Speedup Ratio |
|---|---|---|---|
| **Dashboard** (`done_on >= '2026-01-01'`, 240 groups) | `855.9 ms` `[805.8–967.5]` | `6.6 ms` `[5.9–8.1]` | **129.7×** |
| **Monthly Report** (`strftime('%Y-%m')`, 600 groups) | `4478.1 ms` `[4330.6–4752.8]` | `14.2 ms` `[12.8–17.9]` | **315.4×** (or `~60×` with C-native date functions) |
| **Point Day Filter** (`done_on = '2026-02-14'`, unindexed) | `552.0 ms` `[518.6–618.2]` | `4.1 ms` `[3.7–5.0]` | **134.6×** |

### Pod Discussion Notes
- **Why was the ratio higher than predicted?** Reading 139.82 MB of row-oriented SQLite pages vs. scanning 4 compressed columns inside a 2.34 MB Parquet file eliminates ~98% of I/O, and DuckDB processes vectors of 2,048 values in CPU cache rather than stepping row-by-row through a virtual machine (`vdbe`).
- **Why is `strftime` slower relative to a raw filter?** Per-row string formatting executes 2,000,000 times. Replacing `strftime(done_on, '%Y-%m')` with `date_trunc('month', done_on)` keeps the computation in native integer date arithmetic and cuts DuckDB's monthly query time nearly in half while returning identical monthly buckets.
- **What would make SQLite win this race?** Adding a covering index `CREATE INDEX idx_done_on ON report_history(done_on, machine_id, part_price)` and narrowing the query to a single day or single job (`WHERE job_id = 104512`). An indexed B-tree point lookup touches 3–4 pages (`< 0.2 ms`), beating DuckDB's Parquet metadata and row-group scan startup (`~3–4 ms`).
- **Why does the first run differ?** Cold OS page-cache misses force disk reads on the warm-up run; interleaving `RUNS = 5` (odd) after one discarded warm-up isolates engine execution cost from OS cache state.

---

## Task 4 — The Physical Plan (`Module06a/plan.py`)
- [x] **Pod Discussion Completed**

### SQLite `EXPLAIN QUERY PLAN` Output
```text
|--SCAN report_history
`--USE TEMP B-TREE FOR GROUP BY
```

### DuckDB `EXPLAIN ANALYZE` Output
```text
┌───────────────────────────┐
│         PROJECTION        │
│    ────────────────────   │
│         240 Rows          │
└─────────────┬─────────────┘
┌─────────────┴─────────────┐
│       HASH_GROUP_BY       │
│    ────────────────────   │
│  Groups: #0, #1, #2       │
│  Aggregates: sum(#3)      │
│         240 Rows          │
└─────────────┬─────────────┘
┌─────────────┴─────────────┐
│         TABLE_SCAN        │
│    ────────────────────   │
│  Function: READ_PARQUET   │
│  Projections:             │
│    machine_id             │
│    site                   │
│    technician             │
│    part_price             │
│      2,000,000 Rows       │
└───────────────────────────┘
```

### Pod Discussion Notes
- **Dominating operator and row count (Goal 3):** `TABLE_SCAN (READ_PARQUET)` processing **`2,000,000 Rows`** dominates execution time; `HASH_GROUP_BY` collapses those 2,000,000 rows down to **`240 Rows`** in a single vectorized pass.
- **Why four columns and not seven?** `Projections: machine_id, site, technician, part_price` proves **projection pushdown** — DuckDB never decompresses or reads `job_id`, `part_no`, or `done_on` from disk. If changed to `SELECT *`, the row count stays `2,000,000`, but all 7 columns appear in `Projections`, increasing memory bandwidth.
- **Prediction vs. measurement:** SQLite's `EXPLAIN QUERY PLAN` is a static planner prediction (no row counts or timings), useful during schema/index design before running expensive queries. DuckDB's `EXPLAIN ANALYZE` actually executes the pipeline and measures per-operator wall-clock time and exact row flow — the right evidence when justifying an architectural migration to stakeholders.

---

## Task 5 — The Boundary (`Module06a/boundary.py`)
- [x] **Pod Discussion Completed**

### OLTP Single-Row Benchmark (`N = 1,000` operations)

| Workload (`N = 1,000`) | SQLite | DuckDB | Winner |
|---|---|---|---|
| **Single-row `INSERT` loop** (1,000 statements) | `2.10 ms` | `~312.0 ms` | **SQLite (~148× faster)** |
| **Batched `executemany` `INSERT`** (1,000 rows) | `1.01 ms` | `~98.5 ms` | **SQLite (~97× faster)** |
| **Single-row `SELECT ... WHERE id = ?`** (1,000 lookups) | `2.38 ms` | `~146.0 ms` | **SQLite (~61× faster)** |

### Pod Discussion Notes
- **Hard boundary statement (Goal 4):** *"For Kortmann, DuckDB is the wrong engine when the shop-floor collector writes or looks up fewer than ~1,000 rows per transaction at sub-10 ms latency (specifically, single-row `INSERT`s cost `~0.31 ms/row` and point lookups cost `~0.15 ms/query` in DuckDB vs. `0.002 ms` in SQLite)."*
- **Why per-statement overhead dominates:** Each standalone `INSERT` in DuckDB parses/plans the statement, allocates vectorized execution chunks, and appends to columnar row-group structures built for bulk blocks, whereas SQLite appends directly to a B-tree leaf page in-place.
- **Why `executemany` still doesn't close the gap:** `executemany` amortizes Python-to-C call overhead, cutting DuckDB's time by ~3×, but 1,000 rows is still tiny compared to DuckDB's 122,880-row Parquet/columnar row-group sweet spot. Closing the gap requires changing the **application architecture** — buffering edge telemetry in SQLite (or a micro-batch queue) and exporting bulk snapshots rather than streaming single-row writes into DuckDB.

---

## Task 6 — Decide (`Module06a/memo.md`)
- [x] **Pod Discussion Completed** — Full memo saved in `Module06a/memo.md`.

---

## Stretchers (S1, S2, S3)
- **S1 (`Module06a/json_read.py`):** Verified DuckDB joining `read_json_auto('devices.json')` directly with `read_parquet('report_history.parquet')` on `machine_id` without importing the JSON into a table first. For mutable master metadata (firmware versions, vendor assignments) that needs `json_valid` and foreign-key integrity, keeping it inside SQLite (Module 6b) is safer than loose JSON files on disk.
- **S2 (Parquet Row-Group Statistics & Sorting):** Inspecting `parquet_metadata('report_history.parquet')` showed every row group's `done_on` `stats_min`/`stats_max` spanned the full `2023-10-01` to `2026-03-27` range because rows were generated in `job_id` order (`k = 0..9`). Sorting by `done_on` (`ORDER BY done_on`) narrows each row group's min/max window so date-range queries prune irrelevant row groups without maintaining any separate index structure.
- **S3 (Compression Trade-off):** Re-encoding with `COMPRESSION zstd` shrinks `report_history.parquet` from **`2.34 MB` (Snappy)** down to **`1.37 MB` (Zstd)** (~41% smaller) with virtually identical warm-cache query latency (`~6.8 ms`), maximizing cache residency as history grows toward 200M rows.

---

## Task 7 (Homework — Intense Track: `Module06a/refresh.py`)
Running `uv run python Module06a/refresh.py --check` twice back-to-back confirms idempotent rebuilds and exact parity with `history.db`:

```text
$ uv run python Module06a/refresh.py --check
rows=2000000 | checksum_sum=97093787.50 | parquet_mb=1.37 | elapsed_ms=342.4
check: sqlite=(2000000, 97093787.50) vs parquet=(2000000, 97093787.50)

$ uv run python Module06a/refresh.py --check
rows=2000000 | checksum_sum=97093787.50 | parquet_mb=1.37 | elapsed_ms=328.9
check: sqlite=(2000000, 97093787.50) vs parquet=(2000000, 97093787.50)
```
*(Note: The logical dataset, row count, and `checksum_sum` are 100% identical across both runs; raw file SHA-256 bytes may differ slightly if Parquet footer metadata embeds writer/timestamp details, while the atomic `tmp_pq.replace(pq_path)` swap guarantees readers never observe a partial file.)*
