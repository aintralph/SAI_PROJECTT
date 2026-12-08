from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse

from apps.catalog.models import Material, Supplier
from apps.identity.models import Site, Tenant
from apps.inventory.models import StockBalance, StockMovement, Warehouse
from apps.purchasing.models import PurchaseOrder
from apps.purchasing.services import approve_po, send_po
from apps.receiving.models import Delivery, NonConformance
from apps.receiving.services import (
    inspect_delivery,
    receive_delivery,
    record_delivery,
)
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
        self.other_requestor = self.make_user("requestor2", "requestor")
        self.odm = self.make_user("odm", "procurement-odm")
        self.procurement = self.make_user(
            "procurement", "procurement-specialist"
        )
        self.site_lead = self.make_user("sitelead", "procurement-site-lead")
        self.strategic_lead = self.make_user(
            "strategiclead", "procurement-strategic-lead"
        )
        self.store = self.make_user("store", "stockroom")
        self.stockroom_lead = self.make_user(
            "stockroomlead", "stockroom-lead"
        )
        self.staff_no_role = self.make_user(
            "staffnorole", None, is_staff=True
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
            actor=self.procurement, requisition=self.requisition, due_at=None
        )
        quotation = record_quotation(
            actor=self.procurement,
            rfq=rfq,
            supplier=self.supplier,
            reference="Q-001",
            line_data={self.line.id: {"unit_price": "95.50"}},
        )
        _, self.po = award_quotation(
            actor=self.procurement,
            rfq=rfq,
            quotation=quotation,
            rationale="Best value",
        )
        approve_po(actor=self.site_lead, purchase_order=self.po, note="Site ok")
        approve_po(
            actor=self.strategic_lead, purchase_order=self.po, note="Strategic ok"
        )
        self.po = send_po(actor=self.procurement, purchase_order=self.po)
        self.po_line = self.po.lines.get()
        self.client = Client()

    def make_user(self, username, role, *, is_staff=False):
        user = User.objects.create_user(
            username=username,
            password="test-pass",
            email=f"{username}@example.test",
            first_name=username.title(),
            is_staff=is_staff,
        )
        user.profile.tenant = self.tenant
        user.profile.site = self.site
        user.profile.save()
        if role:
            user.groups.add(Group.objects.get_or_create(name=role)[0])
        return user

    def _record(self, received="4"):
        return record_delivery(
            actor=self.store,
            purchase_order=self.po,
            warehouse=self.warehouse,
            lines_data={self.po_line.id: {"received": received}},
        )

    def _inspect(self, delivery, accepted="4", rejected="0", reason=""):
        delivery_line = delivery.lines.get()
        return inspect_delivery(
            actor=self.stockroom_lead,
            delivery=delivery,
            lines_data={
                delivery_line.id: {
                    "accepted": accepted,
                    "rejected": rejected,
                    "reason": reason,
                }
            },
        )

    def test_full_receipt_posts_stock_and_completes_po(self):
        delivery = self._record()
        self.assertEqual(delivery.status, Delivery.Status.PENDING_INSPECTION)
        self.assertEqual(StockBalance.objects.count(), 0)
        delivery = self._inspect(delivery)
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
        delivery = self._record(received="2")
        delivery = self._inspect(delivery, accepted="2")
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
        delivery = self._record()
        delivery = self._inspect(
            delivery, accepted="2", rejected="2", reason="Damaged in transit"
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

    def test_recording_and_inspection_require_separate_roles(self):
        with self.assertRaises(ValidationError):
            record_delivery(
                actor=self.stockroom_lead,
                purchase_order=self.po,
                warehouse=self.warehouse,
                lines_data={self.po_line.id: {"received": "1"}},
            )
        delivery = self._record(received="1")
        with self.assertRaises(ValidationError):
            inspect_delivery(
                actor=self.store,
                delivery=delivery,
                lines_data={
                    delivery.lines.get().id: {
                        "accepted": "1",
                        "rejected": "0",
                    }
                },
            )
        with self.assertRaises(ValidationError):
            receive_delivery(
                actor=self.store,
                purchase_order=self.po,
                warehouse=self.warehouse,
                lines_data={self.po_line.id: {"received": "1"}},
            )
        with self.assertRaises(ValidationError):
            receive_delivery(
                actor=self.stockroom_lead,
                purchase_order=self.po,
                warehouse=self.warehouse,
                lines_data={self.po_line.id: {"received": "1"}},
            )

    def test_receiving_views_enforce_role_separation(self):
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
        self.assertEqual(delivery.status, Delivery.Status.PENDING_INSPECTION)
        self.assertEqual(StockBalance.objects.count(), 0)
        self.assertEqual(
            self.client.get(
                reverse("receiving:inspect", args=[delivery.public_id])
            ).status_code,
            403,
        )

        self.client.logout()
        self.client.login(username="stockroomlead", password="test-pass")
        self.assertEqual(self.client.get(reverse("receiving:home")).status_code, 200)
        self.assertEqual(
            self.client.get(
                reverse("receiving:create", args=[self.po.public_id])
            ).status_code,
            403,
        )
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

        self.client.logout()
        self.client.login(username="procurement", password="test-pass")
        self.assertEqual(self.client.get(reverse("receiving:home")).status_code, 200)
        self.assertEqual(
            self.client.get(
                reverse("receiving:create", args=[self.po.public_id])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                reverse("receiving:inspect", args=[delivery.public_id])
            ).status_code,
            403,
        )

        self.client.logout()
        self.client.login(username="staffnorole", password="test-pass")
        self.assertEqual(
            self.client.get(reverse("receiving:home")).status_code, 403
        )

    def test_requestor_scoped_delivery_acceptance(self):
        delivery = self._record()
        self._inspect(delivery)
        self.client.login(username="requestor", password="test-pass")
        self.assertEqual(
            self.client.get(reverse("receiving:my_deliveries")).status_code, 200
        )
        self.assertEqual(
            self.client.get(delivery.get_absolute_url()).status_code, 200
        )
        self.assertEqual(self.client.get(reverse("inventory:home")).status_code, 200)
        response = self.client.post(
            reverse(
                "receiving:end_user_action", args=[delivery.public_id]
            ),
            {"decision": "accepted", "note": ""},
        )
        self.assertEqual(response.status_code, 302)
        delivery.refresh_from_db()
        self.assertEqual(delivery.end_user_status, Delivery.EndUserStatus.ACCEPTED)
        self.assertEqual(delivery.end_user_checked_by, self.requester)

        self.client.logout()
        self.client.login(username="requestor2", password="test-pass")
        self.assertEqual(
            self.client.get(delivery.get_absolute_url()).status_code, 403
        )
        response = self.client.post(
            reverse(
                "receiving:end_user_action", args=[delivery.public_id]
            ),
            {"decision": "disputed", "note": "Wrong item"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertNotContains(
            self.client.get(reverse("receiving:my_deliveries")),
            delivery.reference,
        )

    def test_requestor_can_dispute_delivery_condition(self):
        delivery = self._record()
        self._inspect(delivery)
        self.client.login(username="requestor", password="test-pass")
        response = self.client.post(
            reverse(
                "receiving:end_user_action", args=[delivery.public_id]
            ),
            {"decision": "disputed", "note": "Seal broken"},
        )
        self.assertEqual(response.status_code, 302)
        delivery.refresh_from_db()
        self.assertEqual(delivery.end_user_status, Delivery.EndUserStatus.DISPUTED)
        self.assertTrue(
            NonConformance.objects.filter(
                delivery_line__delivery=delivery,
                reason__icontains="Seal broken",
            ).exists()
        )

    def test_requestor_cannot_accept_before_inspection(self):
        delivery = self._record()
        self.client.login(username="requestor", password="test-pass")
        response = self.client.post(
            reverse(
                "receiving:end_user_action", args=[delivery.public_id]
            ),
            {"decision": "accepted", "note": ""},
        )
        self.assertEqual(response.status_code, 302)
        delivery.refresh_from_db()
        self.assertEqual(delivery.end_user_status, Delivery.EndUserStatus.PENDING)
