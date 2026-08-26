import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime, today, getdate, flt

BALANCE_TOLERANCE = 1e-7


class Shift(Document):
    def validate(self):
        from fms.fms.rbac.access import check_user_access
        check_user_access(frappe.session.user, self.company, "Shift", "write")
        self._validate_shift_date()
        self._validate_shift_number()
        self._validate_company()
        self._validate_attendants()

    def before_submit(self):
        self._calculate_attendant_totals()
        self._gate_attendant_balances()

    def on_submit(self):
        self.closed_by = frappe.session.user
        self.closed_at = now_datetime()
        self.shift_status = "Closed"
        self.db_set("closed_by", self.closed_by)
        self.db_set("closed_at", self.closed_at)
        self.db_set("shift_status", "Closed")
        from fms.fms.gl_posting.shift_gl import enqueue_shift_gl_posting
        from fms.fms.api.dashboard import invalidate_dashboard_cache
        enqueue_shift_gl_posting(self.name)
        invalidate_dashboard_cache(self.company)

    def before_insert(self):
        self.opened_by = frappe.session.user
        self.opened_at = now_datetime()
        if not self.shift_status:
            self.shift_status = "Open"

    def _validate_shift_date(self):
        if getdate(self.shift_date) < getdate(today()):
            frappe.throw(_("Shift Date cannot be in the past"))

    def _validate_shift_number(self):
        if self.shift_number and not (1 <= self.shift_number <= 3):
            frappe.throw(_("Shift Number must be between 1 and 3"))

    def _validate_company(self):
        if not frappe.db.exists("Company", self.company):
            frappe.throw(_("Company {0} does not exist").format(self.company))

        if frappe.session.user != "Administrator":
            user_company = frappe.db.get_value("User Permission",
                {"user": frappe.session.user, "allow": "Company"},
                "for_value"
            )
            if user_company and user_company != self.company:
                frappe.throw(_("You can only create shifts for your own company"))

    def _validate_attendants(self):
        if self.shift_status == "Ready to Close" and not self.attendants:
            frappe.throw(_("Attendants table is mandatory when Shift Status is 'Ready to Close'"))

    def _gate_attendant_balances(self):
        from fms.fms.doctype.attendant_variance_log.attendant_variance_log import get_attendant_balance
        errors = []
        for row in self.attendants:
            balance = get_attendant_balance(self.name, row.attendant)
            if abs(flt(balance)) > BALANCE_TOLERANCE:
                name = frappe.db.get_value("Employee", row.attendant, "employee_name") or row.attendant
                errors.append(
                    _("Attendant {0} balance {1} KES. Go to Attendant Variance Log and resolve.").format(
                        name, round(balance, 4)
                    )
                )
        if errors:
            frappe.throw(
                "<br>".join(["<b>CANNOT CLOSE:</b>"] + errors),
                title=_("Unreconciled Attendant Balances")
            )

    def _calculate_attendant_totals(self):
        for row in self.attendants:
            result = frappe.db.sql("""
                SELECT
                    SUM(debit) as total_debit,
                    SUM(credit) as total_credit
                FROM `tabAttendant Variance Log`
                WHERE attendant = %s AND shift_reference = %s AND docstatus = 1
            """, (row.attendant, self.name), as_dict=True)

            if result and result[0]:
                row.total_debit = flt(result[0].total_debit)
                row.total_credit = flt(result[0].total_credit)
                row.balance = flt(row.opening_float) + flt(row.total_credit) - flt(row.total_debit)
