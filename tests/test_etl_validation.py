import hashlib
import json
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from etl.audit import Audit
from etl.contracts import TABLES
from etl.extract import read_csv
from etl.validate import check_relationships, check_warnings, transform
from tests.fixtures import rows, write_fixture


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.raw = self.root / "raw"
        write_fixture(self.raw)
        self.audit = Audit(self.root / "reports")

    def tearDown(self):
        if not self.audit.events.closed:
            self.audit.finish("validation_failed" if self.audit.has_errors else "success")
        self.temp.cleanup()

    def prepare(self):
        frames = {}
        for spec in TABLES:
            source = read_csv(spec, self.raw, self.audit)
            if source is not None:
                frames[spec.name] = transform(spec, source, self.audit)
        check_relationships(frames, self.audit)
        check_warnings(frames, self.audit)
        self.audit.validation_counts()
        return frames

    def change(self, table, column, value):
        data = rows()
        data[table][0][column] = value
        write_fixture(self.raw, data)

    def assert_rule(self, rule):
        self.assertTrue(self.audit.has_errors)
        self.assertTrue(any(key.endswith(":" + rule) for key in self.audit.rules), self.audit.rules)

    def test_lossless_types_and_expected_nulls(self):
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.raw.glob("*.csv")}
        frames = self.prepare()
        self.assertFalse(self.audit.has_errors)
        self.assertEqual(frames["customers"].iloc[0].customer_zip_code_prefix, "01234")
        self.assertEqual(frames["order_items"].iloc[0].price, Decimal("12.34"))
        self.assertIsInstance(frames["order_items"].iloc[0].price, Decimal)
        self.assertIsInstance(frames["orders"].iloc[0].order_purchase_timestamp, datetime)
        self.assertIsNone(frames["orders"].iloc[1].order_delivered_customer_date)
        self.assertEqual(frames["products"].iloc[0].product_name_lenght, 10)
        self.assertEqual(frames["order_reviews"].iloc[0].review_comment_title, "NA")
        self.assertIn("\n", frames["order_reviews"].iloc[0].review_comment_message)
        self.assertEqual(before, {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.raw.glob("*.csv")})

    def test_review_id_alone_may_repeat(self):
        frames = self.prepare()
        self.assertEqual(frames["order_reviews"].review_id.nunique(), 1)
        self.assertFalse(self.audit.has_errors)

    def test_money_cannot_be_silently_rounded(self):
        self.change("order_items", "price", "12.345")
        self.prepare()
        self.assert_rule("money_requires_rounding")

    def test_non_finite_money_rejected(self):
        self.change("order_items", "price", "NaN")
        self.prepare()
        self.assert_rule("non_finite_number")

    def test_fractional_integer_rejected(self):
        self.change("products", "product_weight_g", "1.5")
        self.prepare()
        self.assert_rule("integer_required")

    def test_invalid_calendar_date(self):
        self.change("orders", "order_purchase_timestamp", "2018-02-30 12:00:00")
        self.prepare()
        self.assert_rule("invalid_calendar_date")

    def test_timezone_not_silently_removed(self):
        self.change("orders", "order_purchase_timestamp", "2018-01-01 12:00:00+03:00")
        self.prepare()
        self.assert_rule("invalid_date_format")

    def test_required_value_missing(self):
        self.change("orders", "order_purchase_timestamp", "")
        self.prepare()
        self.assert_rule("required_value_missing")

    def test_duplicate_rows_not_dropped(self):
        data = rows()
        data["order_items"].append(data["order_items"][0].copy())
        write_fixture(self.raw, data)
        frames = self.prepare()
        self.assert_rule("duplicate_key")
        self.assertEqual(len(frames["order_items"]), 3)
        self.assertEqual(self.audit.data["tables"]["order_items"]["rejected"], 2)

    def test_normalized_key_collision(self):
        data = rows()
        data["order_items"][1]["order_item_id"] = "1.0"
        write_fixture(self.raw, data)
        self.prepare()
        self.assert_rule("duplicate_key")

    def test_orphan_reference(self):
        self.change("order_items", "product_id", "0" * 32)
        self.prepare()
        self.assert_rule("orphan_foreign_key")

    def test_missing_file_is_fatal(self):
        (self.raw / "olist_products_dataset.csv").unlink()
        self.prepare()
        self.assert_rule("file_read_error")

    def test_extra_field_in_record_is_rejected(self):
        path = self.raw / "olist_customers_dataset.csv"
        with path.open("a", encoding="utf-8") as stream:
            stream.write("a,b,c,d,e,extra\n")
        self.prepare()
        self.assert_rule("ragged_record")

    def test_duplicate_header_is_rejected(self):
        path = self.raw / "olist_customers_dataset.csv"
        content = path.read_text().replace("customer_unique_id", "customer_id", 1)
        path.write_text(content)
        self.prepare()
        self.assert_rule("header_mismatch")

    def test_nul_byte_rejected(self):
        path = self.raw / "olist_customers_dataset.csv"
        path.write_bytes(path.read_bytes() + b"\x00")
        self.prepare()
        self.assert_rule("nul_byte")

    def test_issues_have_record_numbers_without_row_text(self):
        self.change("orders", "order_purchase_timestamp", "secret-looking-invalid-date")
        self.prepare()
        self.audit.finish("validation_failed")
        content = (self.audit.directory / "issues.jsonl").read_text()
        self.assertNotIn("secret-looking-invalid-date", content)
        issues = [json.loads(line) for line in content.splitlines()]
        self.assertTrue(any(issue["source_records"] == [2] for issue in issues if issue["level"] == "error"))


if __name__ == "__main__":
    unittest.main()
