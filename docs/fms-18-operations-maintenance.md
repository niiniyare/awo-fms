# FMS Operations & Maintenance Guide
## Production Support, Monitoring, Upgrades, Disaster Recovery

**Version:** 1.0  
**Date:** August 26, 2026  

---

## Part 1: Daily Operations

### 1.1 Daily Checklist (06:00 AM)

```
MORNING (06:00 - 08:00):

06:00 - System Health Check
  ☐ Check Grafana dashboard (CPU, memory, disk, database)
  ☐ Verify all 5 app servers online
  ☐ Check database replication lag (< 1 second)
  ☐ Verify Redis cluster healthy (3 nodes)
  ☐ Check network connectivity (100 Mbps available)

07:00 - Integration Status
  ☐ Verify PTS-2 webhook receiving pump data
  ☐ Check M-Pesa payment notifications (last 24h)
  ☐ Verify bank reconciliation completed (auto-daily)
  ☐ Check ETMIS export schedule (next: Sunday 23:00)
  ☐ Alert if any integration failed (send Slack notification)

08:00 - Database Status
  ☐ Query performance: Check slow queries (top 10)
  ☐ Table sizes: Verify growth is normal
  ☐ Backup status: Last backup completed successfully?
  ☐ Disk space: Ensure > 20% free on all servers
  ☐ Connection pool: Check active connections (target: < 500)

08:00 - User Alerts
  ☐ Check error logs (Sentry, frappe.log)
  ☐ Review overnight support tickets
  ☐ Verify no security alerts (failed logins, privilege escalation)
  ☐ Check data integrity alert (nightly job result)
```

### 1.2 Weekly Tasks (Sunday 22:00)

```
SUNDAY EVENING (22:00 - 23:00):

Pre-Maintenance Checklist:
  ☐ Notify all users: "Maintenance window 23:00-23:30 UTC"
  ☐ Pause all integrations (graceful shutdown)
  ☐ Disable shift auto-open
  ☐ Complete final backup (full database + code)
  ☐ Test backup restore (verify it works)

System Optimization:
  ☐ Vacuum PostgreSQL (reclaim disk space)
  ☐ Reindex tables (optimize queries)
  ☐ Clear old logs (rotate log files)
  ☐ Update materialized views (refresh cache)
  ☐ Archive old records (shift history > 90 days)

Monitoring Check:
  ☐ Review Grafana metrics (CPU, memory, disk trends)
  ☐ Check alert history (any spikes?)
  ☐ Review performance (response time distribution)
  ☐ Identify slow queries (optimize if needed)

Post-Maintenance:
  ☐ Re-enable all integrations
  ☐ Verify shift auto-open working
  ☐ Send "Maintenance complete" notification
  ☐ Confirm system operational
```

### 1.3 Monthly Tasks (1st of Month)

```
MONTHLY (1st at 00:00 UTC):

Financial Reconciliation:
  ☐ Run trial balance report (GL must balance)
  ☐ Reconcile all bank accounts (variance < 500 KES each)
  ☐ Verify attendant variance log is empty (all resolved)
  ☐ Check for aging unreconciled items (> 30 days)

Data Quality Checks:
  ☐ Run data integrity check job
  ☐ Verify no orphaned records
  ☐ Check for duplicate transactions
  ☐ Validate all GL entries balanced

Compliance & Audit:
  ☐ Generate audit trail report (all GL changes)
  ☐ Export compliance data (KRA ETMIS export)
  ☐ Verify RBAC enforcement (no cross-company access)
  ☐ Review user access (remove inactive users)

Disaster Recovery Test:
  ☐ Test backup restore (full database recovery)
  ☐ Measure RTO (Recovery Time Objective)
  ☐ Verify RPO (Recovery Point Objective)
  ☐ Document any issues found

Capacity Planning:
  ☐ Analyze storage growth rate
  ☐ Project storage needs (6 months ahead)
  ☐ Review query performance trends
  ☐ Identify optimization opportunities
```

---

## Part 2: Troubleshooting & Support

### 2.1 Common Issues & Solutions

