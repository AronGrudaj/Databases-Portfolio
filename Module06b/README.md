# Module 6b — Polyglot Persistence & the Decision

## 🎯 Learning Goals

By the end of this module, you can:

1. Store **semi-structured data (JSON)** in SQLite and query it with `json_extract`/`json_each` and an **expression index**. — [View Evidence →](#evidence-goal-1)
2. Implement and evaluate a **key-value access pattern** against SQLite. — [View Evidence →](#evidence-goal-2)
3. Explain **ACID vs. BASE** and the **CAP theorem** in terms of the systems you actually ran. — [View Evidence →](#evidence-goal-3)
4. Choose an engine per workload and **defend the choice with a measurement**. — [View Evidence →](#evidence-goal-4)
5. Say what changes — and what gets harder — when the same data lives on a **server**. — [View Evidence →](#evidence-goal-5)

---

## 📋 Evidence

### Evidence: Goal 1
**Validated JSON Columns & Expression Indexes (`Module06b/json_bench.py`)**

In `Module06b/json_bench.py`, I stored irregular vendor attributes in `device(device_id, name, meta)` guarded by `CHECK (json_valid(meta))`, unnested key-value pairs with `json_each`, and proved how expression indexes behave in SQLite:

```sql
CREATE INDEX ix_device_vendor ON device(json_extract(meta, '$.vendor'));

-- Matches exact indexed expression:
EXPLAIN QUERY PLAN SELECT name FROM device WHERE json_extract(meta, '$.vendor') = 'Fanuc';
-- Output: [(3, 0, 0, 'SEARCH device USING INDEX ix_device_vendor (<expr>=?)')]

-- Shorthand operator compiles to a different expression and loses the index:
EXPLAIN QUERY PLAN SELECT name FROM device WHERE meta ->> 'vendor' = 'Fanuc';
-- Output: [(2, 0, 0, 'SCAN device')]
```

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 2
**Key-Value Access Pattern Evaluation (`Module06b/kv_compare.py`)**

Running `Module06b/kv_compare.py` across `N = 20,000` dashboard session keys compared Python's `shelve` against a SQLite `session(k TEXT PRIMARY KEY, v TEXT)` table:

```text
shelve  set=   0.217s get=   0.060s
sqlite  set=   0.053s get=   3.151s
```

* **Evaluation (`Module06b/polyglot-notes.md`):** While `shelve` is faster on 20,000 tight-loop reads (`~3 µs/get` vs. SQLite's `~158 µs/get` across 20k individual `SELECT` calls), `0.16 ms` per lookup is imperceptible for human UI clicks, and SQLite avoids platform-dependent `dbm` files while enabling secondary SQL queries across sessions (e.g., counting users by filter).

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 3
**ACID vs. BASE & CAP Theorem in Practice (`Module06b/polyglot-notes.md`)**

* **ACID (SQLite & PostgreSQL):** Both engines we ran enforce single-node ACID guarantees—concurrent `UPDATE machine SET parts_produced = parts_produced + 1` statements serialized cleanly (via row locks in PostgreSQL and `BEGIN IMMEDIATE` / file locks in SQLite) so no increment was lost.
* **BASE & CAP:** Because SQLite runs embedded on a single edge gateway without network replication, it never experiences a network partition and stays strictly ACID. If Kortmann replicated state across plants over an unreliable WAN, a partition would force a **CAP** choice between **CP** (refusing writes until links heal) and **AP / BASE** (accepting local writes with soft-state eventual consistency).

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 4
**Measured Polyglot Decision Record & Single-Engine Defence (`Module06b/polyglot-notes.md`)**

| Workload | Chosen Engine | Measured Evidence | Cost Accepted |
|---|---|---|---|
| **2-Year Month-End Report** | **Parquet + DuckDB** | `855.9 ms → 6.6 ms` (`129.7×`), monthly `315.4×`; `1.37 MB` Zstd vs. `139.82 MB` SQLite | Nightly `refresh.py --check` export; up to 24 h staleness |
| **30s Sensor / Job Ingest** | **Embedded SQLite (`STRICT`)** | `1,000` inserts in `2.10 ms`; idempotent `UPSERT` double-run kept `5` rows | Single-writer file lock; per-connection `PRAGMA foreign_keys = ON` |
| **Variable Vendor Metadata** | **JSON in SQLite + Expr. Index** | `SEARCH device USING INDEX ix_device_vendor` vs. `SCAN device` | No per-key column types; index requires exact expression match |
| **Dashboard Session State** | **SQLite `session` KV Table** | Batched `set=0.053s`, individual `get=0.16 ms/lookup` (`3.151s` / 20k) | ~50× slower per-get than `shelve` (`0.060s`), traded for SQL queryability |

* **Single-Engine Defence:** If Kortmann could run only **one** engine, it would be **SQLite** (handles crash-safe edge writes, relational joins, validated JSON, and sessions in one zero-ops file), and **Controlling's two-year month-end report would break first** as multi-million-row scans block the single shop-floor writer.

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 5
**Local Embedded SQLite vs. Remote Shared Server (`Module06b/polyglot-notes.md`)**

1. **What got easier:** Concurrent multi-user writes on distinct rows worked automatically via PostgreSQL row-level locking without whole-database file locks (`database is locked`).
2. **What got harder:** Managing network endpoints (`127.0.0.1:5432`), pod roles/passwords, SSL modes, server DDL differences (no `STRICT` or `PRAGMA`), and network round-trip latency.
3. **New failure mode:** **Remote server / network partition**—when the PostgreSQL daemon stopped while `pgweb` remained up, all clients failed simultaneously despite healthy local disks, a failure mode that cannot occur in an in-process embedded SQLite database.

[↑ Back to Learning Goals](#-learning-goals)