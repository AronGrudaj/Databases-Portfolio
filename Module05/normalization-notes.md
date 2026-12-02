# Module 05 — Normalization vs. Denormalization (`normalization-notes.md`)

## Learning Objectives Self-Check

| # | Learning Goal | Status | Portfolio Proof |
|---|---|---|---|
| 1 | Derive **functional dependencies** from a relation and identify candidate keys | **Achieved** | Round 1 derives the full FD list (`machine_id → site`, `job_id → {machine_id, technician, done_on}`, `part_no → part_price`), separates domain FDs from sample coincidences, and identifies `(job_id, part_no)` as the candidate key. |
| 2 | Normalize a relation to **1NF, 2NF, and 3NF**, explaining the anomaly each step removes | **Achieved** | Round 2 reproduces update, insert, and delete anomalies on `flat5`; Round 3 decomposes the 200,000-row table into `machine`, `part`, `job`, and `job_part` with exact row-count parity (`200,000 = 200,000`). |
| 3 | **Denormalize deliberately** to speed up a hot read path, and predict what it costs on writes and storage | **Achieved** | Round 4 builds `report_jobpart` for Yasmin Kaya's dashboard and tests both the 4-way and 6-way join expansions (`vendor` and `site_dim`). |
| 4 | **Measure** the trade-off: query latency, write cost, and database size — before and after | **Achieved** | Rounds 4 & 5 measure warm-cache medians (`136.17 ms` 3NF vs. `178.37 ms` indexed denorm vs. `109.43 ms` unindexed denorm), site-update rows touched (`1` vs. `4,000`), and `dbstat` storage (`3,976.0 KB` vs. `10,832.0 KB`). |
| 5 | Decide, and *defend*, where a schema should sit on the normalization spectrum for a given workload | **Achieved** | Round 6 decision memo to Yasmin Kaya recommends keeping OLTP writes in 3NF while serving the dashboard from an unindexed `report_jobpart` table refreshed via triggers/batch rebuild. |

---

## Round 1 — See It: Functional Dependencies & Two ER Sketches
- [x] **Pod Exchange Completed**

### 1. Functional Dependencies (`X → Y`) & Candidate Key
- **Candidate Key:** `(job_id, part_no)` — minimal attribute set uniquely identifying each line item of parts consumed on a maintenance job.
- **Domain-Guaranteed FDs (enforced by business rules):**
  - `machine_id → site` (each physical CNC machine sits at one plant site; **transitive dependency** via `job_id → machine_id → site`).
  - `job_id → {machine_id, technician, done_on}` (each maintenance job runs on one machine, is assigned to one lead technician, and finishes on one date; **partial dependency** on the composite key `(job_id, part_no)`).
  - `part_no → part_price` (each catalog part number has one unit price; **partial dependency** on `(job_id, part_no)`).
- **Merely Observed in the 5-Row Sample (accidental coincidences, NOT true FDs):**
  - `site → Gütersloh` (all 5 sample rows happen to be in Gütersloh, though the full plant also has Bielefeld).
  - `machine_id → technician` (`cnc-01` happens to appear only with `tech-0` and `cnc-02` only with `tech-1` in those 5 rows, even though different shifts/technicians can service the same machine).
  - `part_price → part_no` (the three sample prices `6.00`, `7.00`, `8.50` happen to be distinct, whereas in a real catalog multiple parts share the same price).

### 2. Side-by-Side ER Sketches (Before 1NF/3NF vs. After 3NF)

```text
BEFORE (Unnormalized Flat Table: flat_jobpart)
+-------------------------------------------------------------------------+
| flat_jobpart                                                            |
| PK: (job_id, part_no) [implicit]                                        |
|-------------------------------------------------------------------------|
| job_id | machine_id | site | technician | part_no | part_price | done_on |
+-------------------------------------------------------------------------+
  * Stores repeating machine->site and part_no->part_price facts on every row.

AFTER (3NF Decomposed Schema)
+-------------------+       1:N       +-------------------+
| machine           |----------------<| job               |
|-------------------|                 |-------------------|
| PK machine_id     |                 | PK job_id         |
|    site           |                 | FK machine_id     |
+-------------------+                 |    technician     |
                                      |    done_on        |
                                      +---------+---------+
                                                | 1:N
                                                v
+-------------------+       1:N       +-------------------+
| part              |----------------<| job_part          |
|-------------------|                 |-------------------|
| PK part_no        |                 | PK,FK job_id      |
|    part_price     |                 | PK,FK part_no     |
+-------------------+                 +-------------------+
```

