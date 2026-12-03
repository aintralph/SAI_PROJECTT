from django.core.management.base import BaseCommand

from operations.models import ClientDecision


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


class Command(BaseCommand):
    help = "Seed the client decision register with the unresolved policy points."

    def handle(self, *args, **options):
        created = 0
        for key, label, description, owner in DECISIONS:
            _, was_created = ClientDecision.objects.get_or_create(
                key=key,
                defaults={
                    "label": label,
                    "description": description,
                    "owner": owner,
                },
            )
            created += int(was_created)
        self.stdout.write(
            self.style.SUCCESS(f"Client decisions seeded ({created} new).")
        )
