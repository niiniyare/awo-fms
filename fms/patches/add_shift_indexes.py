import frappe


def execute():
    db = frappe.db

    # Composite indexes
    try:
        db.sql("ALTER TABLE `tabShift` ADD INDEX `idx_company_date` (`company`, `shift_date`)")
    except Exception:
        pass

    try:
        db.sql("ALTER TABLE `tabShift` ADD INDEX `idx_status_company` (`shift_status`(50), `company`)")
    except Exception:
        pass

    # Unique constraint: one shift per number per date per company
    try:
        db.sql("""
            ALTER TABLE `tabShift`
            ADD CONSTRAINT `uq_shift_date_number_company`
            UNIQUE (`shift_date`, `shift_number`, `company`)
        """)
    except Exception:
        pass
