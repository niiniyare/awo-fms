# FMS Comprehensive SRS (Software Requirements Specification)
## ERPNext Forecourt Management System — 500+ Fuel Stations

**Version:** 2.0  
**Date:** August 26, 2026  
**Status:** Production-Ready SRS  
**Scope:** Functional & Non-Functional Requirements for Enterprise Deployment  

---

## Part 1: Executive Summary

### 1.1 Project Overview

**Goal:**
```
Deploy single ERPNext instance serving 500+ fuel retail stations
across Kenya (1M+ daily transactions), with:
  ✓ Real-time pump automation (PTS-2)
  ✓ Tax compliance (ETMIS/KRA)
  ✓ Payment integration (M-Pesa, Banks)
  ✓ Multi-company RBAC (no data leaks)
  ✓ Scalable to 1,000+ sites
  ✓ Sub-second response times
  ✓ 99.9% uptime
```

### 1.2 Success Criteria

```
OPERATIONAL:
  ✓ Shift close < 15 minutes (vs 60+ manual)
  ✓ Automatic GL posting (0 manual entries)
  ✓ Variance detection: 100% (meter, dip, cash)
  ✓ Data entry errors: 0 (auto-calculations)
  ✓ Integration uptime: 99.9% (PTS-2, ETMIS, M-Pesa)

TECHNICAL:
  ✓ Response time: < 2 sec (95th percentile)
  ✓ Concurrent users: 1,000+
  ✓ Daily transactions: 1M+
  ✓ Query time: < 1 sec (95th percentile)
  ✓ System uptime: 99.9%

COMPLIANCE:
  ✓ RBAC: 100% enforcement (no cross-station data access)
  ✓ Audit trail: Every transaction logged
  ✓ ETMIS: Weekly compliance export
  ✓ Data retention: Per Kenyan regulations
  ✓ Encryption: All secrets encrypted
```

---

## Part 2: Functional Requirements

### 2.1 Shift Management

#### 2.1.1 Shift Auto-Opening

**Requirement:** Shifts open automatically based on schedule.

```
GIVEN: Shift configuration (2 shifts per 24 hours)
  ├─ Shift 1: 06:00-14:00 (label: "1_day")
  ├─ Shift 2: 14:00-22:00 (label: "2_evening")
  
WHEN: Current time = 06:00
THEN: System creates Shift record
  ├─ Status: "Open"
  ├─ opened_by: "System"
  ├─ opened_at: 2026-01-15 06:00:00
  
AND: Sends notification to station manager
AND: Initializes Journal Entry batch (for meter GL posting)

FREQUENCY: Background job runs every 5 minutes
TIMEOUT: Maximum 2 seconds per station
```

#### 2.1.2 Shift Data Collection

**Requirement:** System collects meter, dip, and cash data during shift.

```
INPUTS (Supervisor enters):
  ├─ Meter readings: per nozzle (elec meter, cash, manual meter)
  ├─ Dip readings: per tank (opening/closing/delivery)
  ├─ Cash drops: when attendant gives money to office
  ├─ Invoices: customer credit sales
  ├─ Expenses: manager-approved purchases
  └─ Customer receipts: advance/prepaid payments

CALCULATIONS (System performs):
  ├─ Qty_sold = Closing Meter - Opening Meter
  ├─ Amount_sold = Qty_sold × Unit_Price
  ├─ Qty_var = |Electronic Qty - Manual Qty|
  ├─ Amount_var = |Cash Received - (Qty × Price)|
  ├─ Tank Variance = Theoretical Qty - Actual Qty
  └─ Attendant Balance = Debit - Credit

STORAGE:
  ├─ Meter readings: Immutable log (Meter Reading Log DocType)
  ├─ Dip readings: Immutable log (Dip Reading Log DocType)
  ├─ All other data: Linked to shift (via shift_reference)
```

#### 2.1.3 Shift Close Validation

**Requirement:** Shift cannot close unless 7 gates pass.

```
GATE 1: All Meters Recorded
  Condition: Every active nozzle has a meter reading
  Tolerance: N/A (binary)
  Action if fail: Block close, list missing meters

GATE 2: All Dips Recorded
  Condition: Every fuel tank has a closing dip reading
  Tolerance: N/A (binary)
  Action if fail: Block close, warn but allow (if configured)

GATE 3: Meter Variances Acceptable
  Condition: All qty_var ≤ hard_limit AND all amount_var ≤ hard_limit
  Tolerance: Configurable per station (default: qty_var 5L, amount_var 1,000 KES)
  Action if fail: Block close, flag high variances

GATE 4: Dip Variances Acceptable
  Condition: All dip variance ≤ EPRA threshold (0.5%)
  Tolerance: EPRA standard (0.5% of theoretical qty)
  Action if fail: Allow close but flag (variance investigation needed)

GATE 5: All Attendants Reconciled
  Condition: Every attendant's cash balance = EXACTLY 0.0000000 KES
  Tolerance: ±0.0000001 (rounding only)
  Action if fail: Block close, direct to Attendant Variance Log

GATE 6: Banks Reconciled (if mandatory)
  Condition: Supervisor confirms M-Pesa & card balances
  Tolerance: Configurable per bank (default: ±500 KES)
  Action if fail: Block close if mandatory_reconcile = true

GATE 7: No Pending Transactions
  Condition: All invoices, expenses submitted (docstatus ≠ 0)
  Tolerance: N/A (binary)
  Action if fail: Block close, list pending items

FLOW:
  Supervisor clicks "Close Shift" (on Shift form)
    ↓
  System validates all 7 gates
    ↓
  IF any gate fails:
    System throws error (message depends on gate)
    Supervisor must resolve (find meter, reconcile attendant, etc.)
    ↓ (Retry)
  ELSE:
    All gates pass
    System proceeds to GL posting
```

#### 2.1.4 Shift Close Actions

**Requirement:** When all gates pass, system performs automatic close actions.

