"""Turn raw downloads into one sorted CSV per table, plus parameters.

Both engines load these files, so they hold the same rows. NULL is written as
\\N and every string that needs it is quoted.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import duckdb

from .catalog import Dataset

logger = logging.getLogger(__name__)
MANIFEST = "manifest.json"


def prepare(dataset: Dataset, sf: str, data_dir: Path, memory_limit: str | None = None) -> Path:
    """Write `prepared/<dataset>/`; the manifest comes last and marks success."""
    raw = data_dir / "raw" / dataset.directory(sf)
    out = data_dir / "prepared" / dataset.directory(sf)
    if (out / MANIFEST).exists():
        logger.info("%s: already prepared", out)
        return out
    out.mkdir(parents=True, exist_ok=True)
    work = out / "work.duckdb"
    work.unlink(missing_ok=True)
    started = time.perf_counter()
    rows: dict[str, int] = {}
    with duckdb.connect(str(work)) as con:
        con.execute(f"set temp_directory = '{out / 'tmp'}'")
        if memory_limit:
            con.execute(f"set memory_limit = '{memory_limit}'")
        dataset.setup(con, raw, sf)
        for table in dataset.tables:
            names = ", ".join(c.name for c in table.columns)
            casts = ", ".join(f"cast({c.name} as {c.sql_type}) as {c.name}" for c in table.columns)
            order = f" order by {', '.join(table.key)}" if table.key else ""
            con.execute(f"copy (select {casts} from ({table.source}) t({names}){order}) to '{out / table.name}.csv' "
                        "(format csv, delimiter '|', header false, quote '\"', escape '\"', nullstr '\\N', "
                        "timestampformat '%Y-%m-%d %H:%M:%S.%g')")
            result = con.fetchone()
            rows[table.name] = int(result[0]) if result else 0
            logger.info("%s: %d rows", table.name, rows[table.name])
        dataset.write_params(con, raw, out, sf)
    work.unlink()
    manifest = {"dataset": dataset.name, "scale_factor": sf if dataset.scale_factors else None, "rows": rows,
                "urls": dataset.urls(sf), "duckdb": duckdb.__version__,
                "seconds": round(time.perf_counter() - started, 1)}
    (out / MANIFEST).write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return out
