# FMS Forms & UI/UX Design Guide
## Elegant, Fast, Mobile-Friendly Interface Design

**Version:** 1.0  
**Date:** August 26, 2026  

---

## Part 1: Design Principles

### 1.1 Core Principles

```
PRINCIPLE 1: Simplicity > Features
  ✓ Forms with 5 fields (not 50)
  ✓ Auto-calculate what's possible
  ✓ Hide what's not needed (role-based)
  ✓ One primary action per form

PRINCIPLE 2: Fast > Beautiful
  ✓ Response time < 2 seconds
  ✓ No heavy animations
  ✓ Minimal database round-trips
  ✓ Cache aggressively

PRINCIPLE 3: Mobile-First
  ✓ Works on Android tablet (forecourt)
  ✓ Touch targets 44x44px minimum
  ✓ No hover effects (touch devices)
  ✓ Vertical scrolling (not horizontal)

PRINCIPLE 4: Data Integrity > Convenience
  ✓ Validation before submit
  ✓ Immutable after submit
  ✓ Clear error messages
  ✓ Undo not possible (audit trail required)
```

---

## Part 2: Station Manager Forms

### 2.1 Shift Close Form (Mobile-Optimized)

```javascript
// frappe.ui.form.on("Shift", {
//
// LAYOUT: Minimalist (show only what's needed)
// GOAL: Close shift in < 5 minutes
//
frappe.ui.form.on("Shift", {
    
    onload: function(frm) {
        // Hide unnecessary fields
        frm.set_df_property("company", "hidden", 1);
        frm.set_df_property("shift_date", "hidden", 1);
        
        // Auto-detect company from user
        frm.set_value("company", 
            frappe.defaults.get_user_default("company"));
        
        // Load active shift automatically
        frappe.call({
            method: "fms.shift.get_active_shift",
            callback: function(r) {
                if (!r.message) {
                    frappe.msgprint("No active shift");
                    return;
                }
                frm.set_value("shift_reference", r.message);
            }
        });
    },
    
    refresh: function(frm) {
        // Show validation gate status
        if (frm.doc.docstatus === 0) {
            frappe.call({
                method: "fms.shift_close.validate_before_shift_close",
                args: { shift_name: frm.doc.name },
                callback: function(r) {
                    show_gate_status(frm, r.message);
                }
            });
        }
        
        // Only show "Close Shift" button if all gates pass
        frm.page.clear_actions();
        if (frm.doc.shift_status === "Active") {
            frm.add_custom_button("Close Shift", function() {
                close_shift_with_validation(frm);
            }, "primary");
        }
    }
});

function show_gate_status(frm, results) {
    /*
    Visual gate status indicator:
    
    ✓ Meters Recorded
    ✓ Dips Recorded
    ⚠ Meter Variances (high but acceptable)
    ✓ Dip Variances OK
    ✗ HARD: Attendants Unreconciled (Leah Hassan: -1,500 KES)
    ✓ Banks Reconciled
    ✓ No Pending Transactions
    
    → Resolve attendant variance to continue
    */
    
    let html = "<div class='shift-gates'>";
    
    for (let gate_name in results.gates) {
        let passed = results.gates[gate_name];
        let icon = passed ? "✓" : "✗";
        let class_name = passed ? "gate-pass" : "gate-fail";
        
        html += `<div class='gate ${class_name}'>
                    <span class='gate-icon'>${icon}</span>
                    <span class='gate-name'>${gate_name}</span>
                </div>`;
    }
    
    html += "</div>";
    
    // Insert above form
    frm.page.page_form.prepend(html);
}

function close_shift_with_validation(frm) {
    // Re-validate gates
    frappe.call({
        method: "fms.shift_close.validate_before_shift_close",
        args: { shift_name: frm.doc.name },
        callback: function(r) {
            if (!r.message.passed) {
                frappe.msgprint({
                    title: "Cannot Close Shift",
                    message: r.message.errors.join("\n"),
                    indicator: "red"
                });
                return;
            }
            
            // All gates pass → close
            frappe.call({
                method: "fms.shift_close.close_shift_async",
                args: { shift_name: frm.doc.name },
                callback: function(r) {
                    frappe.msgprint({
                        title: "✓ Shift Closing",
                        message: "Processing GL entries...",
                        indicator: "green"
                    });
                    
                    // Refresh after 5 seconds
                    setTimeout(() => frm.reload_doc(), 5000);
                }
            });
        }
    });
}
```

### 2.2 Meter Reading Entry Form (Optimized)

