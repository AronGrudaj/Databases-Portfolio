# Module 04 Studio Lab — Make the Database Refuse to Lie

**Database:** `Module04/edge.db` (SQLite 3.40.1)  
**Setup DDL:** `Module04/setup.sql`  
**Ingestion Script:** `Module04/ingest.py`

---

## Learning Objectives Self-Check

| # | Learning Goal | Status | Portfolio Proof |
|---|---|---|---|
| 1 | Create tables with `NOT NULL`, `UNIQUE`, `CHECK`, `PRIMARY KEY`, `FOREIGN KEY`, and `STRICT` typing | **Achieved** | `Module04/setup.sql` defines `sensor` and `reading` as `STRICT` tables with all five constraint types; verified in Task 1. |
| 2 | Use **generated columns** to derive values at the engine instead of in application code | **Achieved** | `energy_j REAL GENERATED ALWAYS AS (value * interval_s) VIRTUAL` on `reading`; verified automatic calculation (`41.5 * 1 = 41.5` and `41.7 * 1 = 41.7`). |
| 3 | Write **triggers** that enforce domain rules and maintain audit/rollup tables automatically | **Achieved** | `trg_vib_alarm` (`AFTER INSERT`) and `trg_reading_audit` (`AFTER UPDATE OF value`) in Task 3, plus `BEFORE INSERT` comparison in Task 5. |
| 4 | Use **DML** correctly — including `UPSERT` (`ON CONFLICT`) for idempotent edge ingestion | **Achieved** | Unique natural key `ux_reading_sensor_ts` + `ON CONFLICT(sensor_id, ts) DO UPDATE` in `Module04/ingest.py`; double-run test kept row count at `5`. |
| 5 | Reason about **access control (DCL)**: mapping server `GRANT`s to an embedded, local-first world | **Achieved** | Created `machine_health` view, locked `edge.db` with `chmod 444`, tested `file:Module04/edge.db?mode=ro`, and compared against PostgreSQL RBAC in Task 4. |

---

## Task 1: Proving the Constraints Work

### Schema & Setup (`Module04/setup.sql`)
```sql
PRAGMA foreign_keys = ON;        -- per-connection, and OFF by default: remember this.

CREATE TABLE sensor(
    sensor_id   INTEGER PRIMARY KEY,
    machine_id  TEXT    NOT NULL,
    metric      TEXT    NOT NULL CHECK (metric IN ('temp_c','vib_rms','spindle_load')),
    unit        TEXT    NOT NULL,
    UNIQUE (machine_id, metric)
) STRICT;

CREATE TABLE reading(
    reading_id  INTEGER PRIMARY KEY,
    sensor_id   INTEGER NOT NULL REFERENCES sensor(sensor_id),
    ts          TEXT    NOT NULL,
    value       REAL    NOT NULL,
    interval_s  INTEGER NOT NULL CHECK (interval_s > 0),
    energy_j    REAL    GENERATED ALWAYS AS (value * interval_s) VIRTUAL,
    CHECK (value >= -273.15 AND value <= 5000)
) STRICT;
```

### Valid Baseline & Virtual Generated Column Proof
```sql
INSERT INTO sensor VALUES (1,'cnc-01','temp_c','degC'), (2,'cnc-01','vib_rms','mm/s');
INSERT INTO reading(sensor_id, ts, value, interval_s) VALUES (1,'2026-03-01 08:00:00', 41.5, 1);
SELECT reading_id, sensor_id, ts, value, interval_s, energy_j FROM reading;
```
**Output:**
```text
1|1|2026-03-01 08:00:00|41.5|1|41.5
```
`energy_j` (`41.5`) was computed automatically by SQLite's `VIRTUAL` generated column without being supplied in the `INSERT` list.

### Rejected Statements & Exact Error Messages

| Integrity Layer | Test Statement | Exact SQLite Error Message |
|---|---|---|
| **Domain (`CHECK`)** | `INSERT INTO reading(sensor_id, ts, value, interval_s) VALUES (1,'2026-03-01 08:00:01', 9000, 1);` | `CHECK constraint failed: value >= -273.15 AND value <= 5000` |
| **Domain (`STRICT` type)** | `INSERT INTO reading(sensor_id, ts, value, interval_s) VALUES (1,'2026-03-01 08:00:02', 'hot', 1);` | `cannot store TEXT value in REAL column reading.value` |
| **Referential (`FOREIGN KEY`)** | `INSERT INTO reading(sensor_id, ts, value, interval_s) VALUES (99,'2026-03-01 08:00:03', 40, 1);` | `FOREIGN KEY constraint failed` |
| **Entity (`UNIQUE`)** | `INSERT INTO sensor VALUES (3,'cnc-01','temp_c','degC');` | `UNIQUE constraint failed: sensor.machine_id, sensor.metric` |