### 3. LLM Diff & Pod Exchange Question
- **Where an LLM over-reaches:** Asked blindly on the 5-row extract, an LLM frequently promotes `machine_id → technician` and `part_price → part_no` into FDs because they hold in the 5 rows. Rejecting those coincidences prevents locking a machine to a single technician forever.
- **Exchange Question (*"Which arrow disappears in the second diagram?"*):** The transitive dependency arrow `job_id → machine_id → site` disappears as a direct attribute on `job`—`site` moves onto `machine`, so `job` only references `machine_id`.

---

## Round 2 — Break It: Update, Insert & Delete Anomalies
- [x] **Pod Exchange Completed**

Running all three anomalies against `flat5`:

```sql
-- 1. Update anomaly: moving cnc-01 to Bielefeld touches 3 rows instead of 1.
-- If Session A updates job 1 and Session B crashes before updating job 3,
-- cnc-01 is simultaneously in Gütersloh and Bielefeld.
UPDATE flat5 SET site = 'Bielefeld' WHERE machine_id = 'cnc-01';
-- Result: 3 rows modified (scales to 4,000 rows in the 200k table).

-- 2. Insert anomaly: adding a new catalog part 'P-0099' ($14.50) before any job uses it
-- forces NULLs into job_id, machine_id, site, and technician (impossible once PK is NOT NULL).
INSERT INTO flat5(part_no, part_price) VALUES ('P-0099', 14.50);
-- Inserted row: (NULL, NULL, NULL, NULL, 'P-0099', 14.5)

-- 3. Delete anomaly: deleting the only job that used 'P-0002' silently erases
-- the catalog existence and $7.00 price of part 'P-0002'.
DELETE FROM flat5 WHERE job_id = 1;
-- Remaining parts: [('P-0001', 6.0), ('P-0003', 8.5), ('P-0099', 14.5)] -> P-0002 vanished!
```

---

## Round 3 — Build It: 200,000-Row Dataset & 3NF Decomposition
- [x] **Pod Exchange Completed**

### Row-Count Integrity Verification (`Module05/setup.sql` → `Module05/normalize.db`)
```sql
SELECT (SELECT COUNT(*) FROM flat_jobpart) AS flat_rows,
       (SELECT COUNT(*) FROM machine)      AS machines,
       (SELECT COUNT(*) FROM part)         AS parts,
       (SELECT COUNT(*) FROM job)          AS jobs,
       (SELECT COUNT(*) FROM job_part)     AS normalized_rows;
```
**Output:**
```text
flat_rows=200000 | machines=50 | parts=10 | jobs=20000 | normalized_rows=200000
```
- **Foreign-key & `DISTINCT` check:** Enabling `PRAGMA foreign_keys = ON` before loading `machine`, `part`, `job`, and `job_part` succeeds cleanly with zero violations, confirming every `job` has a single deterministic `technician` and `done_on` date.
- **Exchange Question (*"Why does `part` have 10 rows, not 40?"*):** Because the recursive CTE `p(k)` generates `k = 1..10`, so `(k % 40) + 1` only ever takes values `2..11` (`P-0002` through `P-0011`) — 10 distinct parts, not 40.

---

## Round 4 — Race It: Normalized vs. Denormalized
- [x] **Pod Exchange Completed**

### `EXPLAIN QUERY PLAN` Comparison

**A) Normalized 4-Way Join (`job` ⋈ `machine` ⋈ `job_part` ⋈ `part`):**
```text
|--SCAN jp
|--SEARCH j USING INTEGER PRIMARY KEY (rowid=?)
|--SEARCH m USING INDEX sqlite_autoindex_machine_1 (machine_id=?)
|--SEARCH p USING INDEX sqlite_autoindex_part_1 (part_no=?)
`--USE TEMP B-TREE FOR GROUP BY
```

**B1) Denormalized (`report_jobpart` WITH `ix_report_machine`):**
```text
|--SCAN report_jobpart USING INDEX ix_report_machine
`--USE TEMP B-TREE FOR GROUP BY
```

