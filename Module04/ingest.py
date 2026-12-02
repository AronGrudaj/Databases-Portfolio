#!/usr/bin/env python3
"""Idempotent edge telemetry ingestion script using SQLite UPSERT."""

import csv
import sqlite3
import sys
from pathlib import Path


UPSERT_SQL = """
INSERT INTO reading (sensor_id, ts, value, interval_s)
VALUES (:sensor_id, :ts, :value, :interval_s)
ON CONFLICT(sensor_id, ts) DO UPDATE SET
    value = excluded.value,
    interval_s = excluded.interval_s;
"""


def ingest_csv(db_path: Path, csv_path: Path) -> int:
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON;")
        with csv_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            rows = [
                {
                    "sensor_id": int(row["sensor_id"]),
                    "ts": row["ts"].strip(),
                    "value": float(row["value"]),
                    "interval_s": int(row["interval_s"]),
                }
                for row in reader
            ]
        conn.executemany(UPSERT_SQL, rows)
        conn.commit()
        total = conn.execute("SELECT COUNT(*) FROM reading;").fetchone()[0]
    return total


if __name__ == "__main__":
    default_db = Path(__file__).resolve().parent / "edge.db"
    default_csv = Path(__file__).resolve().parent / "replay_readings.csv"

    db_arg = Path(sys.argv[1]) if len(sys.argv) > 1 else default_db
    csv_arg = Path(sys.argv[2]) if len(sys.argv) > 2 else default_csv

    count = ingest_csv(db_arg, csv_arg)
    print(f"Ingested {csv_arg.name} into {db_arg.name}. Total rows in reading: {count}")
