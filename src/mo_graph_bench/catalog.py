"""Table and dataset descriptions, shared by preparation, loading and checks."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import duckdb

Connection = duckdb.DuckDBPyConnection
NUMERIC_TYPES = ("bigint", "int")
TIME_TYPES = ("datetime(3)", "date")


@dataclass(frozen=True)
class Column:
    """One column; `sql_type` is valid in both MatrixOne and DuckDB."""

    name: str
    sql_type: str
    nullable: bool = False


@dataclass(frozen=True)
class Table:
    """One benchmark table.

    `source` is a DuckDB SELECT over the raw data that yields the columns in
    order. `key` is the MatrixOne primary key. Files are sorted by it, so both
    engines store the rows in the same order.
    """

    name: str
    columns: tuple[Column, ...]
    key: tuple[str, ...]
    source: str

    def ddl(self, primary_key: bool) -> str:
        parts = [f"{c.name} {c.sql_type}{'' if c.nullable else ' not null'}" for c in self.columns]
        if primary_key and self.key:
            parts.append(f"primary key ({', '.join(self.key)})")
        return f"create table {self.name} ({', '.join(parts)})"

    def fingerprint_sql(self) -> str:
        """A row count plus one order-independent check per column.

        It catches shifted columns, lost NULLs, truncated strings and wrong
        time zones, which a row count alone would miss.
        """
        checks = ["count(*)"]
        for c in self.columns:
            if c.sql_type in NUMERIC_TYPES:
                checks.append(f"sum({c.name} % 1000003)")
            elif c.sql_type in TIME_TYPES:
                checks += [f"min({c.name})", f"max({c.name})"]
            else:
                checks.append(f"sum(char_length({c.name}))")
            if c.nullable:
                checks.append(f"count({c.name})")
        return f"select {', '.join(checks)} from {self.name}"


@dataclass(frozen=True)
class Dataset:
    """A data source: what to download, how to prepare it, what to load."""

    name: str
    scale_factors: tuple[str, ...]  # empty when the data has one fixed size
    tables: tuple[Table, ...]
    urls: Callable[[str], tuple[str, ...]]
    setup: Callable[[Connection, Path, str], None]  # creates what Table.source reads
    write_params: Callable[[Connection, Path, Path, str], None]  # (con, raw, out, sf)
    views: tuple[str, ...] = ()

    def database(self, sf: str) -> str:
        return f"gb_{self.name}" + (f"_sf{sf.replace('.', '_')}" if self.scale_factors else "")

    def directory(self, sf: str) -> str:
        return self.name + (f"-sf{sf}" if self.scale_factors else "")

    def check_sf(self, sf: str) -> None:
        if self.scale_factors and sf not in self.scale_factors:
            raise ValueError(f"{self.name} has no SF{sf}; choose from {', '.join(self.scale_factors)}")


def columns(spec: str) -> tuple[Column, ...]:
    """Parse "name type, name type null, ..." (no commas inside types)."""
    result = []
    for item in spec.split(","):
        name, sql_type, *rest = item.split()
        result.append(Column(name, sql_type, rest == ["null"]))
    return tuple(result)


def no_params(con: Connection, raw: Path, out: Path, sf: str) -> None:
    """For workloads whose queries take no parameters."""


def find_one(root: Path, pattern: str) -> Path:
    """The only path under `root` matching `pattern`."""
    found = sorted(p for p in root.rglob(pattern) if not any(part.startswith("__MACOSX") for part in p.parts))
    if len(found) != 1:
        raise FileNotFoundError(f"expected one {pattern} under {root}, found {len(found)}")
    return found[0]