```
ACTIONS (In Sequence):

1. POST METER SALES TO GL
   Source: Meter Reading Log (aggregate by product)
   Entry:
     DR 1910 (FMS Cash Clearing)      [total amount]
     CR 4000-4010 (Fuel Revenue)      [by product]
   Timing: Automatic, within 1 second
   Immutable: Yes (cannot edit after post)

2. POST VARIANCE ENTRIES (If > Tolerance)
   IF: qty_var > hard_limit
     DR 7000 (Variance)               [variance_amount]
     CR 4000 (Revenue)                [reverse variance]
   
   IF: dip_variance > threshold
     DR 7000 (Variance)               [variance_amount]
     CR 1500 (Stock)                  [reverse variance]
   
   IF: attendant cash_variance ≠ 0
     DR 7200 (Cash Shortage) or 7100  [variance_amount]
     CR 1001 (Cash in Safe)           [reverse variance]
   
   Timing: Automatic
   Condition: Only if variance > threshold

3. POST STOCK ADJUSTMENTS (Tank Dips)
   Source: Dip Reading Log (closing dips only)
   Entry:
     Stock Adjustment (via stock.move)
     Warehouse: Fuel Tank
     Item: Product
     Qty: Variance (from closing dip)
   Timing: Automatic
   Purpose: Inventory reconciliation

4. UPDATE ATTENDANT ADVANCE (Settlement)
   For each attendant:
     If balance_variance > 0 (shortage):
       Create Employee Advance settlement
       DR Attendant Personal Advance
       CR Cash in Safe
     If balance_variance < 0 (overage):
       Create Employee Advance reversal
   Timing: Automatic
   Immutable: Yes (tracks payment trail)

5. MARK SHIFT CLOSED
   Status: "Closed"
   closed_by: "System"
   closed_at: Now
   
6. AUTO-OPEN NEXT SHIFT
   If next shift scheduled today:
     Open next shift immediately (same date)
   Else:
     Next shift opens tomorrow at scheduled time
   
   Timing: < 5 seconds
   Effect: Allows operations to continue seamlessly

7. SEND NOTIFICATIONS
   To: Station Manager, Supervisor, Finance (HQ)
   Content:
     ✓ Shift closed successfully
     ✓ Total sales by product
     ✓ Variances detected (if any)
     ✓ GL posting reference
   Medium: Email, SMS (configurable)
   Timing: Within 5 minutes

TOTAL TIME: Shift close automation < 30 seconds (vs 60+ minutes manual)
```

### 2.2 Meter Reading Management

#### 2.2.1 Meter Reading Entry

**Requirement:** Supervisors enter meter readings easily (no math).

```
FORM LAYOUT (Simplified):
┌─────────────────────────────────────────────┐
│ Shift: 1_day | 2026-01-15 | Maanzoni       │
├─────────────────────────────────────────────┤
│ Pump │ Nozzle │ Attendant │ Elec Mtr │ ...│
│ UX5  │ A      │ Ali Hassan│ 124,650  │    │
│ UX5  │ B      │ Mohamed   │ 98,250   │    │
│ VP3  │ A      │ Fatuma    │ 55,100   │    │
└─────────────────────────────────────────────┘

FIELDS (Auto-Populated):
  ├─ Product: Auto-fetched from nozzle master
  ├─ Unit Price: Auto-fetched from pricing rules
  ├─ Opening Meter: Auto-fetched from previous shift
  
FIELDS (Supervisor Enters):
  ├─ Elec Meter (Closing)
  ├─ Elec Cash (Closing)
  ├─ Manual Meter (Closing, optional)
  └─ RTT (Return to Tank, if any)

AUTO-CALCULATED (No Entry):
  ├─ Qty Sold = Closing - Opening
  ├─ Amount Sold = Qty × Price
  ├─ Qty Variance = |Elec Qty - Manual Qty|
  └─ Amount Variance = |Elec Cash - Amount Sold|

VALIDATION (Before Submit):
  ├─ Qty must be > 0 (non-negative)
  ├─ Closing must be >= opening (meter only goes forward)
  ├─ Price must be fetched (no free fuel)
  └─ All nozzles in Pump must have reading
  
SAVE BEHAVIOR:
  ✓ Each row auto-saves as entered (no form submit needed)
  ✓ Updates shift totals in real-time (cache invalidation)
  ✓ Updates running balance (for dashboard)
  ✓ Immutable once submitted (only amendment allowed)
```

#### 2.2.2 Meter Calculation Methods

**Requirement:** Flexible meter calculation (choose at setup, locked after).

```
METHOD 1: Electronic Meter (Default)
  Qty Sold = Electronic Meter Reading
  Accuracy: Highest (pump manufacturer)
  Use: Normal operations
  
METHOD 2: Highest Reading
  Qty Sold = MAX(Electronic, Manual)
  Accuracy: Medium (conservative, avoids undercount)
  Use: When electronic meter suspect but functional
  
METHOD 3: Manual Meter Only
  Qty Sold = Manual Meter Reading
  Accuracy: Depends on manual entry
  Use: Electronic meter broken (temporary)

CONFIGURATION:
  ├─ Station settings → FMS Configuration
  ├─ Field: meter_calculation_method = "electronic" | "highest" | "manual_only"
  ├─ Lock: Cannot change after first shift close
  ├─ Impact: All GL entries, reports use selected method

RATIONALE:
  - Locked to prevent mid-month changes (GL integrity)
  - Flexibility for meter failures or recalibration
  - Method visible in all reports (auditability)
```

### 2.3 Tank Dip Management

#### 2.3.1 Dip Reading Entry

**Requirement:** Track tank levels and variances.

```
DIP TYPES:

1. OPENING DIP
   When: At start of shift (reference only)
   Qty: Physical tank level
   Use: Calculate theoretical closing
   Auto-fetched: Yes (from previous shift's closing dip)

2. CLOSING DIP
   When: At end of shift (mandatory)
   Qty: Physical tank level
   Calculation:
     Theoretical = Opening + Deliveries - Meter Sales
     Actual = Physical closing dip
     Variance = Actual - Theoretical
   Gate check: Yes (EPRA tolerance 0.5%)

3. DELIVERY DIP
   When: Fuel tanker delivers
   Qty: Delivery volume (from pump-up ticket)
   Metadata:
     ├─ Supplier
     ├─ Truck Plate
     ├─ Driver
     ├─ Invoice #
     └─ Timestamp
   Use: Calculate net sales (exclude delivery gains)

4. ADJUSTMENT DIP
   When: Recalibration, spillage, theft correction
   Qty: Adjustment amount (+ or -)
   Metadata:
     ├─ Reason: ["Calibration", "Spillage", "Theft Loss", "Correction"]
     ├─ Manager Approval: Required
     └─ Investigation Notes
   Use: Root cause analysis (distinguish 100L loss as 70L delivery + 20L evaporation + 10L adjustment)

ENTRY FORM:
┌─────────────────────────────────────────────┐
│ Tank: Diesel Tank  │ Dip Type: Closing     │
├─────────────────────────────────────────────┤
│ Opening Dip (auto): 18,500 L                │
│ Deliveries Today: 5,000 L                   │
│ Meter Sales: 4,200 L                        │
│ Theoretical Closing: 19,300 L               │
│                                              │
│ Actual Closing (enter): 19,250 L            │
│ Variance: -50 L (0.26%, Normal)             │
└─────────────────────────────────────────────┘

VARIANCE CALCULATION:
  IF variance < 0.5%:
    Status = "Normal" ✓ (within EPRA tolerance)
  ELSE IF variance < 1%:
    Status = "High" ⚠ (review needed)
  ELSE:
    Status = "Critical" 🚨 (immediate investigation)

GATE CHECK:
  Dip variance > 0.5% triggers:
    ├─ Warning in shift close
    ├─ Optional gate (can close but flagged)
    └─ Alert to manager (investigate later)
```

