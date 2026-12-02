# Module06a/json_read.py — run with:  uv run python Module06a/json_read.py
import json
from pathlib import Path

import duckdb

here = Path(__file__).parent
devices = [
    {"machine_id": "cnc-01", "vendor": "Siemens", "firmware": "4.2"},
    {"machine_id": "cnc-02", "vendor": "Fanuc", "firmware": "3.9"},
    {"machine_id": "cnc-03", "vendor": "Siemens", "firmware": "4.0"},
]
(here / "devices.json").write_text(json.dumps(devices), encoding="utf-8")

con = duckdb.connect()
print(con.execute(f"""
    SELECT d.vendor, r.machine_id, SUM(r.part_price) AS cost
    FROM read_json_auto('{here / 'devices.json'}') d
    JOIN read_parquet('{here / 'report_history.parquet'}') r USING (machine_id)
    GROUP BY d.vendor, r.machine_id ORDER BY cost DESC
""").fetchall())
