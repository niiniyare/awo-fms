"""
Create FMS roles and permission rules.

bench --site fms.localhost execute fms.fms.setup.rbac_setup.setup_all
"""
import frappe

FMS_ROLES = [
    {"role_name": "FMS Station Manager", "desk_access": 1},
    {"role_name": "FMS Territory Manager", "desk_access": 1},
    {"role_name": "FMS Finance Controller", "desk_access": 1},
    {"role_name": "FMS Supervisor", "desk_access": 1},
    {"role_name": "FMS Attendant", "desk_access": 1},
]

# DocType → list of (role, perms dict)
ROLE_PERMISSIONS = {
    "Shift": [
        ("FMS Station Manager", {"read": 1, "write": 1, "create": 1, "submit": 1}),
        ("FMS Supervisor",      {"read": 1, "write": 1, "create": 1}),
        ("FMS Attendant",       {"read": 1}),
        ("FMS Territory Manager",   {"read": 1}),
        ("FMS Finance Controller",  {"read": 1, "export": 1}),
    ],
    "Attendant Variance Log": [
        ("FMS Station Manager", {"read": 1, "write": 1, "create": 1, "submit": 1}),
        ("FMS Supervisor",      {"read": 1, "write": 1, "create": 1, "submit": 1}),
        ("FMS Attendant",       {"read": 1}),
        ("FMS Territory Manager",   {"read": 1}),
        ("FMS Finance Controller",  {"read": 1, "export": 1}),
    ],
    "Journal Entry": [
        ("FMS Finance Controller", {"read": 1, "export": 1}),
        ("FMS Station Manager",    {"read": 1}),
    ],
}


def setup_all():
    _create_roles()
    _create_permissions()
    frappe.db.commit()
    print("FMS RBAC setup complete.")


def _create_roles():
    for r in FMS_ROLES:
        if not frappe.db.exists("Role", r["role_name"]):
            frappe.get_doc({"doctype": "Role", **r}).insert(ignore_permissions=True)
            print(f"  Created role: {r['role_name']}")
        else:
            print(f"  Role exists: {r['role_name']}")


def _create_permissions():
    for doctype, role_perms in ROLE_PERMISSIONS.items():
        for role, perms in role_perms:
            exists = frappe.db.exists("Custom DocPerm", {
                "parent": doctype,
                "role": role,
            })
            if exists:
                continue
            doc = frappe.get_doc({
                "doctype": "Custom DocPerm",
                "parent": doctype,
                "parenttype": "DocType",
                "parentfield": "permissions",
                "role": role,
                **perms,
            })
            doc.insert(ignore_permissions=True)
            print(f"  Permission: {doctype} → {role}")
