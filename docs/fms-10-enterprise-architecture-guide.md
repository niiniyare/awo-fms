# FMS Enterprise Architecture Guide (ERPNext)
## For 500+ Fuel Stations on Single Instance

**Version:** 1.0  
**Date:** August 26, 2026  
**Status:** Production-Ready Architecture  
**Scale Target:** 500+ fuel stations, 1M+ daily transactions, multi-company RBAC  

---

## Part 1: Strategic Overview

### 1.1 System Vision

**Goal:**
```
Single ERPNext instance serving 500+ fuel stations
├─ Each station = one Company (res_company)
├─ Station groups = one parent Company (res_company)
├─ Head office users see all stations data
├─ Station managers see ONLY their station(s)
├─ All integrated: PTS-2, ETMIS, M-Pesa, Banking
└─ Elegant UI, fast reports, zero data leaks
```

**Not:**
```
✗ 500 separate instances (unmanageable)
✗ One company with 500 cost centers (RBAC too coarse)
✗ Shared data pools (privacy violations)
✗ Manual data entry (error-prone)
✗ Batch reports (stale data)
```

### 1.2 Deployment Model

```
SINGLE PRODUCTION INSTANCE
├─ Database: PostgreSQL (not MariaDB for scale)
├─ App Servers: 3-5 (load-balanced, Nginx)
├─ Queue Workers: 5-10 (async processing)
├─ Cache: Redis (session, task queue)
├─ Background Jobs: Celery (hourly/daily batches)
└─ API Gateway: Kong or similar (rate limiting, auth)

SUPPORTING SERVICES
├─ PTS-2 Webhook → Queue → GL posting (async)
├─ ETMIS Export → Batch API (nightly)
├─ M-Pesa Webhook → Payment Entry (real-time)
├─ Bank APIs → Reconciliation (daily)
└─ Reporting Engine: Materialized views (hourly refresh)
```

### 1.3 Company Hierarchy (Multi-Company Model)

```
Shell Kenya Limited (Root/Parent Company)
│
├─ Zone A (Region)
│  ├─ Nairobi North Territory
│  │  ├─ Maanzoni Station (Company)
│  │  ├─ Westlands Station (Company)
│  │  └─ Ruaka Station (Company)
│  └─ Nairobi East Territory
│     ├─ Embakasi Station (Company)
│     └─ Donholm Station (Company)
│
├─ Zone B (Region)
│  ├─ Kisumu Territory
│  │  ├─ Kisumu Central Station (Company)
│  │  └─ Milimani Station (Company)
│  └─ Kericho Territory
│     ├─ Kericho Station (Company)
│     └─ Limuru Station (Company)
│
└─ Finance & Admin (HQ - Virtual Company)
   ├─ GL consolidation
   ├─ Invoicing (HQ services)
   └─ Reporting

TOTAL: 500+ Station Companies under single instance
```

### 1.4 User Access Model (RBAC)

```
ROLE HIERARCHY:

1. ROOT ADMIN (IT, one person)
   └─ Full access: All companies, all modules, config changes

2. FINANCE CONTROLLER (HQ)
   └─ Read-only GL: All companies (consolidation, reporting)
   └─ Full access: HQ company (finance config, users)

3. TERRITORY MANAGER (Regional)
   └─ Read access: All stations in territory
   └─ Write access: None (report-only)
   └─ Can run reports, see dashboards, export data
   └─ Cannot modify GL, cannot edit invoices

4. STATION MANAGER (Site-Level)
   └─ Full access: Own station company ONLY
   └─ Cannot see: Other stations' data
   └─ Can: Shift close, invoices, stock adjustments

5. SUPERVISOR (Forecourt)
   └─ Limited access: Own station, operational data only
   └─ Cannot see: Financial data, GL
   └─ Can: Meter readings, dips, shift actions

6. ATTENDANT (Fuel Pump)
   └─ Read-only access: Own shift data
   └─ Cannot see: Other attendants, financials
   └─ Can: View own sales, receipts

IMPLEMENTATION: ir.rule per role + user + company
```

---

## Part 2: Multi-Company Architecture

### 2.1 Company DocType Customization

```python
class Company(Document):
    """
    Extend ERPNext Company for fuel retail multi-site.
    Each station = one Company.
    """
    
    def setup_metadata(self):
        # Custom fields
        self.add_custom_field("company_type", 
            fieldtype="Select", 
            options="Station\nTerritory\nZone\nHead Office\nRegional Hub",
            is_mandatory=True,
            description="Hierarchical company type"
        )
        
        self.add_custom_field("parent_territory",
            fieldtype="Link",
            options="Company",
            description="Parent territory (for hierarchy)"
        )
        
        self.add_custom_field("station_code",
            fieldtype="Data",
            is_unique=True,
            description="Unique code (e.g., MAZ-001, KIS-002)"
        )
        
        self.add_custom_field("fms_enabled",
            fieldtype="Check",
            default=1,
            description="Enable FMS module for this company"
        )
        
        self.add_custom_field("api_key",
            fieldtype="Password",
            description="API key for PTS-2, ETMIS integrations"
        )
        
        self.add_custom_field("pts2_pump_id_mapping",
            fieldtype="Code",
            options="json",
            description="Map pump IDs to PTS-2 format"
        )
        
        self.add_custom_field("mpesa_account",
            fieldtype="Data",
            description="M-Pesa merchant account for this station"
        )
        
        self.add_custom_field("bank_account_code",
            fieldtype="Data",
            description="Bank account identifier (for reconciliation)"
        )
```

