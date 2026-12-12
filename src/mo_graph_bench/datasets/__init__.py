"""All datasets by name."""
from __future__ import annotations

from ..catalog import Dataset
from . import bi, interactive, job, lsqb

__all__ = ["DATASETS"]

DATASETS: dict[str, Dataset] = {m.DATASET.name: m.DATASET for m in (bi, interactive, lsqb, job)}
