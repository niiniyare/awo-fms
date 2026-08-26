import time
import unittest
from unittest.mock import patch, MagicMock
import frappe
from frappe.utils import flt


class TestRevenueCalculation(unittest.TestCase):
    def test_totals_correctly(self):
        from fms.fms.api.dashboard import _get_today_revenue
        rows = [
            {"product": "Diesel", "total_qty": 250.5, "total_amount": 56727.87},
            {"product": "Unleaded", "total_qty": 175.0, "total_amount": 37486.75},
        ]
        with patch("fms.fms.api.dashboard._fetch_revenue_rows", return_value=rows):
            result = _get_today_revenue("Test Station")
        self.assertAlmostEqual(result["total"], 94214.62, places=1)
        self.assertEqual(len(result["products"]), 2)

    def test_empty_returns_zero(self):
        from fms.fms.api.dashboard import _get_today_revenue
        with patch("fms.fms.api.dashboard._fetch_revenue_rows", return_value=[]):
            result = _get_today_revenue("Test Station")
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["products"], [])


class TestHourlyTrend(unittest.TestCase):
    def test_shape(self):
        from fms.fms.api.dashboard import _get_hourly_trend
        rows = [
            {"hour": 6, "amount": 5000.0},
            {"hour": 7, "amount": 8000.0},
            {"hour": 8, "amount": 12000.0},
        ]
        with patch("fms.fms.api.dashboard._fetch_hourly_rows", return_value=rows):
            result = _get_hourly_trend("Test Station")
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0]["hour"], 6)
        self.assertAlmostEqual(result[2]["amount"], 12000.0)


class TestTopAttendants(unittest.TestCase):
    def test_sorted_by_sales(self):
        from fms.fms.api.dashboard import _get_top_attendants
        rows = [
            {"attendant": "EMP-001", "employee_name": "Ali", "total_sales": 50000.0, "transactions": 20},
            {"attendant": "EMP-002", "employee_name": "Bob", "total_sales": 30000.0, "transactions": 12},
        ]
        with patch("fms.fms.api.dashboard._fetch_top_attendant_rows", return_value=rows):
            result = _get_top_attendants("Test Station")
        self.assertEqual(result[0]["name"], "Ali")
        self.assertGreater(result[0]["sales"], result[1]["sales"])


class TestAttendantStatus(unittest.TestCase):
    def test_counts(self):
        from fms.fms.api.dashboard import _get_attendant_status
        with patch("fms.fms.api.dashboard._fetch_shift_for_company", return_value="SHIFT-001"), \
             patch("fms.fms.api.dashboard._fetch_attendant_count", return_value=4), \
             patch("fms.fms.api.dashboard._fetch_reconciled_count", return_value=3):
            result = _get_attendant_status("Test Station")
        self.assertEqual(result["total"], 4)
        self.assertEqual(result["reconciled"], 3)

    def test_no_shift(self):
        from fms.fms.api.dashboard import _get_attendant_status
        with patch("fms.fms.api.dashboard._fetch_shift_for_company", return_value=None):
            result = _get_attendant_status("Test Station")
        self.assertEqual(result["total"], 0)


class TestDashboardPerformance(unittest.TestCase):
    def test_load_under_2s(self):
        from fms.fms.api.dashboard import _get_today_revenue
        with patch("fms.fms.api.dashboard._fetch_revenue_rows", return_value=[]):
            start = time.time()
            for _ in range(100):
                _get_today_revenue("Test Station")
            elapsed = time.time() - start
        self.assertLess(elapsed / 100, 2.0)
