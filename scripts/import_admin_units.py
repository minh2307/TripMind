"""Import pinned approved local HDX GeoJSON + MIT inventory; no network or serving writes."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import zipfile
from pathlib import Path

from pipelines.tripmind_de.admin_import import build_admin_dataset, read_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hdx-zip", type=Path, required=True)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--history", type=Path)
    parser.add_argument("--legacy", type=Path, default=Path("pipelines/data/admin_units_vn_2025.json"))
    parser.add_argument("--output", type=Path, default=Path("pipelines/data/admin_units_vn_2026.json.gz"))
    parser.add_argument("--report", type=Path, default=Path("pipelines/data/admin_geometry_report.json"))
    args = parser.parse_args()
    with zipfile.ZipFile(args.hdx_zip) as archive:
        admin1 = json.loads(archive.read("vnm_admin1.geojson"))["features"]
        admin2 = json.loads(archive.read("vnm_admin2.geojson"))["features"]
    data, report = build_admin_dataset(
        read_json(args.inventory),
        admin1,
        admin2,
        read_json(args.history) if args.history else None,
        read_json(args.legacy),
    )
    data["provenance"] = {
        "geometry": {
            "source_url": "https://data.humdata.org/dataset/cod-ab-vnm",
            "version": "01",
            "valid_from": "2026-02-18",
            "license": "CC-BY-IGO-3.0",
            "sha256": hashlib.sha256(args.hdx_zip.read_bytes()).hexdigest(),
            "attribution": "Cục Đo đạc, Bản đồ và Thông tin địa lý Việt Nam / FAO / OCHA HDX. No endorsement implied.",
        },
        "inventory": {
            "source_url": "https://github.com/thanglequoc/vietnamese-provinces-database/tree/v5.2.0",
            "version": "v5.2.0",
            "effective_from": "2026-09-20",
            "license": "MIT",
            "sha256": hashlib.sha256(args.inventory.read_bytes()).hexdigest(),
        },
        "history": {"version": "v2.4.1", "license": "MIT"},
        "limitations": "Exact name+parent matches only. Missing polygons stay null and appear in admin_geometry_report.json; no fabricated boundaries.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = args.output.with_name(args.output.name + ".tmp")
    with gzip.open(temporary_output, "wt", encoding="utf-8", compresslevel=9) as stream:
        json.dump(data, stream, ensure_ascii=False, separators=(",", ":"))
    temporary_output.replace(args.output)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if not isinstance(v, list)}))


if __name__ == "__main__":
    main()
