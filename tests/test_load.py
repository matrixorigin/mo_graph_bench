"""Round trip through the prepared CSV format with the awkward values."""
from pathlib import Path

import pytest

from mo_graph_bench.catalog import Connection, Dataset, Table, columns, no_params
from mo_graph_bench.engines import connect
from mo_graph_bench.load import ensure_loaded, load
from mo_graph_bench.prepare import prepare

ROWS = r"""(2, 'a|b', timestamp '2011-01-01 00:00:00.007', null), (1, 'say "hi" \N \', timestamp '2012-02-29', 5),
(3, '', timestamp '2010-01-01', null), (4, 'añb', timestamp '2010-01-01', 0)"""


def setup(con: Connection, raw: Path, sf: str) -> None:
    con.execute(f"create view raw_t as select * from (values {ROWS}) v(id, s, d, n)")


TABLE = Table("t", columns("id bigint, s text, d datetime(3), n int null"), ("id",), "select * from raw_t")
DATASET = Dataset("demo", ("1",), (TABLE,), lambda sf: (), setup, no_params)


def test_round_trip(tmp_path: Path) -> None:
    out = prepare(DATASET, "1", tmp_path)
    assert (out / "t.csv").read_text(encoding="utf-8").splitlines()[0].startswith("1|")
    load("duckdb", DATASET, "1", tmp_path)
    engine = connect("duckdb", DATASET, "1", tmp_path)
    assert [row[1] for row in engine.run("select * from t order by id")] == ['say "hi" \\N \\', "a|b", "", "añb"]
    assert [row[0] for row in engine.run("select n from t order by id")] == [5, None, None, 0]
    engine.close()
    ensure_loaded("duckdb", DATASET, "1", tmp_path)
    with pytest.raises(FileExistsError):
        load("duckdb", DATASET, "1", tmp_path)


def test_a_changed_file_is_detected(tmp_path: Path) -> None:
    out = prepare(DATASET, "1", tmp_path)
    load("duckdb", DATASET, "1", tmp_path)
    (tmp_path / "duckdb" / "gb_demo_sf1.duckdb").unlink()
    text = (out / "t.csv").read_text(encoding="utf-8")
    (out / "t.csv").write_text(text.replace("a|b", "a|"), encoding="utf-8")
    with pytest.raises(ValueError, match="differs from the file"):
        load("duckdb", DATASET, "1", tmp_path)
