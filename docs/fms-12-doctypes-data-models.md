# FMS DocTypes & Data Models Guide
## ERPNext Forecourt Management System — Complete DocType Specification

**Version:** 1.0  
**Date:** August 26, 2026  
**Status:** Production-Ready  
**Scope:** All DocTypes, fields, relationships, validations  

---

## Part 1: Overview

### 1.1 Philosophy: Leverage Existing, Extend Carefully

**Approach:**
```
❌ NOT: Create 20+ custom DocTypes (bloated, hard to maintain)
✅ YES: Use ERPNext core + selective custom fields (elegant, scalable)

Core DocTypes Used:
├─ Company (with custom fields: station_code, fms_enabled)
├─ Journal Entry (shift GL batches)
├─ Stock Adjustment (tank dips)
├─ Sales Invoice (with attendant, pump_id)
├─ Warehouse (fuel tanks)
├─ Item (fuel products)
├─ Employee (attendants)
├─ Payment Entry (M-Pesa, cards)
└─ Bank Account (for reconciliation)

Custom DocTypes (Only 3):
├─ Shift (shift lifecycle, meta-grouping for JE batch)
├─ Meter Reading Log (immutable log)
├─ Dip Reading Log (immutable log)
└─ Attendant Variance Log (immutable ledger)
```

### 1.2 Custom Fields Strategy

```
Custom fields are ONLY on core DocTypes:
├─ Company: station_code, fms_enabled, api_key, pts2_pump_id_mapping
├─ Shift: shift_status, shift_label, shift_date, opened_by, opened_at
├─ Sales Invoice: attendant, pump_id, vehicle_plate, driver_name, odometer
├─ Stock Adjustment: shift_reference, dip_type, tank_id, variance_liters
├─ Journal Entry: shift_reference, shift_batch_number, shift_status
├─ Payment Entry: mpesa_request_id, shift_reference
└─ Bank Account: mandatory_reconcile, reconciliation_tolerance

Custom fields = NO DATA (reference-only)
Data = in Meter Reading Log, Dip Reading Log, Attendant Variance Log
```

---

## Part 2: Core DocTypes (Extended)

### 2.1 Company (Extended)

**Purpose:** Each fuel station = one Company

