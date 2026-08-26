import time
import frappe
from frappe import _
from frappe.utils import now_datetime, flt


VARIANCE_ACCOUNT = "7000"
CASH_CLEARING_ACCOUNT = "1910"
FUEL_REVENUE_BASE = "4001"
STOCK_ACCOUNT = "1500"
GL_BALANCE_TOLERANCE = 0.01
DIP_VARIANCE_EPRA_LIMIT = 0.005  # 0.5%


def enqueue_shift_gl_posting(shift_name):
    frappe.enqueue(
        "fms.fms.gl_posting.shift_gl.run_shift_gl_posting",
        shift_name=shift_name,
        queue="long",
        timeout=300,
    )


def run_shift_gl_posting(shift_name):
    shift_doc = frappe.get_doc("Shift", shift_name)
    try:
        post_shift_gl_entry(shift_doc)
        post_variance_gl_entries(shift_doc)
        post_tank_adjustments(shift_doc)
        _notify_user(shift_doc, success=True)
    except Exception as e:
        frappe.log_error(frappe.get_traceback(), f"GL Posting Failed: {shift_name}")
        _notify_user(shift_doc, success=False, error=str(e))
        frappe.db.set_value("Shift", shift_name, "shift_status", "Dispute")
        frappe.db.commit()


def _fetch_meter_sales(shift_name):
    return frappe.db.sql("""
        SELECT product, SUM(amount_sold) AS total
        FROM `tabMeter Reading Log`
        WHERE shift_reference = %s
        GROUP BY product
    """, shift_name, as_dict=True)


def post_shift_gl_entry(shift_doc):
    sales = _fetch_meter_sales(shift_doc.name)

    if not sales:
        return

    total_sales = sum(flt(r["total"]) for r in sales)
    accounts = _get_revenue_accounts(shift_doc.company)

    accounts_list = []
    # DR cash clearing
    accounts_list.append({
        "account": _resolve_account(CASH_CLEARING_ACCOUNT, shift_doc.company),
        "debit_in_account_currency": total_sales,
        "credit_in_account_currency": 0,
        "cost_center": _default_cost_center(shift_doc.company),
    })
    # CR revenue per product
    for row in sales:
        account = accounts.get(row["product"]) or _resolve_account(FUEL_REVENUE_BASE, shift_doc.company)
        accounts_list.append({
            "account": account,
            "debit_in_account_currency": 0,
            "credit_in_account_currency": flt(row["total"]),
            "cost_center": _default_cost_center(shift_doc.company),
        })

    _validate_balance(accounts_list)
    je = _create_je(
        shift_doc,
        accounts_list,
        title=f"Shift Sales - {shift_doc.name}",
        batch_ref=shift_doc.shift_batch_number,
    )
    frappe.db.set_value("Shift", shift_doc.name, "shift_batch_number", je.name)
    return je


def post_variance_gl_entries(shift_doc):
    variances = frappe.db.sql("""
        SELECT product, qty_var, amount_var
        FROM `tabMeter Reading Log`
        WHERE shift_reference = %s AND (ABS(qty_var) > 0 OR ABS(amount_var) > 0)
    """, shift_doc.name, as_dict=True)

    meter_entries = []
    for row in variances:
        hard_limit = _get_hard_limit(row["product"], shift_doc.company)
        if abs(flt(row["amount_var"])) > hard_limit:
            meter_entries.append({
                "account": _resolve_account(VARIANCE_ACCOUNT, shift_doc.company),
                "debit_in_account_currency": abs(flt(row["amount_var"])),
                "credit_in_account_currency": 0,
                "cost_center": _default_cost_center(shift_doc.company),
            })
            meter_entries.append({
                "account": _resolve_account(FUEL_REVENUE_BASE, shift_doc.company),
                "debit_in_account_currency": 0,
                "credit_in_account_currency": abs(flt(row["amount_var"])),
                "cost_center": _default_cost_center(shift_doc.company),
            })

    if meter_entries:
        _validate_balance(meter_entries)
        _create_je(shift_doc, meter_entries, title=f"Meter Variance - {shift_doc.name}")

    dip_variances = frappe.db.sql("""
        SELECT tank, variance_liters, closing_qty
        FROM `tabDip Reading Log`
        WHERE shift_reference = %s AND dip_type = 'Closing' AND closing_qty > 0
    """, shift_doc.name, as_dict=True)

    stock_entries = []
    for row in dip_variances:
        var_pct = abs(flt(row["variance_liters"])) / flt(row["closing_qty"])
        if var_pct > DIP_VARIANCE_EPRA_LIMIT:
            amount = abs(flt(row["variance_liters"])) * _get_product_cost(row["tank"], shift_doc.company)
            stock_entries.append({
                "account": _resolve_account(VARIANCE_ACCOUNT, shift_doc.company),
                "debit_in_account_currency": amount,
                "credit_in_account_currency": 0,
                "cost_center": _default_cost_center(shift_doc.company),
            })
            stock_entries.append({
                "account": _resolve_account(STOCK_ACCOUNT, shift_doc.company),
                "debit_in_account_currency": 0,
                "credit_in_account_currency": amount,
                "cost_center": _default_cost_center(shift_doc.company),
            })

    if stock_entries:
        _validate_balance(stock_entries)
        _create_je(shift_doc, stock_entries, title=f"Stock Variance - {shift_doc.name}")


