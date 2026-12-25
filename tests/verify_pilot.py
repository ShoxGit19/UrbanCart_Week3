"""Read-only reconciliation of the 14 pilot days after Airflow catchup.

PowerShell: Get-Content -Raw tests/verify_pilot.py | docker compose exec -T airflow python -
"""
import json
import os
from collections import Counter
from contextlib import closing
from datetime import date
from pathlib import Path

import psycopg2

from urbancart import files, transform


def verify_day(cur, landing, reports, catalog, day):
    expected = files.expected_stores(landing, day)
    paths = files.list_sales_files(landing, day)
    batches = {
        store: transform.read_sales_file(paths[store], day, catalog)
        for store in expected if store in paths
    }
    cur.execute(
        """SELECT store_id, file_name, rows_read, rows_loaded, rows_rejected, duplicates
           FROM urbancart.load_audit WHERE business_date = %s ORDER BY store_id""", (day,)
    )
    assert cur.fetchall() == [
        (s, b.file_name, b.rows_read, len(b.rows), len(b.rejects), b.duplicates)
        for s, b in batches.items()
    ], (day, "audit")

    cur.execute(
        """SELECT store_id, file_name, line_number, reason FROM urbancart.rejects
           WHERE business_date = %s ORDER BY store_id, line_number""", (day,)
    )
    rejects = [(s, b.file_name, n, reason) for s, b in batches.items() for n, reason in b.rejects]
    assert cur.fetchall() == rejects, (day, "rejects")

    cur.execute(
        """SELECT store_id, receipt_id, line_no, sold_at, sku, qty, unit_price,
                  discount, amount, payment
           FROM urbancart.sales_lines WHERE business_date = %s""", (day,)
    )
    fields = ("receipt_id", "line_no", "sold_at", "sku", "qty", "unit_price",
              "discount", "amount", "payment")
    lines = [(s, *(r[k] for k in fields)) for s, b in batches.items() for r in b.rows]
    assert sorted(cur.fetchall()) == sorted(lines), (day, "sales lines")

    cur.execute(
        """SELECT store_id, receipts, items, gross_amount, refunds_amount, net_amount
           FROM urbancart.daily_store_sales WHERE business_date = %s ORDER BY store_id""", (day,)
    )
    mart = cur.fetchall()
    report = reports / f"{day}.json"
    if day == date(2026, 12, 7):
        assert not mart and not report.exists(), (day, "failed day was published")
        print(day, "quality gate blocked publication")
        return

    totals = []
    for store, batch in batches.items():
        sales = [r for r in batch.rows if r["qty"] > 0]
        gross = sum(r["amount"] for r in sales)
        refunds = -sum(r["amount"] for r in batch.rows if r["qty"] < 0)
        totals.append((store, len({r["receipt_id"] for r in sales}),
                       sum(r["qty"] for r in sales), gross, refunds, gross - refunds))
    assert mart == totals, (day, "mart")
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data == {
        "business_date": day.isoformat(),
        "expected_stores": expected,
        "loaded_stores": sorted(batches),
        "missing_stores": sorted(set(expected) - batches.keys()),
        "ignored_files": sorted(p.name for s, p in paths.items() if s not in expected),
        "rows_loaded": len(lines),
        "rows_rejected": len(rejects),
        "duplicates": sum(b.duplicates for b in batches.values()),
        "rejects_by_reason": dict(Counter(row[-1] for row in rejects)),
        "net_amount": format(sum(row[-1] for row in totals), ".2f"),
    }, (day, "report")
    print(day, len(mart), "stores,", len(lines), "lines,", data["net_amount"], "UZS")


if __name__ == "__main__":
    landing = Path("/opt/airflow/data/landing")
    reports = Path("/opt/airflow/reports")
    catalog = transform.load_catalog(landing)
    with closing(psycopg2.connect(os.environ["AIRFLOW_CONN_URBANCART_DW"])) as conn:
        conn.set_session(readonly=True)
        with conn.cursor() as cur:
            for number in range(1, 15):
                verify_day(cur, landing, reports, catalog, date(2026, 12, number))