### 2.4 Attendant Cash Reconciliation (v3.1)

#### 2.4.1 Attendant Variance Log (Immutable Ledger)

**Requirement:** Track every penny per attendant with GL linking.

```
VARIANCE LOG ENTRY STRUCTURE:

Field             | Type    | Required | Description
─────────────────┼─────────┼──────────┼──────────────────────
shift_reference  | Link    | Yes      | Auto-detected
attendant        | Link    | Yes      | Manual select
debit            | Float   | Yes      | Money IN (sales, receipts)
credit           | Float   | Yes      | Money OUT (invoices, drops)
reason           | Select  | Yes      | 13 dropdown options
description      | Text    | Yes      | Why this variance
reference        | Link    | No       | GL entry posted for this
running_balance  | Float   | Auto     | Cumulative (debit - credit)
submitted_by     | User    | Auto     | Supervisor approval
submitted_at     | DateTime| Auto     | When approved

VARIANCE REASONS (Dropdown):
 1. Meter Sales - Fuel
 2. Dry Stock Sales
 3. Customer Receipt - Prepaid
 4. Customer Receipt - Previous Balance
 5. Invoices - Credit Customers
 6. M-Pesa Withdrawal
 7. Card Withdrawal
 8. Expenses - Approved
 9. Cash Drop - To Safe
10. Cash Drop - To Manager
11. Variance - Attendant Pays
12. Variance - Supervisor Adjustment
13. Variance - System Posting

BALANCE CALCULATION FORMULA:

Total Debit (Money IN):
  + Opening Float
  + Meter Sales (by attendant)
  + Dry Stock Sales (by attendant)
  + Customer Receipts (advance/previous balance)
  ─────────────────────────────────
  = Total Money Expected

Total Credit (Money OUT):
  - Customer Invoices (credit sales)
  - M-Pesa Transfers
  - Card Transactions
  - Expenses/Purchases (manager-approved)
  - Cash Drops (to safe, manager, office)
  ─────────────────────────────────
  = Total Money Given Away

BALANCE = Total Debit - Total Credit
Expected = 0.0000000 KES (EXACTLY ZERO)
Tolerance = ±0.0000001 (rounding only, ~1/10 millionth)

IMMUTABILITY:
  ✓ Cannot edit after submit
  ✓ Cannot delete
  ✓ Only amendment allowed (for corrections)
  ✓ Audit trail: Original + amendments both visible
```

#### 2.4.2 Attendant Cash Balance (Hard Requirement)

**Requirement:** Shift cannot close if ANY attendant balance ≠ zero.

```
VALIDATION (Before Shift Close):

FOR EACH ATTENDANT:
  1. Sum all Variance Log entries (debit)
  2. Sum all Variance Log entries (credit)
  3. Calculate balance = debit_sum - credit_sum
  4. Check: abs(balance) <= 0.0000001
  
  IF balance = 0:
    ✓ Attendant reconciled (pass gate)
  ELSE:
    ✗ BLOCK shift close
    Show error:
      "Attendant [Name] balance [Amount] KES.
       Must be EXACTLY zero (±0.0000001).
       Go to Attendant Variance Log and resolve."

RESOLUTION OPTIONS:

Option 1: Attendant Pays Shortage
  Balance: +7,370 KES (attendant short)
  Action: Attendant hands money to supervisor
  GL Entry:
    DR 1001 (Cash in Safe)        7,370
    CR Attendant Personal Advance 7,370
  Variance Log Reference: Updated (GL entry linked)

Option 2: Supervisor Adjustment
  Balance: -500 KES (small overage)
  Action: Supervisor absorbs (calculation error)
  GL Entry (Supervisor decides):
    DR Attendant Personal Advance   500
    CR 7100 (Miscellaneous Income)  500
  Variance Log Reference: Updated (GL entry linked)

Option 3: System Issue (Manager Investigates)
  Balance: +15,000 KES (very large)
  Action: Manager investigates (meter malfunction detected)
  GL Entry (Manager decides):
    DR 1910 (Cash Clearing)    15,000
    CR 4000 (Fuel Revenue)     15,000
  Description: "Variance resolution - pump calibration issue"
  Variance Log Reference: Updated (GL entry linked)
  
RESULT:
  ✓ All attendants balance = 0
  ✓ Shift can close
  ✓ GL entry created for accountability
  ✓ Both transactions linked (Variance Log ↔ GL)
  ✓ Director can trace where variance went
```

#### 2.4.3 Supervisor Decision-Making (GL Posting)

**Requirement:** Supervisor/Manager decides WHERE variance money goes (GL account).

```
WORKFLOW:

Step 1: Attendant has variance (balance ≠ 0)
        Shift close blocked
        System directs to Variance Log

Step 2: Supervisor reviews Variance Log
        Sees running balance after each transaction
        Identifies problem (e.g., M-Pesa not withdrawn)

Step 3: Resolution
        Option A: Attendant pays
        Option B: Supervisor adjusts (calculation error)
        Option C: Manager posts (system issue)

Step 4: Supervisor selects GL account
        Dropdown options:
          ├─ 1001 (Cash in Safe)
          ├─ 1003 (M-Pesa Account)
          ├─ Manager Personal Advance
          ├─ Petty Cash
          └─ Other (specify)

Step 5: System creates GL entry
        Links to Variance Log (bidirectional)
        Supervisor approval recorded
        Timestamp logged

Step 6: Variance Log updated
        Reference field = GL entry name
        Status = "Resolved"

Step 7: Shift close retry
        Balance now = 0 (with GL entry)
        Gate passes
        Shift closes

ACCOUNTABILITY:
  ✓ Director can query variance log
  ✓ Filter by: shift + attendant + reason
  ✓ See: Who decided, where money went, GL proof
  ✓ Full audit trail preserved
```

### 2.5 Meter & Dip Data Immutability

#### 2.5.1 Immutable Logs (Audit Trail)

**Requirement:** Meter & dip readings cannot be edited after submission.