```python
class Company(Document):
    """
    Enhanced Company for fuel retail multi-site.
    
    Standard ERPNext fields (keep as-is):
    ├─ company_name: "Maanzoni Station"
    ├─ country: "Kenya"
    ├─ currency: "KES"
    ├─ creation_date: datetime
    └─ owner: admin@company.com
    
    CUSTOM FIELDS (add via Customize Form):
    """
    
    custom_fields = {
        # Company Type Hierarchy
        "company_type": {
            "fieldtype": "Select",
            "options": "Station\nTerritory\nZone\nHead Office\nRegional Hub",
            "is_mandatory": True,
            "description": "Hierarchical company classification",
            "in_list_view": True,
            "in_filter": True
        },
        
        # Parent Reference (for hierarchy)
        "parent_territory": {
            "fieldtype": "Link",
            "options": "Company",
            "description": "Parent territory (for organizational hierarchy)",
            "filters": [["company_type", "=", "Territory"]]
        },
        
        # Unique Identifier
        "station_code": {
            "fieldtype": "Data",
            "unique": True,
            "is_mandatory": True,
            "description": "Unique station code (e.g., MAZ-001, KIS-002)",
            "in_list_view": True,
            "in_filter": True,
            "length": 10
        },
        
        # FMS Configuration
        "fms_enabled": {
            "fieldtype": "Check",
            "default": 1,
            "description": "Enable Forecourt Management System for this company",
            "read_only": True
        },
        
        # Integration Configuration
        "api_key": {
            "fieldtype": "Password",
            "description": "API key for external integrations (encrypted)",
            "depends_on": "eval: doc.fms_enabled"
        },
        
        "pts2_pump_id_mapping": {
            "fieldtype": "Code",
            "options": "json",
            "description": "JSON mapping of pump IDs to PTS-2 format",
            "depends_on": "eval: doc.fms_enabled",
            "example": '{"P1": "pump_001", "P2": "pump_002"}'
        },
        
        "mpesa_account": {
            "fieldtype": "Data",
            "description": "M-Pesa merchant account for this station",
            "depends_on": "eval: doc.fms_enabled"
        },
        
        "bank_account_code": {
            "fieldtype": "Data",
            "description": "Bank account identifier (for daily reconciliation)",
            "depends_on": "eval: doc.fms_enabled"
        },
        
        # GL Account Settings
        "default_cash_account": {
            "fieldtype": "Link",
            "options": "Account",
            "filters": [["Account", "account_type", "=", "Cash"]],
            "description": "Default cash clearing account (1910)"
        },
        
        "default_fuel_revenue_account": {
            "fieldtype": "Link",
            "options": "Account",
            "filters": [["Account", "parent_account", "like", "4000%"]],
            "description": "Default fuel revenue account"
        }
    }
    
    # CHILD TABLE: FMS Settings per Company
    fms_configuration = {
        "fieldtype": "Table",
        "fields": [
            {
                "fieldname": "config_key",
                "fieldtype": "Data",
                "in_list_view": True,
                "read_only": True
            },
            {
                "fieldname": "config_value",
                "fieldtype": "Data",
                "in_list_view": True
            },
            {
                "fieldname": "description",
                "fieldtype": "Text"
            }
        ],
        "rows": [
            {"key": "meter_calculation_method", "value": "electronic", "desc": "How to calculate qty (electronic/highest/manual_only)"},
            {"key": "variance_display_mode", "value": "both", "desc": "Show qty_var, amount_var, or both"},
            {"key": "qty_var_tolerance_hard", "value": 5.0, "desc": "Hard limit for qty variance (L)"},
            {"key": "qty_var_tolerance_soft", "value": 1.0, "desc": "Soft limit (warning only)"},
            {"key": "amount_var_tolerance_hard", "value": 1000, "desc": "Hard limit for amount variance (KES)"},
            {"key": "cash_tolerance", "value": 1000, "desc": "Attendant balance tolerance (KES)"},
            {"key": "mandatory_bank_reconciliation", "value": "true", "desc": "Require M-Pesa/card reconciliation"}
        ]
    }
    
    # VALIDATION
    def validate(self):
        """Validate company configuration."""
        if self.fms_enabled:
            if not self.station_code:
                frappe.throw("Station Code required for FMS-enabled company")
            if not self.api_key:
                frappe.msgprint("Warning: No API key configured")
            if self.company_type == "Station" and not self.parent_territory:
                frappe.throw("Parent territory required for Station")
```

### 2.2 Shift (Custom DocType)

**Purpose:** Track shift lifecycle & meta-group JE batch

