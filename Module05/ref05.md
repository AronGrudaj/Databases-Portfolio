# Reflection 05 — Normalization vs. Denormalization Benchmarking Studio

## 1. Summary of What I Built & Measured
In Module 5, I took a 200,000-row flat maintenance dataset (`flat_jobpart`), identified its true domain functional dependencies (`machine_id → site`, `job_id → {machine_id, technician, done_on}`, `part_no → part_price`), demonstrated update, insert, and delete anomalies on `flat5`, and normalized the schema into 3NF (`machine`, `part`, `job`, `job_part`) inside `Module05/normalize.db`. I then built Yasmin Kaya's denormalized `report_jobpart` table and measured warm-cache query latency, update fan-out, and `dbstat` storage across both designs.

## 2. Key Insights & "Aha!" Moments
- **An index can make an analytical query slower:** Seeing `report_jobpart` run in `178.37 ms` *with* `ix_report_machine` and drop to `109.43 ms` *without* it proved why `EXPLAIN QUERY PLAN` is essential. Walking a non-covering B-tree index for a broad scan triggers 200,000 random table lookups, whereas a plain table scan reads sequential pages.
- **Denormalization has a concrete write multiplier:** Moving one machine (`cnc-02`) from Gütersloh to Bielefeld touched **1 row** (`0.44 ms`) in 3NF versus **4,000 rows** (`20.26 ms`) in `report_jobpart`, and expanded storage from `4.07 MB` to `11.09 MB` (`14.08 MB` with the index).
- **Warm cache and dimension count determine when denormalization pays off:** On 4 tables with small cached dimensions (`50` machines, `10` parts), 3NF (`136.17 ms`) was already close to unindexed `report_jobpart` (`109.43 ms`); adding two more dimensions (`vendor`, `site_dim`) widened the gap (`232.76 ms` vs. `186.35 ms`).
- **Sample coincidences are not functional dependencies:** Checking FDs against domain rules rather than blindly trusting a 5-row extract prevented falsely locking a machine to a single technician.

## 3. Connection to Learning Goals & Next Steps
I can now decompose schemas cleanly to 3NF, deliberately introduce a denormalized read path backed by triggers/batch refreshes, and quantify the exact storage, write-amplification, and latency trade-offs. Next, in Module 6a, I will stretch this exact `report_jobpart` table to 2,000,000 rows and benchmark SQLite against DuckDB + Parquet.