```
ISSUE 1: Slow Form Load (> 5 seconds)

Symptoms:
  - Form takes 5+ seconds to open
  - Multiple field calls to database
  - User clicks again (duplicate submission)

Diagnosis:
  $ tail -f /var/log/frappe/frappe.log | grep "slow"
  $ SELECT query, total_time FROM pg_stat_statements 
    WHERE query LIKE '%Shift%' 
    ORDER BY total_time DESC LIMIT 5;

Solutions:
  a) Add database index (if missing)
     CREATE INDEX idx_shift_company ON tabShift(company, shift_date);
  
  b) Enable Redis caching
     frappe.cache.set(key, value, timeout=300)
  
  c) Reduce join complexity
     Load child table data separately (async)

Prevention:
  - Monitor P95 response time (target: < 2 sec)
  - Alert if P95 > 5 seconds
  - Profile slow endpoints weekly

─────────────────────────────────────────────────────────

ISSUE 2: GL Entry Not Posted

Symptoms:
  - Shift closed but no GL entry created
  - "Closed" status but GL blank
  - Manual GL posting required

Diagnosis:
  $ frappe --site fms.prod.co.ke shell
  >>> shift = frappe.get_doc("Shift", "name")
  >>> frappe.get_list("Journal Entry", 
      {"custom_shift_reference": shift.name})
  # If empty → GL posting failed

Possible Causes:
  1. Queue job timeout (shift close too slow)
  2. Database constraint violated (validation error)
  3. Integration failure (GL posting endpoint down)
  4. Permission issue (user cannot create GL)

Solutions:
  a) Increase queue job timeout
     In site config: queue_job_timeout = 300
  
  b) Check queue job log
     SELECT * FROM tabQueue Job 
     WHERE method LIKE '%post_shift_gl%' 
     ORDER BY creation DESC LIMIT 5;
  
  c) Retry shift close manually
     frappe.call({
       method: 'fms.shift_close.close_shift_async',
       args: {shift_name: 'MAZ-2026-01-15-1'}
     })

Prevention:
  - Monitor queue job failures (alert if > 0)
  - Test GL posting in UAT before go-live
  - Have manual GL posting procedure ready

─────────────────────────────────────────────────────────

ISSUE 3: Attendant Balance Won't Reconcile

Symptoms:
  - Attendant balance ≠ 0 (shows 500 KES short)
  - Variance Log shows all entries
  - Shift cannot close (hard gate fails)

Diagnosis:
  $ frappe --site fms.prod.co.ke shell
  >>> variances = frappe.get_list("Attendant Variance Log",
      {"shift_reference": "MAZ-2026-01-15-1", "attendant": "EMP-001"},
      ["debit", "credit"])
  >>> total_debit = sum([v["debit"] for v in variances])
  >>> total_credit = sum([v["credit"] for v in variances])
  >>> balance = total_debit - total_credit
  >>> print(f"Balance: {balance}")

Possible Causes:
  1. Missing variance log entry (payment not recorded)
  2. Double entry (transaction recorded twice)
  3. Rounding error (accumulation of small errors)
  4. Integration data mismatch (PTS-2 vs actual)

Solutions:
  a) If missing M-Pesa withdrawal
     Create manual variance log entry
     reason: "M-Pesa Withdrawal (Manual)"
     description: "Attendant withdrew 5,000 KES 14:30"
  
  b) If double entry
     Amendment the duplicate (mark as reversed)
     Create new entry: balance correction
  
  c) If rounding error
     Create correction entry (< 1 KES)
     reason: "Variance - System Posting"

Prevention:
  - Reconcile attendants every 30 minutes (not just shift close)
  - Require supervisor approval before shift close
  - Monitor variance log for missing entries (audit job)

─────────────────────────────────────────────────────────
```

### 2.2 Escalation Procedure

```
TIER 1 (Station Operator Support):
  - Handle: User questions, form entry help
  - Response time: < 30 minutes
  - Escalate if: Database error, system downtime, data loss

TIER 2 (System Administrator):
  - Handle: Database issues, permissions, integration failures
  - Response time: < 1 hour
  - Tools: SQL queries, log analysis, API testing
  - Escalate if: Requires code changes, security issue, data corruption

TIER 3 (Architecture / DevOps):
  - Handle: Infrastructure issues, capacity, performance
  - Response time: < 2 hours
  - Tools: Server management, database optimization, scaling
  - Escalate if: Multiple failures, suspected DDoS, compliance issue

TIER 4 (Escalation Committee):
  - Handle: Critical incidents (uptime < 99%, data loss)
  - Response time: Immediate (call ops director)
  - Authority: Approve rollback, declare go-live off, halt operations
```

---

## Part 3: Monitoring Setup

### 3.1 Prometheus Metrics (Key Indicators)

