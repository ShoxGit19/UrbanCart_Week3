"""T7: the daily report that operations reads every morning."""
from __future__ import annotations

import datetime as dt


def build_report(conn, business_date: dt.date, expected: list[str], files: dict) -> dict:
    """T7. The report dict of DATASET.md §5."""
    with conn, conn.cursor() as cur:
        cur.execute(
            """SELECT store_id, rows_loaded, rows_rejected, duplicates
               FROM urbancart.load_audit
               WHERE business_date = %s
               ORDER BY store_id""",
            (business_date,),
        )
        audit = cur.fetchall()

        cur.execute(
            """SELECT reason, COUNT(*)
               FROM urbancart.rejects
               WHERE business_date = %s
               GROUP BY reason ORDER BY reason""",
            (business_date,),
        )
        rejects_by_reason = dict(cur.fetchall())

        cur.execute(
            """SELECT COALESCE(SUM(net_amount), 0)
               FROM urbancart.daily_store_sales
               WHERE business_date = %s""",
            (business_date,),
        )
        net_amount = cur.fetchone()[0]

    loaded = [row[0] for row in audit]
    expected_ids = set(expected)
    return {
        "business_date": business_date.isoformat(),
        "expected_stores": sorted(expected_ids),
        "loaded_stores": loaded,
        "missing_stores": sorted(expected_ids.difference(loaded)),
        "ignored_files": sorted(path.name for store, path in files.items() if store not in expected_ids),
        "rows_loaded": sum(row[1] for row in audit),
        "rows_rejected": sum(row[2] for row in audit),
        "duplicates": sum(row[3] for row in audit),
        "rejects_by_reason": rejects_by_reason,
        "net_amount": f"{net_amount:.2f}",
    }
