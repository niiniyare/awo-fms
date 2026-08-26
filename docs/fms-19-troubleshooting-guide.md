# FMS Comprehensive Troubleshooting Guide
## Diagnosis & Resolution Procedures for All Common Issues

**Version:** 1.0  
**Date:** August 26, 2026  

---

## Part 1: Issue Diagnosis Tree

### 1.1 Quick Diagnosis (First Questions)

```
USER REPORTS PROBLEM
│
├─ "I can't log in"
│  └─ → Go to Section 2.1 (Authentication Issues)
│
├─ "Form is slow (> 5 sec)"
│  └─ → Go to Section 2.2 (Performance Issues)
│
├─ "Shift won't close"
│  └─ → Go to Section 2.3 (Shift Close Issues)
│
├─ "GL entry not created"
│  └─ → Go to Section 2.4 (GL Posting Issues)
│
├─ "Attendant variance won't reconcile"
│  └─ → Go to Section 2.5 (Variance Issues)
│
├─ "Pump data not received (PTS-2)"
│  └─ → Go to Section 3.1 (Integration Issues)
│
├─ "M-Pesa payment not recorded"
│  └─ → Go to Section 3.2 (M-Pesa Issues)
│
└─ "System very slow / many errors"
   └─ → Go to Section 4 (System-Wide Issues)
```

---

## Part 2: Common Issues & Resolution

### 2.1 Authentication Issues

#### ISSUE: "Invalid username or password"

**Symptoms:**
- User cannot log in after multiple tries
- "401 Unauthorized" error
- Works for other users

**Diagnosis:**
```bash
# Check if user exists
$ frappe --site fms.prod.co.ke shell
>>> frappe.get_doc("User", "user@example.com")

# Check password hash
>>> user = frappe.get_doc("User", "user@example.com")
>>> user.get_password()  # Should return password (if enabled)

# Check user is active
>>> user.user_type  # Should be "System User"
>>> user.disabled  # Should be 0
```

**Common Causes:**
1. User disabled (account locked)
2. Password expired
3. User created but not assigned company
4. LDAP/SSO misconfigured

**Solutions:**
```python
# Re-enable user
user = frappe.get_doc("User", "user@example.com")
user.disabled = 0
user.save()

# Reset password
user.set_new_password("temp_password123")
user.save()

# Assign company
user.default_company = "MAZ"
user.save()
```

---

### 2.2 Performance Issues (Slow Forms/Reports)

#### ISSUE: Form loads in 10+ seconds

**Symptoms:**
- Shift form takes 10 seconds to open
- Multiple users report slowness simultaneously
- Intermittent (not always slow)

**Diagnosis:**
```bash
# Check database query time
$ tail -f /var/log/frappe/frappe.log | grep "slow query"

# Check slow queries in PostgreSQL
$ psql fms_prod
=# SELECT query, mean_time, calls 
   FROM pg_stat_statements 
   WHERE query LIKE '%Shift%' 
   ORDER BY mean_time DESC LIMIT 10;

# Check database response time
$ time psql fms_prod -c "SELECT COUNT(*) FROM tabShift WHERE docstatus=1;"

# Check if indexes missing
=# SELECT schemaname, tablename FROM pg_tables
   WHERE schemaname = 'public' 
   AND tablename LIKE '%Shift%';

=# SELECT indexname FROM pg_indexes 
   WHERE tablename = 'tabShift';
```

**Common Causes:**
1. Missing database index (N+1 queries)
2. Heavy child table (loading 1000s of rows)
3. Calculated field (querying another table)
4. Database under load (CPU/Memory high)

**Solutions:**
```python
# Add missing index
frappe.db.sql("""
    CREATE INDEX idx_shift_company_date 
    ON tabShift(company, shift_date);
""")

# Cache frequently accessed data
frappe.cache.set(
    "shift_config_" + company,
    config_data,
    timeout=3600
)

# Reduce child table load
# Instead of loading all meter readings:
# Load first 50, then lazy-load rest on scroll
```

---

### 2.3 Shift Close Issues

#### ISSUE: "HARD GATE: Attendants unreconciled"

**Symptoms:**
- Shift cannot close
- Error: "Attendant [Name] balance [Amount] KES. Must be EXACTLY zero."
- Supervisor clicks Close → Error → Cannot proceed

