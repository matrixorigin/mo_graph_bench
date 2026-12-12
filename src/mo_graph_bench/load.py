"""Load prepared files into an engine and verify what arrived."""
from __future__ import annotations

import json
import logging
import math
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from .catalog import Dataset, Table
from .engines import connect, exists
from .prepare import MANIFEST

logger = logging.getLogger(__name__)
FINGERPRINTS = "fingerprints.json"


def plain(value: Any) -> Any:
    """A JSON value that is equal across drivers for equal SQL values."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, float):
        return int(value) if math.isfinite(value) and value == int(value) else value
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="milliseconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return value


def file_fingerprints(dataset: Dataset, prepared: Path) -> dict[str, list[Any]]:
    """Each table's fingerprint computed from the prepared files, cached on disk."""
    cache = prepared / FINGERPRINTS
    if cache.exists():
        cached: dict[str, list[Any]] = json.loads(cache.read_text(encoding="utf-8"))
        return cached
    result = {}
    with duckdb.connect() as con:
        for table in dataset.tables:
            cols = ", ".join(f"'{c.name}': '{c.sql_type.upper()}'" for c in table.columns)
            con.execute(f"create view {table.name} as select * from read_csv('{prepared / table.name}.csv', "
                        "delim='|', header=false, quote='\"', escape='\"', nullstr='\\N', auto_detect=false, "
                        f"columns={{{cols}}})")
            row = con.execute(table.fingerprint_sql()).fetchone()
            result[table.name] = [plain(v) for v in row or ()]
    cache.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def load(engine_name: str, dataset: Dataset, sf: str, data_dir: Path) -> None:
    """Create the database, load every table and compare it with its file."""
    prepared = data_dir / "prepared" / dataset.directory(sf)
    if not (prepared / MANIFEST).exists():
        raise FileNotFoundError(f"{prepared} is not prepared; run `graphbench prepare` first")
    want = file_fingerprints(dataset, prepared)
    engine = connect(engine_name, dataset, sf, data_dir, create=True)
    try:
        seconds: dict[str, float] = {}
        started = time.perf_counter()
        for table in dataset.tables:
            begin = time.perf_counter()
            engine.load_table(table, prepared / f"{table.name}.csv")
            seconds[table.name] = round(time.perf_counter() - begin, 3)
            verify(engine.run(table.fingerprint_sql())[0], want[table.name], table)
            logger.info("%s %s: %d rows in %.1f s", engine.name, table.name, want[table.name][0], seconds[table.name])
        begin = time.perf_counter()
        for view in dataset.views:
            engine.run(view)
        engine.finish_load(dataset)
        seconds["finish"] = round(time.perf_counter() - begin, 3)
        report = {"engine": engine.name, "version": engine.version(), "database": dataset.database(sf),
                  "load_seconds": round(sum(seconds.values()), 3),
                  "wall_seconds": round(time.perf_counter() - started, 3), "seconds": seconds}
        (prepared / f"load-{engine.name}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    finally:
        engine.close()


def ensure_loaded(engine_name: str, dataset: Dataset, sf: str, data_dir: Path) -> None:
    """Load the dataset unless a complete copy is already there."""
    if not exists(engine_name, dataset, sf, data_dir):
        load(engine_name, dataset, sf, data_dir)
        return
    want = json.loads((data_dir / "prepared" / dataset.directory(sf) / MANIFEST).read_text(encoding="utf-8"))["rows"]
    engine = connect(engine_name, dataset, sf, data_dir)
    try:
        for table in dataset.tables:
            got = engine.run(f"select count(*) from {table.name}")[0][0]
            if got != want[table.name]:
                raise ValueError(f"{dataset.database(sf)} on {engine_name} is incomplete: {table.name} has {got} rows, "
                                 f"expected {want[table.name]}; drop the database and load again")
        engine.refresh_statistics(dataset)
        logger.info("%s %s: already loaded", engine_name, dataset.database(sf))
    finally:
        engine.close()


def verify(row: tuple[Any, ...], want: list[Any], table: Table) -> None:
    got = [plain(v) for v in row]
    if got != want:
        raise ValueError(f"{table.name}: loaded data differs from the file\n  loaded {got}\n  file   {want}\n"
                         f"  check  {table.fingerprint_sql()}")