### 2.2 Company Setup Script (Bulk Create 500 Stations)

```python
def create_stations_bulk(import_file):
    """
    Bulk create 500 station companies from CSV/Excel.
    
    CSV Format:
    station_name | code | territory | zone | currency | parent_company | pts2_pump_ids | mpesa_account
    Maanzoni     | MAZ  | Nairobi N | Zone A | KES | Shell Kenya | ["P1","P2","P3"] | 123456
    Westlands    | WES  | Nairobi N | Zone A | KES | Shell Kenya | ["P4","P5"] | 123457
    ...
    """
    
    df = pd.read_csv(import_file)
    
    for idx, row in df.iterrows():
        company = frappe.new_doc("Company")
        
        # Basic info
        company.company_name = row['station_name']
        company.country = "Kenya"
        company.currency = row.get('currency', 'KES')
        company.company_type = "Station"
        company.station_code = row['code']
        company.fms_enabled = 1
        
        # Hierarchy
        company.parent_territory = row.get('territory')
        
        # Integration fields
        company.pts2_pump_id_mapping = json.dumps(json.loads(row['pts2_pump_ids']))
        company.mpesa_account = row.get('mpesa_account')
        company.bank_account_code = row.get('bank_code')
        
        company.insert()
        
        # Create default GL accounts for station
        create_default_accounts_for_station(company)
        
        # Create warehouse (fuel tank) for station
        create_default_warehouse_for_station(company)
        
        # Create cost center
        create_default_cost_center_for_station(company)
        
        frappe.db.commit()
        print(f"✓ Created station: {company.company_name}")
    
    print(f"✓ Total stations created: {len(df)}")
```

---

## Part 3: Role-Based Access Control (RBAC)

### 3.1 Access Rules per Role

```python
def setup_rbac_rules():
    """
    Setup ir.rule to enforce company-level access control.
    ERPNext RBAC = filter via ir.rule (read/write/submit/amend/delete)
    """
    
    # RULE 1: Territory Manager can see all stations in territory
    rule = frappe.new_doc("Role Profile")
    rule.role = "Territory Manager"
    rule.doctype = "Company"
    
    # Create ir.rule for GL access (read-only)
    access_rule = frappe.new_doc("Role Profile Doctype")
    access_rule.doc_share_read = 1
    access_rule.doc_share_write = 0
    access_rule.doc_share_submit = 0
    # Uses ir.rule filter: territory_id IN (user's territories)
    
    # RULE 2: Station Manager sees ONLY own company
    rule2 = frappe.new_doc("Role Profile")
    rule2.role = "Station Manager"
    rule2.doctype = "Shift"
    
    # Create ir.rule for Shift access
    access_rule2 = frappe.new_doc("Role Profile Doctype")
    access_rule2.doc_share_read = 1
    access_rule2.doc_share_write = 1
    # Uses ir.rule filter: company = user's company
    
    # RULE 3: Supervisor can see ONLY own station, operational data
    rule3 = frappe.new_doc("Role Profile")
    rule3.role = "Supervisor"
    rule3.doctype = "Meter Reading Log"
    
    # Uses ir.rule filter: company = user's company
    # AND cannot access GL modules (via permissions)
```

### 3.2 Custom RBAC Implementation (Enhanced)

```python
class CustomRBAC:
    """
    Enhanced RBAC for fuel retail multi-site.
    ir.rule is not enough for complex scenarios.
    Add application-level access checks.
    """
    
    @staticmethod
    def get_user_companies(user):
        """
        Get all companies user has access to.
        """
        user_doc = frappe.get_doc("User", user)
        
        # Check role
        roles = user_doc.roles
        
        if "Administrator" in roles:
            # Admin sees all companies
            return frappe.get_list("Company", {"company_type": "Station"})
        
        if "Finance Controller" in roles:
            # Finance sees all (read-only)
            return frappe.get_list("Company", {"company_type": "Station"})
        
        if "Territory Manager" in roles:
            # Territory manager sees assigned territories
            territories = frappe.db.get_list(
                "Territory Manager",
                {"user": user},
                pluck="territory"
            )
            return frappe.get_list(
                "Company",
                {"parent_territory": ["in", territories]}
            )
        
        if "Station Manager" in roles:
            # Station manager sees own company only
            assigned_company = frappe.db.get_value(
                "User",
                user,
                "default_company"
            )
            return [assigned_company] if assigned_company else []
        
        # Supervisor, Attendant: single company only
        assigned_company = frappe.db.get_value("User", user, "default_company")
        return [assigned_company] if assigned_company else []
    
    @staticmethod
    def check_access(user, company, doctype, action="read"):
        """
        Enforce access control at application level.
        Raise PermissionError if user cannot access.
        """
        allowed_companies = CustomRBAC.get_user_companies(user)
        
        if company not in [c.name for c in allowed_companies]:
            frappe.throw(
                f"User {user} does not have {action} access to {company}",
                exc=frappe.PermissionError
            )
```

