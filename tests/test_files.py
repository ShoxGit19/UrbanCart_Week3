"""Focused T1-T2 checks; run with python -m unittest discover -s tests -p test_files.py."""
import datetime as dt
from pathlib import Path
import tempfile
import unittest

from urbancart import files


class SalesFilesTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.landing = Path(self.temp_dir.name)
        self.day = dt.date(2026, 12, 6)
        self.day_dir = self.landing / "sales" / self.day.isoformat()
        self.day_dir.mkdir(parents=True)

    def write_stores(self, rows):
        (self.landing / "stores.csv").write_text(
            "store_id,name,city,opened_on,closed_on\n" + rows, encoding="utf-8"
        )

    def test_versions_uploads_case_and_header_only(self):
        for name in ("s01.csv", "S01_v2.csv", "s01_V10.CSV", "S02.csv"):
            (self.day_dir / name).write_text("receipt_id,line_no\n", encoding="utf-8")
        for name in ("S01_v11.csv", "S03.csv"):
            (self.day_dir / name).touch()
        (self.day_dir / "S04.csv.part").write_text("uploading", encoding="utf-8")
        (self.day_dir / "README.txt").write_text("ignore", encoding="utf-8")
        (self.day_dir / "S05.csv").mkdir()
        found = files.list_sales_files(self.landing, self.day)
        self.assertEqual(set(found), {"S01", "S02"})
        self.assertEqual(found["S01"].name, "s01_V10.CSV")

    def test_missing_day(self):
        self.assertEqual(files.list_sales_files(self.landing, self.day + dt.timedelta(days=1)), {})

    def test_opening_and_closing_boundaries_and_sorting(self):
        self.write_stores(
            "S03,Third,City,2026-12-07,\n"
            "S02,Second,City,2026-12-06,\n"
            "S01,First,City,2020-01-01,\n"
            "S04,Fourth,City,2020-01-01,2026-12-06\n"
        )
        self.assertEqual(files.expected_stores(self.landing, self.day), ["S01", "S02"])

    def test_share_counts_only_expected_stores(self):
        self.write_stores(
            "S01,First,City,2020-01-01,\n"
            "S02,Second,City,2020-01-01,\n"
        )
        for store in ("S01", "S99"):
            (self.day_dir / f"{store}.csv").write_text("receipt_id\n", encoding="utf-8")
        self.assertTrue(files.sales_ready(self.landing, self.day, 0.5))
        self.assertFalse(files.sales_ready(self.landing, self.day, 0.8))
        self.assertFalse(files.sales_ready(self.landing, self.day, 1.0))

    def test_no_expected_stores_is_ready(self):
        self.write_stores("S01,First,City,2027-01-01,\n")
        self.assertTrue(files.sales_ready(self.landing, self.day, 1.0))

    def test_provided_dataset_examples(self):
        landing = Path(__file__).resolve().parents[1] / "data" / "landing"
        found = files.list_sales_files(landing, self.day)
        self.assertEqual(found["S07"].name, "S07_v2.csv")
        self.assertNotIn("S04", found)
        self.assertNotIn("S12", files.expected_stores(landing, dt.date(2026, 12, 3)))
        self.assertIn("S12", files.expected_stores(landing, dt.date(2026, 12, 4)))
        self.assertTrue(files.sales_ready(landing, self.day, 0.8))
        self.assertFalse(files.sales_ready(landing, self.day, 1.0))


if __name__ == "__main__":
    unittest.main()
