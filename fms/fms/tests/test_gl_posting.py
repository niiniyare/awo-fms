import time
import unittest
from unittest.mock import patch, MagicMock
import frappe
from frappe.utils import today
from fms.fms.gl_posting.shift_gl import (
    post_shift_gl_entry,
    _validate_balance,
    GL_BALANCE_TOLERANCE,
)


def _mock_shift(name="SHIFT-TEST-001"):
    shift = MagicMock()
    shift.name = name
    shift.company = "Test Company"
    shift.shift_date = today()
    shift.shift_batch_number = None
    return shift


class TestGLBalanceValidation(unittest.TestCase):
    def test_balanced_passes(self):
        accounts = [
            {"debit_in_account_currency": 100.0, "credit_in_account_currency": 0},
            {"debit_in_account_currency": 0, "credit_in_account_currency": 100.0},
        ]
        _validate_balance(accounts)

    def test_imbalanced_raises(self):
        accounts = [
            {"debit_in_account_currency": 100.0, "credit_in_account_currency": 0},
            {"debit_in_account_currency": 0, "credit_in_account_currency": 99.0},
        ]
        self.assertRaises(frappe.ValidationError, _validate_balance, accounts)

    def test_tolerance_edge(self):
        accounts = [
            {"debit_in_account_currency": 100.0, "credit_in_account_currency": 0},
            {"debit_in_account_currency": 0, "credit_in_account_currency": 100.0 - GL_BALANCE_TOLERANCE + 0.001},
        ]
        _validate_balance(accounts)


_PATCHES = [
    "fms.fms.gl_posting.shift_gl._fetch_meter_sales",
    "fms.fms.gl_posting.shift_gl._resolve_account",
    "fms.fms.gl_posting.shift_gl._default_cost_center",
    "fms.fms.gl_posting.shift_gl._get_revenue_accounts",
    "fms.fms.gl_posting.shift_gl._create_je",
    "fms.fms.gl_posting.shift_gl.frappe.db.set_value",
]


class TestPostShiftGLEntry(unittest.TestCase):
    def setUp(self):
        self.mocks = {}
        self.patchers = []
        for target in _PATCHES:
            p = patch(target)
            m = p.start()
            self.patchers.append(p)
            self.mocks[target.split(".")[-1]] = m
        self.mocks["_resolve_account"].return_value = "1910 - Cash Clearing"
        self.mocks["_default_cost_center"].return_value = "Main CC"
        self.mocks["_get_revenue_accounts"].return_value = {}

    def tearDown(self):
        for p in self.patchers:
            p.stop()

    def test_no_sales_returns_none(self):
        self.mocks["_fetch_meter_sales"].return_value = []
        result = post_shift_gl_entry(_mock_shift())
        self.assertIsNone(result)
        self.mocks["_create_je"].assert_not_called()

    def test_sales_creates_balanced_je(self):
        self.mocks["_fetch_meter_sales"].return_value = [{"product": "Diesel", "total": 5000.0}]
        self.mocks["_create_je"].return_value = MagicMock(name="JE-001")
        post_shift_gl_entry(_mock_shift())
        self.mocks["_create_je"].assert_called_once()
        accounts = self.mocks["_create_je"].call_args[0][1]
        total_dr = sum(r["debit_in_account_currency"] for r in accounts)
        total_cr = sum(r["credit_in_account_currency"] for r in accounts)
        self.assertAlmostEqual(total_dr, total_cr, places=2)

    def test_multi_product_balance(self):
        self.mocks["_fetch_meter_sales"].return_value = [
            {"product": "Diesel", "total": 3000.0},
            {"product": "Petrol", "total": 2000.0},
        ]
        self.mocks["_create_je"].return_value = MagicMock(name="JE-002")
        post_shift_gl_entry(_mock_shift())
        accounts = self.mocks["_create_je"].call_args[0][1]
        total_dr = sum(r["debit_in_account_currency"] for r in accounts)
        total_cr = sum(r["credit_in_account_currency"] for r in accounts)
        self.assertAlmostEqual(total_dr, total_cr, places=2)
        self.assertAlmostEqual(total_dr, 5000.0, places=2)


class TestGLPostingPerformance(unittest.TestCase):
    def setUp(self):
        self.patchers = []
        self.mocks = {}
        for target in _PATCHES:
            p = patch(target)
            m = p.start()
            self.patchers.append(p)
            self.mocks[target.split(".")[-1]] = m
        self.mocks["_resolve_account"].return_value = "1910 - Cash"
        self.mocks["_default_cost_center"].return_value = "CC"
        self.mocks["_get_revenue_accounts"].return_value = {}
        self.mocks["_create_je"].return_value = MagicMock(name="JE-PERF")

    def tearDown(self):
        for p in self.patchers:
            p.stop()

    def test_1000_products_under_5s(self):
        self.mocks["_fetch_meter_sales"].return_value = [
            {"product": f"Product-{i}", "total": float(i * 10)} for i in range(1, 1001)
        ]
        start = time.time()
        post_shift_gl_entry(_mock_shift("SHIFT-PERF"))
        elapsed = time.time() - start
        self.assertLess(elapsed, 5.0, f"GL posting took {elapsed:.2f}s, expected < 5s")
