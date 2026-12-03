# Module 5 — Normalization vs. Denormalization Benchmarking Studio

## 🎯 Learning Goals

By the end of this module, you can:

1. Derive **functional dependencies** from a relation and identify candidate keys. — [View Evidence →](#evidence-goal-1)
2. Normalize a relation to **1NF, 2NF, and 3NF**, explaining the anomaly each step removes. — [View Evidence →](#evidence-goal-2)
3. **Denormalize deliberately** to speed up a hot read path, and predict what it costs on writes and storage. — [View Evidence →](#evidence-goal-3)
4. **Measure** the trade-off: query latency, write cost, and database size — before and after. — [View Evidence →](#evidence-goal-4)
5. Decide, and *defend*, where a schema should sit on the normalization spectrum for a given workload. — [View Evidence →](#evidence-goal-5)

---

## 📋 Evidence

### Evidence: Goal 1
**Functional Dependencies (`X → Y`) & Candidate Keys**

In `Module05/normalization-notes.md` (Round 1), I analyzed the flat maintenance extract and identified `(job_id, part_no)` as the minimal **candidate key**, separating true domain-guaranteed functional dependencies from accidental sample coincidences:

* **Domain-Guaranteed FDs:**
  * `machine_id → site` (transitive dependency via `job_id → machine_id → site`)
  * `job_id → {machine_id, technician, done_on}` (partial dependency on `(job_id, part_no)`)
  * `part_no → part_price` (partial dependency on `(job_id, part_no)`)
* **Rejected Sample Coincidences:** `machine_id → technician` and `part_price → part_no` (true in the 5-row sample, but false across plant shifts and part catalogs).

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 2
**Normalizing to 1NF, 2NF, and 3NF & Eliminating Anomalies**

In `Module05/normalization-notes.md` (Rounds 2 & 3) and `Module05/setup.sql`, I demonstrated update, insert, and delete anomalies on `flat5` and decomposed the 200,000-row staging table (`flat_jobpart`) into 3NF (`machine`, `part`, `job`, `job_part`):

* **1NF:** Ensures atomic columns (`part_price` cast to `REAL` rather than formatted strings/lists).
* **2NF:** Removes partial dependencies (`part_no → part_price` and `job_id → {machine_id, technician, done_on}`), preventing part price drift and allowing catalog parts (`P-0099`) to be inserted before any job uses them (eliminating the **insert anomaly**).
* **3NF:** Removes the transitive dependency `machine_id → site` by moving `site` into `machine`, eliminating multi-row **update anomalies** and preserving machine/part metadata when jobs are deleted (eliminating the **delete anomaly**).
* **Integrity Check (`Module05/normalize.db`):** `flat_rows = 200,000` matches `normalized_rows = 200,000` (`50` machines, `10` parts, `20,000` jobs, `200,000` job-part rows) with `PRAGMA foreign_keys = ON`.

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 3
**Deliberate Denormalization (`report_jobpart`)**

In `Module05/setup.sql` (Round 4), I built the denormalized `report_jobpart` table joining `job`, `machine`, `job_part`, and `part` into a single pre-joined table for Yasmin Kaya's 30-second dashboard, predicting higher storage usage (`3×` wider rows) and multiplied write fan-out whenever a machine's `site` or a part's `part_price` changes. I also verified the 6-join dimension expansion (`vendor` and `site_dim`), where the single wide table outperformed the 6-way 3NF join (`186.35 ms` vs. `232.76 ms`).

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 4
**Empirical Trade-Off Measurements (`Module05/benchmark.py` & `dbstat`)**

| Design | Dashboard Query Median (ms) | Rows Changed by One Site Update (`cnc-02`) | Storage (`dbstat`) |
|---|---|---|---|
| **Normalized (3NF)** | `136.17 ms` `[129.82–201.35]` | **1 row** (`0.44 ms`) | **`3,976.0 KB` (`4.07 MB`)** |
| **Denormalized (`report_jobpart`, WITH `ix_report_machine`)** | `178.37 ms` `[170.09–184.16]` | **4,000 rows** (`20.26 ms`) | `13,752.0 KB` (`14.08 MB`) |
| **Denormalized (`report_jobpart`, WITHOUT `ix_report_machine`)** | **`109.43 ms`** `[105.42–149.03]` | **4,000 rows** (`20.26 ms`) | **`10,832.0 KB` (`11.09 MB`)** |

* **Key Experimental Finding:** Dropping the non-covering secondary index `ix_report_machine` made the full-window dashboard query **38.6% faster** (`178.37 ms` → `109.43 ms`) and saved `2.92 MB` because SQLite avoided 200,000 random index-to-table rowid lookups.

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 5
**Schema Placement & Defence (`Module05/memo.md`)**

In my recommendation memo to **Yasmin Kaya**, I defended a hybrid placement on the normalization spectrum:
* **Keep operational tables (`machine`, `part`, `job`, `job_part`) in 3NF** so dimension updates touch **1 row** (`0.44 ms`) instead of **4,000 rows** (`20.26 ms`) and core storage stays compact at `4.07 MB`.
* **Serve the dashboard from an unindexed `report_jobpart` table** (`109.43 ms`), kept synchronized via `AFTER INSERT` / `AFTER UPDATE` triggers (or scheduled batch rebuilds) so the reporting path never goes stale while remaining safe from direct manual edits.

[↑ Back to Learning Goals](#-learning-goals)