```javascript
// LAYOUT: Minimal, auto-calculating, mobile-first
//
// Goal: Enter 475 meters in < 30 minutes (26/meter)
// Not: Supervisor thinks about calculations
//
frappe.ui.form.on("Meter Reading Log", {
    
    onload: function(frm) {
        // Auto-detect shift (one less field to fill)
        auto_detect_shift(frm);
        
        // Load nozzle list (pump → nozzles)
        load_active_nozzles(frm);
    },
    
    refresh: function(frm) {
        // Display shift info (read-only context)
        show_shift_banner(frm);
        
        // Make grid in-place editable (no separate edit form)
        frm.fields_dict.meter_readings.grid.update({
            in_place_edit: true,
            allow_bulk_edit: true
        });
    }
});

// GRID CONFIGURATION: Minimal columns
frappe.ui.form.on("Meter Reading Log Grid", {
    
    meter_readings_add: function(frm, cdt, cdn) {
        // Pre-fill: pump, nozzle, product (auto-lookup)
        let row = locals[cdt][cdn];
        
        frappe.call({
            method: "fms.nozzle.get_nozzle_details",
            args: { pump_id: row.pump },
            callback: function(r) {
                row.product = r.message.product;
                row.unit_price = r.message.price;
                row.elec_meter_opening = r.message.previous_closing;
                refresh_field("meter_readings");
            }
        });
    },
    
    elec_meter_closing: function(frm, cdt, cdn) {
        // Auto-calculate qty_sold, amount_sold, variance
        let row = locals[cdt][cdn];
        
        row.qty_sold = row.elec_meter_closing - row.elec_meter_opening;
        row.amount_sold = row.qty_sold * row.unit_price;
        
        // Variance (if manual meter entered)
        if (row.manual_meter_closing) {
            let manual_qty = row.manual_meter_closing - row.manual_meter_opening;
            row.qty_var = Math.abs(row.qty_sold - manual_qty);
        }
        
        row.amount_var = Math.abs(
            row.elec_cash_closing - row.amount_sold
        );
        
        // Color-code variance
        if (row.amount_var > 1000) {
            row._amountvar_style = "color: red; font-weight: bold";
        }
        
        refresh_field("meter_readings");
        
        // Update shift total (cache invalidation)
        invalidate_shift_cache(frm.doc.company, frm.doc.shift_date);
    }
});

// SHORTCUT: Enter data super-fast with keyboard
// Tab → Next field
// Shift+Tab → Previous field
// Enter → Next row
// Escape → Exit grid
```

---

## Part 3: Role-Based Workspaces

### 3.1 Station Manager Workspace (Dashboard + Quick Actions)

```html
<!-- 
LAYOUT: 4 sections (top to bottom)

Section 1: Status Indicator (Green/Yellow/Red)
  - Shift status
  - Attendant reconciliation status
  - GL posting status

Section 2: Quick Actions (1-click)
  - "Open Shift" (if not open)
  - "Enter Meter Readings" (if open)
  - "Close Shift" (if ready)
  - "View Attendant Variance Log" (if issues)

Section 3: Real-Time Metrics (auto-refresh 5 min)
  - Today's revenue (by fuel type)
  - Number of transactions
  - Average sale value
  - Fuel inventory status

Section 4: Quick Links (shortcuts)
  - Recent shifts
  - Outstanding invoices
  - Bank reconciliation status
-->

<section class="workspace-header">
    <h2>Station Manager Dashboard</h2>
    <span class="shift-status-badge">
        Shift 1: ACTIVE (06:00-14:00) | 6 hours remaining
    </span>
</section>

<section class="status-grid">
    <div class="status-card green">
        <h3>✓ Metrics</h3>
        <p>Today's Revenue: 98,714.62 KES</p>
        <p>Attendant Status: 4/4 reconciled ✓</p>
    </div>
    
    <div class="status-card yellow">
        <h3>⚠ Variances</h3>
        <p>High Meter Variance: Nozzle A (+5L)</p>
        <p>Action: Normal, monitor</p>
    </div>
    
    <div class="status-card green">
        <h3>✓ GL Status</h3>
        <p>Last Shift GL Posted: 2026-01-15 14:15</p>
        <p>Status: Complete</p>
    </div>
</section>

<section class="quick-actions">
    <button class="action-btn primary">Close Shift</button>
    <button class="action-btn secondary">View Variance Log</button>
    <button class="action-btn secondary">Manual GL Entry</button>
</section>

<section class="metrics">
    <chart type="line" title="Today's Sales Trend" data="hourly_sales"></chart>
    <chart type="pie" title="Sales by Fuel Type" data="fuel_breakdown"></chart>
    <leaderboard title="Top Attendants" data="attendant_sales"></leaderboard>
</section>
```

---

## Part 4: Mobile Optimization

### 4.1 Android Tablet Responsiveness (Forecourt)

```css
/* Mobile-first CSS (applies to all screens) */

/* Touch targets: 44x44px minimum */
button, .grid-row {
    min-height: 44px;
}

/* Text size: Readable for outdoor */
body {
    font-size: 16px;  /* Not 12px */
}

/* Grid: Vertical scrolling only */
.grid-wrapper {
    overflow-x: hidden;  /* No horizontal scroll */
    max-width: 100%;
}

/* Forms: Single column on mobile */
@media (max-width: 768px) {
    .form-column {
        width: 100% !important;
        margin-bottom: 1em;
    }
    
    /* Hide secondary fields */
    .secondary-field {
        display: none;
    }
    
    /* Large buttons (easier tap) */
    button {
        width: 100%;
        font-size: 18px;
        padding: 12px;
    }
}

/* Desktop: Side-by-side */
@media (min-width: 769px) {
    .form-row {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 1em;
    }
}

/* Landscape: Wider grid */
@media (orientation: landscape) {
    .grid-wrapper {
        max-height: 60vh;  /* Leave room for keyboard */
        overflow-y: auto;
    }
}

/* Dark mode (outdoor readability) */
@media (prefers-color-scheme: dark) {
    body {
        background: #1a1a1a;
        color: #ffffff;
    }
    
    input {
        background: #333;
        color: #fff;
        border: 1px solid #555;
    }
}

/* Loading state */
.loading {
    opacity: 0.6;
    pointer-events: none;
}

.spinner {
    animation: spin 1s linear infinite;
}

@keyframes spin {
    0% { transform: rotate(0deg); }
    100% { transform: rotate(360deg); }
}
```

---

**Document Status:** Production-Ready UI/UX Design  
**Covers:** Design principles, forms, workspaces, mobile optimization  