---

## Task 2: Idempotent Edge Ingestion with `UPSERT`

### Natural Key & `UPSERT` Statement
```sql
CREATE UNIQUE INDEX ux_reading_sensor_ts ON reading(sensor_id, ts);

INSERT INTO reading(sensor_id, ts, value, interval_s)
VALUES (1,'2026-03-01 08:00:00', 41.7, 1)
ON CONFLICT(sensor_id, ts) DO UPDATE SET value = excluded.value;

SELECT sensor_id, ts, value FROM reading WHERE sensor_id = 1;
-- Result: 1|2026-03-01 08:00:00|41.7 (updated in place, still 1 row)
```

### Double-Run Proof with `Module04/ingest.py`
Using `Module04/replay_readings.csv` (5 rows, including a corrected replay for `(1, '2026-03-01 08:00:00')` with value `41.8`), I executed `Module04/ingest.py` twice in a row:

```sh
$ python3 Module04/ingest.py Module04/edge.db Module04/replay_readings.csv
Ingested replay_readings.csv into edge.db. Total rows in reading: 5

$ python3 Module04/ingest.py Module04/edge.db Module04/replay_readings.csv
Ingested replay_readings.csv into edge.db. Total rows in reading: 5
```
The table stayed at **5 rows** after both runs, and row `(1, '2026-03-01 08:00:00')` updated cleanly to `41.8` (`energy_j = 41.8`) with zero duplicates.

---

## Task 3: Triggers for Alarms and Audit

### Trigger DDL
```sql
CREATE TABLE alarm(
    alarm_id  INTEGER PRIMARY KEY,
    sensor_id INTEGER NOT NULL REFERENCES sensor(sensor_id),
    ts        TEXT NOT NULL,
    value     REAL NOT NULL,
    reason    TEXT NOT NULL
) STRICT;

CREATE TABLE audit(
    audit_id  INTEGER PRIMARY KEY,
    reading_id INTEGER NOT NULL,
    old_value REAL,
    new_value REAL,
    changed_at TEXT NOT NULL DEFAULT (datetime('now'))
) STRICT;

CREATE TRIGGER trg_vib_alarm
AFTER INSERT ON reading
FOR EACH ROW
WHEN NEW.value > 2.0 AND (SELECT metric FROM sensor WHERE sensor_id = NEW.sensor_id) = 'vib_rms'
BEGIN
    INSERT INTO alarm(sensor_id, ts, value, reason)
    VALUES (NEW.sensor_id, NEW.ts, NEW.value, 'vibration over 2.0 mm/s');
END;

CREATE TRIGGER trg_reading_audit
AFTER UPDATE OF value ON reading
FOR EACH ROW
BEGIN
    INSERT INTO audit(reading_id, old_value, new_value)
    VALUES (NEW.reading_id, OLD.value, NEW.value);
END;
```

### Trigger Execution Results
```sql
INSERT INTO reading(sensor_id, ts, value, interval_s) VALUES (2,'2026-03-01 09:00:00', 2.7, 1);
UPDATE reading SET value = 1.4 WHERE sensor_id = 2;
```

**`SELECT * FROM alarm;` output:**
```text
1|2|2026-03-01 09:00:00|2.7|vibration over 2.0 mm/s
```

**`SELECT * FROM audit;` output:**
```text
1|4|1.15|1.4|2026-12-02 21:52:07
2|5|1.22|1.4|2026-12-02 21:52:07
3|6|2.7|1.4|2026-12-02 21:52:07
```
*(All three `sensor_id = 2` readings had their previous values preserved automatically in `audit` when updated to `1.4`.)*

### Trigger Cost Measurement (10,000-Row Batch Ingest)
I benchmarked inserting 10,000 rows (`executemany` in a single transaction, averaged over 5 runs) with 20% of vibration rows crossing the `> 2.0` threshold (1,000 alarms fired):

