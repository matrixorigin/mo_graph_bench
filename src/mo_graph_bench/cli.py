"""Command line: download, prepare, load, run, report, or all of them."""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from .datasets import DATASETS
from .download import download
from .engines import ENGINES
from .load import ensure_loaded, load
from .prepare import prepare
from .report import report
from .run import RunConfig, run_workload
from .workloads import WORKLOADS, dataset_of

logger = logging.getLogger(__name__)


def names(choices: tuple[str, ...]) -> type[str]:
    """An argparse type for a comma-separated subset of `choices`."""
    def parse(text: str) -> list[str]:
        chosen = list(dict.fromkeys(text.split(",")))
        if unknown := [c for c in chosen if c not in choices]:
            raise argparse.ArgumentTypeError(f"unknown {', '.join(unknown)}; choose from {', '.join(choices)}")
        return chosen
    return parse  # type: ignore[return-value]


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="graphbench", description=__doc__)
    commands = p.add_subparsers(dest="command", required=True)
    help_texts = {"download": "fetch and unpack the raw data", "prepare": "write sorted CSV files and parameters",
                  "load": "create and fill the databases", "run": "time the queries",
                  "all": "every step, skipping those already done, then the report"}
    for name, text in help_texts.items():
        c = commands.add_parser(name, help=text, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
        c.add_argument("-w", "--workloads", type=names(tuple(WORKLOADS)), default=",".join(WORKLOADS))
        c.add_argument("--sf", default="10", help="scale factor; JOB has one fixed size")
        c.add_argument("--data", type=Path, default=Path("data"), help="must be readable by the MatrixOne server")
        if name in ("prepare", "all"):
            c.add_argument("--memory-limit", help="DuckDB memory during preparation, e.g. 64GB")
        if name in ("load", "run", "all"):
            c.add_argument("-e", "--engines", type=names(ENGINES), default=",".join(ENGINES))
        if name in ("run", "all"):
            d = RunConfig()
            c.add_argument("--runs", type=int, default=d.runs, help="executions per parameter, the first included")
            c.add_argument("--params", type=int, default=d.params, help="parameters per query")
            c.add_argument("--timeout", type=float, default=d.timeout, help="seconds per execution")
            c.add_argument("--only", default=d.only, help="regular expression on query names")
            c.add_argument("--plans", action="store_true", help="save one profiled plan per query")
            c.add_argument("--out", type=Path, help="default: results/<time>")
    r = commands.add_parser("report", help="compare the result files of one run")
    r.add_argument("out", type=Path)
    return p


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    p = parser()
    args = p.parse_args(argv)
    if args.command == "report":
        return finish(args.out)
    datasets = [DATASETS[d] for d in dict.fromkeys(dataset_of(w) for w in args.workloads)]
    for dataset in datasets:
        try:
            dataset.check_sf(args.sf)
        except ValueError as e:
            p.error(str(e))
    everything = args.command == "all"
    for dataset in datasets:
        if everything or args.command == "download":
            download(dataset, args.sf, args.data)
        if everything or args.command == "prepare":
            prepare(dataset, args.sf, args.data, args.memory_limit)
        if everything or args.command == "load":
            for engine in args.engines:
                (ensure_loaded if everything else load)(engine, dataset, args.sf, args.data)
    if not everything and args.command != "run":
        return 0
    if args.runs < 2 or args.params < 1:
        p.error("--runs must be at least 2 and --params at least 1")
    out = args.out or Path("results") / time.strftime("%Y%m%d-%H%M%S")
    config = RunConfig(args.runs, args.params, args.timeout, args.only, args.plans)
    for workload in args.workloads:
        for engine in args.engines:
            run_workload(workload, engine, args.sf, args.data, out, config)
    return finish(out)


def finish(out: Path) -> int:
    path, failed = report(out)
    logger.info("%s: %s", path, "some checks FAILED" if failed else "all checks passed")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
