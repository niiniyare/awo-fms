import frappe
import unittest
from frappe.utils import today, add_days


class TestShift(unittest.TestCase):
    def setUp(self):
        self.company = frappe.db.get_value("Company", {}, "name")

    def _make_shift(self, **kwargs):
        defaults = {
            "doctype": "Shift",
            "shift_date": today(),
            "shift_label": "1_day",
            "shift_number": 1,
            "company": self.company,
            "shift_status": "Open",
        }
        defaults.update(kwargs)
        return frappe.get_doc(defaults)

    def test_shift_date_not_in_past(self):
        doc = self._make_shift(shift_date=add_days(today(), -1))
        self.assertRaises(frappe.ValidationError, doc.insert)

    def test_shift_number_out_of_range(self):
        doc = self._make_shift(shift_number=5)
        self.assertRaises(frappe.ValidationError, doc.insert)

    def test_shift_number_valid(self):
        for n in [1, 2, 3]:
            doc = self._make_shift(shift_number=n)
            doc.insert()
            doc.delete()

    def test_attendants_required_on_ready_to_close(self):
        doc = self._make_shift(shift_status="Ready to Close")
        self.assertRaises(frappe.ValidationError, doc.insert)

    def test_opened_by_set_on_insert(self):
        doc = self._make_shift()
        doc.insert()
        self.assertEqual(doc.opened_by, frappe.session.user)
        doc.delete()

    def tearDown(self):
        frappe.db.rollback()