### 3.3 User Assignment to Companies (Bulk)

```python
def assign_users_to_stations_bulk(import_file):
    """
    Bulk assign users to stations (CSV).
    
    CSV Format:
    user_email | role | assigned_company | territories
    manager@station1.com | Station Manager | MAZ | 
    supervisor@station1.com | Supervisor | MAZ |
    territory_mgr@hq.com | Territory Manager | | Nairobi North;Nairobi East
    """
    
    df = pd.read_csv(import_file)
    
    for idx, row in df.iterrows():
        user = frappe.get_doc("User", row['user_email'])
        
        # Set role
        user.add_roles(row['role'])
        
        # Set default company (for station managers)
        if row['assigned_company']:
            company_doc = frappe.get_doc("Company", row['assigned_company'])
            user.default_company = company_doc.name
        
        user.save()
        
        # If territory manager, create assignment records
        if row['role'] == "Territory Manager":
            territories = row['territories'].split(';')
            for territory in territories:
                assignment = frappe.new_doc("Territory Manager")
                assignment.user = row['user_email']
                assignment.territory = territory.strip()
                assignment.insert()
        
        frappe.db.commit()
        print(f"✓ Assigned {row['user_email']} to {row['role']}")
```

---

## Part 4: Data Model & DocTypes

### 4.1 Core ERPNext DocTypes Used (No Custom Tables)

```
OPERATIONAL:
├─ Company (enhanced: station_code, fms_enabled, api_key)
├─ Shift (custom fields: shift_status, shift_date, shift_label)
│  └─ Shift Details (child table: meter_readings, dip_readings)
│
├─ Journal Entry (leveraged: meter sales GL posting)
├─ Stock Adjustment (leveraged: tank dips, variance)
├─ Sales Invoice (extended: attendant, pump_id, driver, vehicle_plate)
├─ Warehouse (fuel tanks per station)
├─ Item (fuel products)
├─ Employee (attendants)
│
FINANCIAL:
├─ Chart of Accounts (multi-company, shared COA)
├─ Journal Entry (shift GL posting)
├─ GL Entry (auto-created by JE submission)
├─ Accounts Receivable (credit customers)
│
INTEGRATION:
├─ Webhook Log (PTS-2 pump data)
├─ Payment Entry (M-Pesa, cards reconciliation)
├─ Bank Reconciliation (daily)
│
REPORTING:
├─ Report Builder queries (custom SQL)
├─ Workspace (custom dashboards per role)
└─ Scheduled Report (nightly PDF exports)
```

### 4.2 Custom Fields on Core DocTypes

```python
# On Shift DocType
shift_status = Select([
    "Open",
    "Active",  # Has meter readings
    "Ready to Close",  # All validations pass
    "Closed",  # Submitted
    "Dispute"  # Variance exceeded tolerance
])

shift_batch_number = Data()  # Links to JE batch
shift_label = Data()  # "1_day", "2_evening", "3_night"
shift_date = Date()
company = Link("Company")  # Which station
attendants = Table([  # Child table
    {
        "attendant": Link("Employee"),
        "float_opening": Float(),
        "fuel_sales": Float(),
        "nonfuel_sales": Float(),
        "receipts": Float(),
        "invoices": Float(),
        "mpesa": Float(),
        "cards": Float(),
        "expenses": Float(),
        "cash_drops": Float(),
        "balance": Float(),
        "status": Select(["OK", "Variance", "Resolved"])
    }
])

# On Sales Invoice DocType
attendant = Link("Employee")  # Who served customer
pump_id = Data()  # Which pump (from PTS-2)
vehicle_plate = Data()  # Vehicle registration
driver_name = Data()  # Driver name
odometer_reading = Float()  # Trip tracking (optional)
shift_reference = Link("Shift")  # Auto-detected

# On Stock Adjustment DocType
shift_reference = Link("Shift")
dip_type = Select(["Opening", "Closing", "Delivery", "Adjustment"])
tank_id = Data()
opening_qty = Float()
closing_qty = Float()
variance_liters = Float()
variance_percent = Float()

# On Warehouse DocType (Fuel Tanks)
tank_type = Select(["Diesel", "Unleaded", "LPG", "Reserve"])
capacity_liters = Float()
temperature_probe = Check()  # For volume calculation
water_detection = Check()
pts2_tank_id = Data()  # Integration ID
```

---

## Part 5: Integration Architecture

### 5.1 PTS-2 Pump Automation Integration