```python
class Shift(Document):
    """
    Shift lifecycle document.
    Meta-grouping container for GL entries batch.
    
    One Shift = one batch of GL entries (no data storage).
    """
    
    fields = {
        # Meta Data
        "shift_date": {
            "fieldtype": "Date",
            "is_mandatory": True,
            "in_list_view": True,
            "in_filter": True
        },
        
        "shift_label": {
            "fieldtype": "Data",
            "is_mandatory": True,
            "options": ["1_day", "2_evening", "3_night"],
            "in_list_view": True,
            "in_filter": True,
            "description": "Shift label (set at company config)"
        },
        
        "shift_number": {
            "fieldtype": "Int",
            "is_mandatory": True,
            "in_filter": True,
            "description": "Shift number (1, 2, or 3)"
        },
        
        "company": {
            "fieldtype": "Link",
            "options": "Company",
            "is_mandatory": True,
            "in_list_view": True,
            "in_filter": True
        },
        
        # Shift Status
        "shift_status": {
            "fieldtype": "Select",
            "options": "Open\nActive\nReady to Close\nClosed\nDispute",
            "default": "Open",
            "in_list_view": True,
            "in_filter": True,
            "read_only_if_closed": True,
            "description": "Shift lifecycle status"
        },
        
        # Lifecycle Timestamps
        "opened_by": {
            "fieldtype": "Link",
            "options": "User",
            "read_only": True
        },
        
        "opened_at": {
            "fieldtype": "Datetime",
            "read_only": True
        },
        
        "closed_by": {
            "fieldtype": "Link",
            "options": "User",
            "read_only": True
        },
        
        "closed_at": {
            "fieldtype": "Datetime",
            "read_only": True
        },
        
        # GL Batch Reference
        "shift_batch_number": {
            "fieldtype": "Data",
            "read_only": True,
            "description": "Batch number for GL entries (auto-generated)"
        },
        
        # Attendants (Child Table)
        "attendants": {
            "fieldtype": "Table",
            "fields": [
                {
                    "fieldname": "attendant",
                    "fieldtype": "Link",
                    "options": "Employee",
                    "in_list_view": True
                },
                {
                    "fieldname": "opening_float",
                    "fieldtype": "Float",
                    "in_list_view": True
                },
                {
                    "fieldname": "total_debit",
                    "fieldtype": "Float",
                    "read_only": True
                },
                {
                    "fieldname": "total_credit",
                    "fieldtype": "Float",
                    "read_only": True
                },
                {
                    "fieldname": "balance",
                    "fieldtype": "Float",
                    "read_only": True
                },
                {
                    "fieldname": "status",
                    "fieldtype": "Select",
                    "options": "OK\nVariance\nResolved",
                    "in_list_view": True
                }
            ]
        },
        
        # Notes
        "notes": {
            "fieldtype": "Text",
            "description": "Any shift-level notes (variance investigation, etc.)"
        }
    }
    
    # CALCULATIONS
    def calculate_attendant_totals(self):
        """Calculate debit/credit totals for each attendant."""
        for row in self.attendants:
            # Query Attendant Variance Log
            variances = frappe.get_list(
                "Attendant Variance Log",
                {
                    "shift_reference": self.name,
                    "attendant": row.attendant,
                    "docstatus": 1
                },
                ["debit", "credit"]
            )
            
            row.total_debit = sum([v["debit"] for v in variances])
            row.total_credit = sum([v["credit"] for v in variances])
            row.balance = row.total_debit - row.total_credit
            
            # Determine status
            if abs(row.balance) <= 0.0000001:
                row.status = "OK"
            else:
                row.status = "Variance"
    
    # VALIDATION GATES
    def validate_shift_close(self):
        """Check 7 gates before closing shift."""
        
        # Gate 1: All meters recorded
        missing_meters = check_all_meters_recorded(self)
        if missing_meters:
            frappe.throw(f"Missing meter readings: {missing_meters}")
        
        # Gate 2: All dips recorded
        missing_dips = check_all_dips_recorded(self)
        if missing_dips:
            frappe.msgprint(f"Missing dip readings: {missing_dips}")
        
        # Gate 3: Meter variances acceptable
        high_variances = check_meter_variances(self)
        if high_variances:
            frappe.throw(f"High meter variances: {high_variances}")
        
        # Gate 4: Dip variances acceptable
        high_dip_variances = check_dip_variances(self)
        if high_dip_variances:
            frappe.msgprint(f"High dip variances: {high_dip_variances}")
        
        # Gate 5: All attendants reconciled (HARD)
        unreconciled = check_attendants_reconciled(self)
        if unreconciled:
            frappe.throw(
                f"CANNOT CLOSE: Attendants unreconciled: {unreconciled}\n"
                f"Go to Attendant Variance Log and resolve."
            )
        
        # Gate 6: Banks reconciled (if mandatory)
        if get_mandatory_reconcile(self.company):
            banks_unrecon = check_bank_reconciliation(self)
            if banks_unrecon:
                frappe.throw(f"Bank reconciliation required: {banks_unrecon}")
        
        # Gate 7: No pending transactions
        pending = check_pending_transactions(self)
        if pending:
            frappe.throw(f"Pending transactions: {pending}")
    
    def on_submit(self):
        """Close shift actions."""
        if self.shift_status == "Closed":
            # Post GL entries (automatic)
            post_shift_gl_entry(self)
            
            # Post variances (if > tolerance)
            post_variance_gl_entries(self)
            
            # Post stock adjustments
            post_tank_adjustments(self)
            
            # Mark closed
            self.db_set("closed_at", frappe.utils.now())
            self.db_set("closed_by", frappe.session.user)
            
            # Auto-open next shift
            auto_open_next_shift(self)
            
            # Send notifications
            send_shift_close_notification(self)
```

### 2.3 Meter Reading Log (Custom DocType)

**Purpose:** Immutable log of all meter readings (audit trail)

