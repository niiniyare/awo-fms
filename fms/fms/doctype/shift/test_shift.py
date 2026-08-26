import unittest
from unittest.mock import patch, MagicMock
import frappe
from frappe.utils import today, add_days


def _make_shift_doc(**kwargs):
    from fms.fms.doctype.shift.shift import Shift
    doc = Shift.__new__(Shift)
    doc.name = "SHIFT-TEST-001"
    doc.shift_date = today()
    doc.shift_label = "1_day"
    doc.shift_number = 1
    doc.company = "_Test Company"
    doc.shift_status = "Open"
    doc.attendants = []
    for k, v in kwargs.items():
        setattr(doc, k, v)
    return doc


class TestShiftValidation(unittest.TestCase):
    @patch("fms.fms.doctype.shift.shift.frappe.db.exists", return_value=True)
    @patch("fms.fms.doctype.shift.shift.frappe.db.get_value", return_value=None)
    def test_shift_date_not_in_past(self, *_):
        doc = _make_shift_doc(shift_date=add_days(today(), -1))
        self.assertRaises(frappe.ValidationError, doc._validate_shift_date)

    @patch("fms.fms.doctype.shift.shift.frappe.db.exists", return_value=True)
    @patch("fms.fms.doctype.shift.shift.frappe.db.get_value", return_value=None)
    def test_shift_number_out_of_range(self, *_):
        doc = _make_shift_doc(shift_number=5)
        self.assertRaises(frappe.ValidationError, doc._validate_shift_number)

    @patch("fms.fms.doctype.shift.shift.frappe.db.exists", return_value=True)
    @patch("fms.fms.doctype.shift.shift.frappe.db.get_value", return_value=None)
    def test_shift_number_valid(self, *_):
        for n in [1, 2, 3]:
            doc = _make_shift_doc(shift_number=n)
            doc._validate_shift_number()  # no exception

    @patch("fms.fms.doctype.shift.shift.frappe.db.exists", return_value=True)
    @patch("fms.fms.doctype.shift.shift.frappe.db.get_value", return_value=None)
    def test_attendants_required_on_ready_to_close(self, *_):
        doc = _make_shift_doc(shift_status="Ready to Close", attendants=[])
        self.assertRaises(frappe.ValidationError, doc._validate_attendants)

    @patch("fms.fms.doctype.shift.shift.frappe.db.exists", return_value=False)
    def test_company_not_exist_raises(self, _):
        doc = _make_shift_doc()
        self.assertRaises(frappe.ValidationError, doc._validate_company)