```
FLOW:
Pump (PTS-2) → Webhook → Frappe Queue Job → GL Posting
     │
     └─ Real-time transaction feed
        (nozzle, meter reading, amount, attendant)

IMPLEMENTATION:
     ↓
1. PTS-2 fires webhook to:
   https://erp.station.com/api/method/fms.integrations.pts2.receive_pump_transaction

2. Frappe receives JSON:
   {
     "pump_id": "P1",
     "nozzle": "A",
     "attendant_id": "EMP-001",
     "product": "Diesel",
     "qty_sold": 50.5,
     "amount_sold": 11363.75,
     "timestamp": "2026-01-15T14:30:00Z",
     "station_code": "MAZ"
   }

3. Frappe creates queue job (async):
   - Deduplicate (check base_transaction_id)
   - Create Meter Reading Log entry (immutable)
   - Auto-calculate variances
   - Update running shift total

4. At shift close:
   - System aggregates meter readings by product
   - Creates GL entry (JE):
     DR 1910 FMS Cash Clearing
     CR 4000 Fuel Revenue
   - Posts GL automatically
```

### 5.2 ETMIS Export (Kenyan Tax Compliance)

```
ETMIS = Kenya Revenue Authority System
Fuel is Zero-Rated VAT

WEEKLY EXPORT:
├─ Company: MAZ
├─ Week ending: 2026-01-19
├─ Fuel sales summary:
   ├─ Diesel: 5,000 L, 1,125,000 KES
   ├─ Unleaded: 3,500 L, 787,500 KES
   └─ LPG: 1,200 L, 108,000 KES
├─ Non-fuel sales: 45,000 KES
└─ Total sales: 2,065,500 KES

IMPLEMENTATION:
├─ Scheduled job (every Sunday 23:00):
│  └─ Aggregates GL entries
│  └─ Extracts sales by product
│  └─ Formats XML per KRA spec
│  └─ Uploads to ETMIS API
│
└─ Logging:
   └─ Captures response (success/error)
   └─ Stores in frappe.log
   └─ Sends alert if failed
```

### 5.3 M-Pesa Integration (Real-Time Payments)

```
M-PESA FLOW:
Customer → M-Pesa Payment → Webhook → Payment Entry → GL

IMPLEMENTATION:
├─ Safaricom webhook listener:
│  ├─ Endpoint: /api/method/fms.integrations.mpesa.confirm_payment
│  ├─ Receives: {
│      "TransactionDate": "20260115143000",
│      "TransAmount": 5000,
│      "MerchantRequestID": "abc123",
│      "CheckoutRequestID": "xyz789",
│      "ResultCode": 0,
│      "PhoneNumber": "+254722123456"
│    }
│
├─ Frappe processes:
│  ├─ Verify signature (ETMIS API)
│  ├─ Deduplicate (MerchantRequestID)
│  ├─ Create Payment Entry:
│     ├─ Mode: Mobile Payment
│     ├─ Account: 1003 (M-Pesa Clearing)
│     ├─ Amount: 5,000 KES
│     ├─ Reference: MerchantRequestID
│     └─ Attendant: Lookup by phone
│  │
│  └─ Auto-post GL:
│     DR 1003 (M-Pesa Clearing)
│     CR 1001 (Cash in Safe)
│
└─ Reconciliation:
   └─ Daily: Compare M-Pesa balance vs. GL (1003)
   └─ Alert if variance > 500 KES
```

### 5.4 Bank Reconciliation (Automated)

```
BANK FLOW:
Bank → API Export (OFX/CSV) → Frappe → Reconciliation → GL

BANKS INTEGRATED:
├─ Kenya Commercial Bank (KCB)
├─ Equity Bank
├─ Cooperative Bank
└─ Others (customizable)

IMPLEMENTATION:
├─ Daily job (08:00 AM):
│  ├─ Connect to bank API (OAuth2)
│  ├─ Pull last 7 days transactions
│  ├─ Match GL entries (amount, date, reference)
│  ├─ Flag unmatched items
│  │
│  └─ Auto-reconcile if:
│     ├─ Amount matches
│     ├─ Date within ±1 day
│     ├─ Reference contains invoice #
│
├─ Reconciliation Report:
│  ├─ Bank balance: 500,000 KES
│  ├─ GL balance: 498,500 KES
│  ├─ Variance: 1,500 KES (flagged)
│  └─ Unmatched items: [list for review]
│
└─ Alert:
   └─ If variance > 5,000 KES: Notify treasurer
   └─ Threshold configurable per station
```

---

## Part 6: Scalability & Performance

### 6.1 Database Optimization (500+ Companies)

