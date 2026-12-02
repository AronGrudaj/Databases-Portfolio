# Module 04 — Integrity Study Notes (`integrity-notes.md`)

## Pod Study — Task A: Unconstrained vs. Constrained Acceptance Test

### 1. Breaking the Unconstrained Table
Before adding constraints, I created a standard dynamic-typed SQLite table (`CREATE TABLE t(sensor_id INTEGER, metric TEXT, value REAL);`) and pushed both the provided rows and several creative edge-case/corrupt payloads to see what would slip through:

```sql
CREATE TABLE t(sensor_id INTEGER, metric TEXT, value REAL);
INSERT INTO t VALUES (1,'temp_c',9000), (1,'temp_c','hot'), (2,'bogus',-500);
INSERT INTO t VALUES (NULL, NULL, NULL);
INSERT INTO t VALUES (-999, '', 9e999);
INSERT INTO t VALUES (1, 'DROP TABLE t;--', -999999999.99);
INSERT INTO t VALUES (1, 'temp_c', 'NaN');
```

**Observation:** Every single one of those 7 rows was silently accepted into `t`:
- `(1, 'temp_c', 9000.0)` — physically impossible temperature for a CNC spindle.
- `(1, 'temp_c', 'hot')` — a string stored inside a `REAL` column because SQLite uses type affinity rather than strict enforcement by default.
- `(2, 'bogus', -500.0)` — unknown metric name and a temperature below absolute zero ($-273.15\,^\circ\text{C}$).
- `(None, None, None)` — completely empty row with no identity, metric, or reading.
- `(-999, '', inf)` — negative sensor ID, empty metric string, and IEEE 754 `Infinity`.
- `(1, 'DROP TABLE t;--', -999999999.99)` — unvalidated string in `metric` and extreme negative float.
- `(1, 'temp_c', 'NaN')` — stored as text `'NaN'` in a numeric column.

### 2. Re-running Against the Hardened `STRICT` Table
Next, I rebuilt the scratch table using `STRICT`, `PRIMARY KEY`, `NOT NULL`, and `CHECK` constraints:

```sql
CREATE TABLE t_strict(
    reading_id INTEGER PRIMARY KEY,
    sensor_id  INTEGER NOT NULL,
    metric     TEXT NOT NULL CHECK (metric IN ('temp_c', 'vib_rms', 'spindle_load')),
    value      REAL NOT NULL CHECK (value BETWEEN -273.15 AND 5000)
) STRICT;
```

Running each statement one at a time produced the following results:

| Test Case | SQL Statement | Integrity Layer | Outcome & Exact SQLite Error Message |
|---|---|---|---|
| Valid baseline | `INSERT INTO t_strict(sensor_id, metric, value) VALUES (1, 'temp_c', 42.5);` | All layers pass | **ACCEPTED** |
| Disconnected sensor spike | `INSERT INTO t_strict(sensor_id, metric, value) VALUES (1, 'temp_c', 9000);` | Semantic (Domain) | **REJECTED:** `CHECK constraint failed: value BETWEEN -273.15 AND 5000` |
| String in numeric column | `INSERT INTO t_strict(sensor_id, metric, value) VALUES (1, 'temp_c', 'hot');` | Semantic (Domain / Type) | **REJECTED:** `cannot store TEXT value in REAL column t_strict.value` |
| Unknown metric name | `INSERT INTO t_strict(sensor_id, metric, value) VALUES (2, 'bogus', 25.0);` | Semantic (Domain) | **REJECTED:** `CHECK constraint failed: metric IN ('temp_c', 'vib_rms', 'spindle_load')` |
| Below absolute zero | `INSERT INTO t_strict(sensor_id, metric, value) VALUES (2, 'temp_c', -500);` | Semantic (Domain) | **REJECTED:** `CHECK constraint failed: value BETWEEN -273.15 AND 5000` |
| Missing reading value | `INSERT INTO t_strict(sensor_id, metric, value) VALUES (1, 'temp_c', NULL);` | Entity | **REJECTED:** `NOT NULL constraint failed: t_strict.value` |
| Missing sensor identity | `INSERT INTO t_strict(sensor_id, metric, value) VALUES (NULL, 'temp_c', 25.0);` | Entity | **REJECTED:** `NOT NULL constraint failed: t_strict.sensor_id` |
| Float overflow (`Infinity`) | `INSERT INTO t_strict(sensor_id, metric, value) VALUES (1, 'temp_c', 9e999);` | Semantic (Domain) | **REJECTED:** `CHECK constraint failed: value BETWEEN -273.15 AND 5000` |

### 3. Follow-Up Questions (5-Minute Deep Dive)
- **What does `CHECK` do with a `NULL` value?**
  In SQL three-valued logic, a `CHECK` constraint only rejects a row when the boolean expression evaluates to **FALSE** (`0`). When a column is `NULL`, `NULL BETWEEN -273.15 AND 5000` evaluates to **UNKNOWN (`NULL`)**, which SQLite treats as passing the `CHECK`. I verified this by creating a column `val REAL CHECK (val BETWEEN -273.15 AND 5000)` without `NOT NULL` and inserting `NULL` — it succeeded. Therefore, `CHECK` must always be paired with `NOT NULL` when missing values are unacceptable.
- **What plausible-but-wrong values still get through?**
  1. **Cross-metric range mismatch:** A `vib_rms` reading of `450.0` mm/s passes `BETWEEN -273.15 AND 5000` because that wide bound was chosen to cover temperatures, even though `450` mm/s vibration would mean the CNC machine is tearing itself apart.
  2. **Stuck/frozen sensor values:** A sensor sending `41.5` every second for 6 hours passes every single-row constraint, even though identical floats over thousands of ticks indicate a frozen ADC register.
  3. **Future or out-of-order timestamps:** `ts` is `TEXT NOT NULL`, so `'not-a-timestamp'` or `'2099-01-01 00:00:00'` passes without an ISO-8601 format check or temporal trigger.
  4. **Orphaned `sensor_id` (in `t_strict`):** Without a `FOREIGN KEY` referencing `sensor(sensor_id)` and `PRAGMA foreign_keys = ON`, `sensor_id = 999` is accepted.

---

## Pod Study — Task B: Pod Exchange & Key Takeaways
- **Most surprising unconstrained behavior:** Seeing `'hot'` and `'NaN'` land cleanly inside a `REAL` column without even a warning, and realizing that `9e999` silently becomes `Inf` in SQLite unless bounded by a `CHECK` or `typeof()` guard.
- **Hardest constraint to get right:** `CHECK` with `NULL` and multi-column `UNIQUE` constraints. Because `UNIQUE (machine_id, metric)` treats two `NULL`s as distinct in SQLite, forgetting `NOT NULL` on either column lets duplicate `(machine_id, NULL)` rows slip in. Similarly, forgetting `PRAGMA foreign_keys = ON` on every new connection silently disables referential integrity.
- **LLM Claim Verification Summary:**
  - *Can `CHECK` cover referential integrity?* No — SQLite `CHECK` expressions cannot contain subqueries or reference other tables; referential integrity requires `FOREIGN KEY` (with `PRAGMA foreign_keys = ON`).
  - *`BEFORE` vs `AFTER` triggers:* Both can abort a statement using `SELECT RAISE(ABORT, '...')`, while `BEFORE` triggers can also inspect/validate before constraints or modify behavior on views via `INSTEAD OF`. `AFTER` triggers are cleaner for side effects (alarms, audit logs) because they only execute once the row has already passed `NOT NULL`, `STRICT`, `CHECK`, and `FOREIGN KEY` checks.