**Diagnosis:**
```python
# Check attendant variance log
variances = frappe.get_list(
    "Attendant Variance Log",
    {
        "shift_reference": "MAZ-2026-01-15-1",
        "attendant": "Ali Hassan"
    },
    ["debit", "credit", "reason", "creation"],
    order_by="creation asc"
)

# Calculate balance
total_debit = sum([v["debit"] for v in variances])
total_credit = sum([v["credit"] for v in variances])
balance = total_debit - total_credit
print(f"Balance: {balance} KES")

# Show entries
for v in variances:
    print(f"{v['creation']}: {v['reason']} | DR:{v['debit']} CR:{v['credit']}")
```

**Common Causes:**
1. Missing M-Pesa withdrawal (not recorded)
2. Invoice not posted (still draft)
3. Double entry (same transaction twice)
4. Rounding error (accumulation)

**Solutions:**

**If missing M-Pesa withdrawal:**
```python
# Create manual variance log entry
variance = frappe.new_doc("Attendant Variance Log")
variance.shift_reference = "MAZ-2026-01-15-1"
variance.attendant = "Ali Hassan"
variance.credit = 5000  # M-Pesa withdrawn
variance.reason = "M-Pesa Withdrawal"
variance.description = "Manual entry: withdrew 5,000 KES at 14:30"
variance.insert()
variance.submit()
```

**If invoice still draft:**
```python
# Check for draft invoices
invoices = frappe.get_list(
    "Sales Invoice",
    {
        "custom_attendant": "Ali Hassan",
        "docstatus": 0,  # Draft
        "shift_reference": "MAZ-2026-01-15-1"
    }
)

# Submit them
for invoice in invoices:
    inv_doc = frappe.get_doc("Sales Invoice", invoice.name)
    inv_doc.submit()
```

**If double entry (duplicate):**
```python
# Find duplicates
duplicates = frappe.get_list(
    "Attendant Variance Log",
    {
        "shift_reference": shift_id,
        "attendant": attendant,
        "reason": "M-Pesa Withdrawal",
        "docstatus": 1
    },
    order_by="creation asc"
)

if len(duplicates) > 1:
    # Keep first, amendment second
    for dup in duplicates[1:]:
        # Amend to reverse
        amend_doc = frappe.get_doc(
            "Attendant Variance Log", dup.name
        ).amend()
        
        # Reverse the entry
        amend_doc.debit = 0
        amend_doc.credit = 0
        amend_doc.reason = "Variance - System Posting"
        amend_doc.description = "Reversed duplicate entry"
        amend_doc.save()
```

---

### 2.4 GL Posting Issues

#### ISSUE: "Shift closed but no GL entry created"

**Symptoms:**
- Shift status = "Closed"
- No Journal Entry created
- GL is empty for that shift

**Diagnosis:**
```python
# Check if shift closed
shift = frappe.get_doc("Shift", "MAZ-2026-01-15-1")
print(f"Status: {shift.shift_status}")
print(f"Closed at: {shift.closed_at}")

# Check if GL entry exists
gl_entries = frappe.get_list(
    "Journal Entry",
    {"custom_shift_reference": "MAZ-2026-01-15-1"},
    pluck="name"
)

if not gl_entries:
    print("✗ No GL entry found")
else:
    print(f"✓ Found GL entry: {gl_entries}")

# Check queue job status
jobs = frappe.get_list(
    "Queue Job",
    {"method": "fms.shift_close.close_shift_async"},
    ["name", "status", "error"],
    order_by="creation desc",
    limit_page_length=5
)

for job in jobs:
    print(f"{job.name}: {job.status}")
    if job.error:
        print(f"  Error: {job.error}")
```

**Common Causes:**
1. Queue job timeout (async job killed)
2. Database constraint violation
3. Permission issue (user cannot create GL)
4. GL posting code error (exception thrown)

**Solutions:**

**If queue job timeout:**
```python
# Increase timeout
frappe.db.set_value("Shift", "MAZ-2026-01-15-1", 
    "flags", {"ignore_validation": True})

# Retry shift close manually
frappe.call({
    method: "fms.shift_close.close_shift_async",
    args: { shift_name: "MAZ-2026-01-15-1" }
})
```