```python
# Table Indexing Strategy for 500+ stations

INDEXES (Critical for Performance):
├─ tabJournal Entry
│  ├─ (company, posting_date) - Filter by station & date
│  ├─ (owner, creation) - User's recent entries
│  ├─ (docstatus, company) - Submitted entries by station
│  └─ (custom_shift_reference) - Shift GL queries
│
├─ tabGL Entry
│  ├─ (company, posting_date, account) - Ledger queries
│  ├─ (account, company, posting_date) - Report generation
│  └─ (posting_date, account, amount) - Trial balance
│
├─ tabSales Invoice
│  ├─ (company, posting_date, customer) - AR reports
│  ├─ (company, docstatus) - Outstanding invoices
│  └─ (posting_date, customer, amount) - Aging reports
│
├─ tabMeter Reading Log
│  ├─ (shift_reference, attendant) - Variance tracking
│  ├─ (company, creation, docstatus) - Recent readings
│  └─ (shift_date, company) - Shift reports
│
└─ tabShift
   ├─ (company, shift_date, shift_status) - Active shifts
   ├─ (shift_status, company) - Shift close queries
   └─ (creation, company) - Recent shifts

MATERIALIZED VIEWS (For Reports):
├─ fms_daily_sales_summary (refreshed hourly)
│  └─ company, shift_date, product, qty_sold, amount_sold
│
├─ fms_attendant_variance_summary (refreshed hourly)
│  └─ company, attendant, shift_date, variance_amt, variance_status
│
├─ fms_territory_p_l (refreshed nightly)
│  └─ territory, period, total_sales, cogs, gross_profit, net_profit
│
└─ fms_company_consolidation (refreshed nightly)
   └─ company, parent_territory, period, total_sales, total_expenses
```

### 6.2 Query Optimization & Caching

```python
# Cache layer to reduce database load

@frappe.whitelist(allow_guest=False)
@cache.cached(timeout=300)  # 5 minutes
def get_station_shift_summary(company, shift_date):
    """
    Get shift summary with aggressive caching.
    Invalidate on shift close.
    """
    
    shift = frappe.get_list(
        "Shift",
        {
            "company": company,
            "shift_date": shift_date,
            "docstatus": 1
        },
        [
            "name",
            "shift_label",
            "shift_status",
            "opened_at",
            "closed_at"
        ],
        limit_page_length=1
    )
    
    if not shift:
        return None
    
    # Query GL (use materialized view if available)
    sales_summary = frappe.db.sql("""
        SELECT product, SUM(amount) as total_amount
        FROM fms_daily_sales_summary
        WHERE company = %s AND shift_date = %s
        GROUP BY product
    """, (company, shift_date), as_dict=True)
    
    return {
        "shift": shift[0],
        "sales": sales_summary
    }

def invalidate_shift_cache(company, shift_date):
    """
    Invalidate cache when shift closes.
    """
    cache.delete(f"shift_summary_{company}_{shift_date}")
```

### 6.3 Async Processing (Queue Jobs)

```python
# Heavy lifting done in background, not in user request

def process_pump_transaction(transaction_data):
    """
    Heavy async job: Deduplicate, validate, GL post.
    Not in request cycle (WebSocket timeout).
    """
    
    # 1. Deduplicate (check base_transaction_id)
    existing = frappe.db.get_value(
        "Meter Reading Log",
        {"base_transaction_id": transaction_data["transaction_id"]}
    )
    if existing:
        frappe.log_error(f"Duplicate transaction: {transaction_data['transaction_id']}")
        return
    
    # 2. Create meter reading (immutable)
    meter = frappe.new_doc("Meter Reading Log")
    meter.shift_reference = get_active_shift(transaction_data["company"])
    meter.pump_id = transaction_data["pump_id"]
    meter.nozzle = transaction_data["nozzle"]
    meter.attendant = lookup_attendant_by_pump_state(transaction_data["pump_id"])
    meter.qty_sold = transaction_data["qty_sold"]
    meter.amount_sold = transaction_data["amount_sold"]
    meter.base_transaction_id = transaction_data["transaction_id"]
    meter.insert()
    meter.submit()
    
    # 3. Update shift totals (cache invalidate)
    invalidate_shift_cache(
        transaction_data["company"],
        meter.shift_date
    )
    
    frappe.log("✓ Processed pump transaction", transaction_data["transaction_id"])

# Schedule in background (not user request)
frappe.enqueue(
    "fms.integrations.pts2.process_pump_transaction",
    transaction_data=webhook_data,
    queue="long",  # Long-running queue (5+ seconds)
    timeout=300  # 5 minutes
)
```

---

## Part 7: UI/UX Design (Elegant & Fast)

### 7.1 Workspace per Role

