"""Shared helpers: paths, config, DB engine, and laptop-safe execution."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "raw"
SYN = RAW / "synthetic"
PROCESSED = DATA / "processed"
CONFIG = ROOT / "config"
REPORTS = ROOT / "reports"
FIGS = REPORTS / "figures"

# Max CPU threads any job may use (the laptop has 16; leave headroom so it stays cool & responsive)
MAX_THREADS = int(os.environ.get("RGM_MAX_THREADS", "4"))


def safe_mode() -> None:
    """Call first in every heavy script: cap BLAS/OpenMP threads and lower process priority."""
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        os.environ[var] = str(MAX_THREADS)
    try:
        import psutil
        p = psutil.Process()
        if os.name == "nt":
            p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        else:
            p.nice(10)
    except Exception:  # pragma: no cover - priority is best effort
        pass


def load_yaml(name: str) -> dict:
    import yaml
    with open(CONFIG / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def engine():
    from dotenv import dotenv_values
    from sqlalchemy import create_engine
    c = {**dotenv_values(ROOT / ".env"), **{k: v for k, v in os.environ.items() if k.startswith("PG")}}
    url = f"postgresql+psycopg://{c['PGUSER']}:{c['PGPASSWORD']}@{c['PGHOST']}:{c['PGPORT']}/{c['PGDATABASE']}"
    return create_engine(url, pool_pre_ping=True)


def write_table(df, schema: str, name: str, eng=None) -> None:
    """Replace a model-output table. Dependent bi.* views are dropped (CASCADE) and rebuilt by
    sql/40_bi_views.sql at the end of the pipeline."""
    eng = eng or engine()
    with eng.begin() as conn:
        conn.exec_driver_sql(f'DROP TABLE IF EXISTS {schema}."{name}" CASCADE')
    df.to_sql(name, eng, schema=schema, if_exists="replace", index=False, chunksize=10_000)


def run_sql_file(path: Path) -> None:
    """Execute a .sql file (multiple statements) inside one transaction."""
    sql = Path(path).read_text(encoding="utf-8-sig")   # tolerate a BOM
    eng = engine()
    with eng.begin() as conn:
        conn.exec_driver_sql(sql)
