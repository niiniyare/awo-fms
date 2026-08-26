import unittest
from unittest.mock import patch, MagicMock
import frappe


def _patch_roles(roles):
    return patch(
        "fms.fms.rbac.access._get_user_roles",
        return_value=set(roles),
    )


def _patch_companies(companies):
    return patch(
        "fms.fms.rbac.access._all_companies",
        return_value=set(companies),
    )


def _patch_permitted(companies):
    return patch(
        "fms.fms.rbac.access._get_permitted_companies",
        return_value=set(companies),
    )


def _patch_default(company):
    return patch(
        "fms.fms.rbac.access._get_default_company",
        return_value=company,
    )


def _patch_territory(companies):
    return patch(
        "fms.fms.rbac.access._get_territory_companies",
        return_value=set(companies),
    )


class TestGetUserCompanies(unittest.TestCase):
    def setUp(self):
        patch("fms.fms.rbac.access.frappe.cache", return_value=MagicMock(
            get_value=MagicMock(return_value=None),
            set_value=MagicMock(),
        )).start()
        self.addCleanup(patch.stopall)

    def test_finance_controller_sees_all(self):
        from fms.fms.rbac.access import get_user_companies
        with _patch_roles(["FMS Finance Controller"]), \
             _patch_companies(["Station A", "Station B", "Station C"]):
            result = get_user_companies("finance@test.com")
        self.assertEqual(result, {"Station A", "Station B", "Station C"})

    def test_station_manager_sees_own_only(self):
        from fms.fms.rbac.access import get_user_companies
        with _patch_roles(["FMS Station Manager"]), \
             _patch_default("Station A"), \
             _patch_permitted(set()), \
             _patch_territory(set()):
            result = get_user_companies("manager@test.com")
        self.assertEqual(result, {"Station A"})

    def test_territory_manager_sees_territory_stations(self):
        from fms.fms.rbac.access import get_user_companies
        with _patch_roles(["FMS Territory Manager"]), \
             _patch_default(None), \
             _patch_permitted(set()), \
             _patch_territory({"Station B", "Station C"}):
            result = get_user_companies("territory@test.com")
        self.assertEqual(result, {"Station B", "Station C"})

    def test_administrator_is_global(self):
        from fms.fms.rbac.access import get_user_companies
        with _patch_companies({"Station A", "Station B"}):
            result = get_user_companies("Administrator")
        self.assertEqual(result, {"Station A", "Station B"})


class TestCheckUserAccess(unittest.TestCase):
    def setUp(self):
        patch("fms.fms.rbac.access.frappe.cache", return_value=MagicMock(
            get_value=MagicMock(return_value=None),
            set_value=MagicMock(),
        )).start()
        self.addCleanup(patch.stopall)

    def test_allowed_company_passes(self):
        from fms.fms.rbac.access import check_user_access
        with _patch_roles(["FMS Station Manager"]), \
             _patch_default("Station A"), \
             _patch_permitted(set()), \
             _patch_territory(set()):
            check_user_access("manager@test.com", "Station A", "Shift", "write")

    def test_blocked_company_raises(self):
        from fms.fms.rbac.access import check_user_access
        with _patch_roles(["FMS Station Manager"]), \
             _patch_default("Station A"), \
             _patch_permitted(set()), \
             _patch_territory(set()):
            self.assertRaises(
                frappe.PermissionError,
                check_user_access,
                "manager@test.com", "Station B", "Shift", "write"
            )

    def test_global_role_not_blocked(self):
        from fms.fms.rbac.access import check_user_access
        with _patch_roles(["FMS Finance Controller"]), \
             _patch_companies({"Station A", "Station B"}):
            check_user_access("finance@test.com", "Station B", "Journal Entry", "read")


class TestCompanyFilterCondition(unittest.TestCase):
    def setUp(self):
        patch("fms.fms.rbac.access.frappe.cache", return_value=MagicMock(
            get_value=MagicMock(return_value=None),
            set_value=MagicMock(),
        )).start()
        self.addCleanup(patch.stopall)

    def test_global_role_returns_empty_filter(self):
        from fms.fms.rbac.access import get_company_filter_condition
        with _patch_roles(["FMS Finance Controller"]):
            result = get_company_filter_condition("finance@test.com")
        self.assertEqual(result, "")

    def test_station_manager_gets_in_clause(self):
        from fms.fms.rbac.access import get_company_filter_condition
        with _patch_roles(["FMS Station Manager"]), \
             _patch_default("Station A"), \
             _patch_permitted(set()), \
             _patch_territory(set()):
            result = get_company_filter_condition("manager@test.com")
        self.assertIn("IN", result)
        self.assertIn("Station A", result)

    def test_no_companies_returns_deny_all(self):
        from fms.fms.rbac.access import get_company_filter_condition
        with _patch_roles(["FMS Attendant"]), \
             _patch_default(None), \
             _patch_permitted(set()), \
             _patch_territory(set()):
            result = get_company_filter_condition("attendant@test.com")
        self.assertEqual(result, "1=0")


class TestBulkStationValidation(unittest.TestCase):
    def test_missing_station_name_raises(self):
        from fms.fms.setup.bulk_stations import _validate_row
        self.assertRaises(ValueError, _validate_row, {"station_code": "X-001"})

    def test_missing_station_code_raises(self):
        from fms.fms.setup.bulk_stations import _validate_row
        self.assertRaises(ValueError, _validate_row, {"station_name": "Test Station"})

    @patch("fms.fms.setup.bulk_stations.frappe.db.exists", return_value=True)
    def test_duplicate_code_raises(self, _):
        from fms.fms.setup.bulk_stations import _validate_row
        self.assertRaises(
            frappe.DuplicateEntryError,
            _validate_row,
            {"station_name": "Test", "station_code": "DUP-001"}
        )

    @patch("fms.fms.setup.bulk_stations.frappe.db.exists", return_value=False)
    def test_valid_row_passes(self, _):
        from fms.fms.setup.bulk_stations import _validate_row
        _validate_row({"station_name": "Test Station", "station_code": "TST-001"})
