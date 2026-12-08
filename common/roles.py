"""Canonical application roles shared by seeds, migrations, and sync commands."""

ROLE_DEFINITIONS = [
    ("system-administrator", "System Administrator"),
    ("requestor", "Requestor"),
    ("pr-creator", "PR Creator"),
    ("procurement-odm", "ODM"),
    ("procurement-specialist", "Procurement Specialist"),
    ("procurement-site-lead", "Procurement Site Lead"),
    ("procurement-strategic-lead", "Strategic Lead"),
    ("stockroom", "Stockroom"),
    ("stockroom-lead", "Stockroom Lead"),
    ("invoice-intake-coordinator", "Invoice Intake Coordinator"),
    ("finance", "Finance"),
]

ROLE_CODES = [code for code, _label in ROLE_DEFINITIONS]