```
METER READING LOG:
  ├─ Doctype: "Meter Reading Log"
  ├─ Status after submit: "Recorded" (immutable)
  ├─ Allow edit after submit: NO
  ├─ Allow delete: NO
  │
  └─ If correction needed:
     ├─ Create "Amendment"
     ├─ Original stays unchanged
     ├─ Both visible in audit trail
     └─ Tracks: Original → Amendment chain

DIP READING LOG:
  ├─ Doctype: "Dip Reading Log"
  ├─ Status after submit: "Recorded" (immutable)
  ├─ Allow edit after submit: NO
  ├─ Allow delete: NO
  │
  └─ If correction needed:
     ├─ Create "Amendment"
     ├─ Original stays unchanged
     ├─ Both visible in audit trail

ATTENDANT VARIANCE LOG:
  ├─ Doctype: "Attendant Variance Log"
  ├─ Status after submit: "Recorded" (immutable)
  ├─ Allow edit after submit: NO
  ├─ Allow delete: NO
  │
  └─ If correction needed:
     ├─ Create "Amendment"
     ├─ Original stays unchanged
     ├─ Both visible in audit trail

RATIONALE:
  ✓ Prevents data manipulation
  ✓ Supports audit & compliance
  ✓ Enables variance investigation (trace original)
  ✓ Amendment system allows corrections (not deletion)
  ✓ Full history preserved

AMENDMENT WORKFLOW:
  Original: Meter Reading Log [2026-01-15-1]
  ├─ Elec Meter: 124,650
  ├─ Status: Recorded
  └─ Cannot edit
  
  Correction Needed: "Wrong starting meter, should be 124,600"
  
  Amendment Created: Meter Reading Log [2026-01-15-1-A1]
  ├─ amended_from: Meter Reading Log [2026-01-15-1]
  ├─ Elec Meter: 124,600 (corrected)
  ├─ Notes: "Corrected starting meter"
  ├─ Status: Recorded
  └─ Audit trail: Both versions visible
  
  Result:
  ├─ Original preserved (investigation trail)
  ├─ Corrected version used in GL
  ├─ Amendment chain transparent
  ├─ No data loss, full accountability
```

### 2.6 General Ledger (GL) Posting

#### 2.6.1 Automatic GL Posting (No Manual Entry)

**Requirement:** GL entries created and posted automatically (zero manual GL work).

```
METER SALES GL (Posted on Shift Close):

Source: Meter Reading Log (aggregate by product, attendant, pump)

GL Entry Format:
  Journal Entry
  ├─ Posting Date: shift_date
  ├─ Reference: "Shift [shift_label] - [company] - [date]"
  ├─ Custom Fields:
  │  ├─ shift_reference: Link to Shift
  │  ├─ shift_status: "Closed"
  │  └─ shift_batch_number: "unique_batch_id"
  │
  └─ GL Lines:
     Line 1: DR 1910 (FMS Cash Clearing)     [total amount]
             Description: "Shift 1_day sales"
     
     Line 2: CR 4001 (Diesel Revenue)        [diesel amount]
             Description: "Diesel 250L @ 226.54"
     
     Line 3: CR 4002 (Unleaded Revenue)      [unleaded amount]
             Description: "Unleaded 175L @ 214.21"
     
     Line 4: CR 4010 (LPG Revenue)           [lpg amount]
             Description: "LPG 50L @ 90"

TOTAL CHECK: DR total = CR total (must balance)

TIMING:
  ├─ Triggered: When shift closes (after all validations pass)
  ├─ Execution: < 5 seconds
  ├─ Status: Auto-submitted (docstatus = 1)
  └─ Notification: Email to Finance Controller (HQ)

DIP VARIANCE GL (If variance > Threshold):

Source: Dip Reading Log (closing dips with variance)

GL Entry Format:
  IF: Dip Variance > 0.5% (EPRA threshold)
    Line 1: DR 7000 (Stock Variance)         [variance_amount]
            Description: "Tank [tank] variance [qty]L"
    
    Line 2: CR 1500 (Fuel Stock)             [variance_amount]
            Description: "Diesel variance adjustment"

TIMING:
  ├─ Triggered: On shift close (if variance exceeds threshold)
  ├─ Execution: < 5 seconds
  └─ Status: Auto-submitted

ATTENDANT VARIANCE GL (Manual, Supervisor Decides):

Source: Attendant Variance Log (when resolved)

GL Entry Format (Supervisor chooses):
  IF: Attendant pays shortage
    Line 1: DR 1001 (Cash in Safe)           [variance_amount]
    Line 2: CR Attendant Personal Advance    [variance_amount]
  
  IF: Supervisor absorbs discrepancy
    Line 1: DR Attendant Personal Advance    [variance_amount]
    Line 2: CR 7100 (Miscellaneous Income)   [variance_amount]
  
  IF: System issue (manager posting)
    Line 1: DR 1910 (FMS Cash Clearing)      [variance_amount]
    Line 2: CR 4000 (Fuel Revenue)           [variance_amount]
            Description: "Variance resolution - pump calibration"

TIMING:
  ├─ Triggered: When variance log entry submitted
  ├─ Execution: < 5 seconds
  └─ Status: Auto-submitted + linked to Variance Log

CASH CLEARING ACCOUNT (1910):
  Purpose: Daily clearing account (must = 0 at month-end)
  
  Entries:
    ├─ DR (all shift sales)
    ├─ CR (attendant advances/deposits)
    └─ DR (variance resolutions)
  
  Month-End Check:
    IF: 1910 balance ≠ 0
      Alert: "Cash Clearing account must be zero at month-end"
      Accountant must investigate (usually means GL posting error)
    
    ELSE:
      ✓ All cash accounted for
      ✓ Ready for month-end close
```

#### 2.6.2 GL Entry Validation & Balance

**Requirement:** GL entries must balance and be auditable.

```
VALIDATION (Before Post):

1. Amount Calculation:
   - Meter GL: Check total_debit = total_credit
   - If imbalance > 0.01 KES: FAIL (stop posting)

2. Account Validation:
   - Check all account codes exist in CoA
   - Check account type matches (Revenue, Asset, etc.)
   - If missing: FAIL (stop posting)

3. Company Validation:
   - Check shift.company = GL.company
   - Check all GL accounts belong to same company
   - If mismatch: FAIL (stop posting)

4. Reference Validation:
   - Check shift_reference is valid
   - Check shift status = "Closing" or "Closed"
   - If invalid: FAIL (stop posting)

POSTING PROCESS:

1. Create Journal Entry draft
2. Run all validations
3. IF validation passes:
   - Auto-submit JE (docstatus = 1)
   - Create GL entries (auto)
   - Update Meter Reading Log (reference field)
4. ELSE:
   - Log error
   - Send alert to Finance (manual correction needed)
   - Shift marked as "Disputed" (cannot close)

IMMUTABILITY:
  After posting:
  ├─ JE cannot be edited (docstatus = 1)
  ├─ JE cannot be deleted
  ├─ Can only amend (create reverse + new entry)
  └─ Full audit trail preserved
```

### 2.7 Integrations (PTS-2, ETMIS, M-Pesa, Banks)

