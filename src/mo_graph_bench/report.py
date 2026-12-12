"""Check that the engines agree, then tabulate their times."""
from __future__ import annotations

import json
from pathlib import Path
from statistics import geometric_mean, mean, median
from typing import Any

from .engines import ENGINES
from .run import same_rows
from .workloads import lsqb_expected

Entries = list[dict[str, Any]]


def first_ms(entries: Entries) -> float:
    return float(mean(e["seconds"][0] for e in entries)) * 1000


def warm_ms(entries: Entries) -> float:
    """The mean over parameter bindings of each binding's median warm time."""
    return float(mean(median(e["seconds"][1:] or e["seconds"]) for e in entries)) * 1000


def status(entries: Entries | None) -> str:
    """'' when every binding ran, else the first problem."""
    if not entries:
        return "not run"
    if any(e.get("timeout") for e in entries):
        return "timeout"
    if any("error" in e for e in entries):
        return "error"
    return ""


def check_rows(mo: Entries | None, reference: Entries | None, expected: int | None) -> tuple[str, bool]:
    """(verdict, failed) for one case; a timeout is a result, not a failure."""
    problem = status(mo)
    if problem:
        return f"MatrixOne {problem}", problem == "error"
    assert mo is not None
    if expected is not None and mo[0]["rows"] != [[expected]]:
        return f"WRONG: {mo[0]['rows']}, LDBC has {expected}", True
    published = "equal to LDBC's count" if expected is not None else ""
    other = status(reference)
    if other:
        return published or f"unchecked: DuckDB {other}", other == "error"
    assert reference is not None
    if [e["param"] for e in mo] != [e["param"] for e in reference]:
        return "unchecked: different parameters", True
    bad = [e["param"] for e, r in zip(mo, reference, strict=True) if not same_rows(e["rows"], r["rows"])]
    if bad:
        return f"DIFFERENT for {len(bad)} of {len(mo)} parameters, first {bad[0]}", True
    return published or "equal", False


def workload_table(results: dict[str, dict[str, Any]]) -> tuple[list[str], bool]:
    """Markdown lines for one workload and whether any check failed."""
    meta = next(iter(results.values()))
    mo, duck = (results.get(e, {}).get("cases", {}) for e in ENGINES)
    expected = lsqb_expected(meta["scale_factor"]) if meta["workload"] == "lsqb" else {}
    title = meta["workload"] + (f" SF{meta['scale_factor']}" if meta["scale_factor"] else "")
    lines = [f"## {title}", "",
             "| Query | MatrixOne first (ms) | MatrixOne warm (ms) | DuckDB first (ms) | DuckDB warm (ms) "
             "| MatrixOne / DuckDB | Rows |", "|---|---:|---:|---:|---:|---:|---|"]
    failed, ratios = False, []
    for name in [*mo, *(n for n in duck if n not in mo)]:
        verdict, bad = check_rows(mo.get(name), duck.get(name), expected.get(name))
        failed |= bad
        cells = []
        for entries in (mo.get(name), duck.get(name)):
            problem = status(entries)
            cells += [problem or f"{first_ms(entries or []):.1f}", problem or f"{warm_ms(entries or []):.1f}"]
        ratio = "-"
        if not status(mo.get(name)) and not status(duck.get(name)):
            ratios.append(warm_ms(mo[name]) / warm_ms(duck[name]))
            ratio = f"{ratios[-1]:.2f}"
        lines.append(f"| {name} | {' | '.join(cells)} | {ratio} | {verdict} |")
    if ratios:
        lines.append(f"| geometric mean of {len(ratios)} | | | | | {geometric_mean(ratios):.2f} | |")
    return [*lines, ""], failed


def report(out_dir: Path) -> tuple[Path, bool]:
    """Write `report.md` for every result file in a run directory."""
    groups: dict[str, dict[str, dict[str, Any]]] = {}
    for path in sorted(out_dir.glob("*.json")):
        result = json.loads(path.read_text(encoding="utf-8"))
        groups.setdefault(path.stem.rsplit("-", 1)[0], {})[result["engine"]] = result
    if not groups:
        raise FileNotFoundError(f"no results in {out_dir}")
    versions = sorted({f"{r['engine']}: {r['version']}" for g in groups.values() for r in g.values()})
    config = next(iter(next(iter(groups.values())).values()))["config"]
    lines = ["# Graph workload results", "", *(f"- {v}" for v in versions),
             f"- {config['runs']} runs per parameter: the first, then {config['runs'] - 1} warm ones. A query's time "
             f"is the mean over at most {config['params']} parameters of the first run and of the warm median.",
             "- Unaudited. These are measurements on LDBC data, not LDBC benchmark results.", ""]
    failed = False
    for group in groups.values():
        table, bad = workload_table(group)
        lines += table
        failed |= bad
    path = out_dir / "report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path, failed
