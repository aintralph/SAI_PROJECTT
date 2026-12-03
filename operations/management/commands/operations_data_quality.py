from django.core.management.base import BaseCommand, CommandError
from django.db.models import Sum

from operations.models import (
    Delivery,
    Invoice,
    IssueSlip,
    Material,
    MaterialNeed,
    PurchaseOrder,
    PurchaseRequest,
    SapPosting,
    StockMovement,
)


class Command(BaseCommand):
    help = "Read-only data-quality report for operational records."

    def handle(self, *args, **options):
        findings = []
        findings.extend(self._accepted_without_gr())
        findings.extend(self._duplicate_gr())
        findings.extend(self._duplicate_invoice())
        findings.extend(self._orders_without_snapshot())
        findings.extend(self._converted_without_request())
        findings.extend(self._rejected_orders())
        findings.extend(self._issues_without_owner())
        findings.extend(self._stock_drift())
        findings.extend(self._failed_sap())
        for finding in findings:
            self.stdout.write(f"- {finding}")
        critical = [f for f in findings if f.startswith("CRITICAL")]
        if critical:
            raise CommandError(f"{len(critical)} critical data-quality finding(s).")
        self.stdout.write(self.style.SUCCESS("Data-quality report complete."))

    def _accepted_without_gr(self):
        rows = Delivery.objects.filter(
            status__in=[Delivery.Status.ACCEPTED, Delivery.Status.PARTIALLY_ACCEPTED],
            sap_gr_number="",
        )
        return [f"CRITICAL accepted delivery without GR: {row.reference}" for row in rows]

    def _duplicate_gr(self):
        findings = []
        for order in PurchaseOrder.objects.all():
            seen = set()
            for delivery in order.deliveries.exclude(sap_gr_number=""):
                if delivery.sap_gr_number in seen:
                    findings.append(
                        f"CRITICAL duplicate GR {delivery.sap_gr_number} on {order.reference}"
                    )
                seen.add(delivery.sap_gr_number)
        return findings

    def _duplicate_invoice(self):
        findings = []
        seen = set()
        for invoice in Invoice.objects.select_related("supplier"):
            key = (invoice.supplier_id, invoice.invoice_number)
            if key in seen:
                findings.append(
                    f"CRITICAL duplicate invoice {invoice.invoice_number} ({invoice.supplier})"
                )
            seen.add(key)
        return findings

    def _orders_without_snapshot(self):
        return [
            f"HIGH order missing commercial snapshot: {order.reference}"
            for order in PurchaseOrder.objects.filter(quantity_ordered=0)
        ]

    def _converted_without_request(self):
        return [
            f"HIGH converted need without active request: {need.reference}"
            for need in MaterialNeed.objects.filter(status=MaterialNeed.Status.CONVERTED)
            if not PurchaseRequest.objects.filter(
                material_need=need,
                status__in=[
                    PurchaseRequest.Status.PENDING_ODM,
                    PurchaseRequest.Status.APPROVED,
                ],
            ).exists()
        ]

    def _rejected_orders(self):
        return [
            f"HIGH rejected order without replacement: {order.reference}"
            for order in PurchaseOrder.objects.filter(status=PurchaseOrder.Status.REJECTED)
            if not order.revisions.exists()
        ]

    def _issues_without_owner(self):
        return [
            f"HIGH issue without need or department: {issue.reference}"
            for issue in IssueSlip.objects.filter(
                material_need__isnull=True, department__isnull=True
            )
        ]

    def _stock_drift(self):
        findings = []
        for material in Material.objects.all():
            ledger = (
                StockMovement.objects.filter(material=material).aggregate(
                    total=Sum("delta")
                )["total"]
                or 0
            )
            if material.stock_on_hand != ledger:
                findings.append(
                    f"HIGH stock drift {material.code}: on_hand={material.stock_on_hand} ledger={ledger}"
                )
        return findings

    def _failed_sap(self):
        return [
            f"HIGH failed SAP posting: {posting.object_reference} ({posting.last_error})"
            for posting in SapPosting.objects.filter(
                status__in=[SapPosting.Status.FAILED, SapPosting.Status.DEFERRED]
            )
        ]
