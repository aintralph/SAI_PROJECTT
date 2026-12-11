import json
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.catalog.models import Material, Supplier
from apps.identity.models import Site, Tenant
from apps.inventory.models import StockBalance, StockMovement, Warehouse
from apps.purchasing.models import PurchaseOrder, PurchaseOrderLine
from apps.purchasing.services import approve_po, send_po
from apps.receiving.models import Delivery, Inspection, NonConformance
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


@override_settings(SAI_STRATEGIC_PO_LIMITS={"test": {"PHP": "100000"}})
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

    def _inspect(self, delivery, accepted="4", rejected="0", reason="", notes=""):
        delivery_line = delivery.lines.get()
        return inspect_delivery(
            actor=self.store,
            delivery=delivery,
            lines_data={
                delivery_line.id: {
                    "accepted": accepted,
                    "rejected": rejected,
                    "reason": reason,
                    "notes": notes,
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

    def test_inspection_discards_rejection_details_for_a_fully_accepted_line(self):
        delivery = self._record()
        self._inspect(delivery, reason="Stale reason", notes="Stale notes")
        line = delivery.lines.get()
        self.assertEqual(line.inspection.notes, "")
        self.assertFalse(line.non_conformances.exists())

    def test_inspection_uses_whole_piece_counts_and_allows_measured_quantities(self):
        delivery = self._record()
        line = delivery.lines.get()
        url = reverse("receiving:inspect", args=[delivery.public_id])
        self.client.force_login(self.store)
        self.assertContains(self.client.get(url), 'step="1"', count=2)
        self.assertContains(self.client.get(url), 'max="4"', count=2)
        quantities = {
            f"accepted_{line.pk}": "2.5", f"rejected_{line.pk}": "1.5", f"reason_{line.pk}": "Damaged packaging"
        }
        response = self.client.post(url, quantities)
        self.assertContains(response, "Use whole numbers for accepted and rejected piece quantities.")
        self.assertEqual(StockBalance.objects.count(), 0)

        self.po_line.unit = "kg"
        self.po_line.save(update_fields=["unit"])
        self.assertContains(self.client.get(url), 'step="0.0001"', count=2)
        self.assertRedirects(self.client.post(url, quantities), delivery.get_absolute_url())
        line.refresh_from_db()
        self.assertEqual((line.quantity_accepted, line.quantity_rejected), (Decimal("2.5"), Decimal("1.5")))

    def test_inspection_requires_explicit_balanced_quantities_and_rejection_reason(self):
        delivery = self._record()
        line = delivery.lines.get()
        url = reverse("receiving:inspect", args=[delivery.public_id])
        self.client.force_login(self.store)
        accepted, rejected, reason = (f"{name}_{line.pk}" for name in ("accepted", "rejected", "reason"))
        cases = [
            ({}, "Enter both accepted and rejected quantities."),
            ({accepted: "3", rejected: "0"}, "Accepted plus rejected must equal the received quantity."),
            ({accepted: "2", rejected: "2", reason: "   "}, "Enter a rejection reason for the rejected quantity."),
            ({accepted: "2.00001", rejected: "0"}, "Use at most four decimal places for accepted quantity."),
            ({accepted: "-1", rejected: "4"}, "accepted quantity cannot be negative."),
            ({accepted: "NaN", rejected: "0"}, "Enter a valid quantity for accepted quantity."),
        ]
        for data, message in cases:
            with self.subTest(data=data):
                response = self.client.post(url, data)
                self.assertContains(response, message)
                self.assertContains(response, f'id="inspection-server-error-{line.pk}"')
                self.assertFalse(StockMovement.objects.exists())
                self.assertFalse(NonConformance.objects.exists())
                delivery.refresh_from_db()
                self.assertEqual(delivery.status, Delivery.Status.PENDING_INSPECTION)

    def test_inspection_rechecks_po_balance_before_posting_a_pending_delivery(self):
        extra_delivery = self._record(received="5")
        first_delivery = self._record(received="3")
        self._inspect(first_delivery, accepted="3")
        line = extra_delivery.lines.get()
        url = reverse("receiving:inspect", args=[extra_delivery.public_id])
        self.client.force_login(self.store)
        page = self.client.get(url)
        self.assertContains(page, "Up to 1 pc can be accepted against this PO.")
        self.assertContains(page, 'max="1"')

        with self.assertRaisesMessage(ValidationError, "You can accept at most 1 pc"):
            self._inspect(extra_delivery, accepted="5")
        self.po_line.refresh_from_db()
        self.assertEqual(self.po_line.received_quantity, Decimal("3"))
        self.assertEqual(StockMovement.objects.count(), 1)

        extra_delivery = self._inspect(extra_delivery, accepted="1", rejected="4", reason="Received above PO quantity")
        self.assertEqual(extra_delivery.status, Delivery.Status.PARTIALLY_ACCEPTED)
        self.po_line.refresh_from_db()
        self.po.refresh_from_db()
        self.assertEqual(self.po_line.received_quantity, Decimal("4"))
        self.assertEqual(self.po.status, PurchaseOrder.Status.RECEIVED)
        self.assertEqual(StockBalance.objects.get().quantity_on_hand, Decimal("4"))

    def test_rejected_receipt_does_not_advance_po_or_post_stock(self):
        delivery = self._record()
        delivery = self._inspect(delivery, accepted="0", rejected="4", reason="Damaged shipment")
        self.assertEqual(delivery.status, Delivery.Status.REJECTED)
        self.po.refresh_from_db()
        self.assertEqual(self.po.status, PurchaseOrder.Status.SENT)
        self.assertFalse(StockMovement.objects.exists())
        with self.assertRaisesMessage(ValidationError, "already been inspected"):
            self._inspect(delivery, accepted="0", rejected="4", reason="Damaged shipment")
        self.assertEqual(NonConformance.objects.count(), 1)

    def test_delivery_entry_rejects_invalid_quantities_and_warehouses(self):
        for quantity, message in (
            ("1.5", "Use whole numbers"),
            ("1.00001", "Use at most four decimal places"),
            ("100000000000000", "exceeds the maximum supported quantity"),
        ):
            with self.subTest(quantity=quantity), self.assertRaisesMessage(ValidationError, message):
                self._record(received=quantity)

        other_site = Site.objects.create(tenant=self.tenant, code="other", name="Other Site")
        other_warehouse = Warehouse.objects.create(
            tenant=self.tenant, site=other_site, code="other", name="Other Warehouse"
        )
        url = reverse("receiving:create", args=[self.po.public_id])
        self.client.force_login(self.store)
        self.assertNotContains(self.client.get(url), "Other Warehouse")
        for warehouse in (str(other_warehouse.pk), "invalid"):
            self.assertRedirects(self.client.post(url, {"warehouse": warehouse}), url)
        self.assertFalse(Delivery.objects.exists())

    @patch("common.writing_ai.complete_json")
    def test_ai_inspection_notes_use_saved_receipt_and_live_quantities(self, complete):
        self.line.specification = "Shielded bearing"
        self.line.save(update_fields=["specification"])
        delivery = record_delivery(
            actor=self.store,
            purchase_order=self.po,
            warehouse=self.warehouse,
            lines_data={self.po_line.pk: {"received": "3", "notes": "Carton opened at receiving"}},
            notes="Received at dock 2",
            evidence_reference="Delivery slip 18",
        )
        line = delivery.lines.get()
        url = reverse("receiving:inspection_notes_draft", args=[delivery.public_id])
        self.client.force_login(self.store)
        self.assertContains(
            self.client.get(reverse("receiving:inspect", args=[delivery.public_id])),
            f'data-ai-writing-url="{url}"',
        )
        complete.return_value = ({"text": "Proposed inspection summary."}, "test")
        response = self.client.post(url, {
            "field": "Overall inspection notes",
            "current": "Check the seal",
            "context": {"lines": [{
                "id": str(line.pk), "accepted": "2.0000", "rejected": "1",
                "reason": "Seal damaged", "received": "99",
            }]},
        }, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        guidance, source = complete.call_args.args
        request_data = json.loads(source)
        self.assertIn("proposed entries", guidance)
        self.assertEqual(request_data["existing_text"], "Check the seal")
        context = request_data["form_context"]
        self.assertEqual(context["delivery"], delivery.reference)
        self.assertEqual(context["purchase_order"], self.po.reference)
        self.assertEqual(context["receiving_notes"], "Received at dock 2")
        self.assertEqual(context["delivery_document_reference"], "Delivery slip 18")
        self.assertEqual(context["items"], [{
            "material": self.po_line.description, "unit": "pc", "expected": "4",
            "received": "3", "proposed_accepted": "2", "proposed_rejected": "1",
            "unaccounted": "0", "specification": "Shielded bearing",
            "receiving_note": "Carton opened at receiving", "rejection_reason": "Seal damaged",
        }])
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, Delivery.Status.PENDING_INSPECTION)

    @patch("common.writing_ai.complete_json")
    def test_inspection_ai_requires_permission_and_valid_quantities(self, complete):
        delivery = self._record()
        line = delivery.lines.get()
        url = reverse("receiving:inspection_notes_draft", args=[delivery.public_id])
        payload = {
            "field": "Inspection rejection reason",
            "context": {
                "line_id": str(line.pk),
                "lines": [{"id": str(line.pk), "accepted": "4", "rejected": "1"}],
            },
        }
        self.client.force_login(self.requester)
        self.assertEqual(self.client.post(url, payload, content_type="application/json").status_code, 403)
        self.client.force_login(self.store)
        response = self.client.post(url, payload, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("exceeds the received quantity", response.json()["error"])
        payload["context"]["lines"][0]["rejected"] = "0"
        response = self.client.post(url, payload, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Enter a rejected quantity", response.json()["error"])
        complete.assert_not_called()

    def test_rejection_details_are_preserved_only_for_the_rejected_item(self):
        second_po_line = PurchaseOrderLine.objects.create(
            purchase_order=self.po,
            requisition_line=self.line,
            line_no=2,
            material=self.material,
            description="Second bearing",
            quantity=Decimal("4"),
            unit="pc",
            unit_price=self.po_line.unit_price,
            line_total=self.po_line.line_total,
        )
        delivery = record_delivery(
            actor=self.store,
            purchase_order=self.po,
            warehouse=self.warehouse,
            lines_data={
                self.po_line.pk: {"received": "4"},
                second_po_line.pk: {"received": "4"},
            },
        )
        accepted, rejected = delivery.lines.all()
        url = reverse("receiving:inspect", args=[delivery.public_id])
        self.client.force_login(self.store)
        initial = self.client.get(url)
        self.assertContains(initial, f'id="rejection-{accepted.pk}" hidden')
        self.assertContains(initial, f'id="rejection-{rejected.pk}" hidden')
        self.assertContains(initial, '<fieldset class="inspection-rejection" disabled>', count=2)
        self.assertNotContains(initial, "<th>Rejection reason</th>")

        rejection_notes = "Photo REF-123\nSeal detached along the lower edge."
        data = {
            f"accepted_{accepted.pk}": "4",
            f"rejected_{accepted.pk}": "0",
            f"reason_{accepted.pk}": "Discard this reason",
            f"notes_{accepted.pk}": "Discard this note",
            f"accepted_{rejected.pk}": "4",
            f"rejected_{rejected.pk}": "1",
            f"reason_{rejected.pk}": "Damaged seal",
            f"notes_{rejected.pk}": rejection_notes,
            "notes": "Overall inspection complete",
        }
        invalid = self.client.post(url, data)
        self.assertContains(invalid, "Accepted plus rejected exceeds the received quantity.")
        self.assertContains(invalid, f'id="rejection-{accepted.pk}" hidden')
        self.assertNotContains(invalid, f'id="rejection-{rejected.pk}" hidden')
        self.assertContains(invalid, f'name="notes_{rejected.pk}" rows="4"')
        self.assertContains(invalid, f">{rejection_notes}</textarea>")
        self.assertNotContains(invalid, "Discard this note")
        self.assertFalse(StockMovement.objects.exists())
        self.assertFalse(Inspection.objects.filter(delivery_line=accepted).exists())

        data[f"accepted_{rejected.pk}"] = "3"
        self.assertRedirects(self.client.post(url, data), delivery.get_absolute_url())
        self.assertEqual(accepted.inspection.notes, "")
        self.assertFalse(accepted.non_conformances.exists())
        self.assertEqual(rejected.inspection.notes, rejection_notes)
        self.assertEqual(rejected.non_conformances.get().reason, "Damaged seal")
        detail = self.client.get(delivery.get_absolute_url())
        self.assertContains(detail, "Photo REF-123")
        self.assertContains(detail, "Overall inspection complete")
        self.assertNotContains(detail, "Discard this note")

    def test_stockroom_records_and_inspects_in_separate_steps(self):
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
                actor=self.stockroom_lead,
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
        self.client.login(username="stockroomlead", password="test-pass")
        self.assertEqual(self.client.get(reverse("receiving:inspect", args=[delivery.public_id])).status_code, 403)
        self.client.login(username="store", password="test-pass")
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

    @override_settings(SAI_DELIVERY_ACK_TENANTS=("test",))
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

    @override_settings(SAI_DELIVERY_ACK_TENANTS=("test",))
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

    @override_settings(SAI_DELIVERY_ACK_TENANTS=("test",))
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
