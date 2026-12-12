"""The two engines behind one small interface."""
from __future__ import annotations

import logging
import os
import threading
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import duckdb
import pymysql

from .catalog import Dataset, Table

logger = logging.getLogger(__name__)
Row = tuple[Any, ...]


class QueryTimeout(Exception):
    """The query ran longer than the configured limit."""


class Engine(ABC):
    """A connection to one prepared database."""

    name: str

    @abstractmethod
    def run(self, sql: str) -> list[Row]:
        """Execute one statement and fetch every row."""

    @abstractmethod
    def version(self) -> str: ...

    @abstractmethod
    def load_table(self, table: Table, path: Path) -> None: ...

    @abstractmethod
    def finish_load(self, dataset: Dataset) -> None:
        """Make the data durable and collect optimizer statistics."""

    def refresh_statistics(self, dataset: Dataset) -> None:  # noqa: B027
        """Called before reusing a database, which may follow a server restart."""

    @abstractmethod
    def set_timeout(self, seconds: float) -> None: ...

    @abstractmethod
    def quote(self, value: str) -> str:
        """A string literal in this engine's dialect."""

    @abstractmethod
    def explain(self, sql: str) -> str:
        """Execute the query and return its profiled plan."""

    @abstractmethod
    def close(self) -> None: ...


class MatrixOne(Engine):
    """MatrixOne over the MySQL protocol, configured by MO_HOST/PORT/USER/PASSWORD."""

    name = "mo"

    def __init__(self, database: str, create: bool = False) -> None:
        self.database = database
        self.connection = pymysql.connect(
            host=os.getenv("MO_HOST", "127.0.0.1"), port=int(os.getenv("MO_PORT", "6001")),
            user=os.getenv("MO_USER", "root"), password=os.getenv("MO_PASSWORD", "111"),
            autocommit=True, charset="utf8mb4")
        if create:
            # Fails if it exists: never overwrite. The default collation ignores case in LIKE, ORDER BY and
            # MIN, which changes join sizes in JOB and differs from every published baseline.
            self.run(f"create database {database} default character set utf8mb4 collate utf8mb4_bin")
        self.run(f"use {database}")
        self.run("set group_concat_max_len = 1048576")  # IC1 and IC12 must not truncate

    def run(self, sql: str) -> list[Row]:
        try:
            with self.connection.cursor() as cursor:
                cursor.execute(sql)
                return list(cursor.fetchall())
        except pymysql.MySQLError as e:
            if "max_execution_time" in str(e) or "maximum statement execution time" in str(e):
                raise QueryTimeout(str(e)) from e
            raise

    def version(self) -> str:
        commit = self.run("select git_version()")[0][0]
        return f"{self.run('select version()')[0][0]} {commit}"

    def load_table(self, table: Table, path: Path) -> None:
        self.run(table.ddl(primary_key=True))
        self.run(f"load data infile {self.quote(str(path.resolve()))} into table {table.name} "
                 "fields terminated by '|' enclosed by '\"' escaped by '' lines terminated by '\\n'")

    def finish_load(self, dataset: Dataset) -> None:
        for table in dataset.tables:
            self.run(f"select mo_ctl('dn', 'flush', '{self.database}.{table.name.lower()}')")
        self.refresh_statistics(dataset)

    def refresh_statistics(self, dataset: Dataset) -> None:
        for table in dataset.tables:
            self.run(f"analyze table {table.name}({', '.join(c.name for c in table.columns)})")

    def set_timeout(self, seconds: float) -> None:
        self.run(f"set max_execution_time = {int(seconds * 1000)}")

    def quote(self, value: str) -> str:
        return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"

    def explain(self, sql: str) -> str:
        return "\n".join(str(row[0]) for row in self.run("explain analyze " + sql))

    def close(self) -> None:
        self.connection.close()


class DuckDB(Engine):
    """DuckDB on a database file: the reference for rows and a relational baseline."""

    name = "duckdb"

    def __init__(self, path: Path, create: bool = False) -> None:
        if create == path.exists():
            raise FileExistsError(f"{path} exists") if create else FileNotFoundError(f"{path}: load it first")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = duckdb.connect(str(path), read_only=not create)
        self.timeout = 0.0
        if threads := os.getenv("DUCKDB_THREADS"):
            self.run(f"set threads = {int(threads)}")
        if memory := os.getenv("DUCKDB_MEMORY_LIMIT"):
            self.run(f"set memory_limit = {self.quote(memory)}")

    def run(self, sql: str) -> list[Row]:
        timer = threading.Timer(self.timeout, self.connection.interrupt) if self.timeout else None
        started = time.monotonic()
        if timer:
            timer.start()
        try:
            return self.connection.execute(sql).fetchall()
        except duckdb.InterruptException as e:
            if self.timeout and time.monotonic() - started >= self.timeout:
                raise QueryTimeout(f"interrupted after {self.timeout} s") from e
            raise KeyboardInterrupt from e
        finally:
            if timer:
                timer.cancel()

    def version(self) -> str:
        return duckdb.__version__

    def load_table(self, table: Table, path: Path) -> None:
        # No primary key: DuckDB would build an ART index for it, and the file is already sorted.
        self.run(table.ddl(primary_key=False))
        self.run(f"copy {table.name} from {self.quote(str(path.resolve()))} "
                 "(format csv, delimiter '|', header false, quote '\"', escape '\"', nullstr '\\N', auto_detect false)")

    def finish_load(self, dataset: Dataset) -> None:
        self.run("checkpoint")
        self.run("analyze")

    def set_timeout(self, seconds: float) -> None:
        self.timeout = seconds

    def quote(self, value: str) -> str:
        return "'" + value.replace("'", "''") + "'"

    def explain(self, sql: str) -> str:
        return "\n".join(str(row[1]) for row in self.run("explain analyze " + sql))

    def close(self) -> None:
        self.connection.close()


ENGINES = ("mo", "duckdb")


def connect(engine: str, dataset: Dataset, sf: str, data_dir: Path, create: bool = False) -> Engine:
    """Open a dataset's database; `create` makes a new one and refuses to replace."""
    database = dataset.database(sf)
    if engine == "mo":
        return MatrixOne(database, create)
    if engine == "duckdb":
        return DuckDB(data_dir / "duckdb" / f"{database}.duckdb", create)
    raise ValueError(f"unknown engine {engine}; choose from {', '.join(ENGINES)}")


def exists(engine: str, dataset: Dataset, sf: str, data_dir: Path) -> bool:
    """Whether the dataset's database exists, complete or not."""
    database = dataset.database(sf)
    if engine == "duckdb":
        return (data_dir / "duckdb" / f"{database}.duckdb").exists()
    server = MatrixOne("mo_catalog")
    try:
        return bool(server.run(f"select 1 from mo_catalog.mo_database where datname = {server.quote(database)}"))
    finally:
        server.close()
