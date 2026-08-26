import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime, flt


BALANCE_TOLERANCE = 1e-7


class AttendantVarianceLog(Document):
    def validate(self):
        from fms.fms.rbac.access import check_user_access
        if self.company:
            check_user_access(frappe.session.user, self.company, "Attendant Variance Log", "write")
        if flt(self.debit) < 0:
            frappe.throw(_("Debit cannot be negative"))
        if flt(self.credit) < 0:
            frappe.throw(_("Credit cannot be negative"))
        if not self.company:
            self.company = frappe.db.get_value("Shift", self.shift_reference, "company")

    def before_submit(self):
        self.submitted_by = frappe.session.user
        self.submitted_at = now_datetime()
        self.running_balance = self._calculate_running_balance()

    def on_submit(self):
        self._link_je_bidirectional()

    def before_cancel(self):
        frappe.throw(_("Attendant Variance Log cannot be cancelled. Use Amendment to correct."))

    def _calculate_running_balance(self):
        previous = frappe.db.sql("""
            SELECT SUM(debit) as total_debit, SUM(credit) as total_credit
            FROM `tabAttendant Variance Log`
            WHERE attendant = %s
              AND shift_reference = %s
              AND docstatus = 1
            ORDER BY creation ASC
        """, (self.attendant, self.shift_reference), as_dict=True)

        prev_dr = flt(previous[0]["total_debit"]) if previous and previous[0]["total_debit"] else 0
        prev_cr = flt(previous[0]["total_credit"]) if previous and previous[0]["total_credit"] else 0
        return (prev_dr + flt(self.debit)) - (prev_cr + flt(self.credit))

    def _link_je_bidirectional(self):
        if not self.reference:
            return
        try:
            frappe.db.set_value(
                "Journal Entry",
                self.reference,
                "custom_variance_log_reference",
                self.name,
            )
        except Exception:
            pass


def get_attendant_balance(shift_name, attendant):
    result = frappe.db.sql("""
        SELECT SUM(debit) as total_debit, SUM(credit) as total_credit
        FROM `tabAttendant Variance Log`
        WHERE shift_reference = %s
          AND attendant = %s
          AND docstatus = 1
    """, (shift_name, attendant), as_dict=True)
    if not result or (not result[0]["total_debit"] and not result[0]["total_credit"]):
        return 0.0
    return flt(result[0]["total_debit"]) - flt(result[0]["total_credit"])


def create_auto_variance_entry(shift_name, attendant, debit=0, credit=0, reason="Other", description="", reference=None):
    company = frappe.db.get_value("Shift", shift_name, "company")
    doc = frappe.get_doc({
        "doctype": "Attendant Variance Log",
        "shift_reference": shift_name,
        "attendant": attendant,
        "company": company,
        "debit": flt(debit),
        "credit": flt(credit),
        "reason": reason,
        "description": description or reason,
        "reference": reference,
    })
    doc.insert(ignore_permissions=True)
    doc.submit()
    return doc