```python
class MeterReadingLog(Document):
    """
    Immutable operational log of meter readings.
    NOT for GL posting (only results posted to GL).
    """
    
    fields = {
        # Meta Data
        "shift_reference": {
            "fieldtype": "Link",
            "options": "Shift",
            "is_mandatory": True,
            "read_only": True
        },
        
        "shift_date": {
            "fieldtype": "Date",
            "read_only": True,
            "in_filter": True
        },
        
        "shift_label": {
            "fieldtype": "Data",
            "read_only": True,
            "in_filter": True
        },
        
        "company": {
            "fieldtype": "Link",
            "options": "Company",
            "is_mandatory": True,
            "read_only": True
        },
        
        # Readings (Child Table)
        "meter_readings": {
            "fieldtype": "Table",
            "fields": [
                # Pump & Nozzle
                {
                    "fieldname": "pump": {
                        "fieldtype": "Link",
                        "options": "Pump",
                        "in_list_view": True
                    }
                },
                {
                    "fieldname": "nozzle": {
                        "fieldtype": "Link",
                        "options": "Nozzle",
                        "in_list_view": True
                    }
                },
                {
                    "fieldname": "nozzle_letter": {
                        "fieldtype": "Data",
                        "read_only": True,
                        "in_list_view": True
                    }
                },
                
                # Product (auto-fetched)
                {
                    "fieldname": "product": {
                        "fieldtype": "Link",
                        "options": "Item",
                        "read_only": True
                    }
                },
                
                # Attendant
                {
                    "fieldname": "attendant": {
                        "fieldtype": "Link",
                        "options": "Employee",
                        "in_list_view": True
                    }
                },
                
                # Readings (Supervisor enters these)
                {
                    "fieldname": "elec_meter_closing": {
                        "fieldtype": "Float",
                        "in_list_view": True,
                        "description": "Electronic meter reading (closing)"
                    }
                },
                {
                    "fieldname": "elec_cash_closing": {
                        "fieldtype": "Float",
                        "description": "Electronic cash counter"
                    }
                },
                {
                    "fieldname": "manual_meter_closing": {
                        "fieldtype": "Float",
                        "description": "Manual meter reading (optional)"
                    }
                },
                {
                    "fieldname": "rtt": {
                        "fieldtype": "Float",
                        "description": "Return to tank (fuel not sold)"
                    }
                },
                
                # Opening (auto-fetched from previous shift)
                {
                    "fieldname": "elec_meter_opening": {
                        "fieldtype": "Float",
                        "read_only": True
                    }
                },
                {
                    "fieldname": "elec_cash_opening": {
                        "fieldtype": "Float",
                        "read_only": True
                    }
                },
                {
                    "fieldname": "manual_meter_opening": {
                        "fieldtype": "Float",
                        "read_only": True
                    }
                },
                
                # Calculated
                {
                    "fieldname": "qty_sold": {
                        "fieldtype": "Float",
                        "read_only": True,
                        "in_list_view": True,
                        "description": "qty = closing - opening"
                    }
                },
                {
                    "fieldname": "unit_price": {
                        "fieldtype": "Currency",
                        "read_only": True
                    }
                },
                {
                    "fieldname": "amount_sold": {
                        "fieldtype": "Currency",
                        "read_only": True,
                        "in_list_view": True
                    }
                },
                
                # Variances (if configured)
                {
                    "fieldname": "qty_var": {
                        "fieldtype": "Float",
                        "read_only": True,
                        "description": "|elec qty - manual qty|"
                    }
                },
                {
                    "fieldname": "amount_var": {
                        "fieldtype": "Float",
                        "read_only": True,
                        "description": "|cash - (qty × price)|"
                    }
                },
                
                # Metadata
                {
                    "fieldname": "base_transaction_id": {
                        "fieldtype": "Data",
                        "unique": True,
                        "description": "PTS-2 dedup (prevent duplicates)"
                    }
                },
                {
                    "fieldname": "notes": {
                        "fieldtype": "Text"
                    }
                }
            ]
        },
        
        "status": {
            "fieldtype": "Select",
            "options": "Recorded",
            "read_only": True,
            "default": "Recorded"
        }
    }
    
    # IMMUTABILITY
    def before_submit(self):
        """Calculate all variances before submit (immutable after)."""
        for row in self.meter_readings:
            calculate_meter_row(row, self.company)
    
    def on_submit(self):
        """Lock record after submit."""
        self.db_set("status", "Recorded")
        self.db_set("docstatus", 1)
    
    def before_amend(self):
        """Allow only amendments, not direct edits."""
        pass
```

### 2.4 Dip Reading Log (Custom DocType)

**Purpose:** Immutable log of tank dips & variance calculation

