# Module06a/boundary.py — run with:  uv run python Module06a/boundary.py
"""1,000 single-row writes and lookups: the workload DuckDB is not built for."""
import sqlite3
import time

import duckdb

N = 1_000


def run_sqlite():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE s(id INTEGER PRIMARY KEY, k TEXT, v REAL)")
    t0 = time.perf_counter()
    for i in range(N):
        con.execute("INSERT INTO s VALUES (?, ?, ?)", (i, f"k{i}", i * 1.5))
    con.commit()
    insert = (time.perf_counter() - t0) * 1000

    con.execute("DELETE FROM s")
    con.commit()
    rows = [(i, f"k{i}", i * 1.5) for i in range(N)]
    t0 = time.perf_counter()
    con.executemany("INSERT INTO s VALUES (?, ?, ?)", rows)
    con.commit()
    insert_batch = (time.perf_counter() - t0) * 1000

    t0 = time.perf_counter()
    for i in range(N):
        con.execute("SELECT v FROM s WHERE id = ?", (i,)).fetchone()
    lookup = (time.perf_counter() - t0) * 1000
    return insert, insert_batch, lookup


def run_duckdb():
    con = duckdb.connect()
    con.execute("CREATE TABLE s(id INTEGER PRIMARY KEY, k TEXT, v DOUBLE)")
    t0 = time.perf_counter()
    for i in range(N):
        con.execute("INSERT INTO s VALUES (?, ?, ?)", (i, f"k{i}", i * 1.5))
    insert = (time.perf_counter() - t0) * 1000

    con.execute("DELETE FROM s")
    rows = [(i, f"k{i}", i * 1.5) for i in range(N)]
    t0 = time.perf_counter()
    con.executemany("INSERT INTO s VALUES (?, ?, ?)", rows)
    insert_batch = (time.perf_counter() - t0) * 1000

    t0 = time.perf_counter()
    for i in range(N):
        con.execute("SELECT v FROM s WHERE id = ?", (i,)).fetchone()
    lookup = (time.perf_counter() - t0) * 1000
    return insert, insert_batch, lookup


si, sib, sl = run_sqlite()
di, dib, dl = run_duckdb()
print(f"inserts (1-by-1) sqlite {si:8.2f} ms | duckdb {di:8.2f} ms")
print(f"inserts (batch)  sqlite {sib:8.2f} ms | duckdb {dib:8.2f} ms")
print(f"lookups (1-by-1) sqlite {sl:8.2f} ms | duckdb {dl:8.2f} ms")
