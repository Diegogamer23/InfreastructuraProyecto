import copy
from datetime import date
from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from migration_audit import compare_rows, normalize_source


class MigrationAuditTests(unittest.TestCase):
    def setUp(self):
        self.rows = {"cards": [{"userId": "synthetic-a", "cardId": "card-a", "currentBalance": Decimal("12.30")}],
                     "budgets": [], "transactions": []}

    def test_changed_value_fails_even_with_identical_counts_and_keys(self):
        target = copy.deepcopy(self.rows)
        target["cards"][0]["currentBalance"] = Decimal("12.31")
        result = compare_rows(self.rows, target)
        self.assertFalse(result["verified"])
        self.assertEqual(result["valueMismatches"]["cards"], 1)
        self.assertNotIn("synthetic-a", str(result))

    def test_swapped_user_key_fails(self):
        target = copy.deepcopy(self.rows)
        target["cards"][0]["userId"] = "synthetic-b"
        result = compare_rows(self.rows, target)
        self.assertFalse(result["verified"])
        self.assertEqual(result["keyMismatches"]["cards"], {"missing": 1, "extra": 1})

    def test_stale_extra_rows_prevent_successful_rollback(self):
        target = copy.deepcopy(self.rows)
        target["cards"].append({"userId": "synthetic-a", "cardId": "stale"})
        self.assertFalse(compare_rows(self.rows, target)["verified"])

    def test_dates_nulls_and_decimal_strings_roundtrip(self):
        target = copy.deepcopy(self.rows)
        target["cards"][0].update(currentBalance="12.30", creditLimit=None)
        self.assertTrue(compare_rows(self.rows, target)["verified"])

    def test_unknown_data_is_not_silently_lost(self):
        self.rows["cards"][0]["unmapped"] = "must-preserve"
        with self.assertRaises(ValueError):
            normalize_source(self.rows, "2026-12-03T00:00:00Z")

    def test_budget_relation_uses_user_month_category_and_excludes_income(self):
        self.rows["budgets"] = [{"userId": "synthetic-a", "budgetKey": "2026-12#comida", "month": "2026-12", "category": "comida", "limitAmount": 100}]
        for user, kind, month in [("synthetic-a", "expense", 12), ("synthetic-b", "expense", 12), ("synthetic-a", "income", 12), ("synthetic-a", "expense", 11)]:
            self.rows["transactions"].append({"userId": user, "transactionId": str(len(self.rows["transactions"])), "type": kind, "date": date(2026, month, 1), "category": "Comida", "amount": 10})
        result = normalize_source(self.rows, "2026-12-03T00:00:00Z")
        self.assertEqual(result["transactions"][0]["budgetKey"], "2026-12#comida")
        self.assertTrue(all("budgetKey" not in row for row in result["transactions"][1:]))


if __name__ == "__main__":
    unittest.main()
