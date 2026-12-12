from pathlib import Path

import pytest

from mo_graph_bench.datasets import DATASETS
from mo_graph_bench.datasets.job import portable
from mo_graph_bench.workloads import SQL_DIR, WORKLOADS, Case, Parameter, cases, lsqb_expected, read_bindings


def quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def test_query_sets_match_the_plan() -> None:
    assert WORKLOADS["bi"].queries == tuple(f"bi-{i}" for i in [*range(1, 15), 16, 17, 18])
    assert set(WORKLOADS["interactive"].queries) == {f"is-{i}" for i in range(1, 8)} | {f"ic-{i}" for i in range(1, 13)}
    assert WORKLOADS["lsqb"].queries == tuple(f"q{i}" for i in range(1, 10))


def test_every_query_has_exactly_one_file_and_no_file_is_unused() -> None:
    for name, workload in WORKLOADS.items():
        if name != "job":
            shared = {p.stem for p in (SQL_DIR / name).glob("*.sql") if "." not in p.stem}
            assert shared == set(workload.queries)


@pytest.mark.parametrize(("kind", "value", "literal"), [
    ("ID", "4398046511333", "4398046511333"),
    ("STRING", "T'way", "'T''way'"),
    ("STRING[]", "es;ta", "('es', 'ta')"),
    ("DATE", "2010-06-08", "cast('2010-06-08' as date)"),
    ("DATETIME", "2010-06-11T09:21:46.000+00:00", "cast('2010-06-11 09:21:46.000' as datetime(3))"),
    ("EPOCH_MS", "1354060800000", "cast('2012-11-28 00:00:00.000' as datetime(3))"),
])
def test_literals(kind: str, value: str, literal: str) -> None:
    assert Parameter("x", kind, value).literal(quote) == literal


def test_numeric_parameters_cannot_carry_sql() -> None:
    with pytest.raises(ValueError):
        Parameter("personId", "ID", "1 or 1=1").literal(quote)


def test_missing_parameter_is_an_error() -> None:
    with pytest.raises(ValueError, match="personId"):
        Case("c", "select {personId}", ((),)).sql((), quote)


def test_parameter_files_typed_and_untyped(tmp_path: Path) -> None:
    typed, untyped = tmp_path / "bi-2a.csv", tmp_path / "ic-2.csv"
    typed.write_text("date:DATE|tagClass:STRING\n2010-06-08|Saint\n2010-06-09|Song\n")
    untyped.write_text("personId|maxDate\n19|1354060800000\n")
    assert [p.kind for p in read_bindings(typed, 5)[0]] == ["DATE", "STRING"]
    assert len(read_bindings(typed, 1)) == 1
    assert [p.kind for p in read_bindings(untyped, 5)[0]] == ["INT", "EPOCH_MS"]


def test_bi_variants_become_cases_without_mixing_bi_1_and_bi_10(tmp_path: Path) -> None:
    for query in WORKLOADS["bi"].queries:
        for suffix in ("a", "b") if query in ("bi-2", "bi-8", "bi-10", "bi-14", "bi-16") else ("",):
            (tmp_path / f"{query}{suffix}.csv").write_text("tag:STRING\nx\n")
    names = [c.name for c in cases("bi", "mo", tmp_path, 1)]
    assert len(names) == len(set(names)) == 22
    assert "bi-1" in names and "bi-10a" in names


def test_lsqb_answers_cover_the_target_scales() -> None:
    assert lsqb_expected("10")["q1"] == 3113376721
    assert all(len(lsqb_expected(sf)) == 9 for sf in ("0.1", "1", "10", "100"))


def test_job_reserved_aliases_are_renamed() -> None:
    query = "SELECT MIN(chn.name) AS character FROM aka_title AS at WHERE at.movie_id = t.id AND x.note = 'at.'"
    assert "AS character_name FROM aka_title AS aka_t WHERE aka_t.movie_id" in portable(query)


def test_database_names_and_scale_factors() -> None:
    assert DATASETS["bi"].database("10") == "gb_bi_sf10"
    assert DATASETS["lsqb"].database("0.1") == "gb_lsqb_sf0_1"
    assert DATASETS["job"].database("10") == "gb_job"
    with pytest.raises(ValueError, match="SF0.1"):
        DATASETS["bi"].check_sf("0.1")
    for dataset in DATASETS.values():
        if dataset.scale_factors:
            assert {"10", "100"} <= set(dataset.scale_factors)
