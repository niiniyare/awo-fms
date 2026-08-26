# FMS Integration Guide
## PTS-2, ETMIS, M-Pesa, Bank Reconciliation, Custom Integrations

**Version:** 1.0  
**Date:** August 26, 2026  

---

## Part 1: PTS-2 Pump Automation Integration

### 1.1 Real-Time Pump Transaction Feed

```
FLOW:
  Pump (PTS-2) 
    → HTTP POST webhook
    → Frappe queue job
    → Meter Reading Log (immutable)
    → Shift totals updated (cache)
    → GL posting (on shift close)
```

**Webhook Endpoint:**
```
POST https://erp.station.com/api/method/fms.integrations.pts2.receive_pump_transaction
```

**Payload (from PTS-2):**
```json
{
  "pump_id": "P1",
  "nozzle": "A",
  "product": "Diesel",
  "qty_sold": 50.5,
  "amount_sold": 11363.75,
  "attendant_card": "EMP-001",
  "timestamp": "2026-01-15T14:30:00Z",
  "transaction_id": "TXN-2026-000001",
  "station_code": "MAZ",
  "signature": "HMAC-SHA256(payload, secret_key)"
}
```

**Response (immediately):**
```json
{
  "status": "queued",
  "message": "Processing transaction asynchronously"
}
```

**Retry Logic:**
- Retry 3 times on failure (exponential backoff: 5s, 15s, 30s)
- Webhook can be safely retried (idempotent dedup by transaction_id)
- Max queue time: 30 seconds
- Alert if failed > 3 times

---

## Part 2: ETMIS Integration (KRA Compliance)

### 2.1 Weekly Fuel Sales Export

```
TRIGGER: Every Sunday 23:00 UTC

DATA COLLECTED:
├─ All stations (500+)
├─ Period: Week ending [date]
├─ Aggregated by: product, customer_type
└─ Includes: Diesel, Unleaded, LPG, non-fuel revenue

EXPORT FORMAT:
├─ XML (KRA specification)
├─ Digitally signed (RSA key)
├─ PIN-based authentication
└─ OAuth2 API endpoint
```

**Sample Export Data:**
```
Week: 2026-01-12 to 2026-01-18
Total Diesel: 150,000 L × 226.54 = 33,981,000 KES (Zero-rated VAT)
Total Unleaded: 105,000 L × 214.21 = 22,491,050 KES (Zero-rated)
Total LPG: 30,000 L × 90 = 2,700,000 KES (Excisable)
Total Non-Fuel: 2,500,000 KES (Standard VAT)
─────────────────────────────
GRAND TOTAL: 61,672,050 KES
```

**ETMIS API Submission:**
```python
def export_to_etmis():
    """Weekly export to KRA."""
    
    # Aggregate sales by product
    sales = frappe.db.sql("""
        SELECT 
            p.name as product,
            SUM(m.qty_sold) as total_qty,
            SUM(m.amount_sold) as total_amount
        FROM tabMeter Reading Log m
        JOIN tabItem p ON m.product = p.name
        WHERE DATE(m.creation) BETWEEN %s AND %s
        AND m.docstatus = 1
        GROUP BY p.name
    """, (week_start, week_end), as_dict=True)
    
    # Format XML (KRA spec)
    xml_payload = format_etmis_xml(sales)
    
    # Sign with RSA key
    signed_payload = sign_payload(xml_payload, private_key)
    
    # Upload to ETMIS API
    response = requests.post(
        "https://etmis.kra.go.ke/api/submit",
        data=signed_payload,
        headers={
            "Authorization": f"Bearer {oauth2_token}",
            "Content-Type": "application/xml"
        }
    )
    
    # Log submission
    doc = frappe.new_doc("ETMIS Submission")
    doc.week_ending = week_end
    doc.total_sales = sum([s.total_amount for s in sales])
    doc.response_code = response.status_code
    doc.receipt_number = response.json()["receipt_id"]
    doc.insert()
    
    return response.json()
```

---

## Part 3: M-Pesa Integration (Real-Time Payments)

### 3.1 Payment Confirmation Webhook

```
FLOW:
  Customer → M-Pesa Payment
    → Safaricom Webhook
    → Frappe payment confirmation
    → Payment Entry created
    → Attendant Variance Log updated
    → GL entry auto-posted (1003 ↔ 1001)
```

**Webhook Endpoint:**
```
POST https://erp.station.com/api/method/fms.integrations.mpesa.confirm_mpesa_payment
```

