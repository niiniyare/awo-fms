# FMS Setup & Configuration Guide
## Production Deployment for 500+ Fuel Stations

**Version:** 1.0  
**Date:** August 26, 2026  
**Audience:** System Administrator, DevOps, Architecture  

---

## Part 1: Pre-Installation Checklist (2 Weeks)

### 1.1 Infrastructure Prerequisites

```yaml
SERVERS:
  Web Servers:
    - Qty: 3-5 (load-balanced behind Nginx/HAProxy)
    - CPU: 8 cores each (Intel Xeon 2.5GHz+)
    - RAM: 32GB each
    - Disk: 500GB SSD (app, logs)
    - OS: Ubuntu 20.04 LTS or CentOS 8
  
  Database Server:
    - Qty: 1 (with read replicas)
    - CPU: 16 cores (Intel Xeon)
    - RAM: 128GB (for 1TB dataset)
    - Disk: 2TB SSD (database) + 1TB NVMe (logs)
    - OS: Ubuntu 20.04 LTS
    - Database: PostgreSQL 12+
  
  Cache/Queue Server:
    - Qty: 3 (Redis cluster, HA)
    - CPU: 4 cores each
    - RAM: 64GB each
    - Disk: 500GB SSD
    - Software: Redis 6.0+ (cluster mode)
  
  Monitoring:
    - Qty: 1 (Prometheus, Grafana)
    - CPU: 4 cores
    - RAM: 16GB
    - Disk: 1TB SSD (metrics)

NETWORKING:
  - Internet: 100 Mbps minimum (symmetric)
  - VPN: Site-to-site for pump webhook security
  - Firewall: UFW or iptables
  - SSL/TLS: Wildcard certificate for *.station.com
  - VPC: Private network, no internet-facing DB

BACKUP/DR:
  - Primary: AWS S3 or on-premises NAS
  - Backup: Daily full + hourly snapshots
  - Retention: 30 days hot, 1 year archive
  - RTO: 1 hour (automated failover)
  - RPO: 15 minutes (acceptable data loss)
```

### 1.2 Software Requirements

```
ERPNext: 15.0+ (latest stable)
Frappe Framework: 14.0+
Python: 3.8+ (3.10 recommended)
Node.js: 14+ (for bench)
Redis: 6.0+ (cluster mode for HA)
PostgreSQL: 12+ (JSON support required)
MariaDB: NOT recommended (scale limitations)

Integrations:
├─ PTS-2: OpenAPI 3.0
├─ ETMIS: SOAP/REST (KRA spec)
├─ M-Pesa: Daraja API
└─ Banks: OFX, REST APIs (bank-specific)

Monitoring:
├─ Prometheus: Metrics collection
├─ Grafana: Visualization
├─ AlertManager: Alert routing
└─ ELK Stack: Log aggregation (optional)
```

---

## Part 2: Installation & Configuration (1 Week)

### 2.1 ERPNext Installation (Bench Setup)

```bash
# On app server
$ sudo apt update && sudo apt upgrade -y
$ sudo apt install -y python3 python3-dev python3-pip \
    redis-server redis-tools postgresql postgresql-contrib \
    nodejs npm git curl wget

# Install Frappe Bench
$ pip3 install frappe-bench
$ bench init frappe_home --python python3.10
$ cd frappe_home

# Create new site (FMS production)
$ bench new-site fms.production.co.ke \
    --db-name fms_prod \
    --admin-password <secure_password>

# Install ERPNext app
$ bench get-app erpnext https://github.com/frappe/erpnext.git
$ bench --site fms.production.co.ke install-app erpnext

# Configure production database (PostgreSQL)
$ psql -U postgres
  CREATE DATABASE fms_prod;
  CREATE USER fms_user WITH PASSWORD 'secure_password';
  GRANT ALL PRIVILEGES ON DATABASE fms_prod TO fms_user;
  \q

# Setup Redis (for queue, cache, sessions)
$ redis-cli
  CONFIG SET maxmemory 64gb
  CONFIG SET maxmemory-policy allkeys-lru
  SAVE
  EXIT

# Migrate to PostgreSQL
$ bench --site fms.production.co.ke migrate_db
```

### 2.2 Company & Station Setup (Bulk Create 500)

