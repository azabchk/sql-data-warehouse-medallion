"""Helpers for running the real pipeline SQL against a scratch database.

Used by benchmark_scale.py and holdout_evaluation.py so both exercise the
exact SQL files that ship in sql/ (via psql, same as CI), without ever
touching the default demo database or its verified numbers.
"""
import os
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URL = "postgresql://warehouse:warehouse@localhost:5434/warehouse"

# Same order as scripts/run_pipeline.sh and CI. Bronze load uses psql
# \copy with paths relative to the working directory, so callers stage a
# datasets/ tree in a temp dir and run psql from there.
PIPELINE_FILES = [
    "sql/00_init_schemas.sql",
    "sql/bronze/01_ddl_bronze.sql",
    "sql/bronze/02_load_bronze.sql",
    "sql/silver/01_ddl_silver.sql",
    "sql/silver/02_load_silver.sql",
    "sql/silver/03_backfill.sql",
    "sql/gold/01_ddl_gold.sql",
    "sql/observability/01_observability_views.sql",
]

LAYER_OF = {
    "sql/00_init_schemas.sql": "init",
    "sql/bronze/01_ddl_bronze.sql": "bronze",
    "sql/bronze/02_load_bronze.sql": "bronze",
    "sql/silver/01_ddl_silver.sql": "silver",
    "sql/silver/02_load_silver.sql": "silver",
    "sql/silver/03_backfill.sql": "silver",
    "sql/gold/01_ddl_gold.sql": "gold",
    "sql/observability/01_observability_views.sql": "observability",
}


def base_url() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_URL)


def url_for_db(dbname: str) -> str:
    parts = urlparse(base_url())
    return urlunparse(parts._replace(path=f"/{dbname}"))


def recreate_database(dbname: str) -> str:
    """Drop and recreate a scratch database; return its URL."""
    admin = psycopg2.connect(url_for_db("postgres"))
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()", (dbname,))
        cur.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
        cur.execute(f'CREATE DATABASE "{dbname}"')
    admin.close()
    return url_for_db(dbname)


def drop_database(dbname: str) -> None:
    admin = psycopg2.connect(url_for_db("postgres"))
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()", (dbname,))
        cur.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
    admin.close()


def run_pipeline(database_url: str, workdir: Path) -> dict[str, float]:
    """Run every pipeline SQL file with psql from workdir.

    workdir must contain datasets/source_crm/*.csv and
    datasets/source_erp/*.csv. Returns per-layer wall-clock seconds.
    """
    timings: dict[str, float] = {}
    for rel in PIPELINE_FILES:
        start = time.perf_counter()
        subprocess.run(
            ["psql", database_url, "-v", "ON_ERROR_STOP=1", "-q",
             "-f", str(ROOT / rel)],
            cwd=workdir, check=True, capture_output=True, text=True)
        layer = LAYER_OF[rel]
        timings[layer] = timings.get(layer, 0.0) + (time.perf_counter() - start)
    return timings
