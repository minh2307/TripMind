#!/usr/bin/env python3
"""Install signed DuckDB 1.1.3 extensions from the official HTTPS repository.

Requires curl for the initial httpfs bootstrap (DuckDB's HTTPS installer itself
needs httpfs). Run with the same DUCKDB_EXTENSION_DIRECTORY as the pipeline.
"""

from __future__ import annotations

import argparse
import gzip
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> None:
    from pipelines.tripmind_de.duckdb_spatial import DUCKDB_VERSION, EXTENSIONS

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default=os.getenv("DUCKDB_EXTENSION_DIRECTORY"))
    args = parser.parse_args()
    if duckdb.__version__ != DUCKDB_VERSION:
        parser.error(f"DuckDB {DUCKDB_VERSION} is required")
    config = {"threads": "2", "autoinstall_known_extensions": "false", "autoload_known_extensions": "false"}
    if args.directory:
        config["extension_directory"] = args.directory
    with duckdb.connect(config=config) as connection:
        platform = connection.execute("PRAGMA platform").fetchone()[0]
        for extension in EXTENSIONS:
            installed = connection.execute(
                "SELECT installed FROM duckdb_extensions() WHERE extension_name = ?", [extension]
            ).fetchone()[0]
            if not installed:
                url = f"https://extensions.duckdb.org/v{DUCKDB_VERSION}/{platform}/{extension}.duckdb_extension.gz"
                with tempfile.TemporaryDirectory(prefix="tripmind-duckdb-") as directory:
                    archive = Path(directory) / f"{extension}.gz"
                    binary = Path(directory) / f"{extension}.duckdb_extension"
                    subprocess.run(
                        [
                            "curl",
                            "--fail",
                            "--location",
                            "--silent",
                            "--show-error",
                            "--proto",
                            "=https",
                            "--connect-timeout",
                            "15",
                            "--max-time",
                            "120",
                            url,
                            "--output",
                            str(archive),
                        ],
                        check=True,
                    )
                    with gzip.open(archive, "rb") as source, binary.open("wb") as target:
                        shutil.copyfileobj(source, target)
                    connection.install_extension(str(binary))
            # DuckDB verifies the official binary signature/ABI when loading.
            connection.load_extension(extension)
            print(f"Loaded {extension} for DuckDB {DUCKDB_VERSION}")


if __name__ == "__main__":
    main()
