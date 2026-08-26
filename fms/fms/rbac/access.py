"""
FMS RBAC — app-level access enforcement.

Call check_user_access() in hooks (before_insert, before_submit, etc.)
to prevent cross-company data leaks.
"""
import frappe
from frappe import _
from frappe.utils import cint

# Roles whose members can see ALL companies (no company filter applied)
GLOBAL_ROLES = {"System Manager", "FMS Finance Controller"}

# Roles that are limited to their territory (read-only)
TERRITORY_ROLES = {"FMS Territory Manager"}

_CACHE_TTL = 300  # seconds


# ── Public API ────────────────────────────────────────────────────────────────

def check_user_access(user, company, doctype=None, action="access"):
    """Hard block if user has no access to company. Call from hooks."""
    if _is_global_user(user):
        return
    allowed = get_user_companies(user)
    if company not in allowed:
        frappe.throw(
            _("No {0} access to {1}").format(action, company),
            frappe.PermissionError,
            title=_("Access Denied"),
        )


def get_user_companies(user):
    """Return set of company names accessible to user."""
    cache_key = f"fms_user_companies_{user}"
    cached = frappe.cache().get_value(cache_key)
    if cached is not None:
        return set(cached)

    companies = _resolve_user_companies(user)
    frappe.cache().set_value(cache_key, list(companies), expires_in_sec=_CACHE_TTL)
    return companies


def invalidate_user_cache(user):
    frappe.cache().delete_value(f"fms_user_companies_{user}")


def get_company_filter_condition(user, table_alias=""):
    """
    Return SQL WHERE fragment for company restriction.
    Returns empty string for global roles (no filter needed).
    """
    if _is_global_user(user):
        return ""
    companies = get_user_companies(user)
    if not companies:
        return "1=0"  # deny all
    prefix = f"{table_alias}." if table_alias else ""
    quoted = ", ".join(f"'{c}'" for c in companies)
    return f"{prefix}company IN ({quoted})"


# ── Resolution ────────────────────────────────────────────────────────────────

def _resolve_user_companies(user):
    roles = _get_user_roles(user)

    if GLOBAL_ROLES & roles:
        return _all_companies()

    companies = set()

    # Station Manager / Supervisor / Attendant — own company only
    if roles & {"FMS Station Manager", "FMS Supervisor", "FMS Attendant"}:
        own = _get_default_company(user)
        if own:
            companies.add(own)
        # also check User Permission records
        companies |= _get_permitted_companies(user)

    # Territory Manager — all stations in assigned territories
    if "FMS Territory Manager" in roles:
        companies |= _get_territory_companies(user)

    return companies


def _is_global_user(user):
    if user == "Administrator":
        return True
    return bool(GLOBAL_ROLES & _get_user_roles(user))


def _get_user_roles(user):
    rows = frappe.db.sql(
        "SELECT role FROM `tabHas Role` WHERE parent = %s AND parenttype = 'User'",
        user,
    )
    return {r[0] for r in rows}


def _get_default_company(user):
    return frappe.db.get_value("User", user, "company")


def _get_permitted_companies(user):
    rows = frappe.db.sql("""
        SELECT for_value FROM `tabUser Permission`
        WHERE user = %s AND allow = 'Company'
    """, user)
    return {r[0] for r in rows}


def _get_territory_companies(user):
    territories = frappe.db.sql("""
        SELECT for_value FROM `tabUser Permission`
        WHERE user = %s AND allow = 'Territory'
    """, user)
    if not territories:
        return set()
    territory_list = [r[0] for r in territories]
    placeholders = ", ".join("%s" for _ in territory_list)
    rows = frappe.db.sql(
        f"SELECT name FROM `tabCompany` WHERE territory IN ({placeholders})",
        territory_list,
    )
    return {r[0] for r in rows}


def _all_companies():
    rows = frappe.db.sql("SELECT name FROM `tabCompany`")
    return {r[0] for r in rows}