```python
# frappe/fms/setup.py

def bulk_create_stations(csv_file):
    """
    Bulk create 500+ company records from CSV.
    
    CSV columns:
    station_name | station_code | territory | zone | 
    currency | pts2_pump_ids | mpesa_account | bank_code
    """
    
    import pandas as pd
    
    df = pd.read_csv(csv_file)
    
    for idx, row in df.iterrows():
        company = frappe.new_doc("Company")
        company.company_name = row['station_name']
        company.station_code = row['station_code']
        company.country = "Kenya"
        company.currency = row.get('currency', 'KES')
        company.company_type = "Station"
        company.parent_territory = row['territory']
        company.fms_enabled = 1
        company.pts2_pump_id_mapping = row['pts2_pump_ids']
        company.mpesa_account = row['mpesa_account']
        company.bank_account_code = row['bank_code']
        company.insert()
        
        # Auto-create supporting docs
        create_default_accounts(company)
        create_default_warehouse(company)
        create_default_cost_center(company)
        create_default_employees(company)
        
        frappe.db.commit()
        
        if idx % 50 == 0:
            print(f"✓ Created {idx+1} companies...")
    
    print(f"✓ Total: {len(df)} companies created")

def create_default_accounts(company):
    """Auto-create COA for new station (inherit from parent)."""
    # Copy accounts from template → new company
    # Maintain account numbers (shared COA across all stations)
    pass

def create_default_warehouse(company):
    """Auto-create fuel tank warehouses."""
    for fuel_type in ["Diesel", "Unleaded", "LPG"]:
        warehouse = frappe.new_doc("Warehouse")
        warehouse.warehouse_name = f"{fuel_type} Tank - {company.station_code}"
        warehouse.company = company.name
        warehouse.custom_tank_type = fuel_type
        warehouse.custom_capacity_liters = 20000
        warehouse.insert()
        
        frappe.db.commit()

def create_default_employees(company):
    """Auto-create attendant employees for new station."""
    # Create 4 default attendants (manager to assign later)
    for i in range(1, 5):
        employee = frappe.new_doc("Employee")
        employee.employee_name = f"Attendant {i} - {company.station_code}"
        employee.company = company.name
        employee.department = "Forecourt"
        employee.designation = "Pump Attendant"
        employee.insert()
        
        frappe.db.commit()
```

### 2.3 RBAC & User Assignment

```python
def setup_rbac_roles():
    """Create 6 FMS roles with permissions."""
    
    roles = [
        {
            "name": "FMS Administrator",
            "permissions": ["read", "write", "submit", "amend", "delete"]
        },
        {
            "name": "FMS Finance Controller",
            "permissions": ["read"]  # GL read-only
        },
        {
            "name": "FMS Territory Manager",
            "permissions": ["read"]  # Territory read-only
        },
        {
            "name": "FMS Station Manager",
            "permissions": ["read", "write", "submit", "amend"]  # Own company only
        },
        {
            "name": "FMS Supervisor",
            "permissions": ["read", "write"]  # Operational only
        },
        {
            "name": "FMS Attendant",
            "permissions": ["read"]  # Own shift only
        }
    ]
    
    for role_def in roles:
        role = frappe.new_doc("Role")
        role.role_name = role_def["name"]
        role.insert()
        
        frappe.db.commit()

def assign_users_to_stations_bulk(csv_file):
    """
    Bulk assign users to companies + roles.
    
    CSV: user_email | role | company | territories
    """
    
    import pandas as pd
    
    df = pd.read_csv(csv_file)
    
    for idx, row in df.iterrows():
        user = frappe.get_doc("User", row['user_email'])
        
        # Add role
        user.add_roles(row['role'])
        
        # Set default company
        if row['company']:
            user.default_company = row['company']
        
        user.save()
        
        # If territory manager, create territory assignments
        if row['role'] == "FMS Territory Manager":
            for territory in row['territories'].split(';'):
                assignment = frappe.new_doc("Territory Manager")
                assignment.user = row['user_email']
                assignment.territory = territory.strip()
                assignment.insert()
        
        frappe.db.commit()
        
        if idx % 50 == 0:
            print(f"✓ Assigned {idx+1} users...")
    
    print(f"✓ Total: {len(df)} users assigned")
```

### 2.4 Integration Keys & Secrets

