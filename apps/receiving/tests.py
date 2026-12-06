from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse

from apps.catalog.models import Material, Supplier
from apps.identity.models import Site, Tenant
from apps.inventory.models import StockBalance, StockMovement, Warehouse
from apps.purchasing.models import PurchaseOrder
from apps.purchasing.services import approve_po, send_po
from apps.receiving.models import Delivery, NonConformance
from apps.receiving.services import receive_delivery
from apps.requisitions.models import Requisition, RequisitionLine
from apps.requisitions.services import approve_requisition, submit_requisition
from apps.sourcing.services import (
    award_quotation,
    create_rfq,
    record_quotation,
)

User = get_user_model()


class ReceivingFlowTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(code="test", name="Test Tenant")
        self.site = Site.objects.create(
            tenant=self.tenant, code="site", name="Test Site"
        )
        self.warehouse = Warehouse.objects.create(
            tenant=self.tenant, site=self.site, code="wh", name="Main Warehouse"
        )
        self.requester = self.make_user("requestor", "requestor")
        self.odm = self.make_user("odm", "procurement-odm")
        self.site_lead = self.make_user(
            "sitelead", "procurement-site-lead"
        )
        self.strategic_lead = self.make_user(
            "strategiclead", "procurement-strategic-lead"
        )
        self.store = self.make_user("store", "storekeeper")
        self.stockroom_lead = self.make_user(
            "stockroomlead", "stockroom-lead"
        )
        self.supplier = Supplier.objects.create(
            tenant=self.tenant,
            code="supplier-a",
            name="Supplier A",
            payment_terms="30 days",
        )
        self.material = Material.objects.create(
            tenant=self.tenant, code="MAT-001", name="Bearing assembly", unit="pc"
        )
        self.requisition = Requisition.objects.create(
            tenant=self.tenant,
            requester=self.requester,
            site=self.site,
            department="Maintenance",
            justification="Receiving test",
            needed_by=date(2026, 12, 31),
        )
        self.line = RequisitionLine.objects.create(
            requisition=self.requisition,
            line_no=1,
            item_type=RequisitionLine.ItemType.STANDARD,
            material=self.material,
            description=self.material.name,
            quantity=Decimal("4"),
            unit="pc",
            estimated_unit_price=Decimal("100"),
        )
        submit_requisition(self.requisition, self.requester, "Please review")
        approve_requisition(self.requisition, self.odm, "Approved")
        self.requisition.refresh_from_db()
        rfq = create_rfq(
            actor=self.site_lead, requisition=self.requisition, due_at=None
        )
        quotation = record_quotation(
            actor=self.site_lead,
            rfq=rfq,
            supplier=self.supplier,
            reference="Q-001",
            line_data={self.line.id: {"unit_price": "95.50"}},
        )
        _, self.po = award_quotation(
            actor=self.site_lead,
            rfq=rfq,
            quotation=quotation,
            rationale="Best value",
        )
        approve_po(actor=self.site_lead, purchase_order=self.po, note="Site ok")
        approve_po(
            actor=self.strategic_lead, purchase_order=self.po, note="Strategic ok"
        )
        self.po = send_po(actor=self.strategic_lead, purchase_order=self.po)
        self.po_line = self.po.lines.get()
        self.client = Client()

    def make_user(self, username, role):
        user = User.objects.create_user(
            username=username,
            password="test-pass",
            email=f"{username}@example.test",
            first_name=username.title(),
        )
        user.profile.tenant = self.tenant
        user.profile.site = self.site
        user.profile.save()
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        return user

    def test_full_receipt_posts_stock_and_completes_po(self):
        delivery = receive_delivery(
            actor=self.store,
            purchase_order=self.po,
            warehouse=self.warehouse,
            lines_data={
                self.po_line.id: {
                    "received": "4",
                    "accepted": "4",
                    "rejected": "0",
                }
            },
        )
        self.assertEqual(delivery.status, Delivery.Status.ACCEPTED)
        self.po.refresh_from_db()
        self.assertEqual(self.po.status, PurchaseOrder.Status.RECEIVED)
        balance = StockBalance.objects.get(
            warehouse=self.warehouse, material=self.material
        )
        self.assertEqual(balance.quantity_on_hand, Decimal("4"))
        self.assertTrue(
            StockMovement.objects.filter(
                source_type="delivery", source_id=str(delivery.id)
            ).exists()
        )

    def test_partial_receipt_leaves_po_partially_received(self):
        delivery = receive_delivery(
            actor=self.store,
            purchase_order=self.po,
            warehouse=self.warehouse,
            lines_data={
                self.po_line.id: {
                    "received": "2",
                    "accepted": "2",
                    "rejected": "0",
                }
            },
        )
        self.po.refresh_from_db()
        self.assertEqual(self.po.status, PurchaseOrder.Status.PARTIALLY_RECEIVED)
        self.assertEqual(delivery.status, Delivery.Status.ACCEPTED)
        self.assertEqual(
            StockBalance.objects.get(
                warehouse=self.warehouse, material=self.material
            ).quantity_on_hand,
            Decimal("2"),
        )

    def test_rejection_creates_non_conformance(self):
        delivery = receive_delivery(
            actor=self.store,
            purchase_order=self.po,
            warehouse=self.warehouse,
            lines_data={
                self.po_line.id: {
                    "received": "4",
                    "accepted": "2",
                    "rejected": "2",
                    "reason": "Damaged in transit",
                }
            },
        )
        self.assertEqual(delivery.status, Delivery.Status.PARTIALLY_ACCEPTED)
        self.assertTrue(
            NonConformance.objects.filter(
                delivery_line__delivery=delivery, reason="Damaged in transit"
            ).exists()
        )
        self.assertEqual(
            StockBalance.objects.get(
                warehouse=self.warehouse, material=self.material
            ).quantity_on_hand,
            Decimal("2"),
        )

    def test_receiving_view_and_permissions(self):
        self.client.login(username="store", password="test-pass")
        self.assertEqual(self.client.get(reverse("receiving:home")).status_code, 200)
        response = self.client.get(
            reverse("receiving:create", args=[self.po.public_id])
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("receiving:create", args=[self.po.public_id]),
            {
                "warehouse": str(self.warehouse.pk),
                "notes": "Received via view",
                f"received_{self.po_line.id}": "4",
            },
        )
        self.assertEqual(response.status_code, 302)
        delivery = Delivery.objects.get()
        self.assertEqual(
            delivery.status, Delivery.Status.PENDING_INSPECTION
        )
        self.assertEqual(StockBalance.objects.count(), 0)

        self.client.logout()
        self.client.login(username="stockroomlead", password="test-pass")
        response = self.client.get(
            reverse("receiving:inspect", args=[delivery.public_id])
        )
        self.assertEqual(response.status_code, 200)
        delivery_line = delivery.lines.get()
        response = self.client.post(
            reverse("receiving:inspect", args=[delivery.public_id]),
            {
                f"accepted_{delivery_line.id}": "4",
                f"rejected_{delivery_line.id}": "0",
                "notes": "Good condition",
            },
        )
        self.assertEqual(response.status_code, 302)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, Delivery.Status.ACCEPTED)
        self.assertEqual(
            StockBalance.objects.get(
                warehouse=self.warehouse, material=self.material
            ).quantity_on_hand,
            Decimal("4"),
        )
        inventory = self.client.get(reverse("inventory:home"))
        self.assertEqual(inventory.status_code, 200)
        self.assertContains(inventory, self.material.name)
        self.client.logout()
        self.client.login(username="requestor", password="test-pass")
        self.assertEqual(self.client.get(reverse("receiving:home")).status_code, 403)
        self.assertEqual(self.client.get(reverse("inventory:home")).status_code, 403)
