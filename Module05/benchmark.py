#!/usr/bin/env python3
"""Reproducible benchmark runner for Module 5 (Normalized 3NF vs. Denormalized report_jobpart)."""
import sqlite3
import statistics
import time
from pathlib import Path

here = Path(__file__).parent
db_path = here / "normalize.db"
setup_sql = (here / "setup.sql").read_text(encoding="utf-8")

con = sqlite3.connect(db_path)
con.executescript(setup_sql)
con.commit()

Q_NORM = """
SELECT m.machine_id, m.site, j.technician, SUM(p.part_price) AS cost
FROM job j
JOIN machine m   ON m.machine_id = j.machine_id
JOIN job_part jp ON jp.job_id = j.job_id
JOIN part p      ON p.part_no = jp.part_no
WHERE j.done_on >= date('2026-03-01')
GROUP BY m.machine_id, j.technician;
"""

Q_DENORM = """
SELECT machine_id, site, technician, SUM(part_price) AS cost
FROM report_jobpart
WHERE done_on >= date('2026-03-01')
GROUP BY machine_id, technician;
"""


def timed_ms(sql: str) -> float:
    t0 = time.perf_counter()
    con.execute(sql).fetchall()
    return (time.perf_counter() - t0) * 1000


# Warm cache
con.execute(Q_NORM).fetchall()
con.execute(Q_DENORM).fetchall()

t_norm = [timed_ms(Q_NORM) for _ in range(7)]
t_denorm_idx = [timed_ms(Q_DENORM) for _ in range(7)]

con.execute("DROP INDEX ix_report_machine;")
con.execute(Q_DENORM).fetchall()
t_denorm_noidx = [timed_ms(Q_DENORM) for _ in range(7)]
con.execute("CREATE INDEX ix_report_machine ON report_jobpart(machine_id);")

print(f"Normalized 3NF (median of 7):              {statistics.median(t_norm):.2f} ms")
print(f"Denormalized WITH index (median of 7):     {statistics.median(t_denorm_idx):.2f} ms")
print(f"Denormalized WITHOUT index (median of 7):  {statistics.median(t_denorm_noidx):.2f} ms")
con.close()