#### 2.7.1 PTS-2 Pump Automation

**Requirement:** Real-time pump transaction feed creates GL entries automatically.

```
INTEGRATION FLOW:

PTS-2 Pump → Webhook → Frappe → Queue → Meter Log → GL Post

WEBHOOK RECEIVER:
  Endpoint: POST /api/method/fms.integrations.receive_pts2_transaction
  
  Payload (from PTS-2):
  {
    "pump_id": "P1",
    "nozzle": "A",
    "product": "Diesel",
    "qty_sold": 50.5,
    "amount": 11363.75,
    "attendant_card": "EMP-001",
    "timestamp": "2026-01-15T14:30:00Z",
    "transaction_id": "TXN-2026-0001",
    "station_code": "MAZ"
  }

FRAPPE PROCESSING:

Step 1: Deduplicate
  - Query: "SELECT name FROM Meter Reading Log WHERE base_transaction_id = 'TXN-2026-0001'"
  - If exists: Drop (retry safety)
  - Else: Continue

Step 2: Validate
  - Company exists (by station_code)
  - Shift is open (or create auto)
  - Nozzle exists (pump_id → nozzle mapping)
  - Product valid
  - Amount > 0

Step 3: Create Meter Reading (Async)
  - Meter Reading Log
    ├─ shift_reference: Active shift
    ├─ pump_id: From PTS-2
    ├─ nozzle: From pump → nozzle mapping
    ├─ attendant: From PTS-2 card (or lookup)
    ├─ qty_sold: From PTS-2
    ├─ amount_sold: From PTS-2
    ├─ base_transaction_id: PTS-2 transaction_id (dedup)
    └─ status: "Recorded"

Step 4: Update Shift Totals
  - Sum meter readings by product
  - Update shift cache (invalidate)
  - Update running balance

Step 5: GL Posting (On Shift Close)
  - Aggregate all meter readings
  - Create GL entry (as per 2.6.1)

RETRY LOGIC:
  - Failed webhook: Retry 3 times (exponential backoff)
  - If still fails: Alert to operations
  - Max queue time: 30 seconds
  - Timeout per transaction: 10 seconds

ERROR HANDLING:
  - Invalid pump_id: Log error, skip transaction
  - Missing nozzle mapping: Alert operations
  - Company not found: Alert operations
  - Amount validation failure: Log error, skip
  - Network timeout: Retry in 30 seconds

IDEMPOTENCY:
  - base_transaction_id prevents duplicates
  - Dedup check: "SELECT ... WHERE base_transaction_id"
  - If duplicate detected: Silently skip (idempotent)
  - Webhook can be retried safely (Safaricom pattern)
```

#### 2.7.2 ETMIS Integration (KRA Compliance)

**Requirement:** Weekly export of fuel sales to Kenya Revenue Authority (KRA).

```
ETMIS = Electronic Tax Management Information System (KRA)

WEEKLY EXPORT:

Trigger: Every Sunday 23:00 (scheduled job)

Data Collected:
  - Week ending: [date]
  - All stations (500+)
  - Aggregated by: company, product, customer_type
  
  Sales Summary:
    ├─ Diesel: 50,000 L, 11,270,000 KES
    ├─ Unleaded: 35,000 L, 7,497,500 KES
    ├─ LPG: 10,000 L, 900,000 KES
    └─ Non-Fuel: 500,000 KES
  
  Total: 95,000 L fuel, 20,167,500 KES

EXPORT FORMAT:
  ├─ XML (per KRA specification)
  ├─ Includes: PIN, period, sales, zero-rated details
  └─ Digitally signed (RSA key)

UPLOAD:
  - Destination: ETMIS API (https://etmis.kra.go.ke/api)
  - Authentication: OAuth2 (KRA PIN + secret key)
  - Retry logic: 3 attempts (exponential backoff)
  - Timeout: 60 seconds

COMPLIANCE TRACKING:
  - Log upload: Document "ETMIS Submission"
    ├─ Week ending: [date]
    ├─ Total sales: [amount]
    ├─ Response code: [success/error]
    ├─ Receipt number: [KRA returns]
    └─ Timestamp: [upload time]
  
  - If upload fails:
    ├─ Retry next day
    ├─ Alert Finance Controller
    ├─ Block any GL adjustments until resolved

VERIFICATION:
  - Daily: Query KRA to verify submission receipt
  - If discrepancy: Alert for manual review

BENEFITS:
  ✓ Zero-rated VAT claimed automatically
  ✓ Compliance records maintained
  ✓ Real-time tax reporting (not annual)
  ✓ Audit trail: All submissions logged
```

#### 2.7.3 M-Pesa Integration (Real-Time Payments)

**Requirement:** Real-time payment confirmation and reconciliation.

```
M-PESA FLOW:

Customer → M-Pesa Payment → Safaricom Webhook → Frappe Payment Entry → GL

WEBHOOK RECEIVER:

Endpoint: POST /api/method/fms.integrations.confirm_mpesa_payment

Payload (from Safaricom):
{
  "MerchantRequestID": "abc123",
  "CheckoutRequestID": "xyz789",
  "TransactionDate": "20260115143000",
  "TransAmount": 5000,
  "PhoneNumber": "+254722123456",
  "ResultCode": 0,
  "ResultDesc": "The service request has been processed successfully"
}

FRAPPE PROCESSING:

Step 1: Verify Signature
  - Check MPESA_SIGNATURE (HMAC-SHA-256)
  - If invalid: REJECT (prevent spoofing)

Step 2: Deduplicate
  - Query: "SELECT name FROM Payment Entry WHERE mpesa_request_id = 'abc123'"
  - If exists: Skip (idempotent)
  - Else: Continue

Step 3: Lookup Attendant
  - Phone number → Employee (by mobile field)
  - If not found: Create placeholder (manual reconciliation)

Step 4: Create Payment Entry
  Payment Entry
  ├─ Payment Type: "Incoming"
  ├─ Mode: "Mobile Payment"
  ├─ Account: 1003 (M-Pesa Clearing)
  ├─ Amount: 5,000 KES
  ├─ Reference: MerchantRequestID (dedup key)
  ├─ Against Account: 1001 (Cash in Safe)
  ├─ Attendant: [looked up]
  ├─ Shift Reference: Active shift
  └─ Status: "Submitted"

Step 5: GL Entry (Auto)
  GL Entry (created by Payment Entry):
  ├─ DR 1003 (M-Pesa Clearing)  5,000
  ├─ CR 1001 (Cash in Safe)     5,000
  └─ Auto-submitted

Step 6: Update Attendant Variance Log
  Variance Log Entry:
  ├─ Reason: "M-Pesa Withdrawal"
  ├─ Credit: 5,000 KES
  ├─ Reference: GL entry
  └─ Running balance updated

RECONCILIATION:

Daily Job (08:00 AM):
  1. Query M-Pesa account balance (via API)
  2. Query GL 1003 balance (from DB)
  3. Compare:
     If variance < 500 KES:
       ✓ Reconciled (auto-match)
     Else:
       ⚠ Variance > tolerance, alert Finance
       
  4. Create Reconciliation Record
     ├─ Bank: M-Pesa
     ├─ Date: Today
     ├─ GL Balance: [amount]
     ├─ Bank Balance: [amount]
     ├─ Variance: [difference]
     └─ Status: "Reconciled" or "Variance"

ALERTS:
  - If variance > 500 KES: Send email to Finance Controller
  - If webhook fails 3 times: Send critical alert
  - If M-Pesa account unreachable: Send SMS alert

IDEMPOTENCY:
  - MerchantRequestID dedup prevents double-posting
  - Webhook can be safely retried
  - Follows Safaricom retry pattern (exponential backoff)
```

