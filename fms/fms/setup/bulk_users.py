"""
Bulk assign users to FMS roles and companies.

Usage:
    bench --site fms.localhost execute \
        fms.fms.setup.bulk_users.run_from_csv \
        --args "[\"/path/to/users.csv\"]"

CSV columns:
    user_email, role, assigned_company, territories, send_welcome_email
"""
import csv
import frappe
from frappe import _
from frappe.utils import now_datetime
from fms.fms.rbac.access import invalidate_user_cache

FMS_ROLES = {
    "FMS Station Manager",
    "FMS Territory Manager",
    "FMS Finance Controller",
    "FMS Supervisor",
    "FMS Attendant",
}


def run_from_csv(csv_path, dry_run=False):
    rows = _read_csv(csv_path)
    results = {"assigned": [], "failed": []}

    for i, row in enumerate(rows, 1):
        try:
            _process_user_row(row, dry_run)
            results["assigned"].append(row.get("user_email"))
        except Exception as e:
            frappe.log_error(frappe.get_traceback(), f"BulkUser row {i}: {row.get('user_email')}")
            results["failed"].append({"row": i, "email": row.get("user_email"), "error": str(e)})

    if not dry_run:
        frappe.db.commit()

    print(f"Done — assigned:{len(results['assigned'])} failed:{len(results['failed'])}")
    return results


def _process_user_row(row, dry_run):
    email = row.get("user_email", "").strip()
    role = row.get("role", "").strip()
    company = row.get("assigned_company", "").strip() or None
    territories = [t.strip() for t in (row.get("territories") or "").split(",") if t.strip()]
    send_welcome = row.get("send_welcome_email", "").strip().lower() in ("1", "yes", "true")

    if not email:
        raise ValueError("user_email is required")
    if role not in FMS_ROLES:
        raise ValueError(f"Role '{role}' is not a valid FMS role")

    if dry_run:
        print(f"  [DRY RUN] {email} → {role} / {company}")
        return

    user = _get_or_create_user(email)
    _add_role(user, role)

    if company:
        _set_default_company(user.name, company)
        _add_user_permission(user.name, "Company", company)

    for territory in territories:
        _add_user_permission(user.name, "Territory", territory)

    invalidate_user_cache(user.name)

    if send_welcome:
        user.send_welcome_mail()


def _get_or_create_user(email):
    if frappe.db.exists("User", email):
        return frappe.get_doc("User", email)
    user = frappe.get_doc({
        "doctype": "User",
        "email": email,
        "first_name": email.split("@")[0].title(),
        "send_welcome_email": 0,
        "user_type": "System User",
    })
    user.insert(ignore_permissions=True)
    return user


def _add_role(user_doc, role):
    existing = {r.role for r in user_doc.get("roles", [])}
    if role not in existing:
        user_doc.append("roles", {"role": role})
        user_doc.save(ignore_permissions=True)


def _set_default_company(user, company):
    frappe.db.set_value("User", user, "company", company)


def _add_user_permission(user, allow, for_value):
    exists = frappe.db.exists("User Permission", {
        "user": user,
        "allow": allow,
        "for_value": for_value,
    })
    if not exists:
        frappe.get_doc({
            "doctype": "User Permission",
            "user": user,
            "allow": allow,
            "for_value": for_value,
            "apply_to_all_doctypes": 1,
        }).insert(ignore_permissions=True)


def _read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))
