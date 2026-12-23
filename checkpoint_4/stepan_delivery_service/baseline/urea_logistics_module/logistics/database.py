"""SQLite data access. Core module uses only the Python standard library."""
from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE / "data"
DEFAULT_DB = DATA_DIR / "logistics.sqlite3"
DEFAULT_SNAPSHOT = "historical_q1_2026_v1"
TABLES = (
    "regions", "fuel_hubs", "ports", "routes", "snapshots", "port_rates",
    "vessels", "hire_rates", "fuel_rates", "benchmarks", "settings", "sources",
)


def connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Open the configured DB for read-only access. Caller closes connection."""
    path = Path(db_path or os.environ.get("UREA_LOGISTICS_DB", DEFAULT_DB)).resolve()
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def build_database(
    db_path: str | Path = DEFAULT_DB,
    *,
    data_dir: str | Path = DATA_DIR,
    replace: bool = False,
) -> Path:
    """Load CSV source tables into an atomic new SQLite database."""
    target = Path(db_path).resolve()
    if target.exists() and not replace:
        raise FileExistsError(f"{target} exists; use --replace to rebuild")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, filename = tempfile.mkstemp(prefix=".logistics-", suffix=".sqlite3", dir=target.parent)
    os.close(fd)
    temp = Path(filename)
    try:
        db = sqlite3.connect(temp)
        try:
            db.executescript((HERE / "schema.sql").read_text(encoding="utf-8"))
            with db:
                for table in TABLES:
                    with (Path(data_dir) / f"{table}.csv").open(
                        newline="", encoding="utf-8-sig"
                    ) as f:
                        reader = csv.reader(f)
                        cols = next(reader)
                        expected = [
                            row[1] for row in db.execute(f"PRAGMA table_info(logistics_{table})")
                        ]
                        if cols != expected:
                            raise ValueError(f"{table}: unexpected CSV header")
                        if table == "routes":
                            i = cols.index("rank")
                            reader = ([*(row[:i]), None if row[i] == "" else row[i], *(row[i+1:])] for row in reader)
                        db.executemany(
                            f"INSERT INTO logistics_{table} ({','.join(cols)}) VALUES "
                            f"({','.join('?' for _ in cols)})",
                            reader,
                        )
                if db.execute("PRAGMA foreign_key_check").fetchall():
                    raise ValueError("Broken foreign keys")
                if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("SQLite integrity check failed")
        finally:
            db.close()
        if target.exists() and not replace:
            raise FileExistsError(target)
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="Build logistics DB from CSV files")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    print(build_database(args.db, data_dir=args.data_dir, replace=args.replace))


if __name__ == "__main__":
    main()
