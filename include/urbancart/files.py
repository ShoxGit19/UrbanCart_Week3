"""T1-T2: find the POS files of a business day and decide whether enough stores have arrived."""
from __future__ import annotations

import csv
import datetime as dt
import re
from pathlib import Path


def list_sales_files(landing_dir, business_date: dt.date) -> dict[str, Path]:
    """T1. {store_id: path} of the files that count for this business day (DATASET.md §2)."""
    day_dir = Path(landing_dir) / "sales" / business_date.isoformat()
    if not day_dir.is_dir():
        return {}

    selected = {}
    versions = {}
    for path in sorted(day_dir.iterdir()):
        match = re.fullmatch(r"([A-Z0-9]+)(?:_v([1-9][0-9]*))?\.csv", path.name, re.IGNORECASE)
        if match is None or not path.is_file() or path.stat().st_size == 0:
            continue

        store_id = match.group(1).upper()
        version = int(match.group(2) or 1)
        if version > versions.get(store_id, 0):
            selected[store_id] = path
            versions[store_id] = version

    return selected


def expected_stores(landing_dir, business_date: dt.date) -> list[str]:
    """T2. Sorted ids of the stores that are open on this business day (landing/stores.csv)."""
    expected = []
    with open(Path(landing_dir) / "stores.csv", newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            opened_on = dt.date.fromisoformat(row["opened_on"])
            closed_on = dt.date.fromisoformat(row["closed_on"]) if row["closed_on"] else None
            if opened_on <= business_date and (closed_on is None or business_date < closed_on):
                expected.append(row["store_id"].upper())

    return sorted(expected)


def sales_ready(landing_dir, business_date: dt.date, min_share: float) -> bool:
    """T2. True when files from at least `min_share` of the expected stores have arrived."""
    expected = set(expected_stores(landing_dir, business_date))
    if not expected:
        return True

    available = set(list_sales_files(landing_dir, business_date))
    return len(expected & available) / len(expected) >= min_share