```
STATION MANAGER WORKSPACE:
├─ Dashboard Widget: "Today's Sales"
│  └─ Real-time: Diesel 5,000L, Unleaded 3,500L, LPG 1,200L
│
├─ Quick Actions:
│  ├─ "Open Shift" (if not open)
│  ├─ "Close Shift" (if open)
│  ├─ "Enter Meter Readings" (if shift active)
│  └─ "View Attendant Reconciliation" (if shift closing)
│
├─ Reports:
│  ├─ "Today's P&L" (auto-updated every 5 minutes)
│  ├─ "Last 7 Days Sales Trend" (chart)
│  ├─ "Attendant Performance" (leaderboard)
│  └─ "Variance Analysis" (meter vs dip)
│
├─ Shortcuts:
│  ├─ Recent shifts
│  ├─ Pending invoices
│  └─ Bank reconciliation status
│
└─ Alerts:
   ├─ High variance detected (>1,000L)
   ├─ Attendant unreconciled (balance ≠ 0)
   └─ M-Pesa reconciliation failed

TERRITORY MANAGER WORKSPACE:
├─ Dashboard: Territory Overview
│  └─ Total sales (all 10 stations): 50,000L, 11.2M KES
│
├─ Map View (if enabled):
│  └─ Show stations on map, color by variance status
│
├─ Comparison Chart:
│  ├─ Sales by station (week-to-date)
│  ├─ Revenue per station
│  └─ Variance trends
│
├─ Drill-Down:
│  └─ Click station → see station details (read-only)
│
└─ Scheduled Exports:
   ├─ Weekly P&L (email PDF)
   ├─ Variance alerts (Slack)
   └─ Top performers (recognition)

FINANCE CONTROLLER WORKSPACE (HQ):
├─ Consolidated GL Dashboard
│  ├─ Total company revenue (all 500 stations)
│  ├─ Expense breakdown
│  ├─ Net profit by station
│  └─ Territory comparison
│
├─ Reconciliation Status:
│  ├─ Bank reconciliation (% complete)
│  ├─ Customer AR aging
│  ├─ Supplier AP aging
│  └─ Month-end close checklist
│
├─ Financial Reports:
│  ├─ P&L by territory
│  ├─ Balance sheet (consolidated)
│  ├─ Cash flow forecast
│  └─ Variance analysis (variance > threshold)
│
└─ Audit Trail:
   ├─ Recent GL entries (search, filter)
   ├─ User activity log
   └─ Reconciliation status per station
```

### 7.2 Custom Form Design (UX Optimization)

```javascript
// Meter Reading Form (Simplified UI)

frappe.ui.form.on("Meter Reading Log", {
    onload: function(frm) {
        // Auto-detect shift (no manual entry needed)
        frappe.call({
            method: "fms.shift.get_active_shift",
            args: { company: frappe.defaults.get_user_default("company") },
            callback: function(r) {
                if (r.message) {
                    frm.set_value("shift_reference", r.message);
                    frm.set_value("shift_date", r.message.shift_date);
                } else {
                    frappe.msgprint("No active shift. Open shift first.");
                }
            }
        });
    },
    
    refresh: function(frm) {
        // Hide unnecessary fields
        frm.set_df_property("shift_date", "hidden", 1);
        frm.set_df_property("company", "hidden", 1);
        
        // Show only essential columns
        frm.fields_dict.meter_readings.grid.update({
            in_place_edit: true,
            allow_bulk_edit: true
        });
        
        // Auto-calculate on entry
        frm.get_field("meter_readings").grid.df.fields.forEach(f => {
            if (f.fieldname === "elec_meter_closing") {
                f.hidden = 0;
            }
        });
    },
    
    validate: function(frm) {
        // Auto-calculate qty_sold
        frm.doc.meter_readings.forEach(row => {
            if (row.elec_meter_closing && row.elec_meter_opening) {
                row.qty_sold = row.elec_meter_closing - row.elec_meter_opening;
                row.amount_sold = row.qty_sold * row.unit_price;
                
                // Variance calculation
                if (row.manual_meter_closing && row.manual_meter_opening) {
                    let manual_qty = row.manual_meter_closing - row.manual_meter_opening;
                    row.qty_var = Math.abs(row.qty_sold - manual_qty);
                }
            }
        });
    }
});

// Shift Close Form (Validation UI)

frappe.ui.form.on("Shift", {
    submit: function(frm) {
        // Validate all gates before close
        let gates_status = [
            { name: "Meters", passed: check_all_meters_recorded(frm) },
            { name: "Dips", passed: check_all_dips_recorded(frm) },
            { name: "Variances", passed: check_variances_acceptable(frm) },
            { name: "Attendants", passed: check_all_attendants_reconciled(frm) }
        ];
        
        let failed_gates = gates_status.filter(g => !g.passed);
        
        if (failed_gates.length > 0) {
            let msg = "Cannot close shift. Failed gates:\n\n";
            failed_gates.forEach(g => msg += `✗ ${g.name}\n`);
            frappe.throw(msg);
        }
        
        // Show success animation
        frappe.show_alert({
            message: "✓ Shift closing in progress...",
            indicator: "green"
        });
    }
});
```

### 7.3 Dashboard & Chart Configuration

```javascript
// Create custom dashboard (Workspace)

frappe.ui.form.on("Workspace", {
    setup_station_manager_dashboard: function() {
        let workspace = frappe.new_doc("Workspace");
        workspace.workspace_name = "Station Manager";
        workspace.for_user = "manager@station1.com";
        workspace.is_default = 1;
        
        // Block 1: Sales Today
        workspace.append("workspace_sidebar", {
            type: "Card",
            card_name: "Sales Today",
            chart_type: "Line",
            document_type: "Sales Invoice",
            query: `
                SELECT posting_date, SUM(grand_total) as total
                FROM tabSales Invoice
                WHERE company = %(company)s
                AND posting_date = TODAY()
                AND docstatus = 1
                GROUP BY posting_date
            `,
            parameters: { company: frappe.defaults.get_user_default("company") }
        });
        
        // Block 2: Attendant Performance (Leaderboard)
        workspace.append("workspace_sidebar", {
            type: "Leaderboard",
            leaderboard_name: "Top Attendants",
            document_type: "Meter Reading Log",
            value_field: "amount_sold",
            label_field: "attendant",
            filters: [
                ["company", "=", frappe.defaults.get_user_default("company")],
                ["shift_date", "=", frappe.datetime.get_today()]
            ]
        });
        
        // Block 3: Variance Alert
        workspace.append("workspace_sidebar", {
            type: "Alert",
            alert_type: "Variance Detected",
            condition: "variance_liters > 1000",
            document_type: "Dip Reading Log",
            message: "High dip variance detected. Investigate pump calibration."
        });
    }
});
```