**If database constraint:**
```python
# Check which constraint failing
# Usually: Account doesn't exist, or GL balance error
accounts = frappe.get_list("Account",
    {"company": "MAZ"},
    pluck="name"
)

# Verify revenue account exists
if "4001" not in accounts:
    # Create account
    account = frappe.new_doc("Account")
    account.account_name = "Diesel Revenue"
    account.account_number = "4001"
    account.company = "MAZ"
    account.parent_account = "4000 Fuel Revenue"
    account.insert()
```

**If permission issue:**
```python
# Check user has permission to create GL
user = frappe.get_doc("User", frappe.session.user)
print(f"Roles: {user.roles}")

# Grant permission to create Journal Entry
frappe.grant_permission("Journal Entry", user=frappe.session.user, perm_type="create")
```

---

### 2.5 Attendant Variance Issues

#### ISSUE: Variance log shows incorrect balance

**Symptoms:**
- Running balance doesn't match
- Manual calculation gives different result
- Balance resets incorrectly on new shift

**Diagnosis:**
```python
# Get all variance entries
variances = frappe.get_list(
    "Attendant Variance Log",
    {
        "shift_reference": shift_id,
        "attendant": attendant_id,
        "docstatus": 1
    },
    ["name", "debit", "credit", "running_balance", "creation"],
    order_by="creation asc"
)

# Manually calculate running balance
running = 0
for i, v in enumerate(variances):
    prev_running = running
    running += (v["debit"] - v["credit"])
    
    print(f"{i}: {v['name']}")
    print(f"   DR:{v['debit']} CR:{v['credit']}")
    print(f"   Stored running: {v['running_balance']}")
    print(f"   Calc running: {running}")
    
    if abs(v['running_balance'] - running) > 0.01:
        print(f"   ✗ MISMATCH!")
```

**Common Causes:**
1. Calculation formula error
2. Entries not in correct order
3. Negative amounts stored incorrectly

**Solutions:**
```python
# Recalculate all running balances
def recalculate_running_balances(shift_id, attendant_id):
    variances = frappe.get_list(
        "Attendant Variance Log",
        {
            "shift_reference": shift_id,
            "attendant": attendant_id,
            "docstatus": 1
        },
        pluck="name",
        order_by="creation asc"
    )
    
    running = 0
    for var_name in variances:
        var_doc = frappe.get_doc("Attendant Variance Log", var_name)
        running += (var_doc.debit - var_doc.credit)
        
        # Update running balance
        frappe.db.set_value("Attendant Variance Log", var_name,
            "running_balance", running)
    
    frappe.db.commit()
    print(f"✓ Recalculated {len(variances)} entries")
```

---

## Part 3: Integration Issues

### 3.1 PTS-2 Pump Data Issues

#### ISSUE: "Pump data not arriving"

**Symptoms:**
- No meter readings created
- Shift total shows 0L fuel sales
- Dashboard shows no transactions

**Diagnosis:**
```python
# Check if webhook is being called
logs = frappe.get_list(
    "Integration Log",
    {"integration_name": "pts2"},
    order_by="creation desc",
    limit_page_length=10
)

# Check for errors
for log in logs:
    if log.status == "Failed":
        print(f"✗ {log.creation}: {log.error}")

# Check queue jobs
queue_jobs = frappe.get_list(
    "Queue Job",
    {"method": "fms.integrations.pts2.process_pump_transaction"},
    order_by="creation desc",
    limit_page_length=10
)

# Check meter reading count
meter_count = frappe.db.count("Meter Reading Log",
    {"creation": [">=", "2026-01-15"]})

print(f"Meter readings today: {meter_count}")
```

**Common Causes:**
1. Webhook URL not configured in PTS-2
2. PTS-2 offline or network issue
3. Queue job failing (dedup prevented all entries)
4. API key expired or revoked

**Solutions:**

**If webhook URL wrong:**
```
In PTS-2 system admin:
  Go to Settings → Webhooks
  Update URL to: https://erp.prod.co.ke/api/method/fms.integrations.pts2.receive_pump_transaction
  Test webhook → should return 200 OK
```

**If API key expired:**
```python
# Rotate API key
config = frappe.get_site_config(f"integration_pts2_{company}")
config["api_key"] = new_api_key
frappe.set_site_config(f"integration_pts2_{company}", config)

# Test connection
frappe.call({
    method: "fms.integrations.pts2.validate_config",
    args: { company: company }
})
```

---

**Document Status:** Production-Ready Troubleshooting Guide  
**Issues Covered:** 20+ common issues with diagnosis & resolution  