- **Without `trg_vib_alarm`:** `22.60 ms` average (`~442,500 rows/sec`)
- **With `trg_vib_alarm` (1,000 alarms inserted):** `37.28 ms` average (`~268,200 rows/sec`)
- **Measured overhead:** `+14.69 ms` (`+65.0%`) per 10,000 rows (`~1.47 µs` per row)

**Takeaway:** Because `trg_vib_alarm` executes a correlated subquery `(SELECT metric FROM sensor WHERE sensor_id = NEW.sensor_id)` on every row where `NEW.value > 2.0` and performs a secondary `INSERT` into `alarm` when matched, it adds ~65% write overhead under heavy alarm load. At typical industrial edge rates (1–100 Hz), 37 ms for 10,000 rows is negligible, but on a multi-kilohertz ingestion path, batching or filtering in the collector would matter.

---

## Task 4: Access Control Without a Server

### View Creation & Read-Only Enforcement
```sh
# 1. Create summary view while writable
sqlite3 Module04/edge.db "CREATE VIEW machine_health AS
  SELECT s.machine_id, s.metric, MAX(r.value) AS peak, COUNT(*) AS n
  FROM sensor s JOIN reading r USING(sensor_id) GROUP BY s.machine_id, s.metric;"

# View output:
# cnc-01|temp_c|42.4|3
# cnc-01|vib_rms|1.4|3

# 2. Lock database file at OS level
chmod 444 Module04/edge.db

# 3. Read-only URI connection
sqlite3 "file:Module04/edge.db?mode=ro" "SELECT COUNT(*) FROM reading;"
# Output: 6

sqlite3 "file:Module04/edge.db?mode=ro" "DELETE FROM reading;"
# Output: Runtime error: attempt to write a readonly database (8)

# 4. Restore normal permissions
chmod 644 Module04/edge.db
```

### Comparison: SQLite File Permissions vs. PostgreSQL Server DCL
In PostgreSQL, access control is enforced inside the database engine over network connections using roles and fine-grained SQL privileges (`CREATE ROLE reporter; GRANT SELECT ON machine_health TO reporter; REVOKE ALL ON reading FROM reporter;`), plus Row-Level Security (RLS) so different tenants only see their own rows. SQLite has no concept of users, network authentication, or table-level `GRANT`s—anyone who can open the `.db` file can read all tables in it, even through a `mode=ro` connection or a view. On a single-purpose edge gateway at Wittkamp's plant, OS-level Unix file permissions (`chmod 444` or giving the ingest daemon `rw` ownership and a dashboard service `r--` group access) are simple, auditable, and have zero daemon attack surface. In a multi-tenant web app, however, file permissions cannot isolate Tenant A's rows from Tenant B's rows inside the same database, making a client-server RDBMS with per-role `GRANT`s and RLS mandatory.

---

## Task 5 (Stretcher): `BEFORE INSERT` vs. `AFTER INSERT` Trigger Timing

I tested switching `trg_vib_alarm` from `AFTER INSERT` to `BEFORE INSERT` and attempted to insert an out-of-range reading (`value = 9000` on vibration sensor `2`):

```sql
INSERT INTO reading(sensor_id, ts, value, interval_s)
VALUES (2, '2026-03-01 10:00:00', 9000, 1);
-- Error: CHECK constraint failed: value >= -273.15 AND value <= 5000
```

**What changed and why `AFTER INSERT` is the right default:**
1. **Wasted work before validation:** With `BEFORE INSERT`, SQLite evaluates the trigger's `WHEN` subquery and executes the `INSERT INTO alarm` *before* checking `reading`'s `CHECK (value <= 5000)` and `FOREIGN KEY` constraints. When the `CHECK` constraint subsequently fails, SQLite rolls back the entire statement (including the tentative alarm row), meaning the database did extra B-tree work for a garbage row that was never valid.
2. **Unresolved defaults and generated values:** In a `BEFORE INSERT` trigger, `NEW.reading_id` (if auto-assigned) and `VIRTUAL` generated columns like `NEW.energy_j` are not yet finalized, whereas `AFTER INSERT` sees the exact, committed row state.
3. **When `BEFORE` / `INSTEAD OF` makes sense:** `BEFORE INSERT` is only appropriate when sanitizing or validating input before constraints run, and `INSTEAD OF` triggers are specifically required when making a `VIEW` (such as `machine_health`) writable by redirecting `INSERT`/`UPDATE` statements to underlying base tables. For side-effect tables like `alarm` and `audit`, `AFTER` is the right default.
