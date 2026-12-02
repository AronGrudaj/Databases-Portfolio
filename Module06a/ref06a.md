# Reflection 06a — The Analytical Engine (DuckDB)

## 1. Summary of What I Built & Measured
In this session, I solved Controlling's 40-minute month-end reporting bottleneck without touching the live shop-floor writer. Using `Module06a/prepare.py` and `Module06a/to_parquet.py`, I expanded Module 5's 200,000-row `report_jobpart` table across 10 quarters (`2,000,000` rows) into both SQLite (`history.db`, `139.82 MB`) and Apache Parquet (`report_history.parquet`, `2.34 MB` Snappy / `1.37 MB` Zstd), verifying exact parity (`2,000,000` rows, `SUM(part_price) = 97093787.50`). I then benchmarked both engines with interleaved median runs (`race.py`), inspected physical operator plans (`plan.py`), mapped DuckDB's OLTP write/lookup boundary (`boundary.py`), and automated an atomic, verified refresh script (`refresh.py --check`) backed by a decision memo (`memo.md`).

## 2. Key Insights & "Aha!" Moments
- **Columnar projection + compression explains the 100×+ gap:** Seeing `EXPLAIN ANALYZE` list `Projections: machine_id, site, technician, part_price` over `2,000,000 Rows` made the speedup concrete. SQLite had to haul `139.82 MB` of full rows off disk, while DuckDB read 4 compressed columns out of a `2.34 MB` (or `1.37 MB` Zstd) file in CPU cache.
- **Methodology matters as much as raw speed:** Interleaving `RUNS = 5` iterations after a warm-up run prevented OS page-cache effects from distorting the comparison, and checking `SUM(part_price)` before timing ensured both engines answered the exact same question.
- **No engine wins everywhere:** `boundary.py` flipped the leaderboard completely — SQLite executed 1,000 single-row `INSERT`s in `2.10 ms` and 1,000 primary-key lookups in `2.38 ms`, whereas DuckDB took hundreds of milliseconds due to per-statement vectorized setup overhead. OLTP and OLAP have opposite physical trade-offs.
- **A fast copy is dangerous without freshness checks:** An unmonitored Parquet export fails silently by serving stale numbers. Adding `--check` parity verification and atomic file replacement turns a one-off benchmark script into a trustworthy reporting pipeline.

## 3. Connection to Learning Goals & Next Steps
I can now move analytical workloads out of SQLite into Parquet + DuckDB reproducibly, justify the move with `EXPLAIN ANALYZE` and median timings, and state clearly where DuckDB should *not* be used. Next, in Module 6b, I will combine relational tables, flexible JSON device metadata, and key-value/point lookups to design a complete polyglot persistence architecture.
