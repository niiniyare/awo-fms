import frappe
from frappe import _
from frappe.utils import flt, now_datetime
from fms.fms.doctype.attendant_variance_log.attendant_variance_log import create_auto_variance_entry

CASH_ACCOUNT = "1001"
PERSONAL_ADVANCE_ACCOUNT = "1200"
MISC_INCOME_ACCOUNT = "7100"
CASH_CLEARING_ACCOUNT = "1910"
REVENUE_ACCOUNT = "4000"


def resolve_attendant_pays(shift_name, attendant, amount, description="Attendant cash payment"):
    company = frappe.db.get_value("Shift", shift_name, "company")
    je = _create_resolution_je(
        company=company,
        shift_name=shift_name,
        debit_account=CASH_ACCOUNT,
        credit_account=PERSONAL_ADVANCE_ACCOUNT,
        amount=flt(amount),
        title=f"Attendant Pays - {attendant} - {shift_name}",
    )
    return create_auto_variance_entry(
        shift_name=shift_name,
        attendant=attendant,
        credit=flt(amount),
        reason="Attendant Pays",
        description=description,
        reference=je.name,
    )


def resolve_supervisor_absorbs(shift_name, attendant, amount, description="Supervisor adjustment"):
    company = frappe.db.get_value("Shift", shift_name, "company")
    je = _create_resolution_je(
        company=company,
        shift_name=shift_name,
        debit_account=PERSONAL_ADVANCE_ACCOUNT,
        credit_account=MISC_INCOME_ACCOUNT,
        amount=flt(amount),
        title=f"Supervisor Adjustment - {attendant} - {shift_name}",
    )
    return create_auto_variance_entry(
        shift_name=shift_name,
        attendant=attendant,
        credit=flt(amount),
        reason="Supervisor Adjustment",
        description=description,
        reference=je.name,
    )


def resolve_system_issue(shift_name, attendant, amount, description="System posting correction"):
    company = frappe.db.get_value("Shift", shift_name, "company")
    je = _create_resolution_je(
        company=company,
        shift_name=shift_name,
        debit_account=CASH_CLEARING_ACCOUNT,
        credit_account=REVENUE_ACCOUNT,
        amount=flt(amount),
        title=f"System Issue Correction - {attendant} - {shift_name}",
    )
    return create_auto_variance_entry(
        shift_name=shift_name,
        attendant=attendant,
        credit=flt(amount),
        reason="System Posting",
        description=description,
        reference=je.name,
    )


def _create_resolution_je(company, shift_name, debit_account, credit_account, amount, title):
    shift_date = frappe.db.get_value("Shift", shift_name, "shift_date")

    def resolve_account(number):
        acc = frappe.db.get_value("Account", {"account_number": number, "company": company}, "name")
        if not acc:
            frappe.throw(_("Account {0} not configured for company {1}").format(number, company))
        return acc

    cost_center = frappe.db.get_value("Company", company, "cost_center")
    je = frappe.get_doc({
        "doctype": "Journal Entry",
        "title": title,
        "posting_date": shift_date,
        "company": company,
        "shift_reference": shift_name,
        "accounts": [
            {
                "account": resolve_account(debit_account),
                "debit_in_account_currency": amount,
                "credit_in_account_currency": 0,
                "cost_center": cost_center,
            },
            {
                "account": resolve_account(credit_account),
                "debit_in_account_currency": 0,
                "credit_in_account_currency": amount,
                "cost_center": cost_center,
            },
        ],
        "user_remark": f"Variance resolution for {shift_name}",
    })
    je.insert(ignore_permissions=True)
    je.submit()
    return je
