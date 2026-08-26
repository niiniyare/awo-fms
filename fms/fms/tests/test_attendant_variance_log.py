import unittest
from unittest.mock import patch, MagicMock, call
import frappe
from frappe.utils import flt
from fms.fms.doctype.attendant_variance_log.attendant_variance_log import (
    get_attendant_balance,
    BALANCE_TOLERANCE,
)


def _sql_side_effect(query, args=None, as_dict=False):
    if "tabAttendant Variance Log" in query:
        return [{"total_debit": 500.0, "total_credit": 500.0}]
    return []


class TestGetAttendantBalance(unittest.TestCase):
    @patch("fms.fms.doctype.attendant_variance_log.attendant_variance_log.frappe.db.sql")
    def test_zero_balance(self, mock_sql):
        mock_sql.return_value = [{"total_debit": 500.0, "total_credit": 500.0}]
        balance = get_attendant_balance("SHIFT-001", "EMP-001")
        self.assertAlmostEqual(balance, 0.0, places=7)

    @patch("fms.fms.doctype.attendant_variance_log.attendant_variance_log.frappe.db.sql")
    def test_positive_balance(self, mock_sql):
        mock_sql.return_value = [{"total_debit": 1000.0, "total_credit": 800.0}]
        balance = get_attendant_balance("SHIFT-001", "EMP-001")
        self.assertAlmostEqual(balance, 200.0, places=7)

    @patch("fms.fms.doctype.attendant_variance_log.attendant_variance_log.frappe.db.sql")
    def test_negative_balance(self, mock_sql):
        mock_sql.return_value = [{"total_debit": 800.0, "total_credit": 1000.0}]
        balance = get_attendant_balance("SHIFT-001", "EMP-001")
        self.assertAlmostEqual(balance, -200.0, places=7)

    @patch("fms.fms.doctype.attendant_variance_log.attendant_variance_log.frappe.db.sql")
    def test_no_entries_returns_zero(self, mock_sql):
        mock_sql.return_value = [{"total_debit": None, "total_credit": None}]
        balance = get_attendant_balance("SHIFT-001", "EMP-001")
        self.assertAlmostEqual(balance, 0.0, places=7)


class TestShiftCloseGate(unittest.TestCase):
    def _make_shift(self, attendants):
        shift = MagicMock()
        shift.name = "SHIFT-GATE-001"
        shift.attendants = attendants
        return shift

    @patch("fms.fms.doctype.attendant_variance_log.attendant_variance_log.frappe.db.sql")
    def test_gate_passes_zero_balance(self, mock_sql):
        from fms.fms.doctype.shift.shift import Shift
        mock_sql.return_value = [{"total_debit": 500.0, "total_credit": 500.0}]
        shift = Shift.__new__(Shift)
        shift.name = "SHIFT-001"
        row = MagicMock()
        row.attendant = "EMP-001"
        shift.attendants = [row]
        shift._gate_attendant_balances()

    @patch("fms.fms.doctype.attendant_variance_log.attendant_variance_log.frappe.db.sql")
    @patch("fms.fms.doctype.shift.shift.frappe.db.get_value", return_value="John Doe")
    def test_gate_blocks_nonzero_balance(self, mock_name, mock_sql):
        from fms.fms.doctype.shift.shift import Shift
        mock_sql.return_value = [{"total_debit": 1000.0, "total_credit": 800.0}]
        shift = Shift.__new__(Shift)
        shift.name = "SHIFT-001"
        row = MagicMock()
        row.attendant = "EMP-001"
        shift.attendants = [row]
        self.assertRaises(frappe.ValidationError, shift._gate_attendant_balances)

    @patch("fms.fms.doctype.attendant_variance_log.attendant_variance_log.frappe.db.sql")
    def test_gate_passes_within_tolerance(self, mock_sql):
        from fms.fms.doctype.shift.shift import Shift
        tiny = BALANCE_TOLERANCE * 0.5
        mock_sql.return_value = [{"total_debit": 500.0 + tiny, "total_credit": 500.0}]
        shift = Shift.__new__(Shift)
        shift.name = "SHIFT-001"
        row = MagicMock()
        row.attendant = "EMP-001"
        shift.attendants = [row]
        shift._gate_attendant_balances()


class TestRunningBalanceCalculation(unittest.TestCase):
    @patch("fms.fms.doctype.attendant_variance_log.attendant_variance_log.frappe.db.sql")
    def test_running_balance_accumulates(self, mock_sql):
        from fms.fms.doctype.attendant_variance_log.attendant_variance_log import AttendantVarianceLog
        mock_sql.return_value = [{"total_debit": 300.0, "total_credit": 100.0}]
        avl = AttendantVarianceLog.__new__(AttendantVarianceLog)
        avl.attendant = "EMP-001"
        avl.shift_reference = "SHIFT-001"
        avl.debit = 50.0
        avl.credit = 0.0
        balance = avl._calculate_running_balance()
        # prev DR=300, CR=100, current DR=50 → (300+50)-(100+0) = 250
        self.assertAlmostEqual(balance, 250.0, places=7)

    @patch("fms.fms.doctype.attendant_variance_log.attendant_variance_log.frappe.db.sql")
    def test_running_balance_zero_when_equal(self, mock_sql):
        from fms.fms.doctype.attendant_variance_log.attendant_variance_log import AttendantVarianceLog
        mock_sql.return_value = [{"total_debit": 500.0, "total_credit": 450.0}]
        avl = AttendantVarianceLog.__new__(AttendantVarianceLog)
        avl.attendant = "EMP-001"
        avl.shift_reference = "SHIFT-001"
        avl.debit = 0.0
        avl.credit = 50.0
        balance = avl._calculate_running_balance()
        self.assertAlmostEqual(balance, 0.0, places=7)