**Payload (from Safaricom):**
```json
{
  "MerchantRequestID": "abc123",
  "CheckoutRequestID": "xyz789",
  "TransactionDate": "20260115143000",
  "TransAmount": 5000,
  "PhoneNumber": "+254722123456",
  "ResultCode": 0,
  "ResultDesc": "The service request has been processed successfully",
  "MPESA_SIGNATURE": "HMAC-SHA-256(payload_str, mpesa_secret)"
}
```

**Processing:**
```python
def process_mpesa_payment(mpesa_data):
    """
    1. Verify signature
    2. Dedup check
    3. Lookup attendant by phone
    4. Create Payment Entry
    5. Update Attendant Variance Log
    6. GL auto-created
    """
    
    # 1. Verify signature
    if not verify_mpesa_signature(mpesa_data):
        frappe.throw("Invalid M-Pesa signature (spoofing attempt)")
    
    # 2. Dedup
    existing = frappe.db.get_value(
        "Payment Entry",
        {"mpesa_request_id": mpesa_data["MerchantRequestID"]}
    )
    
    if existing:
        return {"status": "ok"}  # Idempotent
    
    # 3. Lookup attendant
    attendant = frappe.db.get_value(
        "Employee",
        {"mobile_no": mpesa_data["PhoneNumber"]}
    )
    
    if not attendant:
        # Create placeholder for manual review
        attendant = create_unknown_attendant_placeholder()
    
    # 4. Create Payment Entry
    pe = frappe.new_doc("Payment Entry")
    pe.payment_type = "Incoming"
    pe.mode = "Mobile Payment"
    pe.account = "1003"  # M-Pesa Clearing
    pe.amount = mpesa_data["TransAmount"]
    pe.reference = mpesa_data["MerchantRequestID"]
    pe.mpesa_request_id = mpesa_data["MerchantRequestID"]
    pe.party = attendant
    pe.insert()
    pe.submit()  # GL auto-created by ERPNext
    
    # 5. Update Attendant Variance Log
    variance = frappe.new_doc("Attendant Variance Log")
    variance.shift_reference = get_active_shift().name
    variance.attendant = attendant
    variance.credit = mpesa_data["TransAmount"]
    variance.reason = "M-Pesa Withdrawal"
    variance.description = f"M-Pesa payment: {mpesa_data['PhoneNumber']}"
    variance.insert()
    variance.submit()
    
    return {"status": "ok"}
```

---

## Part 4: Bank Reconciliation Integration

### 4.1 Daily Automated Bank Matching

```
FLOW:
  Bank API (KCB, Equity, Cooperative, etc.)
    → Daily 08:00 AM
    → Fetch last 7 days transactions
    → Match GL entries
    → Auto-reconcile if matched
    → Flag unmatched for review
```

**Supported Banks:**
```
├─ Kenya Commercial Bank (KCB)
├─ Equity Bank
├─ Cooperative Bank
├─ Barclays Kenya
├─ Diamond Trust Bank
└─ Others (configurable)
```

**Reconciliation Algorithm:**
```python
def reconcile_bank_account():
    """Daily bank reconciliation (automatic)."""
    
    # 1. Fetch bank transactions
    bank_txns = fetch_bank_transactions(
        account_id=bank_account.api_id,
        days=7
    )
    
    # 2. For each bank transaction, find matching GL entry
    for bank_txn in bank_txns:
        matched = False
        
        # Try exact match (amount + date)
        gl_entries = frappe.db.sql("""
            SELECT name FROM tabGL Entry
            WHERE amount = %s
            AND posting_date BETWEEN %s AND %s
            AND account = %s
            LIMIT 1
        """, (
            bank_txn.amount,
            bank_txn.date - 1 day,
            bank_txn.date + 1 day,
            bank_account.gl_account
        ))
        
        if gl_entries:
            # Create reconciliation record
            recon = frappe.new_doc("Bank Reconciliation Detail")
            recon.bank_transaction_id = bank_txn.id
            recon.gl_entry = gl_entries[0]
            recon.status = "Matched"
            recon.insert()
            matched = True
        
        if not matched:
            # Flag for manual review
            unmatched = frappe.new_doc("Unmatched Bank Transaction")
            unmatched.bank_txn_id = bank_txn.id
            unmatched.amount = bank_txn.amount
            unmatched.date = bank_txn.date
            unmatched.reference = bank_txn.reference
            unmatched.insert()
    
    # 3. Generate reconciliation report
    bank_balance = sum([t.amount for t in bank_txns])
    gl_balance = frappe.db.get_value(
        "GL Entry",
        {"account": bank_account.gl_account},
        "SUM(amount)"
    )
    
    variance = bank_balance - gl_balance
    
    # Create report
    report = frappe.new_doc("Bank Reconciliation")
    report.bank = bank_account.bank
    report.date = frappe.utils.today()
    report.bank_balance = bank_balance
    report.gl_balance = gl_balance
    report.variance = variance
    
    if abs(variance) <= bank_account.reconciliation_tolerance:
        report.status = "Reconciled"
    else:
        report.status = "Variance"
        send_alert(f"Bank reconciliation variance: {variance} KES")
    
    report.insert()
```

