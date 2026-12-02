# Reflection 04 — Data Integrity, Constraints & Edge Triggers

## 1. Summary of What I Built & Tested
In this module, I shifted data validation from fragile application logic directly into SQLite on an edge gateway (`Module04/edge.db`). I contrasted an unconstrained dynamic SQLite table against a `STRICT` schema enforced with `PRIMARY KEY`, `NOT NULL`, `UNIQUE`, `FOREIGN KEY`, `CHECK`, and a `VIRTUAL` generated column (`energy_j`). I then built an idempotent CSV ingestion script (`Module04/ingest.py`) using `ON CONFLICT(sensor_id, ts) DO UPDATE`, added `AFTER INSERT` and `AFTER UPDATE` triggers for real-time vibration alarms and value-change auditing, benchmarked trigger overhead across 10,000 rows, and demonstrated embedded read-only access control with a summary `VIEW`, `chmod 444`, and `mode=ro`.

## 2. Key Insights & "Aha!" Moments
- **SQLite is permissive until told otherwise:** Without `STRICT` and `PRAGMA foreign_keys = ON`, SQLite happily stores `'hot'` in a `REAL` column, `9e999` as `Inf`, and dangling `sensor_id` references. Remembering that `PRAGMA foreign_keys = ON` is **per-connection** (not persisted in the database file) is critical for every script and CLI session that touches `edge.db`.
- **`CHECK` + `NULL` three-valued logic:** A `CHECK` constraint only blocks rows that evaluate to `FALSE`; `NULL` evaluates to `UNKNOWN` and passes right through. Pairing `CHECK` with `NOT NULL` is mandatory whenever missing sensor values must be rejected.
- **Idempotency via `UPSERT`:** Edge networks drop packets and replay batches. Defining a natural composite key `(sensor_id, ts)` with `ON CONFLICT DO UPDATE` makes ingestion safe to retry infinitely without duplicating telemetry.
- **Triggers have a real cost:** Benchmarking 10,000 inserts showed `trg_vib_alarm` added `+14.69 ms` (`+65%`) when 1,000 alarms fired. Keeping trigger logic `AFTER` row validation avoids wasted work on invalid rows, and knowing the per-row cost helps decide when a trigger belongs on the hot path versus a downstream rollup.

## 3. Connection to Learning Goals & Next Steps
I now feel confident designing local-first schemas that refuse bad sensor data at write time, derive deterministic metrics (`energy_j`) inside the engine, and lock down reporting access using OS permissions and views. Next, in Module 5, I want to explore how normalization versus denormalization affects write throughput and query speed on constrained edge hardware.