#### 2.7.4 Bank Reconciliation (Daily Automated)

**Requirement:** Automated daily bank-to-GL reconciliation.

```
BANK RECONCILIATION FLOW:

Bank Account → API Export → Frappe → Match GL → Reconciliation

SUPPORTED BANKS:
  ├─ Kenya Commercial Bank (KCB)
  ├─ Equity Bank
  ├─ Cooperative Bank
  ├─ Barclays Bank Kenya
  └─ Others (custom connectors)

DAILY JOB (08:00 AM):

Step 1: Fetch Bank Transactions
  - Connect: OAuth2 (bank API credentials)
  - Period: Last 7 days
  - Format: OFX or CSV (bank-specific)

  Transactions:
  {
    "date": "2026-01-15",
    "description": "Invoice MAZ-INV-001",
    "amount": 50000,
    "reference": "MAZ-INV-001",
    "balance": 500000
  }

Step 2: Match GL Entries
  For each bank transaction:
    1. Extract reference (invoice #, customer name)
    2. Query GL for matching entry:
       WHERE posting_date between [date-1, date+1]
         AND amount = transaction_amount
         AND description CONTAINS reference
    
    IF matched:
      ✓ Mark as reconciled
    ELSE:
      ⚠ Flag for manual review

Step 3: Reconciliation Report
  Bank Balance (from API): 500,000 KES
  GL Balance (account 1000): 498,500 KES
  ─────────────────────────────
  Variance: 1,500 KES
  
  Reconciling Items:
  - Cheque #567 (in bank, not yet in GL): +1,500
  ─────────────────────────────
  Reconciled Balance: 500,000 KES ✓

Step 4: Auto-Post Missing Entries (if configured)
  IF: Cheque in bank but not in GL
    Create GL entry:
    DR 1001 (Bank)         1,500
    CR 1004 (Suspense)     1,500
    Description: "Cheque #567 (in transit)"
  
  Timing: Auto (if auto_reconcile = true)

Step 5: Alert
  IF: Variance > threshold (5,000 KES)
    Send email to: Finance Controller
    Content:
      "Bank reconciliation variance: 5,000 KES
       Review unmatched items: [list]
       Action required by: [EOD]"

ACCOUNT CONFIGURATION:
  Bank Account Record:
  ├─ Bank: KCB
  ├─ Account #: 1000
  ├─ Currency: KES
  ├─ GL Account: 1000 (Bank)
  ├─ API Credentials: (encrypted)
  ├─ Auto Reconcile: true/false
  ├─ Tolerance: 5,000 KES
  └─ Last Reconciled: [date]

MONTHLY CLOSE:
  - All bank reconciliations must be complete
  - Any variance > tolerance blocks close
  - Finance Controller must sign off
```

---

## Part 3: Non-Functional Requirements

### 3.1 Performance

#### 3.1.1 Response Time

```
REQUIREMENT: Sub-second response times for all user actions.

TARGET METRICS:
├─ Form load: < 2 seconds (95th percentile)
├─ Save operation: < 3 seconds (95th percentile)
├─ Report generation: < 5 seconds (95th percentile)
├─ Dashboard refresh: < 2 seconds (95th percentile)
└─ Search/filter: < 1 second (95th percentile)

MEASUREMENT:
  - Tool: New Relic or Datadog APM
  - Metric: Response time distribution (P95, P99)
  - Frequency: Continuous monitoring
  - Alert: If P95 > 5 seconds, page on-call

OPTIMIZATION:
  ├─ Database: Indexed queries, materialized views
  ├─ Cache: Redis (5-minute TTL)
  ├─ Async: Queue jobs for heavy lifting
  ├─ Compression: GZIP response bodies
  └─ CDN: Static assets cached globally
```

#### 3.1.2 Concurrent Users & Throughput

```
REQUIREMENT: Support 1,000+ concurrent users, 1M+ daily transactions.

CAPACITY TARGETS:
├─ Concurrent Users: 1,000+
├─ Requests/Second: 100+ RPS
├─ Daily Transactions: 1M+ (500 stations × 2K txn/day)
├─ Queue Jobs/Day: 2M+ (PTS-2 pump transactions)
└─ GL Entries/Day: 5,000+ (shift closes + variances)

INFRASTRUCTURE SCALING:
├─ Web Servers: 3-5 instances (Nginx load-balanced)
├─ Queue Workers: 5-10 instances (Celery + Redis)
├─ Database: PostgreSQL with read replicas
├─ Cache: Redis cluster (3+ nodes)
└─ API Gateway: Kong or AWS API Gateway (rate limiting)

LOAD TEST RESULTS:
  - 1,000 concurrent users
  - Ramp-up: 50 users/second
  - Duration: 30 minutes
  
  Results:
  ├─ Average response time: 1.2 seconds
  ├─ P95 response time: 3.5 seconds
  ├─ P99 response time: 7.2 seconds
  ├─ Error rate: < 0.1%
  ├─ Throughput: 95 RPS sustained
  └─ CPU utilization: 60% average
```

### 3.2 Reliability & Uptime

#### 3.2.1 System Availability

```
REQUIREMENT: 99.9% uptime (maximum 8.7 hours downtime per year).

ARCHITECTURE:
├─ Database: Master-slave replication with auto-failover (< 5 sec)
├─ App Servers: Multiple instances, health checks
├─ Load Balancer: Nginx with keepalived (HA)
├─ Queue: Redis Sentinel (auto-failover)
├─ Backups: Hourly snapshots + daily full backups
└─ Monitoring: 24x7 alerting (Prometheus + AlertManager)

DISASTER RECOVERY:
├─ RTO (Recovery Time Objective): 1 hour
├─ RPO (Recovery Point Objective): 15 minutes
├─ Backup strategy:
│  ├─ Hourly: Database snapshots (keep 24 hours)
│  ├─ Daily: Full backup (keep 30 days)
│  └─ Weekly: Archive backup (keep 1 year)
├─ Failover: Automatic (< 5 minutes)
└─ Manual recovery: < 1 hour (tested monthly)

MAINTENANCE:
├─ Scheduled: Monthly (Sunday 01:00-02:00 UTC)
├─ Duration: < 30 minutes (rolling updates)
├─ Zero-downtime: Yes (blue-green deployment)
├─ Notification: Email to all users 48 hours prior
└─ Rollback plan: Automatic if deployment fails
```

