"""Load generated CSVs into the PostgreSQL star schema using COPY (fast, low memory).

Run:  python -m src.load.load_dw
"""
from __future__ import annotations

import csv
import time

import psycopg
from dotenv import dotenv_values

from src.common import ROOT, SYN, run_sql_file, safe_mode

TABLES = [  # load order respects foreign keys
    ("dim_date", "dw.dim_date"),
    ("dim_warehouses", "dw.dim_warehouses"),
    ("dim_skus", "dw.dim_skus"),
    ("dim_outlets", "dw.dim_outlets"),
    ("dim_promotions", "dw.dim_promotions"),
    ("fact_orders", "dw.fact_orders"),
    ("fact_inventory_daily", "dw.fact_inventory_daily"),
]


def connect() -> psycopg.Connection:
    c = dotenv_values(ROOT / ".env")
    return psycopg.connect(host=c["PGHOST"], port=c["PGPORT"], user=c["PGUSER"],
                           password=c["PGPASSWORD"], dbname=c["PGDATABASE"])


def copy_csv(conn: psycopg.Connection, path, table: str) -> int:
    with open(path, newline="", encoding="utf-8") as f:
        cols = next(csv.reader(f))
    col_sql = ", ".join(cols)
    with conn.cursor() as cur, open(path, "rb") as f:
        with cur.copy(f"COPY {table} ({col_sql}) FROM STDIN WITH (FORMAT csv, HEADER true, NULL '')") as cp:
            while chunk := f.read(1 << 20):
                cp.write(chunk)
        cur.execute(f"SELECT count(*) FROM {table}")
        return cur.fetchone()[0]


def main() -> None:
    safe_mode()
    t0 = time.perf_counter()
    run_sql_file(ROOT / "sql/10_dw_tables.sql")
    with connect() as conn:
        for name, table in TABLES:
            n = copy_csv(conn, SYN / f"{name}.csv", table)
            print(f"  {table:<28} {n:>10,} rows")
        conn.commit()
    run_sql_file(ROOT / "sql/11_dw_indexes.sql")
    print(f"loaded in {time.perf_counter() - t0:.1f}s")


if __name__ == "__main__":
    main()
