"""
Bulk create up to 500 fuel stations as Frappe Company records.

Usage:
    bench --site fms.localhost execute \
        fms.fms.setup.bulk_stations.run_from_csv \
        --args "[\"/path/to/stations.csv\"]"

CSV columns (header required):
    station_name, station_code, territory, zone,
    currency, parent_company, pts2_pump_ids, mpesa_account
"""
import csv
import json
import time
import frappe
from frappe import _
from frappe.utils import now_datetime


TEMPLATE_COMPANY = None   # set to a company name to copy CoA from it
DEFAULT_CURRENCY = "KES"
STATION_TYPE = "Station"
TANK_PRODUCTS = ["Diesel", "Unleaded", "LPG"]


# ── Entry points ──────────────────────────────────────────────────────────────

def run_from_csv(csv_path, dry_run=False):
    rows = _read_csv(csv_path)
    results = {"created": [], "failed": [], "skipped": []}
    start = time.time()

    frappe.db.begin()
    for i, row in enumerate(rows, 1):
        try:
            name = _process_row(row, dry_run)
            results["created"].append(name)
        except frappe.DuplicateEntryError:
            results["skipped"].append(row.get("station_code"))
            frappe.db.rollback()
            frappe.db.begin()
        except Exception as e:
            frappe.log_error(frappe.get_traceback(), f"BulkStation row {i}: {row.get('station_code')}")
            results["failed"].append({"row": i, "code": row.get("station_code"), "error": str(e)})
            frappe.db.rollback()
            frappe.db.begin()

        if i % 50 == 0:
            frappe.db.commit()
            frappe.db.begin()
            print(f"  {i}/{len(rows)} processed …")

    if not dry_run:
        frappe.db.commit()

    elapsed = time.time() - start
    print(f"\nDone in {elapsed:.1f}s — created:{len(results['created'])} "
          f"skipped:{len(results['skipped'])} failed:{len(results['failed'])}")
    if results["failed"]:
        print("Failures:")
        for f in results["failed"]:
            print(f"  row {f['row']} [{f['code']}]: {f['error']}")
    return results


def run_from_list(stations: list[dict], dry_run=False):
    """Accept list of dicts — useful from tests or other scripts."""
    results = {"created": [], "failed": [], "skipped": []}
    for i, row in enumerate(stations, 1):
        try:
            name = _process_row(row, dry_run)
            results["created"].append(name)
        except frappe.DuplicateEntryError:
            results["skipped"].append(row.get("station_code"))
        except Exception as e:
            frappe.log_error(frappe.get_traceback(), f"BulkStation row {i}")
            results["failed"].append({"row": i, "code": row.get("station_code"), "error": str(e)})
    return results


# ── Core ──────────────────────────────────────────────────────────────────────

def _process_row(row, dry_run):
    _validate_row(row)
    if dry_run:
        return f"[DRY RUN] {row['station_code']}"

    company = _create_company(row)
    _create_warehouses(company)
    _create_cost_center(company)
    return company


def _validate_row(row):
    for field in ("station_name", "station_code"):
        if not row.get(field):
            raise ValueError(f"Missing required field: {field}")
    if frappe.db.exists("Company", {"station_code": row["station_code"]}):
        raise frappe.DuplicateEntryError(
            "Company", row["station_code"],
            f"Station code {row['station_code']} already exists"
        )


def _create_company(row):
    pump_ids = _parse_json_field(row.get("pts2_pump_ids"))
    doc = frappe.get_doc({
        "doctype": "Company",
        "company_name": row["station_name"],
        "abbr": _make_abbr(row["station_name"], row["station_code"]),
        "default_currency": row.get("currency") or DEFAULT_CURRENCY,
        "country": "Kenya",
        "parent_company": row.get("parent_company") or None,
        # custom FMS fields — added by migration patch
        "station_code": row["station_code"],
        "company_type": STATION_TYPE,
        "fms_enabled": 1,
        "pts2_pump_id_mapping": json.dumps(pump_ids) if pump_ids else None,
        "mpesa_account": row.get("mpesa_account") or None,
        "territory": row.get("territory") or None,
        "zone": row.get("zone") or None,
    })
    doc.insert(ignore_permissions=True)
    return doc.name


def _create_warehouses(company):
    for product in TANK_PRODUCTS:
        wh_name = f"{product} Tank - {_abbr(company)}"
        if not frappe.db.exists("Warehouse", wh_name):
            frappe.get_doc({
                "doctype": "Warehouse",
                "warehouse_name": f"{product} Tank",
                "company": company,
                "warehouse_type": "Stores",
            }).insert(ignore_permissions=True)


def _create_cost_center(company):
    abbr = _abbr(company)
    cc_name = f"Forecourt - {abbr}"
    if not frappe.db.exists("Cost Center", cc_name):
        parent = frappe.db.get_value("Cost Center", {"company": company, "is_group": 1}, "name")
        frappe.get_doc({
            "doctype": "Cost Center",
            "cost_center_name": "Forecourt",
            "parent_cost_center": parent,
            "company": company,
            "is_group": 0,
        }).insert(ignore_permissions=True)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _parse_json_field(value):
    if not value:
        return None
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return [v.strip() for v in str(value).split(",") if v.strip()]


def _make_abbr(name, code):
    return code[:10].upper()


def _abbr(company):
    return frappe.db.get_value("Company", company, "abbr") or company[:4]