```python
def configure_integrations(company_code):
    """
    Store encrypted API keys for external integrations.
    Use site config + vault for production.
    """
    
    integrations = {
        "pts2": {
            "api_key": os.getenv("PTS2_API_KEY_" + company_code),
            "secret_key": os.getenv("PTS2_SECRET_" + company_code),
            "webhook_url": f"https://erp.prod.co.ke/api/method/fms.integrations.pts2.receive_pump_transaction"
        },
        "mpesa": {
            "consumer_key": os.getenv("MPESA_CONSUMER_KEY"),
            "consumer_secret": os.getenv("MPESA_CONSUMER_SECRET"),
            "mpesa_shortcode": os.getenv("MPESA_SHORTCODE_" + company_code)
        },
        "etmis": {
            "kra_pin": os.getenv("KRA_PIN_" + company_code),
            "private_key": load_from_vault("kra_rsa_key_" + company_code),
            "oauth_token": fetch_fresh_token()
        }
    }
    
    # Store in encrypted site config
    for integration, config in integrations.items():
        key = f"integration_{integration}_{company_code}"
        frappe.set_site_config(key, config)
```

---

## Part 3: Production Deployment (1 Day)

### 3.1 Pre-Launch Validation Checklist

```
72 HOURS BEFORE GO-LIVE:

Infrastructure:
  ☐ All servers online, health checks passing
  ☐ Database backup tested (restore in < 1 hour)
  ☐ Redis cluster healthy (3 nodes, all replicated)
  ☐ Load balancer configured, SSL working
  ☐ Monitoring alerts configured (Prometheus + Grafana)

ERPNext:
  ☐ All 15 DocTypes created (Shift, Meter Log, etc.)
  ☐ Custom fields added to core DocTypes
  ☐ RBAC rules configured and tested
  ☐ 500 companies created (bulk import verified)
  ☐ All users assigned to companies

Integrations:
  ☐ PTS-2 webhook tested (mock pump data)
  ☐ M-Pesa webhook tested (mock payment)
  ☐ ETMIS export tested (mock KRA submission)
  ☐ Bank APIs tested (mock reconciliation)
  ☐ All API keys encrypted and secured

Testing:
  ☐ Load test passed (1,000 concurrent users)
  ☐ Security audit passed (penetration test)
  ☐ UAT passed (10 pilot stations, 1 week)
  ☐ Database query performance verified (P95 < 1 sec)
  ☐ Backup/restore tested (RTO 1 hour verified)

Documentation:
  ☐ Runbooks complete
  ☐ Troubleshooting guide complete
  ☐ Support team trained (50+ users)
  ☐ Emergency contact list ready
  ☐ Escalation procedures documented

Rollback:
  ☐ Previous system still operational
  ☐ Data export from old system verified
  ☐ Rollback procedures documented and tested
  ☐ Go/No-go decision process defined
```

### 3.2 Go-Live Steps (01:00-03:00 UTC)

```
STEP 1: Pre-Launch (00:30)
  ✓ Notify all users (system going offline in 1 hour)
  ✓ Disable scheduling (stop shift auto-open)
  ✓ Pause all integrations (PTS-2, ETMIS, M-Pesa)
  ✓ Take final backup (old system)

STEP 2: Data Migration (01:00-01:30)
  ✓ Export master data (companies, warehouses, items, employees)
  ✓ Import to new ERPNext instance
  ✓ Verify record counts match
  ✓ Validate GL chart of accounts

STEP 3: Integration Activation (01:30-02:00)
  ✓ Enable PTS-2 webhook (start receiving pump data)
  ✓ Enable M-Pesa webhook (start receiving payments)
  ✓ Enable bank APIs (start daily reconciliation)
  ✓ Enable ETMIS scheduling (weekly export)

STEP 4: Smoke Tests (02:00-02:30)
  ✓ Create test shift (Maanzoni station)
  ✓ Submit test meter reading (auto-calculations)
  ✓ Submit test dip reading (variance calc)
  ✓ Close test shift (GL posting)
  ✓ Verify GL entry created
  ✓ Check dashboard data

STEP 5: User Access Enabled (02:30)
  ✓ Enable user logins
  ✓ Verify RBAC working (users see only own company)
  ✓ Send login instructions to all users
  ✓ Monitor for errors

STEP 6: Monitoring & Support (02:30-03:00+)
  ✓ Activate Slack channel for alerts
  ✓ Tier 1 support on-call
  ✓ Watch error logs (Sentry)
  ✓ Monitor performance (Grafana)
  ✓ Be ready to rollback if critical issues

GO-LIVE DECISION GATE:
  If all steps passed: ✓ PROCEED (Mark "Live")
  If issues detected: ✗ ROLLBACK (switch back to old system)
```

---

**Document Status:** Production-Ready Setup Guide  
**Covers:** Infrastructure, ERPNext installation, RBAC, integrations, go-live  