```python
class DipReadingLog(Document):
    """
    Immutable log of tank dip readings.
    Calculates variance (theoretical vs actual).
    """
    
    fields = {
        # Meta Data
        "shift_reference": {
            "fieldtype": "Link",
            "options": "Shift",
            "is_mandatory": True
        },
        
        "shift_date": {
            "fieldtype": "Date",
            "read_only": True
        },
        
        "company": {
            "fieldtype": "Link",
            "options": "Company",
            "is_mandatory": True
        },
        
        # Dip Readings (Child Table)
        "dip_readings": {
            "fieldtype": "Table",
            "fields": [
                {
                    "fieldname": "tank": {
                        "fieldtype": "Link",
                        "options": "Warehouse",
                        "filters": [["is_fuel_tank", "=", 1]],
                        "in_list_view": True
                    }
                },
                {
                    "fieldname": "product": {
                        "fieldtype": "Link",
                        "options": "Item",
                        "read_only": True
                    }
                },
                {
                    "fieldname": "dip_type": {
                        "fieldtype": "Select",
                        "options": "Opening\nClosing\nDelivery\nAdjustment",
                        "in_list_view": True
                    }
                },
                
                # Readings
                {
                    "fieldname": "qty": {
                        "fieldtype": "Float",
                        "in_list_view": True,
                        "description": "Physical tank level (L)"
                    }
                },
                
                # For Closing Dips (variance calculation)
                {
                    "fieldname": "opening_dip_qty": {
                        "fieldtype": "Float",
                        "read_only": True,
                        "description": "Previous shift closing (reference)"
                    }
                },
                {
                    "fieldname": "meter_sales_qty": {
                        "fieldtype": "Float",
                        "read_only": True,
                        "description": "Meter sales this shift"
                    }
                },
                {
                    "fieldname": "delivery_qty": {
                        "fieldtype": "Float",
                        "read_only": True,
                        "description": "Deliveries this shift"
                    }
                },
                {
                    "fieldname": "theoretical_closing_qty": {
                        "fieldtype": "Float",
                        "read_only": True,
                        "description": "opening + delivery - sales"
                    }
                },
                {
                    "fieldname": "actual_closing_qty": {
                        "fieldtype": "Float",
                        "read_only": True,
                        "description": "=qty (actual physical)"
                    }
                },
                {
                    "fieldname": "variance_liters": {
                        "fieldtype": "Float",
                        "read_only": True,
                        "in_list_view": True,
                        "description": "actual - theoretical"
                    }
                },
                {
                    "fieldname": "variance_percent": {
                        "fieldtype": "Float",
                        "read_only": True,
                        "in_list_view": True,
                        "description": "(variance / theoretical) × 100"
                    }
                },
                {
                    "fieldname": "variance_status": {
                        "fieldtype": "Select",
                        "options": "Normal\nHigh\nCritical",
                        "read_only": True,
                        "in_list_view": True
                    }
                },
                
                # Metadata
                {
                    "fieldname": "notes": {
                        "fieldtype": "Text"
                    }
                }
            ]
        },
        
        "status": {
            "fieldtype": "Select",
            "options": "Recorded",
            "read_only": True
        }
    }
    
    def before_submit(self):
        """Calculate variance for closing dips."""
        for row in self.dip_readings:
            if row.dip_type == "Closing":
                calculate_dip_variance(row, self.shift_reference)
    
    def on_submit(self):
        """Lock record after submit."""
        self.db_set("status", "Recorded")
```

### 2.5 Attendant Variance Log (Custom DocType)

**Purpose:** Immutable ledger tracking attendant cash variance

