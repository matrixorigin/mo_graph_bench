"""Download and unpack a dataset's archives with curl, tar and zstd."""
from __future__ import annotations

import logging
import subprocess
import zipfile
from pathlib import Path

from .catalog import Dataset

logger = logging.getLogger(__name__)


def download(dataset: Dataset, sf: str, data_dir: Path) -> Path:
    """Fetch every archive and unpack it once; returns the raw data directory.

    An interrupted download resumes. Each archive unpacks into its own
    directory, marked complete only after it unpacked without an error.
    """
    raw = data_dir / "raw" / dataset.directory(sf)
    archives = data_dir / "archives"
    archives.mkdir(parents=True, exist_ok=True)
    for url in dataset.urls(sf):
        archive = archives / url.rsplit("/", 1)[1]
        target = raw / archive.name.split(".tar")[0].removesuffix(".zip").removesuffix(".tgz")
        marker = target.with_name(target.name + ".complete")
        if marker.exists():
            logger.info("%s: already unpacked", archive.name)
            continue
        fetch(url, archive)
        target.mkdir(parents=True, exist_ok=True)
        unpack(archive, target)
        marker.touch()
    return raw


def fetch(url: str, archive: Path) -> None:
    if archive.exists():
        logger.info("%s: already downloaded", archive.name)
        return
    logger.info("downloading %s", url)
    partial = archive.with_name(archive.name + ".partial")
    subprocess.run(["curl", "-fL", "--retry", "5", "-C", "-", "-o", str(partial), url], check=True)
    partial.rename(archive)


def unpack(archive: Path, target: Path) -> None:
    logger.info("unpacking %s", archive.name)
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(target)
        return
    compression = ["--use-compress-program=unzstd"] if archive.suffix == ".zst" else ["-z"]
    subprocess.run(["tar", *compression, "-xf", str(archive), "-C", str(target)], check=True)
