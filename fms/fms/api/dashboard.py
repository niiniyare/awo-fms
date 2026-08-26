"""
Station Manager Dashboard — whitelisted API endpoints.
All queries scoped to user's accessible companies via RBAC.
Results cached 5 min; invalidated on shift close / GL post / AVL update.
"""
import frappe
from frappe import _
from frappe.utils import now_datetime, today, flt
from fms.fms.rbac.access import get_user_companies, check_user_access

CACHE_TTL = 300  # 5 minutes


@frappe.whitelist()
def get_dashboard_data(company=None):
    user = frappe.session.user
    allowed = get_user_companies(user)

    if company:
        if company not in allowed and user != "Administrator":
            frappe.throw(_("Access denied"), frappe.PermissionError)
    else:
        company = _pick_company(user, allowed)

    if not company:
        return {"error": "No company assigned"}

    cache_key = f"fms_dashboard_{company}_{today()}"
    cached = frappe.cache().get_value(cache_key)
    if cached:
        return cached

    data = {
        "company": company,
        "shift_status": _get_shift_status(company),
        "attendant_status": _get_attendant_status(company),
        "gl_status": _get_gl_status(company),
        "revenue": _get_today_revenue(company),
        "transactions": _get_transaction_count(company),
        "hourly_trend": _get_hourly_trend(company),
        "fuel_type_breakdown": _get_fuel_type_breakdown(company),
        "top_attendants": _get_top_attendants(company),
        "inventory": _get_inventory_status(company),
        "refreshed_at": now_datetime().strftime("%H:%M:%S"),
    }

    frappe.cache().set_value(cache_key, data, expires_in_sec=CACHE_TTL)
    return data


@frappe.whitelist()
def invalidate_dashboard_cache(company):
    frappe.cache().delete_value(f"fms_dashboard_{company}_{today()}")
    return {"ok": True}


# ── Shift status ──────────────────────────────────────────────────────────────

def _get_shift_status(company):
    shift = frappe.db.sql("""
        SELECT name, shift_label, shift_status, opened_at, closed_at
        FROM `tabShift`
        WHERE company = %s AND shift_date = %s
        ORDER BY shift_number DESC
        LIMIT 1
    """, (company, today()), as_dict=True)

    if not shift:
        return {"label": "No shift today", "status": "None", "color": "grey"}

    s = shift[0]
    color_map = {
        "Active": "green", "Open": "blue",
        "Ready to Close": "yellow", "Closed": "blue", "Dispute": "red",
    }
    return {
        "name": s["name"],
        "label": s["shift_label"],
        "status": s["shift_status"],
        "color": color_map.get(s["shift_status"], "grey"),
        "opened_at": str(s["opened_at"] or ""),
        "closed_at": str(s["closed_at"] or ""),
    }



def _get_gl_status(company):
    result = frappe.db.sql("""
        SELECT name, creation
        FROM `tabJournal Entry`
        WHERE company = %s AND shift_reference IS NOT NULL AND docstatus = 1
        ORDER BY creation DESC
        LIMIT 1
    """, company, as_dict=True)

    if not result:
        return {"status": "No GL posted", "last_posted": None}

    return {
        "status": "Complete",
        "last_posted": result[0]["creation"].strftime("%H:%M:%S") if result[0]["creation"] else None,
    }


# ── Revenue ───────────────────────────────────────────────────────────────────

def _get_today_revenue(company):
    rows = _fetch_revenue_rows(company)
    products = []
    grand_total = 0.0
    for r in rows:
        products.append({
            "product": r["product"],
            "qty": flt(r["total_qty"]),
            "amount": flt(r["total_amount"]),
        })
        grand_total += flt(r["total_amount"])
    return {"products": products, "total": grand_total}


def _get_transaction_count(company):
    result = _fetch_txn_rows(company)
    return {
        "count": int(flt(result[0]["cnt"])) if result else 0,
        "avg_sale": flt(result[0]["avg_sale"]) if result else 0,
    }


def _get_hourly_trend(company):
    rows = _fetch_hourly_rows(company)
    return [{"hour": r["hour"], "amount": flt(r["amount"])} for r in rows]


def _get_fuel_type_breakdown(company):
    rows = _fetch_fuel_breakdown_rows(company)
    return [{"label": r["product"], "value": flt(r["amount"])} for r in rows]


