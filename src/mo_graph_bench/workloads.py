"""Query texts and parameters for the five workloads."""
from __future__ import annotations

import csv
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .datasets import DATASETS

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"
EPOCH_MS = {"maxDate", "minDate", "startDate"}  # Interactive parameter files carry no types
INTEGERS = {"personId", "person1Id", "person2Id", "messageId", "durationDays", "month", "workFromYear"}
Quote = Callable[[str], str]


@dataclass(frozen=True)
class Workload:
    """A named set of queries on one dataset."""

    name: str
    dataset: str
    queries: tuple[str, ...]  # SQL file stems; empty means "installed with the data" (JOB)


WORKLOADS = {w.name: w for w in (
    # BI15, 19 and 20 need weighted shortest paths, which SQL here cannot express.
    Workload("bi", "bi", tuple(f"bi-{i}" for i in (*range(1, 15), 16, 17, 18))),
    Workload("interactive", "interactive",
             (*(f"is-{i}" for i in range(1, 8)), *(f"ic-{i}" for i in range(1, 13)))),
    Workload("lsqb", "lsqb", tuple(f"q{i}" for i in range(1, 10))),
    Workload("job", "job", ()),
    Workload("path", "interactive", (*(f"join-walks-{h}" for h in (1, 2, 3)), *(f"cte-walks-{h}" for h in (1, 2, 3)),
                                     "cte-reach", "cte-component", "shortest-path")),
)}


@dataclass(frozen=True)
class Parameter:
    name: str
    kind: str  # an LDBC type: ID, INT, STRING, STRING[], DATE, DATETIME or EPOCH_MS
    value: str

    def literal(self, quote: Quote) -> str:
        if self.kind in ("ID", "INT"):
            return str(int(self.value))
        if self.kind == "STRING":
            return quote(self.value)
        if self.kind == "STRING[]":
            return "(" + ", ".join(quote(v) for v in self.value.split(";")) + ")"
        if self.kind == "DATE":
            return f"cast('{datetime.strptime(self.value, '%Y-%m-%d').date()}' as date)"
        if self.kind == "DATETIME":
            moment = datetime.fromisoformat(self.value).astimezone(UTC)
        elif self.kind == "EPOCH_MS":
            moment = datetime.fromtimestamp(int(self.value) / 1000, UTC)
        else:
            raise ValueError(f"unknown parameter type {self.kind}")
        return f"cast('{moment.replace(tzinfo=None).isoformat(' ', 'milliseconds')}' as datetime(3))"


Binding = tuple[Parameter, ...]


@dataclass(frozen=True)
class Case:
    """One query template with its parameter bindings."""

    name: str
    template: str
    bindings: tuple[Binding, ...]

    def sql(self, binding: Binding, quote: Quote) -> str:
        text = self.template
        for p in binding:
            text = text.replace("{" + p.name + "}", p.literal(quote))
        if left := re.search(r"\{\w+\}", text):
            raise ValueError(f"{self.name}: no value for {left.group()}")
        return text


def read_bindings(path: Path, limit: int) -> tuple[Binding, ...]:
    """The first `limit` rows of an LDBC parameter file ("name:TYPE|..." or "name|...")."""
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.reader(f, delimiter="|", quoting=csv.QUOTE_NONE)
        header = [column.partition(":")[::2] for column in next(reader)]
        kinds = [kind or ("EPOCH_MS" if name in EPOCH_MS else "INT" if name in INTEGERS else "STRING")
                 for name, kind in header]
        rows = [row for _, row in zip(range(limit), reader, strict=False)]
    return tuple(tuple(Parameter(name, kind, value) for (name, _), kind, value in zip(header, kinds, row, strict=True))
                 for row in rows)


def parameter_files(workload: str, query: str, prepared: Path) -> dict[str, Path]:
    """Case name to parameter file; BI queries with two variants yield two cases."""
    if workload == "bi":
        found = {p.stem: p for p in prepared.glob(f"{query}*.csv") if re.fullmatch(rf"{query}[ab]?", p.stem)}
        if not found:
            raise FileNotFoundError(f"no parameters for {query} in {prepared}")
        return dict(sorted(found.items()))
    if workload == "interactive":
        number = int(query[3:])
        name = query if query.startswith("ic") else "persons" if number <= 3 else "messages"
        return {query: prepared / f"{name}.csv"}
    if workload == "path":
        return {query: prepared / ("ic-13.csv" if query == "shortest-path" else "persons.csv")}
    return {}


def template(workload: str, query: str, engine: str) -> str:
    """The shared text, or `<query>.<engine>.sql` where the dialects differ."""
    override = SQL_DIR / workload / f"{query}.{engine}.sql"
    path = override if override.exists() else SQL_DIR / workload / f"{query}.sql"
    return path.read_text(encoding="utf-8").strip().rstrip(";")


def cases(workload: str, engine: str, prepared: Path, limit: int) -> list[Case]:
    """Every case of a workload with at most `limit` parameter bindings each."""
    spec = WORKLOADS[workload]
    if workload == "job":
        paths = sorted((prepared / "queries").glob("*.sql"), key=lambda p: (int(p.stem[:-1]), p.stem[-1]))
        return [Case(p.stem, p.read_text(encoding="utf-8").strip().rstrip(";"), ((),)) for p in paths]
    result = []
    for query in spec.queries:
        text = template(workload, query, engine)
        files = parameter_files(workload, query, prepared)
        result += [Case(name, text, read_bindings(path, limit)) for name, path in files.items()] \
            or [Case(query, text, ((),))]
    return result


def dataset_of(workload: str) -> str:
    name = WORKLOADS[workload].dataset
    assert name in DATASETS
    return name


def lsqb_expected(sf: str) -> dict[str, int]:
    """LDBC's published LSQB counts for a scale factor."""
    with (SQL_DIR / "lsqb" / "expected.csv").open(encoding="utf-8") as f:
        return {row["query"]: int(row["count"]) for row in csv.DictReader(f) if row["sf"] == sf}