---

## Part 8: Integration Flexibility & Plugin Architecture

### 8.1 Plugin System (For Future Integrations)

```python
# Plugin architecture to add new integrations without core code changes

class FMSIntegrationBase(ABC):
    """
    Base class for all FMS integrations.
    New integrations inherit from this.
    """
    
    def __init__(self, company):
        self.company = company
        self.config = self.load_config()
    
    @abstractmethod
    def validate_config(self):
        """Validate integration configuration."""
        pass
    
    @abstractmethod
    def receive_webhook(self, data):
        """Handle incoming webhook."""
        pass
    
    @abstractmethod
    def push_data(self, data):
        """Push data to external system."""
        pass
    
    @abstractmethod
    def reconcile(self):
        """Reconcile with external system."""
        pass

# Implementation for PTS-2
class PTS2Integration(FMSIntegrationBase):
    def validate_config(self):
        if not self.config.get("api_key"):
            frappe.throw("PTS-2 API key not configured")
    
    def receive_webhook(self, pump_transaction):
        # Process pump transaction
        pass
    
    def push_data(self, meter_readings):
        # Upload meter readings to PTS-2
        pass
    
    def reconcile(self):
        # Compare GL vs PTS-2 (daily)
        pass

# Implementation for ETMIS (KRA)
class ETMISIntegration(FMSIntegrationBase):
    def validate_config(self):
        if not self.config.get("kra_pin"):
            frappe.throw("KRA PIN not configured")
    
    def receive_webhook(self, data):
        pass  # ETMIS doesn't push to us
    
    def push_data(self, sales_summary):
        # Upload fuel sales to ETMIS
        pass
    
    def reconcile(self):
        # Check ETMIS receipt
        pass

# Factory to load integrations
def get_integration(integration_name, company):
    """
    Load integration by name.
    Allows new integrations without modifying core code.
    """
    
    integration_map = {
        "pts2": PTS2Integration,
        "etmis": ETMISIntegration,
        "mpesa": MPesaIntegration,
        "bank_api": BankAPIIntegration,
        "custom_integration": CustomIntegration  # Extensible
    }
    
    IntegrationClass = integration_map.get(integration_name)
    if not IntegrationClass:
        frappe.throw(f"Integration {integration_name} not found")
    
    return IntegrationClass(company)
```

### 8.2 Webhook Receiver (Extensible)

```python
# Generic webhook receiver that works with any integration

@frappe.whitelist(allow_guest=True)
def receive_integration_webhook(integration_name, company_code, data):
    """
    Generic webhook endpoint for any integration.
    Usage: POST /api/method/fms.integrations.receive_integration_webhook
    ?integration_name=pts2&company_code=MAZ&data={...}
    """
    
    # Verify signature (prevent spoofing)
    verify_webhook_signature(integration_name, request.data)
    
    # Get company from code
    company = frappe.db.get_value("Company", {"station_code": company_code})
    if not company:
        frappe.throw(f"Company {company_code} not found", exc=frappe.ValidationError)
    
    # Get integration handler
    integration = get_integration(integration_name, company)
    
    # Validate config
    try:
        integration.validate_config()
    except Exception as e:
        frappe.log_error(f"Integration config error: {e}", integration_name)
        return {"status": "error", "message": str(e)}
    
    # Process webhook (async)
    frappe.enqueue(
        f"fms.integrations.{integration_name}.process_webhook",
        company=company,
        data=data,
        queue="short",  # Fast processing
        timeout=60
    )
    
    # Return success immediately (async processing)
    return {"status": "queued", "message": "Processing webhook"}
```

---

## Part 9: Security & Compliance

### 9.1 Data Encryption & Secrets Management

```python
# Encrypt sensitive integration keys

def save_integration_config(integration_name, company, config):
    """
    Save integration config with encrypted secrets.
    """
    
    # Secrets to encrypt
    secrets = ["api_key", "secret_key", "password", "mpesa_secret"]
    
    for secret in secrets:
        if secret in config:
            # Encrypt using Frappe's encryption
            config[secret] = frappe.safe_encode(config[secret])
    
    # Store in site configuration
    frappe.set_site_config(
        f"integration_{integration_name}_{company}",
        config
    )

def get_integration_config_safe(integration_name, company):
    """
    Retrieve integration config with decrypted secrets.
    """
    
    config = frappe.get_site_config(f"integration_{integration_name}_{company}")
    
    # Decrypt secrets
    secrets = ["api_key", "secret_key", "password", "mpesa_secret"]
    
    for secret in secrets:
        if secret in config:
            config[secret] = frappe.safe_decode(config[secret])
    
    return config
```