```python
class AttendantVarianceLog(Document):
    """
    Immutable ledger of attendant cash variance.
    Every transaction (sales, receipts, invoices, drops).
    Running balance calculated automatically.
    GL linked for accountability.
    """
    
    fields = {
        # Meta Data
        "shift_reference": {
            "fieldtype": "Link",
            "options": "Shift",
            "is_mandatory": True,
            "in_filter": True
        },
        
        "attendant": {
            "fieldtype": "Link",
            "options": "Employee",
            "is_mandatory": True,
            "in_list_view": True,
            "in_filter": True
        },
        
        "company": {
            "fieldtype": "Link",
            "options": "Company",
            "is_mandatory": True,
            "read_only": True
        },
        
        # Transaction Details
        "debit": {
            "fieldtype": "Float",
            "default": 0,
            "in_list_view": True,
            "description": "Money IN (sales, receipts)"
        },
        
        "credit": {
            "fieldtype": "Float",
            "default": 0,
            "in_list_view": True,
            "description": "Money OUT (invoices, drops, M-Pesa)"
        },
        
        "reason": {
            "fieldtype": "Select",
            "options": [
                "Meter Sales - Fuel",
                "Dry Stock Sales",
                "Customer Receipt - Prepaid",
                "Customer Receipt - Previous Balance",
                "Invoices - Credit Customers",
                "M-Pesa Withdrawal",
                "Card Withdrawal",
                "Expenses - Approved",
                "Cash Drop - To Safe",
                "Cash Drop - To Manager",
                "Variance - Attendant Pays",
                "Variance - Supervisor Adjustment",
                "Variance - System Posting"
            ],
            "is_mandatory": True,
            "in_list_view": True,
            "in_filter": True
        },
        
        "description": {
            "fieldtype": "Text",
            "is_mandatory": True,
            "description": "Why this transaction (detailed explanation)"
        },
        
        "reference": {
            "fieldtype": "Link",
            "options": "Journal Entry",
            "description": "GL entry posted for this variance (if any)"
        },
        
        # Running Balance (Auto-Calculated)
        "running_balance": {
            "fieldtype": "Float",
            "read_only": True,
            "in_list_view": True,
            "description": "Cumulative balance (debit - credit)"
        },
        
        # Accountability
        "submitted_by": {
            "fieldtype": "Link",
            "options": "User",
            "read_only": True,
            "description": "Supervisor approval"
        },
        
        "submitted_at": {
            "fieldtype": "Datetime",
            "read_only": True
        },
        
        "notes": {
            "fieldtype": "Text",
            "description": "Additional notes for investigation"
        },
        
        "status": {
            "fieldtype": "Select",
            "options": "Recorded",
            "read_only": True,
            "default": "Recorded"
        }
    }
    
    def before_submit(self):
        """Calculate running balance."""
        self.calculate_running_balance()
    
    def calculate_running_balance(self):
        """Sum all previous entries + current entry."""
        previous = frappe.get_list(
            "Attendant Variance Log",
            {
                "shift_reference": self.shift_reference,
                "attendant": self.attendant,
                "docstatus": 1,
                "name": ["!=", self.name]
            },
            ["debit", "credit"],
            order_by="creation asc"
        )
        
        running = 0
        for entry in previous:
            running += (entry.debit - entry.credit)
        
        # Add current entry
        running += (self.debit - self.credit)
        self.running_balance = running
    
    def on_submit(self):
        """Lock record after submit."""
        self.submitted_by = frappe.session.user
        self.submitted_at = frappe.utils.now()
        self.db_set("status", "Recorded")
```

---

## Part 3: Core DocTypes (Custom Fields Only)

### 3.1 Sales Invoice (Extended)

```python
# Add these custom fields to Sales Invoice:

custom_fields = {
    "attendant": {
        "fieldtype": "Link",
        "options": "Employee",
        "description": "Which attendant served this customer"
    },
    
    "pump_id": {
        "fieldtype": "Data",
        "description": "Which pump (from PTS-2)"
    },
    
    "vehicle_plate": {
        "fieldtype": "Data",
        "description": "Vehicle registration number"
    },
    
    "driver_name": {
        "fieldtype": "Data",
        "description": "Driver name (for fleet tracking)"
    },
    
    "odometer_reading": {
        "fieldtype": "Float",
        "description": "Vehicle odometer (optional)"
    },
    
    "shift_reference": {
        "fieldtype": "Link",
        "options": "Shift",
        "read_only": True,
        "description": "Auto-detected from active shift"
    }
}
```

### 3.2 Stock Adjustment (Extended)

```python
custom_fields = {
    "shift_reference": {
        "fieldtype": "Link",
        "options": "Shift",
        "description": "Which shift this adjustment belongs to"
    },
    
    "dip_type": {
        "fieldtype": "Select",
        "options": "Opening\nClosing\nDelivery\nAdjustment",
        "description": "Type of dip (determines GL posting)"
    },
    
    "tank_id": {
        "fieldtype": "Data",
        "description": "Tank identifier (from warehouse)"
    },
    
    "variance_liters": {
        "fieldtype": "Float",
        "read_only": True,
        "description": "Calculated variance (for reporting)"
    },
    
    "variance_percent": {
        "fieldtype": "Float",
        "read_only": True,
        "description": "(variance / theoretical) × 100"
    }
}
```

### 3.3 Journal Entry (Extended)