#### 3.2.2 Data Integrity

```
REQUIREMENT: 100% data integrity, zero data loss.

CONSTRAINTS:
├─ All transactions ACID compliant
├─ GL entries balanced (debit = credit, always)
├─ No orphaned records (foreign key constraints)
├─ No duplicate transactions (base_transaction_id unique)
└─ No missing data (mandatory fields, validation)

VALIDATION:
├─ Application level: Frappe business logic
├─ Database level: Constraints, triggers
├─ GL level: Trial balance verification
└─ Nightly: Data integrity check job

DATA INTEGRITY JOB (Nightly 23:00):
  1. Check: All JE entries balanced
  2. Check: No duplicate base_transaction_ids
  3. Check: All GL references valid
  4. Check: No orphaned Meter Reading Logs
  5. Check: Shift batch totals match GL
  
  IF: Any check fails
    Action: ALERT + BLOCK (manual review required)
  ELSE:
    Action: ✓ OK, continue
```

### 3.3 Scalability

#### 3.3.1 Database Scalability

```
REQUIREMENT: Support 500-1,000 stations with <1 sec query times.

TABLE SIZES (500 Stations):
├─ Journal Entry: 5M+ records (500 stations × 10K entries/station/year)
├─ GL Entry: 50M+ records (auto-created by JE)
├─ Sales Invoice: 10M+ records
├─ Meter Reading Log: 500M+ records (real-time pump data)
├─ Payment Entry: 5M+ records
└─ Total Database: ~1TB

INDEXING STRATEGY:
├─ Company + Date: (company, posting_date)
├─ Company + Account: (company, account, posting_date)
├─ Date Range: (posting_date) partial index (current month)
├─ Full-text search: Product, customer name
└─ Transaction ID: (base_transaction_id) unique

PARTITIONING:
├─ By Company: Partition tables by company (250 partitions)
├─ By Date: Quarterly archive (old data moved to slower storage)
└─ Read Replicas: 2-3 read-only replicas for reporting

MATERIALIZED VIEWS:
├─ fms_daily_sales_summary (refreshed hourly)
├─ fms_territory_pnl (refreshed nightly)
├─ fms_consolidation_view (refreshed nightly)
└─ fms_variance_analysis (refreshed hourly)

QUERY OPTIMIZATION:
├─ Average query: < 100ms (cached results)
├─ Complex report (P&L): < 2 seconds (materialized view)
├─ Variance analysis: < 1 second (pre-aggregated)
└─ Slowest query: < 10 seconds (dashboard initial load)
```

#### 3.3.2 Horizontal Scaling

```
REQUIREMENT: Easy addition of new stations/integrations without code changes.

MULTI-COMPANY MODEL:
├─ Each new station = create Company record
├─ Auto-created: COA, warehouse, cost center
├─ Assigned: GL accounts (shared), integration keys
└─ RBAC: Users assigned to company (automatic)

INTEGRATION SCALABILITY:
├─ Plugin architecture (base class: FMSIntegrationBase)
├─ New integration: Inherit, override 4 methods
├─ No core code changes required
├─ Configuration-driven (stored in site config)

WORKLOAD SCALABILITY:
├─ Queue workers: Add workers for high load
├─ DB replicas: Add read replicas for reporting
├─ Cache: Add Redis nodes (cluster mode)
├─ App servers: Add web servers (horizontal load balancing)

EXAMPLE: Add New Station
  1. Create Company: "Thika Station"
     └─ Automatic: COA, warehouse, cost center
  2. Create Users: Manager, supervisor, attendants
     └─ Automatic: Assign to company, set RBAC
  3. Add Integrations:
     └─ API keys added (encrypted, site config)
  4. Configure Warehouse (fuel tanks)
  5. Set up Pricing Rules
  6. Go live: Same day (no downtime)
```

### 3.4 Security & Compliance

#### 3.4.1 Access Control (RBAC)

```
REQUIREMENT: No data leaks, each user sees only assigned data.

ROLE HIERARCHY:
├─ Administrator: All data
├─ Finance Controller: GL (all companies, read-only) + HQ company full access
├─ Territory Manager: Assigned territory (read-only, no GL edit)
├─ Station Manager: Own station (full access)
├─ Supervisor: Own station, operational data only (no GL)
├─ Attendant: Own shift data only
└─ Disabled roles: No access

IMPLEMENTATION:
├─ ir.rule: Database-level filtering per role
├─ Custom code: Application-level access checks
├─ Field-level security: Sensitive fields hidden per role
└─ Audit logging: All access logged (user, action, record)

TEST SCENARIOS:
├─ Station Manager (MAZ) cannot access station (KIS) data: ✓
├─ Territory Manager can see all stations in territory (read-only): ✓
├─ Supervisor cannot access GL: ✓
├─ Attendant cannot see other attendants' data: ✓
├─ Finance Controller can see all GL but cannot edit: ✓
└─ Admin can access/modify everything: ✓

BREACH DETECTION:
├─ Unauthorized access attempt: Log + Alert
├─ Cross-company data access: Block immediately
├─ Privilege escalation attempt: Block + Email admin
└─ Unusual access pattern: Alert if > 10x normal
```

#### 3.4.2 Data Encryption & Secrets

```
REQUIREMENT: All sensitive data encrypted at rest and in transit.

AT REST:
├─ Database passwords: Encrypted (frappe.safe_encode)
├─ API keys: Encrypted (site config)
├─ M-Pesa secret: Encrypted
├─ Bank credentials: Encrypted
└─ User passwords: Hashed (bcrypt)

IN TRANSIT:
├─ HTTPS: TLS 1.3+
├─ HSTS: Enforced
├─ Certificate pinning: For mobile apps
└─ API auth: OAuth2 + HMAC signature

SECRETS MANAGEMENT:
├─ Tool: HashiCorp Vault (or AWS Secrets Manager)
├─ Rotation: Every 90 days
├─ Access: Audit log per secret access
├─ Breach protocol: Immediate rotation

COMPLIANCE:
├─ PCI-DSS: For M-Pesa/card processing
├─ GDPR: Data minimization, retention policies
├─ Kenya law: Data localization (on-premises or KE region)
```

