# Module 4 — Data Integrity, Constraints & Edge Triggers

## 🎯 Learning Goals

By the end of this module, you can:

1. Create tables with the full constraint toolkit: `NOT NULL`, `UNIQUE`, `CHECK`, `PRIMARY KEY`, `FOREIGN KEY`, and `STRICT` typing. — [View Evidence →](#evidence-goal-1)
2. Use **generated columns** to derive values at the engine instead of in application code. — [View Evidence →](#evidence-goal-2)
3. Write **triggers** that enforce domain rules and maintain audit/rollup tables automatically. — [View Evidence →](#evidence-goal-3)
4. Use **DML** correctly — including `UPSERT` (`ON CONFLICT`) for idempotent edge ingestion. — [View Evidence →](#evidence-goal-4)
5. Reason about **access control (DCL)**: who may read or write, and how that maps from server `GRANT`s to an embedded, local-first world. — [View Evidence →](#evidence-goal-5)

---

## 📋 Evidence

### Evidence: Goal 1
**Full Constraint Toolkit (`NOT NULL`, `UNIQUE`, `CHECK`, `PRIMARY KEY`, `FOREIGN KEY`, `STRICT`)**

In `Module04/setup.sql`, I enabled per-connection foreign-key enforcement (`PRAGMA foreign_keys = ON;`) and defined `sensor` and `reading` as `STRICT` tables enforcing entity, referential, and semantic domain integrity:

```sql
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

**Verified Rejections & Exact SQLite Error Messages (`Module04/lab-report.md`):**
* **Domain (`CHECK`):** `INSERT INTO reading(sensor_id, ts, value, interval_s) VALUES (1,'2026-03-01 08:00:01', 9000, 1);` → `CHECK constraint failed: value >= -273.15 AND value <= 5000`
* **Domain (`STRICT` type):** `INSERT INTO reading(sensor_id, ts, value, interval_s) VALUES (1,'2026-03-01 08:00:02', 'hot', 1);` → `cannot store TEXT value in REAL column reading.value`
* **Referential (`FOREIGN KEY`):** `INSERT INTO reading(sensor_id, ts, value, interval_s) VALUES (99,'2026-03-01 08:00:03', 40, 1);` → `FOREIGN KEY constraint failed`
* **Entity (`UNIQUE`):** `INSERT INTO sensor VALUES (3,'cnc-01','temp_c','degC');` → `UNIQUE constraint failed: sensor.machine_id, sensor.metric`

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 2
**Generated Columns (`VIRTUAL`)**

The `reading` table defines `energy_j REAL GENERATED ALWAYS AS (value * interval_s) VIRTUAL`, computing energy directly inside SQLite so every downstream reader receives a consistent value without duplicating calculation logic in application code.

**Verified Execution:**
```sql
INSERT INTO reading(sensor_id, ts, value, interval_s) VALUES (1,'2026-03-01 08:00:00', 41.5, 1);
SELECT reading_id, sensor_id, ts, value, interval_s, energy_j FROM reading;
-- Output: 1|1|2026-03-01 08:00:00|41.5|1|41.5
```

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 3
**Triggers for Domain Alarms & Automated Auditing**

In `Module04/edge.db`, I implemented two `AFTER` triggers (`trg_vib_alarm` to raise alarms when `vib_rms > 2.0` mm/s, and `trg_reading_audit` to capture every change to `reading.value`):

```sql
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

**Trigger Output & Benchmark (`Module04/lab-report.md`):**
* Inserting `(2, '2026-03-01 09:00:00', 2.7, 1)` generated alarm row: `1|2|2026-03-01 09:00:00|2.7|vibration over 2.0 mm/s`.
* Updating `sensor_id = 2` values to `1.4` automatically logged 3 immutable entries in `audit` (`old_value` → `1.4`).
* **Trigger Cost Measurement (10,000-row batch, 1,000 alarms fired):** `22.60 ms` without trigger vs. `37.28 ms` with trigger (`+14.69 ms` / `+65.0%` overhead).

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 4
**Idempotent Edge Ingestion with DML `UPSERT` (`ON CONFLICT`)**

To prevent duplicate rows when the edge gateway replays telemetry after a network outage, I created a natural composite key (`CREATE UNIQUE INDEX ux_reading_sensor_ts ON reading(sensor_id, ts);`) and used `ON CONFLICT(sensor_id, ts) DO UPDATE` inside `Module04/ingest.py`:

```sql
INSERT INTO reading (sensor_id, ts, value, interval_s)
VALUES (:sensor_id, :ts, :value, :interval_s)
ON CONFLICT(sensor_id, ts) DO UPDATE SET
    value = excluded.value,
    interval_s = excluded.interval_s;
```

**Double-Run Proof:**
```text
$ python3 Module04/ingest.py Module04/edge.db Module04/replay_readings.csv
Ingested replay_readings.csv into edge.db. Total rows in reading: 5

$ python3 Module04/ingest.py Module04/edge.db Module04/replay_readings.csv
Ingested replay_readings.csv into edge.db. Total rows in reading: 5
```

[↑ Back to Learning Goals](#-learning-goals)

---

### Evidence: Goal 5
**Embedded Access Control (DCL Without a Server)**

Because SQLite does not have network users or `GRANT` statements, I combined a reporting `VIEW` (`machine_health`) with OS-level Unix file permissions (`chmod 444`) and SQLite read-only URI connections (`mode=ro`):

```sh
chmod 444 Module04/edge.db
sqlite3 "file:Module04/edge.db?mode=ro" "SELECT COUNT(*) FROM reading;"
# Output: 6
sqlite3 "file:Module04/edge.db?mode=ro" "DELETE FROM reading;"
# Output: Runtime error: attempt to write a readonly database (8)
chmod 644 Module04/edge.db
```

**Comparison Summary (`Module04/lab-report.md`):** On a single-purpose edge gateway, Unix file permissions (`rw` for the collector daemon, `r--` for dashboard readers) plus summary views provide a minimal attack surface with zero server overhead. In a multi-tenant web application, however, file permissions cannot isolate Tenant A's rows from Tenant B's rows inside the same database, making PostgreSQL roles, `GRANT`s, and Row-Level Security (RLS) necessary.

[↑ Back to Learning Goals](#-learning-goals)