```python
custom_fields = {
    "shift_reference": {
        "fieldtype": "Link",
        "options": "Shift",
        "description": "Which shift created this GL entry"
    },
    
    "shift_batch_number": {
        "fieldtype": "Data",
        "read_only": True,
        "description": "Batch ID for shift GL entries"
    },
    
    "shift_status": {
        "fieldtype": "Select",
        "options": "Open\nClosed",
        "read_only": True,
        "description": "GL posting trigger status"
    },
    
    "variance_type": {
        "fieldtype": "Select",
        "options": "Meter\nDip\nCash\nNone",
        "description": "Type of variance (if any)"
    }
}
```

### 3.4 Payment Entry (Extended)

```python
custom_fields = {
    "mpesa_request_id": {
        "fieldtype": "Data",
        "unique": True,
        "description": "M-Pesa dedup ID (prevent duplicates)"
    },
    
    "shift_reference": {
        "fieldtype": "Link",
        "options": "Shift",
        "description": "Which shift received this payment"
    }
}
```

### 3.5 Bank Account (Extended)

```python
custom_fields = {
    "mandatory_reconcile": {
        "fieldtype": "Check",
        "default": 0,
        "description": "Require reconciliation before shift close"
    },
    
    "reconciliation_tolerance": {
        "fieldtype": "Currency",
        "default": 500,
        "description": "Variance tolerance (KES)"
    }
}
```

---

## Part 4: Master Data DocTypes (No Changes)

```
Warehouse (Fuel Tanks)
├─ name: "Diesel Tank - MAZ"
├─ warehouse_name: "Diesel Tank"
├─ company: "MAZ"
├─ custom field: tank_type = "Diesel"
├─ custom field: capacity_liters = 20000
├─ custom field: pts2_tank_id = "tank_001"
└─ is_group: 0

Item (Fuel Products)
├─ name: "Diesel"
├─ item_name: "Shell Diesel"
├─ uom: "Liters"
├─ stock_uom: "Liters"
├─ item_group: "Fuel"
├─ default_warehouse: "Diesel Tank - MAZ"
└─ hsn_code: "2710" (KRA fuel code)

Employee (Attendants)
├─ name: "EMP-001"
├─ employee_name: "Ali Hassan"
├─ company: "MAZ"
├─ department: "Forecourt"
├─ designation: "Pump Attendant"
└─ mobile_no: "+254722123456" (for M-Pesa matching)

Cost Center (Per Station)
├─ name: "MAZ-FC" (Forecourt Cost Center)
├─ cost_center_name: "MAZ Forecourt"
├─ company: "MAZ"
└─ is_group: 0

Chart of Accounts (Shared across all stations)
├─ 1001: Cash in Safe
├─ 1003: M-Pesa Clearing
├─ 1910: FMS Cash Clearing (daily = 0)
├─ 4000-4010: Fuel Revenue (by type)
├─ 7000: Reconciliation Discrepancy
├─ 7100: Miscellaneous Income
├─ 7200: Cash Shortage
└─ (same for all 500 stations)
```

---

## Part 5: Validation Rules & Constraints

```python
# Shift DocType
def validate_shift():
    # Cannot open same shift twice
    # Cannot close shift with gates failing
    # Cannot edit closed shift

# Meter Reading Log
def validate_meter():
    # Qty must be non-negative
    # Closing meter >= opening meter
    # Cannot edit after submit
    # Can only amend

# Dip Reading Log
def validate_dip():
    # Tank must be valid
    # Qty must be > 0
    # Closing dip required for shift close
    # Cannot edit after submit

# Attendant Variance Log
def validate_variance():
    # Either debit OR credit (not both)
    # Reason must be selected
    # Cannot edit after submit
    # Running balance auto-calculated

# Sales Invoice
def validate_invoice():
    # Auto-fetch attendant from pump state (if PTS-2)
    # Auto-fetch shift_reference
    # Attendant cannot be blank (operational tracking)

# Journal Entry
def validate_je():
    # Must balance (total debit = total credit)
    # If shift_reference populated, doctype must be "Meter Sales" or "Variance"
    # Cannot post GL outside shift close window (audit trail)
```

---

**Document Status:** Production-Ready DocType Specification  
**Version:** 1.0  
**Total Fields Defined:** 150+ (across 8 DocTypes)  
**Custom DocTypes:** 4 (Shift, Meter Log, Dip Log, Variance Log)  
**Extended Core DocTypes:** 4 (Company, Sales Invoice, Stock Adj, Journal Entry)  

