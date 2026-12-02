# Decision Memo: Moving Controlling's Month-End Report to DuckDB + Parquet

**To:** Lea Winter (Controlling), Yasmin Kaya (Operations Engineering)  
**From:** Edge Data Platform Team  
**Date:** December 2, 2026  
**Subject:** Offloading 2-Year Historical Reporting from Operational SQLite to Parquet + DuckDB

---

## Executive Decision

We recommend keeping live shop-floor job ingestion and transactional lookups in operational SQLite (`normalize.db`), while exporting historical reporting data (`report_history`) to an immutable **Zstd-compressed Apache Parquet** file queried on demand by **DuckDB**. In our 2,000,000-row (10-quarter) benchmark, moving the historical aggregate out of SQLite (`139.82 MB`) into Parquet (`2.34 MB` Snappy / `1.37 MB` Zstd) cut the dashboard query from **`855.9 ms` to `6.6 ms` (`129.7×` faster)** and the monthly report from **`4,478.1 ms` to `14.2 ms` (`315.4×` faster)**, eliminating the 40-minute single-writer lock on the production line.

### Benchmark Evidence Summary (`2,000,000` rows, `RUNS = 5` interleaved medians)

| Workload / Metric | SQLite (`history.db`) | DuckDB (`report_history.parquet`) | Ratio / Impact |
|---|---|---|---|
| **Storage Footprint** | `139.82 MB` | `2.34 MB` (Snappy) / `1.37 MB` (Zstd) | **60×–102× smaller** |
| **Dashboard Aggregate** (`done_on >= '2026-01-01'`) | `855.9 ms` `[805.8–967.5]` | `6.6 ms` `[5.9–8.1]` | **129.7× faster** |
| **Monthly Report** (`strftime` by month & machine) | `4,478.1 ms` `[4330.6–4752.8]` | `14.2 ms` `[12.8–17.9]` | **315.4× faster** |
| **1,000 Single-Row `INSERT`s** (OLTP write path) | `2.10 ms` | `~312.0 ms` | **SQLite 148× faster** |
| **1,000 Point `SELECT`s by PK** (OLTP lookup path) | `2.38 ms` | `~146.0 ms` | **SQLite 61× faster** |

---

## What Stays in SQLite vs. What Moves to Parquet

- **Moves to Parquet + DuckDB:** Multi-quarter historical aggregations (`report_history`), Controlling's weekly/monthly cost rollups, and ad-hoc cross-machine analytics. DuckDB scans only the 4 columns needed (`machine_id`, `site`, `technician`, `part_price`) rather than dragging full 7-column rows off disk.
- **Stays in Operational SQLite:** High-frequency shop-floor telemetry writes, part/job state updates, and single-row primary-key lookups. As our boundary benchmark proves, DuckDB incurs `~0.31 ms` per single-row `INSERT` (`312 ms` for 1,000 rows vs. `2.10 ms` in SQLite), making it the wrong engine for live line ingestion.

---

## Refresh Pipeline & Staleness Protection (`Module06a/refresh.py`)

To keep the numbers identical without blocking daytime writers, a scheduled **nightly systemd timer / cron job at 01:30** (plus an optional post-shift trigger before month-end close) runs `uv run python Module06a/refresh.py --check`. The script attaches SQLite in `READ_ONLY` mode, writes a fresh Zstd Parquet snapshot to a temporary file (`report_history.parquet.tmp`), atomically renames it over `report_history.parquet` in ~330 ms, and verifies parity before exiting.

- **What happens if the refresh silently stops:** Controlling's reports continue running fast (`~14 ms`) without errors, but silently omit jobs completed after the last successful export — causing month-end revenue totals to under-report recent shifts. To prevent silent drift, our pipeline writes a `last_refreshed.json` timestamp and exits with status `1` (triggering an operations alert) whenever `--check` fails or the Parquet file's `MAX(done_on)` lags behind operational SQLite by more than 24 hours.
- **What `--check` protects us from — and what it does NOT:** `--check` guarantees **row-count parity** (`2,000,000 == 2,000,000`) and **aggregate revenue parity** (`ROUND(SUM(part_price), 2) == 97093787.50`), catching truncated exports, dropped partitions, or file corruption immediately. However, `--check` does **not** detect upstream sensor/data-entry errors already committed to SQLite (e.g., a technician logging the wrong `part_no` with an offsetting price), nor does it catch real-time intra-day changes between nightly runs — which is why live operational queries must still read directly from SQLite.