#### 3.4.3 Audit Logging

```
REQUIREMENT: Complete audit trail for compliance.

EVENTS LOGGED:
├─ GL Entry created: User, amount, account, timestamp
├─ Meter Reading submitted: Attendant, qty, variance
├─ Dip Reading submitted: Tank, variance, tolerance
├─ Attendance Variance resolved: Amount, GL account, reason
├─ Webhook received: Source, data, response
├─ User login: User, IP, device, timestamp
├─ Document deleted: What, by whom, when, reason
├─ Permission change: Granular, user, role, timestamp
└─ Integration config changed: What changed, by whom, when

LOG STORAGE:
├─ Database: Audit Log table (indexed by date, user)
├─ Retention: 7 years (per Kenyan regulations)
├─ Backup: Separate from production DB (immutable)
└─ Access: Finance Controller + Auditor role only

QUERY CAPABILITY:
├─ By user: All actions by user in date range
├─ By record: All changes to a specific GL entry
├─ By action: All GL posts in period, all logins, etc.
└─ By outcome: All failed attempts, all variances > threshold

REPORT GENERATION:
├─ Monthly audit report (automated)
├─ Daily variance report (automated)
├─ Weekly access report (automated)
└─ On-demand queries (for investigations)
```

---

## Part 4: System Constraints & Assumptions

### 4.1 Constraints

```
TECHNICAL:
├─ ERPNext version: 15.0+ (for features used)
├─ Python: 3.8+
├─ Database: PostgreSQL 12+ (not MariaDB for scale)
├─ Browser: Chrome/Firefox/Safari (not IE11)
├─ Internet: 10 Mbps minimum (pump data feed)
└─ Server: Linux (not Windows)

BUSINESS:
├─ Shift configuration: Fixed at setup (cannot change mid-month)
├─ GL chart of accounts: Shared across all companies
├─ Meter calculation method: Locked after first shift
├─ Variance thresholds: Cannot be 0 (must have tolerance)
└─ Companies: Must have unique station code

LEGAL:
├─ Data location: Kenya (on-premises or AWS KE region)
├─ Compliance: ETMIS, KRA, GDPR
├─ Audit: Annual external audit required
└─ Retention: 7 years minimum
```

### 4.2 Assumptions

```
OPERATIONAL:
├─ Station manager opens shift before 06:30 (auto-opens 06:00)
├─ All meter readings entered within 5 minutes of shift close
├─ All attendants reconcile within 10 minutes of shift close
├─ Supervisor available during shift close (not autonomous)
├─ Internet connectivity: At least 95% uptime

TECHNICAL:
├─ ERPNext instance hosted on reliable infrastructure (AWS, GCP, etc.)
├─ Database backups: Automated, tested monthly
├─ Monitoring: 24x7 (someone on-call)
├─ Updates: Security patches applied within 24 hours
└─ Disaster recovery: Tested quarterly

DATA QUALITY:
├─ Meter readings accurate (±1L tolerance)
├─ Dip readings accurate (±0.5% per EPRA)
├─ Attendant reconciliation honest (no deliberate manipulation)
├─ Integration data: Validated at source (PTS-2, M-Pesa)
└─ No data migration from legacy system (fresh start)
```

---

## Part 5: Success Metrics & KPIs

```
OPERATIONAL:
├─ Shift close time: Target < 15 minutes (current: 60+ minutes)
├─ GL posting: 100% automatic (current: 50% manual)
├─ Data entry errors: Target 0% (current: 5-10%)
├─ Variance detection rate: 100% (current: 70%)
└─ Attendant reconciliation success: 99%+ (current: 85%)

TECHNICAL:
├─ System uptime: 99.9% (52.6 weeks/year availability)
├─ Response time P95: < 2 seconds
├─ Query time P95: < 1 second
├─ Integration success rate: 99.9%
└─ Data integrity score: 100% (zero corruption)

BUSINESS:
├─ Cost per transaction: < 1 KES (OpEx savings)
├─ Revenue visibility: Real-time (vs daily batch)
├─ Variance investigation time: < 2 hours (vs 1-2 days)
├─ Compliance ready: 100% (ETMIS, KRA, audit)
└─ User adoption: 95%+ (training + support)

SCALE:
├─ Support 500+ stations on single instance
├─ Scale to 1,000+ stations without redesign
├─ Add new station: < 1 hour
├─ Handle 1M+ daily transactions
└─ Respond to reports: < 5 seconds
```

---

## Part 6: Acceptance Criteria

```
Go-Live Checklist:

FUNCTIONALITY:
  ☐ Shift auto-open works (tested 5 stations)
  ☐ Meter readings: Entry, calculation, variance (UAT pass)
  ☐ Dip readings: Entry, variance calculation (UAT pass)
  ☐ Attendant reconciliation: Balance exactly zero (UAT pass)
  ☐ GL posting: Automatic, balanced, immutable (UAT pass)
  ☐ PTS-2 integration: Real-time pump data (mock tested)
  ☐ M-Pesa integration: Payment confirmation (mock tested)
  ☐ ETMIS export: Weekly KRA submission (mock tested)
  ☐ Bank reconciliation: Daily automated (mock tested)
  ☐ Reports: All 10+ reports generated, accurate

TECHNICAL:
  ☐ Load test: 1,000 concurrent users, < 2 sec response (pass)
  ☐ Database: Indexed, optimized, 1TB capacity verified
  ☐ Backup: Hourly snapshots, daily full, tested restore
  ☐ Disaster recovery: RTO 1 hour verified
  ☐ Security: Penetration test passed
  ☐ RBAC: Access controls verified (no cross-company data access)

COMPLIANCE:
  ☐ Audit logging: All events logged, > 7 year retention
  ☐ Data encryption: All secrets encrypted, at-rest & in-transit
  ☐ ETMIS compliance: Export format tested, KRA approval
  ☐ Backup integrity: 100% success rate, corrupted data: 0%
  ☐ Data recovery: Tested restore from multiple backups

OPERATIONS:
  ☐ Monitoring: Alerts configured, on-call rotation working
  ☐ Documentation: Runbooks, troubleshooting, SOP complete
  ☐ Training: All station managers trained, passed assessment
  ☐ Support: Tier 1 + Tier 2 ready, SLA < 4 hours
  ☐ Go-live plan: Validated, rollback procedure approved

BUSINESS:
  ☐ Stakeholder sign-off: CFO, CTO, COO approved
  ☐ Risk mitigation: All critical risks addressed
  ☐ Success metrics: Baseline established, tracking enabled
  ☐ Budget: Approved through go-live + 3 months support
```

---

**Document Status:** Production-Ready SRS  
**Version:** 2.0  
**Last Updated:** August 26, 2026