---

## Part 5: Custom Integration Framework

### 5.1 Plugin Architecture (Extend Without Coding Core)

```python
# frappe/fms/integrations/base.py

from abc import ABC, abstractmethod

class FMSIntegrationBase(ABC):
    """
    Base class for all FMS integrations.
    Inherit from this to add new integrations (no core code changes).
    """
    
    def __init__(self, company):
        self.company = company
        self.config = self.load_config()
    
    def load_config(self):
        """Load integration config (encrypted, from site config)."""
        config_key = f"integration_{self.__class__.__name__}_{self.company}"
        return frappe.get_site_config(config_key)
    
    @abstractmethod
    def validate_config(self):
        """Validate configuration (API key, credentials, etc.)."""
        pass
    
    @abstractmethod
    def receive_webhook(self, data):
        """Handle incoming webhook from external system."""
        pass
    
    @abstractmethod
    def push_data(self, data):
        """Push data to external system."""
        pass
    
    @abstractmethod
    def reconcile(self):
        """Reconcile with external system (daily)."""
        pass

# Example: Custom Integration
class CustomPumpIntegration(FMSIntegrationBase):
    """Example: Custom pump automation (different vendor)."""
    
    def validate_config(self):
        if not self.config.get("api_key"):
            frappe.throw("API key not configured")
    
    def receive_webhook(self, pump_data):
        # Process pump transaction
        pass
    
    def push_data(self, meter_readings):
        # Send meter readings to custom pump system
        pass
    
    def reconcile(self):
        # Compare GL vs custom system (daily)
        pass

# Usage:
integration = CustomPumpIntegration("MAZ")
integration.validate_config()
integration.receive_webhook(pump_data)
```

### 5.2 Generic Webhook Receiver

```python
@frappe.whitelist(allow_guest=True)
def receive_integration_webhook(
    integration_name,
    company_code,
    data
):
    """
    Generic webhook endpoint for any integration.
    Usage: POST /api/method/fms.integrations.receive_integration_webhook
           ?integration_name=pts2&company_code=MAZ&data={...}
    """
    
    try:
        # Get company from code
        company = frappe.db.get_value(
            "Company",
            {"station_code": company_code}
        )
        
        if not company:
            frappe.throw(f"Company {company_code} not found")
        
        # Get integration handler
        integration_class = get_integration_class(integration_name)
        integration = integration_class(company)
        
        # Validate config
        integration.validate_config()
        
        # Process webhook (async)
        frappe.enqueue(
            f"fms.integrations.{integration_name}.process_webhook",
            company=company,
            data=data,
            queue="short",
            timeout=60
        )
        
        return {"status": "queued"}
        
    except Exception as e:
        frappe.log_error(str(e), f"Integration Webhook: {integration_name}")
        return {"status": "error", "message": str(e)}, 400

def get_integration_class(integration_name):
    """
    Dynamically load integration class by name.
    Allows adding new integrations without core code changes.
    """
    
    integration_map = {
        "pts2": "fms.integrations.pts2.PTS2Integration",
        "etmis": "fms.integrations.etmis.ETMISIntegration",
        "mpesa": "fms.integrations.mpesa.MPesaIntegration",
        "bank_api": "fms.integrations.bank_api.BankAPIIntegration",
    }
    
    class_path = integration_map.get(integration_name)
    
    if not class_path:
        frappe.throw(f"Integration {integration_name} not found")
    
    module_name, class_name = class_path.rsplit(".", 1)
    module = __import__(module_name, fromlist=[class_name])
    return getattr(module, class_name)
```

---

**Document Status:** Production-Ready Integration Specification  
**Integrations Covered:** 4 (PTS-2, ETMIS, M-Pesa, Banks) + framework for custom  

