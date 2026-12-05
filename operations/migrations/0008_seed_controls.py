from django.db import migrations


DECISIONS = [
    ("non_standard_submission_route", "Non-standard submission route", "Confirm the app/manual submission route for non-standard needs.", "Procurement / ODM"),
    ("safety_document_blocking", "Safety-document blocking rules", "Confirm which safety documents block a request.", "Operations / Safety"),
    ("corrected_copy_approval", "Corrected-copy approval route", "Confirm who approves a revised request and what evidence is required.", "ODM"),
    ("approval_matrix_sequence", "Approval matrix and sequence", "Confirm Site Lead, Strategic Lead, CMO/CIO thresholds and sequence.", "Procurement"),
    ("minimum_quotation_count", "Minimum quotation count", "Confirm the minimum quote count and sole-source exception.", "Procurement"),
    ("delivery_responsibility_split", "Delivery responsibility split", "Confirm receiver, inspector and acceptance authority.", "Stockroom"),
    ("partial_acceptance_rules", "Partial acceptance rules", "Confirm partial acceptance, rejection and return handling.", "Stockroom / Finance"),
    ("plan_book_non_standard", "Plan Book and GR for non-standard", "Confirm whether SAP GR and Plan Book apply to non-standard receipts.", "Finance / DCT"),
    ("payment_scope", "Payment scope", "Confirm whether payment recording is in the approved app scope.", "Finance"),
    ("stock_adjustment_authority", "Stock adjustment authority", "Confirm the adjustment threshold and second approver.", "Finance / Stockroom"),
    ("minimum_stock_behavior", "Minimum-stock behavior", "Confirm whether SAP or the app owns minimum-stock replenishment.", "Procurement / SAP"),
]


RULES = [
    ("request.required_fields", "Request required fields", "request", "blocking"),
    ("request.duplicate", "Possible duplicate request", "request", "warning"),
    ("request.budget_code", "Budget / cost code", "request", "blocking"),
    ("order.commercial_snapshot", "Order commercial snapshot", "order", "blocking"),
    ("order.supplier_eligible", "Supplier eligibility", "order", "blocking"),
    ("delivery.quantity_within_order", "Delivery quantity within order", "delivery", "blocking"),
    ("delivery.batch_required", "Batch / expiry required", "delivery", "blocking"),
    ("issue.authorization", "Issue authorization", "issue", "blocking"),
    ("invoice.three_way_match", "Three-way match", "invoice", "blocking"),
    ("payment.segregation", "Payment segregation of duties", "payment", "blocking"),
]


def seed(apps, schema_editor):
    ClientDecision = apps.get_model("operations", "ClientDecision")
    ComplianceRule = apps.get_model("operations", "ComplianceRule")
    for key, label, description, owner in DECISIONS:
        ClientDecision.objects.get_or_create(
            key=key,
            defaults={"label": label, "description": description, "owner": owner},
        )
    for key, label, stage, severity in RULES:
        ComplianceRule.objects.update_or_create(
            key=key,
            defaults={
                "label": label,
                "stage": stage,
                "severity": severity,
                "message": label,
                "is_active": True,
            },
        )


def unseed(apps, schema_editor):
    ClientDecision = apps.get_model("operations", "ClientDecision")
    ComplianceRule = apps.get_model("operations", "ComplianceRule")
    ClientDecision.objects.filter(key__in=[key for key, *_ in DECISIONS]).delete()
    ComplianceRule.objects.filter(key__in=[key for key, *_ in RULES]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("operations", "0007_sap_attempts"),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]