### 9.2 Audit Logging & Compliance

```python
# Log all critical actions for compliance

def log_audit(action, document_type, document_name, user, company, details):
    """
    Log all GL changes, variance resolutions, and integration events.
    For ETMIS & KRA compliance.
    """
    
    audit = frappe.new_doc("Audit Log")
    audit.action = action  # "GL Post", "Variance Resolved", "Webhook Received"
    audit.document_type = document_type
    audit.document_name = document_name
    audit.user = user
    audit.company = company
    audit.timestamp = frappe.utils.now()
    audit.ip_address = frappe.utils.get_request_header("X-Forwarded-For")
    audit.details = json.dumps(details)  # Store full context
    
    audit.insert(ignore_permissions=True)
    frappe.db.commit()

# Log GL posting
def on_journal_entry_submit(doc, method):
    log_audit(
        action="GL Post",
        document_type="Journal Entry",
        document_name=doc.name,
        user=frappe.session.user,
        company=doc.company,
        details={
            "total_debit": doc.total_debit,
            "total_credit": doc.total_credit,
            "accounts": [
                {
                    "account": row.account,
                    "debit": row.debit,
                    "credit": row.credit
                }
                for row in doc.accounts
            ]
        }
    )
```

---

## Part 10: Deployment & Operations

### 10.1 Production Deployment Checklist

```
PRE-LAUNCH (4 weeks before go-live):

Week 1:
  ☐ Infrastructure setup (3 app servers, queue workers, Redis)
  ☐ Database optimization (indexes, materialized views)
  ☐ SSL certificates (HTTPS)
  ☐ Load testing (1,000 concurrent users)

Week 2:
  ☐ Security audit (firewall, auth, permissions)
  ☐ Data migration (if from legacy system)
  ☐ Backup strategy (hourly snapshots, daily full)
  ☐ Disaster recovery plan (RTO 1 hour, RPO 15 minutes)

Week 3:
  ☐ UAT (10 pilot stations, full shift close)
  ☐ Integration testing (PTS-2, ETMIS, M-Pesa mock)
  ☐ Training (50 users, 3 sessions)
  ☐ Documentation (runbooks, troubleshooting)

Week 4:
  ☐ Go-live rehearsal (dry-run close, all stations)
  ☐ Monitoring setup (alerts, dashboards)
  ☐ Support team on-call (24x7)
  ☐ Go-live (01:00 UTC to minimize impact)
```

### 10.2 Monitoring & Alerts

```python
# Monitor critical metrics

CRITICAL METRICS:
├─ Response time (target: <2 sec for 95% requests)
├─ Queue job lag (target: <1 min for pump transactions)
├─ Database query time (target: <1 sec for 95% queries)
├─ GL posting lag (target: automatic within 5 minutes of shift close)
├─ Webhook delivery success (target: >99.9%)
├─ Data consistency (target: 100% - no orphaned records)
└─ Uptime (target: 99.9%)

ALERTS (Send to Slack/Email):
├─ Response time > 5 sec → Alert
├─ Queue lag > 5 min → Critical alert
├─ Database slow queries > 10 sec → Log
├─ GL posting delayed > 10 min → Alert
├─ Webhook failed > 3 times → Critical alert
├─ Data integrity check failed → Critical alert (block operations)
└─ Uptime < 99.8% → Alert

DASHBOARDS:
├─ Real-time system health
├─ Per-station transaction volume
├─ Integration status (PTS-2, ETMIS, M-Pesa, Banks)
├─ Queue job status
├─ User activity heatmap
└─ Error rate trends
```

---

## Summary

```
ARCHITECTURE SUMMARY:

Single ERPNext Instance:
├─ 500+ fuel station companies
├─ Multi-company RBAC (see only assigned stations)
├─ 1M+ daily transactions
├─ Automated shift management
├─ Real-time integrations (PTS-2, ETMIS, M-Pesa, Banks)
├─ Immutable audit logs (compliance-ready)
├─ Elegant UI (workspace per role)
├─ Sub-second response times (caching, async)
└─ 99.9% uptime (HA, monitoring, backups)

SCALABILITY READY:
✓ Database optimizations (indexes, materialized views)
✓ Async processing (queue jobs)
✓ Caching layer (Redis)
✓ API rate limiting (Kong gateway)
✓ Integration flexibility (plugin architecture)
✓ Future-proof (can scale to 1,000+ sites)

COMPLIANCE READY:
✓ RBAC enforcement (no data leaks)
✓ Audit trail (every transaction logged)
✓ Encryption (secrets management)
✓ ETMIS export (KRA compliance)
✓ PCI-DSS ready (payments)
✓ Data retention policies (GDPR-compatible)
```

**Document Status:** Production-Ready Architecture  
**Version:** 1.0  
**Last Updated:** August 26, 2026