```yaml
# prometheus.yml

global:
  scrape_interval: 15s
  scrape_timeout: 10s

scrape_configs:
  - job_name: 'frappe-app'
    static_configs:
      - targets: ['app1:8000', 'app2:8000', 'app3:8000']
    metrics_path: '/api/method/frappe.client.get_metrics'
  
  - job_name: 'postgres'
    static_configs:
      - targets: ['db1:9187']
  
  - job_name: 'redis'
    static_configs:
      - targets: ['redis1:9121', 'redis2:9121', 'redis3:9121']

# Key metrics to monitor:
CRITICAL:
  - frappe_response_time_seconds (P95, P99)
  - frappe_queue_job_failures_total
  - postgres_up (1 = healthy, 0 = down)
  - redis_connected_clients (should be stable)
  - disk_free_bytes (must be > 200GB)

WARNING THRESHOLDS:
  - Response time P95 > 5 seconds (alert)
  - Response time P99 > 10 seconds (critical)
  - Queue failures > 0 per hour (alert)
  - Database connections > 500 (alert)
  - Disk free < 200GB (alert)
```

### 3.2 Grafana Dashboards (5 Standard)

```
DASHBOARD 1: System Health (Red/Yellow/Green)
  - Response time distribution (P50, P95, P99)
  - Error rate (% of requests > 5 sec)
  - Queue job backlog (how many jobs waiting?)
  - Database replication lag (< 1 sec?)
  - Disk space remaining (% free)

DASHBOARD 2: Database Performance
  - Query execution time (slowest queries)
  - Cache hit rate (Redis)
  - Connection pool usage
  - Lock contention (waits)
  - Vacuum/reindex schedule

DASHBOARD 3: Business Metrics (Daily)
  - Total revenue (all stations)
  - Number of shifts closed
  - GL entry count
  - Integration success rate (PTS-2, M-Pesa, ETMIS)
  - Data integrity check result

DASHBOARD 4: Integration Status (Real-Time)
  - PTS-2 webhooks/min (should be ~10/min per station)
  - M-Pesa payments/min (should be ~1-2/min)
  - Bank reconciliation: last completed (should be < 24h)
  - ETMIS export: last completed (should be < 7 days)

DASHBOARD 5: Support/Incidents (Daily)
  - Ticket volume (open/closed)
  - Response time (Tier 1, Tier 2)
  - MTTR (mean time to repair)
  - Root cause breakdown (DB, network, app, etc.)
```

---

## Part 4: Upgrade & Maintenance Procedures

### 4.1 Patch Upgrade (Security Hotfix)

```
PROCEDURE: Apply security patch (30 minutes)

1. Pre-Upgrade:
   ✓ Notify users (5 minute maintenance window)
   ✓ Complete final backup
   ✓ Enable read-only mode (prevent new edits)

2. Upgrade:
   $ cd /home/frappe/frappe_home
   $ git pull origin main
   $ bench migrate --site fms.prod.co.ke
   $ bench restart

3. Smoke Tests (5 minutes):
   ✓ Open form (Shift, Meter Log)
   ✓ Submit test shift
   ✓ Check GL posting
   ✓ Verify integrations

4. Rollback (if issues):
   $ git checkout previous_version
   $ bench migrate --site fms.prod.co.ke
   $ bench restart
```

### 4.2 Major Version Upgrade (ERPNext 15 → 16)

```
PROCEDURE: Major version upgrade (4 hours, done after business hours)

1. Planning (2 weeks prior):
   ✓ Test upgrade in dev environment
   ✓ Identify breaking changes
   ✓ Plan custom code updates
   ✓ Schedule maintenance window

2. Pre-Upgrade:
   ✓ Full backup (database, code, files)
   ✓ Verify backup restore works
   ✓ Notify all users (4-hour maintenance window)
   ✓ Disable all integrations (pause webhooks)

3. Upgrade Process:
   $ bench update --upgrade=major
   $ bench migrate --site fms.prod.co.ke
   $ bench restart

4. Post-Upgrade Validation:
   ✓ All custom DocTypes still work
   ✓ All custom fields still present
   ✓ All workflows execute correctly
   ✓ All integrations reconnect
   ✓ Run data integrity check

5. Gradual Rollout:
   - Day 1: 10% traffic (pilot stations)
   - Day 2: 25% traffic
   - Day 3: 50% traffic
   - Day 4-7: 100% traffic
   - Rollback window: Full 7 days

6. Post-Upgrade Monitoring:
   ✓ Error rate < 0.1%
   ✓ Response time P95 < 2 sec
   ✓ Queue job failures = 0
   ✓ All reports working
```

---

**Document Status:** Production-Ready Operations Guide  
**Covers:** Daily operations, troubleshooting, monitoring, upgrades, maintenance  

