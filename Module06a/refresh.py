# Module06a/refresh.py — run with:  uv run python Module06a/refresh.py [--check]
"""Idempotent rebuild of report_history.parquet (zstd) from history.db with --check verification."""
import argparse
import sqlite3
import sys
import time
from pathlib import Path

import duckdb

here = Path(__file__).parent
db_path = here / "history.db"
pq_path = here / "report_history.parquet"
tmp_pq = here / "report_history.parquet.tmp"


def rebuild_parquet() -> float:
    t0 = time.perf_counter()
    con = duckdb.connect()
    con.execute("INSTALL sqlite; LOAD sqlite;")
    con.execute(f"ATTACH '{db_path}' AS sq (TYPE sqlite, READ_ONLY);")
    con.execute(f"""
        COPY (
            SELECT job_id, machine_id, site, technician, part_no, part_price,
                   CAST(done_on AS DATE) AS done_on
            FROM sq.report_history
        ) TO '{tmp_pq}' (FORMAT parquet, COMPRESSION zstd)
    """)
    con.close()
    tmp_pq.replace(pq_path)  # atomic rename so readers never see a half-written file
    return (time.perf_counter() - t0) * 1000


def verify_copy() -> tuple[int, float, int, float]:
    sq = sqlite3.connect(db_path)
    sq_rows, sq_sum = sq.execute(
        "SELECT COUNT(*), ROUND(SUM(part_price), 2) FROM report_history"
    ).fetchone()
    sq.close()

    con = duckdb.connect()
    pq_rows, pq_sum = con.execute(
        f"SELECT COUNT(*), ROUND(SUM(part_price), 2) FROM read_parquet('{pq_path}')"
    ).fetchone()
    con.close()
    return sq_rows, sq_sum, pq_rows, pq_sum


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh and verify analytical Parquet snapshot.")
    parser.add_argument("--check", action="store_true", help="Verify row count and SUM(part_price) match SQLite.")
    args = parser.parse_args()

    elapsed_ms = rebuild_parquet()
    sq_rows, sq_sum, pq_rows, pq_sum = verify_copy()
    pq_mb = round(pq_path.stat().st_size / 1e6, 2)

    print(
        f"rows={pq_rows} | checksum_sum={pq_sum:.2f} | "
        f"parquet_mb={pq_mb:.2f} | elapsed_ms={elapsed_ms:.1f}"
    )

    if args.check:
        print(f"check: sqlite=({sq_rows}, {sq_sum:.2f}) vs parquet=({pq_rows}, {pq_sum:.2f})")
        if sq_rows != pq_rows or sq_sum != pq_sum:
            print("ERROR: Parity mismatch between operational SQLite and Parquet snapshot!", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
