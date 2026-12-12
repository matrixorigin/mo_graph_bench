"""Time the cases of one workload on one engine."""
from __future__ import annotations

import json
import logging
import os
import platform
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import median
from typing import Any

import duckdb
import pymysql

from .datasets import DATASETS
from .engines import Engine, QueryTimeout, connect
from .load import plain
from .workloads import Case, cases, dataset_of

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RunConfig:
    runs: int = 5  # the first run plus runs - 1 warm ones
    params: int = 5  # parameter bindings per query
    timeout: float = 600.0  # seconds per execution
    only: str = ""  # regular expression on case names
    plans: bool = False


def run_workload(workload: str, engine_name: str, sf: str, data_dir: Path, out_dir: Path, config: RunConfig) -> Path:
    """Run every case and write `<workload>[-sfN]-<engine>.json` as it goes."""
    dataset = DATASETS[dataset_of(workload)]
    label = workload + (f"-sf{sf}" if dataset.scale_factors else "")
    path = out_dir / f"{label}-{engine_name}.json"
    if path.exists():
        raise FileExistsError(f"{path} exists; choose another --out")
    out_dir.mkdir(parents=True, exist_ok=True)
    selected = [c for c in cases(workload, engine_name, data_dir / "prepared" / dataset.directory(sf), config.params)
                if re.search(config.only, c.name)]

    def open_engine() -> Engine:
        engine = connect(engine_name, dataset, sf, data_dir)
        engine.set_timeout(config.timeout)
        return engine

    engine = open_engine()
    out: dict[str, Any] = {
        "workload": workload, "scale_factor": sf if dataset.scale_factors else None, "engine": engine_name,
        "version": engine.version(), "started": time.strftime("%FT%T%z"), "config": asdict(config),
        "client": {"platform": platform.platform(), "cpus": os.cpu_count(), "python": platform.python_version()},
        "cases": {}}
    try:
        for case in selected:
            entries, engine = run_case(case, engine, open_engine, config)
            out["cases"][case.name] = entries
            path.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
            logger.info("%s %s %s: %s", engine_name, label, case.name, summarize(entries))
            if config.plans and entries and "error" not in entries[0]:
                write_plan(engine, case, out_dir / "plans" / f"{label}-{engine_name}-{case.name}.txt")
    finally:
        engine.close()
    return path


def run_case(case: Case, engine: Engine, reopen: Callable[[], Engine],
             config: RunConfig) -> tuple[list[dict[str, Any]], Engine]:
    """All bindings of one case. A failure is recorded, then the connection is replaced.

    After a timeout the remaining bindings are skipped: they would most likely
    cost the full limit too.
    """
    entries: list[dict[str, Any]] = []
    for binding in case.bindings:
        entry: dict[str, Any] = {"param": {p.name: p.value for p in binding}, "seconds": []}
        entries.append(entry)
        try:
            sql = case.sql(binding, engine.quote)
            for i in range(config.runs):
                started = time.perf_counter()
                rows = engine.run(sql)
                entry["seconds"].append(round(time.perf_counter() - started, 6))
                result = [[plain(v) for v in row] for row in rows]
                if i == 0:
                    entry["rows"] = result
                elif not same_rows(result, entry["rows"]):
                    raise ValueError(f"run {i + 1} returned different rows than run 1")
        except QueryTimeout as e:
            entry.update(error=str(e), timeout=True)
        except (pymysql.MySQLError, duckdb.Error, ValueError, OSError) as e:
            entry["error"] = f"{type(e).__name__}: {e}"[:2000]
        if "error" in entry:
            engine.close()
            engine = reopen()
        if entry.get("timeout"):
            break
    return entries, engine


def same_rows(a: list[list[Any]], b: list[list[Any]]) -> bool:
    """Equal rows in the same order; numbers may differ by rounding.

    Every query with more than one row orders its result totally, so the order
    is part of the answer.
    """
    return len(a) == len(b) and all(len(x) == len(y) and all(map(same_value, x, y)) for x, y in zip(a, b, strict=True))


def same_value(x: Any, y: Any) -> bool:
    if isinstance(x, float) or isinstance(y, float):
        return isinstance(x, int | float) and isinstance(y, int | float) and abs(x - y) <= 1e-6 * max(1, abs(x), abs(y))
    return bool(x == y)


def summarize(entries: list[dict[str, Any]]) -> str:
    errors = [e["error"] for e in entries if "error" in e]
    if errors:
        return f"{len(errors)} of {len(entries)} failed: {errors[0][:200]}"
    warm = [median(e["seconds"][1:] or e["seconds"]) * 1000 for e in entries]
    return f"{len(entries)} params, warm median {min(warm):.1f} to {max(warm):.1f} ms, {len(entries[0]['rows'])} rows"


def write_plan(engine: Engine, case: Case, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(engine.explain(case.sql(case.bindings[0], engine.quote)), encoding="utf-8")
