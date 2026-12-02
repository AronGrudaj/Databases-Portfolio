# Recommendation Memo: Balancing 3NF Integrity and Dashboard Read Speed

**To:** Yasmin Kaya, Operations Lead  
**From:** Edge Database Engineering  
**Date:** December 2, 2026  
**Subject:** Schema Design & Refresh Strategy for the Machine-Health Dashboard

---

## Recommendation

Keep all operational writes (`machine`, `part`, `job`, and `job_part`) strictly in **Third Normal Form (3NF)**, and serve the 30-second machine-health dashboard from a dedicated, **unindexed** denormalized reporting table (`report_jobpart`) maintained automatically by SQLite triggers (or a scheduled batch refresh).

## Measured Trade-Offs (`200,000` job-part rows)

| Metric | Normalized (3NF) | Denormalized (`report_jobpart`, no index) | Denormalized (`report_jobpart`, with index) |
|---|---|---|---|
| **Dashboard Query (Median)** | `136.17 ms` | **`109.43 ms`** *(20% faster; beats 6-join 3NF `232.76 ms` vs `186.35 ms`)* | `178.37 ms` *(slower due to random rowid lookups)* |
| **Site Update Cost (`cnc-02`)** | **1 row** (`0.44 ms`) | **4,000 rows** (`20.26 ms`) | **4,000 rows** (+ index maintenance) |
| **Database Storage (`dbstat`)** | **`3,976.0 KB` (`4.07 MB`)** | **`10,832.0 KB` (`11.09 MB`)** | `13,752.0 KB` (`14.08 MB`) |

## Why Both Tables Are Needed & How We Prevent Staleness

1. **Why operational tables stay in 3NF:** Updating a machine's site touches **1 row** (`0.44 ms`) in 3NF versus **4,000 rows** (`20.26 ms`) in `report_jobpart`, eliminating update, insert, and delete anomalies while keeping core storage compact at `4.07 MB`.
2. **Why `report_jobpart` must omit `ix_report_machine`:** Counter-intuitively, indexing `machine_id` slowed the full-window dashboard scan to `178.37 ms` and wasted `2.92 MB`; dropping it cut latency to `109.43 ms`.
3. **Keeping `report_jobpart` fresh without anomalies:** Attach `AFTER INSERT` on `job_part` and `AFTER UPDATE OF site` / `AFTER UPDATE OF part_price` triggers on `machine` and `part` so SQLite propagates dimension changes into `report_jobpart` inside the same ACID transaction—guaranteeing zero staleness while forbidding direct manual edits to the reporting table. *(If historical volume grows from 200k to millions of rows, offload `report_jobpart` to a nightly Parquet + DuckDB export so analytical scans never contend with the single SQLite writer.)*
