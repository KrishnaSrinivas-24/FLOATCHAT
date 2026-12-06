"""Load ARGO core profile NetCDF files into PostgreSQL.

Usage: python -m data_pipeline.build_database [--data "nc files"]
Reads DATABASE_URL (or DB_* variables) from .env. Recreates the argo_profiles table.
"""

from __future__ import annotations

import argparse
import csv
import io
import time
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine

from data_pipeline.argo_reader import COLUMNS, iter_profile_files, read_profile
from data_pipeline.db_config import database_url

SCHEMA = Path(__file__).with_name("schema.sql")


def load(data_dir: Path, url: str) -> dict:
    engine = create_engine(url)
    started = time.perf_counter()
    files = skipped = rows = 0
    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        cur.execute(SCHEMA.read_text())
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        for path in iter_profile_files(data_dir):
            files += 1
            profile = read_profile(path)
            if profile is None:
                skipped += 1
                continue
            for row in profile.rows():
                writer.writerow(["" if v is None else v for v in row])
                rows += 1
        buffer.seek(0)
        cur.copy_expert(
            f"COPY argo_profiles ({', '.join(COLUMNS)}) FROM STDIN WITH (FORMAT csv, NULL '')",
            buffer,
        )
        cur.execute("ANALYZE argo_profiles")
        raw.commit()
    finally:
        raw.close()
    return {
        "files": files,
        "profiles_loaded": files - skipped,
        "profiles_skipped": skipped,
        "rows": rows,
        "seconds": round(time.perf_counter() - started, 1),
    }


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="nc files", help="folder with ARGO NetCDF files")
    args = parser.parse_args()
    print(load(Path(args.data), database_url()))


if __name__ == "__main__":
    main()