**B2) Denormalized (`report_jobpart` AFTER `DROP INDEX ix_report_machine`):**
```text
|--SCAN report_jobpart
`--USE TEMP B-TREE FOR GROUP BY
```

### Warm-Cache Interleaved Timings (`7` interleaved runs after 1 warm-up run)

| Query Variant | Median Latency (ms) | Spread `[min–max]` (ms) | Notes |
|---|---|---|---|
| **Normalized (3NF, 4-way join)** | `136.17 ms` | `[129.82–201.35]` | Small dimension tables (`50` machines, `10` parts) stay pinned in SQLite page cache. |
| **Denormalized (`report_jobpart` WITH `ix_report_machine`)** | `178.37 ms` | `[170.09–184.16]` | **Slower than 3NF!** Planner walks the entire `ix_report_machine` B-tree and performs 200k random table lookups by rowid. |
| **Denormalized (`report_jobpart` WITHOUT `ix_report_machine`)** | `109.43 ms` | `[105.42–149.03]` | **Fastest (~20% faster than 3NF):** straight sequential page scan with zero index-to-table random jumps. |
| **Optional 6-Join Expansion (`+ vendor`, `+ site_dim`) — 3NF** | `232.76 ms` | `3,500` groups (`sum=722610.0`) | Extra per-row join probes push 3NF cost up. |
| **Optional 6-Join Expansion (`+ vendor`, `+ site_dim`) — Denorm** | `186.35 ms` | `3,500` groups (`sum=722610.0`) | Wide single-table scan beats the 6-way join by `46.4 ms` (`~20%` faster). |

---

## Round 5 — Price It: Write Cost, Storage & Index Experiment
- [x] **Pod Exchange Completed**

### Measured Comparison Table

| Design | Dashboard Query (ms) | Rows Changed by One Site Update | Storage (`dbstat`) | Redundancy? |
|---|---|---|---|---|
| **Normalized (3NF)** | `136.17 ms` | **1 row** (`0.44 ms`) | **`3,976.0 KB`** (`4.07 MB`) | **None** — `site`, `technician`, and `part_price` each stored once |
| **Denormalized (`report_jobpart`, unindexed)** | `109.43 ms` *(or `178.37 ms` with `ix_report_machine`)* | **4,000 rows** (`20.26 ms`) | **`10,832.0 KB`** (`11.09 MB` table; `13,752.0 KB` / `14.08 MB` with index) | **High** — `site`, `technician`, and `part_price` duplicated across 200,000 rows |

- **Key negative result:** Dropping `ix_report_machine` cut the dashboard query from **`178.37 ms` down to `109.43 ms`** (`38.6%` faster) and saved **`2,920.0 KB` (`2.99 MB`)** of index storage because full-table aggregations lose when forced through a non-covering secondary index.

---

## Round 6 — Decide and Defend
- [x] **Pod Exchange Completed** — Full recommendation memo written in `Module05/memo.md`.

---

## Round 7 — Harvest & Stretcher
- [x] **Pod Exchange Completed**

### Collected Curiosities (for Pod Swap)
1. **The `CROSS JOIN` generator:** `WITH RECURSIVE j(n) ... CROSS JOIN p(k)` turns `20,000 × 10` into `200,000` rows in pure SQL without any Python loop.
2. **`part_price` stored as `TEXT` in `flat_jobpart`:** `printf('%.2f', 5 + (k % 40))` deliberately stored prices as formatted strings in the staging table, requiring `CAST(part_price AS REAL)` during 3NF normalization (a great callback to Module 4's `STRICT` tables).
3. **`parts` had 10 rows instead of 40:** `p(k)` stopped at `k < 10`, so `(k % 40) + 1` only produced 10 distinct part numbers (`P-0002`..`P-0011`).
4. **Why `SCAN report_jobpart USING INDEX ix_report_machine` hurt performance:** Even without a `WHERE machine_id = ?` filter, SQLite chose `ix_report_machine` to satisfy `GROUP BY machine_id` in sorted order and avoid sorting in a temp B-tree—yet it still used `USE TEMP B-TREE FOR GROUP BY` because `GROUP BY machine_id, technician` wasn't fully covered by `(machine_id)` alone!
5. **`SELECT DISTINCT` hidden assumption:** `INSERT INTO job SELECT DISTINCT job_id, machine_id, technician, done_on` silently assumes `job_id → technician`; if two technicians worked on the same job, `PRIMARY KEY (job_id)` would fail with `UNIQUE constraint failed`.

### ◇ Stretcher — Columnar Engine Comparison (Bridge to Module 6a)
On the same 200,000-row dataset (and scaling to 2,000,000 rows in Module 6a), scanning `report_jobpart` in a columnar engine like DuckDB reads only the 4 needed columns (`machine_id`, `site`, `technician`, `part_price`) in vectorized batches (`~6.6 ms` even at 2M rows), eliminating both SQLite's row-width penalty and the need for secondary B-tree indexes on analytical rollups.
