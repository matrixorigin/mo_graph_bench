# mo_graph_bench

Graph workload benchmark scripts for MatrixOne, with DuckDB as the reference:
it checks every result and is the relational baseline.

| Workload | Queries | Data | Scales |
|---|---|---|---|
| `bi` | LDBC SNB BI 1–14, 16–18 (22 cases with the a/b variants) | BI initial snapshot | SF1, 3, **10**, 30, **100**, 300 |
| `interactive` | LDBC SNB Interactive v1 IS1–7, IC1–12 | Interactive v1 | SF0.1, 0.3, 1, 3, **10**, 30, **100**, 300 |
| `lsqb` | LSQB Q1–Q9 | LSQB merged-fk | the same |
| `job` | Join Order Benchmark, all 113 | IMDb, May 2013 | one fixed size |
| `path` | k-hop walks (joins and recursive CTE), reachability, connected component, shortest path | the Interactive database | as `interactive` |

SF10 and SF100 are the target scales. Use SF1 or less for debugging only.

## Run

Needs [uv](https://docs.astral.sh/uv/), `curl`, `tar` and `zstd`, and a running
MatrixOne **on the same machine**, because it loads the files with
`LOAD DATA INFILE`.

```sh
export MO_HOST=127.0.0.1 MO_PORT=6001 MO_USER=root MO_PASSWORD=111   # the defaults
uv sync

# Debugging pass at SF1
uv run graphbench all --sf 1 --runs 2 --params 2

# SF10 and SF100, everything
DATA=/nvme/graph-bench ./run_all.sh
```

`graphbench all` downloads, prepares, loads, runs and writes
`results/<time>/report.md`. It skips steps that are already done. It exits with
1 if any query failed or any result was wrong. The steps also exist
separately: `download`, `prepare`, `load`, `run`, `report`. Useful options of `run`:

| Option | Default | Meaning |
|---|---|---|
| `--workloads`, `--engines` | all | comma-separated subsets |
| `--only REGEX` | | query names, e.g. `'^ic-'` |
| `--runs` | 5 | executions per parameter: the first, then warm ones |
| `--params` | 5 | parameters per query, from LDBC's files |
| `--timeout` | 600 | seconds per execution; a timeout is reported, not a failure |
| `--plans` | off | save one `EXPLAIN ANALYZE` per query |

`DUCKDB_THREADS` and `DUCKDB_MEMORY_LIMIT` limit DuckDB. Limit MatrixOne outside
(cgroup, `taskset`) and give both engines the same cores and memory.

A database is never overwritten. To load again, drop it yourself: `gb_bi_sf10`,
`gb_interactive_sf10`, `gb_lsqb_sf10` or `gb_job` in MatrixOne, or the file in
`data/duckdb/`.

### Space at SF100

Compressed downloads are 22 GB (BI), 24 GB (Interactive) and 4 GB (LSQB). On top
come the unpacked files, the prepared CSV files and one database per engine, so
plan for several hundred GB. Once loading is done, `data/raw` and
`data/archives` can be deleted. Set `--memory-limit` if preparation must share
the machine; it spills to disk.

## How results are checked

1. **Loading.** Each table's row count and one checksum per column must equal
   those of the prepared file.
2. **Queries.** Both engines must return the same rows in the same order
   (numbers up to 1e-6 relative).
3. **LSQB** must also equal LDBC's published counts, which exist for SF0.1 to SF300.

## Choices that affect the numbers

- **Collation.** The MatrixOne databases use `utf8mb4_bin`. The default
  collation ignores case in `LIKE`, `ORDER BY` and `MIN`. That makes JOB's
  joins larger than in the published setups and changes several answers.
- **Same SQL.** Both engines run the same text from `sql/`, ported from LDBC's
  reference implementations. The one exception is `ic-7.duckdb.sql` (a date
  function). In JOB two aliases that are reserved words are renamed.
- **Order and indexes.** Rows are loaded in primary key order. MatrixOne has
  the primary key and no secondary index; DuckDB has no index.
- **BI precomputation.** Like LDBC's Umbra implementation, BI4 and BI6 read two
  precomputed tables, and each message stores its root post. `prepare` builds
  them, so load times do not include that work.
- **First run is not a cold run.** Caches may be warm from loading or from
  other queries. For cold numbers, restart the engine and drop the OS cache.
- **Short reads.** LDBC publishes no parameters for IS1–7, because its driver
  derives them from other queries' results. IS1–3 use the IC2 persons; IS4–7
  use a fixed sample of posts that have replies.

## Not covered

- **IC13, IC14, BI15, BI19, BI20.** The last four need weighted shortest
  paths. `path/shortest-path` asks IC13's question with a limit of 8 hops.
- **Updates, concurrency and the LDBC driver**, so there are no official
  throughput or power scores. Results are unaudited and must not be called LDBC
  benchmark results.
- **FinBench**, which has no SQL reference implementation.
- **`GRAPH_TABLE`.** `pkg/tests/graphbench` in the MatrixOne repository compares it with SQL.

## Development

```sh
uv run pytest && uv run ruff check . && uv run mypy
```

Queries in `sql/` derive from [ldbc_snb_bi](https://github.com/ldbc/ldbc_snb_bi),
[ldbc_snb_interactive_v1_impls](https://github.com/ldbc/ldbc_snb_interactive_v1_impls) and
[lsqb](https://github.com/ldbc/lsqb), all Apache-2.0. JOB's queries are
downloaded from [a pinned commit](https://github.com/gregrahn/join-order-benchmark/tree/a39603662e023e449cb2121997a5034df9e02ebf).