def post_tank_adjustments(shift_doc):
    dips = frappe.db.sql("""
        SELECT tank, closing_qty, variance_liters
        FROM `tabDip Reading Log`
        WHERE shift_reference = %s AND dip_type = 'Closing'
    """, shift_doc.name, as_dict=True)

    for row in dips:
        if not frappe.db.exists("Stock Adjustment", {"shift_reference": shift_doc.name, "tank": row["tank"]}):
            adj = frappe.get_doc({
                "doctype": "Stock Adjustment",
                "shift_reference": shift_doc.name,
                "tank": row["tank"],
                "adjusted_qty": flt(row["closing_qty"]),
                "variance_liters": flt(row["variance_liters"]),
                "variance_percent": (
                    abs(flt(row["variance_liters"])) / flt(row["closing_qty"]) * 100
                    if flt(row["closing_qty"]) else 0
                ),
                "posting_date": shift_doc.shift_date,
            })
            adj.insert(ignore_permissions=True)


# --- helpers ---

def _create_je(shift_doc, accounts, title, batch_ref=None):
    je = frappe.get_doc({
        "doctype": "Journal Entry",
        "title": title,
        "posting_date": shift_doc.shift_date,
        "company": shift_doc.company,
        "shift_reference": shift_doc.name,
        "accounts": accounts,
        "user_remark": f"Auto-posted by shift close: {shift_doc.name}",
    })
    je.insert(ignore_permissions=True)
    je.submit()
    return je


def _validate_balance(accounts):
    total_dr = sum(flt(r.get("debit_in_account_currency")) for r in accounts)
    total_cr = sum(flt(r.get("credit_in_account_currency")) for r in accounts)
    if abs(total_dr - total_cr) > GL_BALANCE_TOLERANCE:
        _alert_finance(f"GL imbalance: DR={total_dr} CR={total_cr}")
        frappe.throw(_("GL entry is imbalanced: debit {0} != credit {1}").format(total_dr, total_cr))


def _resolve_account(number, company):
    account = frappe.db.get_value(
        "Account",
        {"account_number": number, "company": company},
        "name"
    )
    if not account:
        frappe.throw(_("Revenue account {0} not configured for company {1}").format(number, company))
    return account


def _get_revenue_accounts(company):
    rows = frappe.db.sql("""
        SELECT account_number, name
        FROM `tabAccount`
        WHERE company = %s AND account_number BETWEEN '4001' AND '4010'
    """, company, as_dict=True)
    # map by account_number suffix for product lookup — callers can extend this map
    return {r.account_number: r.name for r in rows}


def _default_cost_center(company):
    return frappe.db.get_value("Company", company, "cost_center")


def _get_hard_limit(product, company):
    limit = frappe.db.get_value(
        "FMS Settings",
        {"company": company},
        "meter_variance_hard_limit"
    )
    return flt(limit) if limit else 100.0


def _get_product_cost(tank, company):
    cost = frappe.db.get_value("Tank", tank, "product_cost")
    return flt(cost) if cost else 0.0


def _alert_finance(message):
    if not frappe.db.exists("DocType", "FMS Settings"):
        return
    finance_email = frappe.db.get_single_value("FMS Settings", "finance_alert_email")
    if finance_email:
        frappe.sendmail(
            recipients=[finance_email],
            subject="FMS GL Posting Alert",
            message=message,
        )


def _notify_user(shift_doc, success, error=None):
    user = shift_doc.closed_by or shift_doc.opened_by
    if not user:
        return
    if success:
        frappe.publish_realtime(
            "msgprint",
            {"message": f"GL entries posted for shift {shift_doc.name}", "alert": True},
            user=user,
        )
    else:
        frappe.publish_realtime(
            "msgprint",
            {"message": f"GL posting failed for {shift_doc.name}: {error}", "alert": True, "indicator": "red"},
            user=user,
        )
