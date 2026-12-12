import json
from pathlib import Path
from typing import Any

import pytest

from mo_graph_bench.engines import DuckDB, QueryTimeout
from mo_graph_bench.report import check_rows, report
from mo_graph_bench.run import RunConfig, run_case, same_rows
from mo_graph_bench.workloads import Case


def entry(rows: list[list[Any]], **extra: Any) -> dict[str, Any]:
    return {"param": {}, "seconds": [0.2, 0.1, 0.1], "rows": rows, **extra}


def test_rows_must_match_in_order_up_to_rounding() -> None:
    assert same_rows([[1, 0.1 + 0.2]], [[1, 0.3]])
    assert not same_rows([[1], [2]], [[2], [1]])
    assert not same_rows([[1]], [[1], [1]])
    assert not same_rows([[None]], [[0]])
    assert not same_rows([["1.0"]], [[1.0]])


def test_verdicts() -> None:
    good, bad = [entry([[8]])], [entry([[9]])]
    assert check_rows(good, good, None) == ("equal", False)
    assert check_rows(good, bad, None)[1]
    assert check_rows(bad, bad, 8)[1], "two engines that agree on a wrong count must still fail"
    assert check_rows(good, None, 8) == ("equal to LDBC's count", False)
    assert check_rows([entry([], error="x")], good, None)[1]
    assert not check_rows([entry([], error="x", timeout=True)], good, None)[1]


def duck(tmp_path: Path) -> DuckDB:
    path = tmp_path / "t.duckdb"
    if not path.exists():
        DuckDB(path, create=True).close()
    return DuckDB(path)


def test_timeout_is_recorded_and_stops_the_case(tmp_path: Path) -> None:
    def reopen() -> DuckDB:
        engine = duck(tmp_path)
        engine.set_timeout(0.2)
        return engine

    slow = Case("slow", "select count(*) from range(10000000) a, range(10000000) b where (a.range * b.range) % 7 = 3",
                ((), ()))
    entries, engine = run_case(slow, reopen(), reopen, RunConfig(runs=2))
    assert len(entries) == 1 and entries[0]["timeout"]
    assert engine.run("select 1") == [(1,)]
    engine.close()


def test_duckdb_timeout_raises(tmp_path: Path) -> None:
    engine = duck(tmp_path)
    engine.set_timeout(0.1)
    with pytest.raises(QueryTimeout):
        engine.run("select count(*) from range(10000000) a, range(10000000) b where (a.range * b.range) % 7 = 3")
    engine.close()


def test_never_overwrites_a_database(tmp_path: Path) -> None:
    duck(tmp_path).close()
    with pytest.raises(FileExistsError):
        DuckDB(tmp_path / "t.duckdb", create=True)


def test_report_flags_a_difference(tmp_path: Path) -> None:
    for engine, value in (("mo", 1), ("duckdb", 2)):
        result = {"workload": "path", "scale_factor": "10", "engine": engine, "version": "v",
                  "config": {"runs": 3, "params": 1}, "cases": {"cte-reach": [entry([[value]])]}}
        (tmp_path / f"path-sf10-{engine}.json").write_text(json.dumps(result))
    path, failed = report(tmp_path)
    assert failed and "DIFFERENT" in path.read_text()