def _get_top_attendants(company):
    rows = _fetch_top_attendant_rows(company)
    return [{
        "attendant": r["attendant"],
        "name": r["employee_name"] or r["attendant"],
        "sales": flt(r["total_sales"]),
        "transactions": int(flt(r["transactions"])),
    } for r in rows]


def _get_inventory_status(company):
    rows = _fetch_inventory_rows(company)
    return [{"tank": r["tank"], "qty": flt(r["closing_qty"])} for r in rows]


def _get_attendant_status(company):
    shift = _fetch_shift_for_company(company)
    if not shift:
        return {"total": 0, "reconciled": 0}
    total = _fetch_attendant_count(shift)
    rec = _fetch_reconciled_count(shift)
    return {"total": int(total), "reconciled": int(rec)}


def _pick_company(user, allowed):
    own = frappe.db.get_value("User", user, "company")
    if own and own in allowed:
        return own
    return next(iter(allowed), None)


# ── SQL fetch layer (mockable) ────────────────────────────────────────────────

def _fetch_revenue_rows(company):
    return frappe.db.sql("""
        SELECT m.product, SUM(m.qty_sold) as total_qty, SUM(m.amount_sold) as total_amount
        FROM `tabMeter Reading Log` m
        JOIN `tabShift` s ON s.name = m.shift_reference
        WHERE s.company = %s AND s.shift_date = %s AND m.docstatus = 1
        GROUP BY m.product
    """, (company, today()), as_dict=True)


def _fetch_txn_rows(company):
    return frappe.db.sql("""
        SELECT COUNT(*) as cnt, AVG(m.amount_sold) as avg_sale
        FROM `tabMeter Reading Log` m
        JOIN `tabShift` s ON s.name = m.shift_reference
        WHERE s.company = %s AND s.shift_date = %s AND m.docstatus = 1
    """, (company, today()), as_dict=True)


def _fetch_hourly_rows(company):
    return frappe.db.sql("""
        SELECT HOUR(m.creation) as hour, SUM(m.amount_sold) as amount
        FROM `tabMeter Reading Log` m
        JOIN `tabShift` s ON s.name = m.shift_reference
        WHERE s.company = %s AND s.shift_date = %s AND m.docstatus = 1
        GROUP BY HOUR(m.creation)
        ORDER BY hour
    """, (company, today()), as_dict=True)


def _fetch_fuel_breakdown_rows(company):
    return frappe.db.sql("""
        SELECT m.product, SUM(m.amount_sold) as amount
        FROM `tabMeter Reading Log` m
        JOIN `tabShift` s ON s.name = m.shift_reference
        WHERE s.company = %s AND s.shift_date = %s AND m.docstatus = 1
        GROUP BY m.product
    """, (company, today()), as_dict=True)


def _fetch_top_attendant_rows(company):
    return frappe.db.sql("""
        SELECT m.attendant, e.employee_name,
               SUM(m.amount_sold) as total_sales, COUNT(*) as transactions
        FROM `tabMeter Reading Log` m
        JOIN `tabShift` s ON s.name = m.shift_reference
        LEFT JOIN `tabEmployee` e ON e.name = m.attendant
        WHERE s.company = %s AND s.shift_date = %s AND m.docstatus = 1
        GROUP BY m.attendant
        ORDER BY total_sales DESC
        LIMIT 10
    """, (company, today()), as_dict=True)


def _fetch_inventory_rows(company):
    return frappe.db.sql("""
        SELECT d.tank, d.closing_qty
        FROM `tabDip Reading Log` d
        JOIN `tabShift` s ON s.name = d.shift_reference
        WHERE s.company = %s AND s.shift_date = %s AND d.dip_type = 'Closing'
        ORDER BY d.creation DESC
    """, (company, today()), as_dict=True)


def _fetch_shift_for_company(company):
    return frappe.db.get_value("Shift", {"company": company, "shift_date": today()}, "name")


def _fetch_attendant_count(shift):
    result = frappe.db.sql(
        "SELECT COUNT(*) as total FROM `tabShift Attendant` WHERE parent = %s",
        shift, as_dict=True,
    )
    return int(flt(result[0]["total"])) if result else 0


def _fetch_reconciled_count(shift):
    result = frappe.db.sql("""
        SELECT COUNT(DISTINCT attendant) as cnt
        FROM `tabAttendant Variance Log`
        WHERE shift_reference = %s AND docstatus = 1
    """, shift, as_dict=True)
    return int(flt(result[0]["cnt"])) if result else 0
