from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse

from apps.catalog.models import Material, Supplier
from apps.identity.models import Site, Tenant
from apps.inventory.forms import StockUrgencyForm
from apps.inventory.models import ReplenishmentRequest, StockBalance, Warehouse
from apps.purchasing.models import PurchaseOrder
from apps.purchasing.services import approve_po, send_po
from apps.receiving.services import record_delivery
from apps.requisitions.forms import RequisitionForm
from apps.requisitions.models import Requisition, RequisitionLine
from apps.requisitions.services import (
    approve_requisition,
    create_stockroom_urgency_request,
    submit_requisition,
)
from apps.sourcing.models import Quotation, RFQ
from apps.sourcing.services import (
    award_quotation,
    create_rfq,
    record_quotation,
)
from apps.workflow.models import WorkflowTask

User = get_user_model()


class SourcingFlowTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(code="test", name="Test Tenant")
        self.site = Site.objects.create(
            tenant=self.tenant, code="site", name="Test Site"
        )
        self.requester = self.make_user("requestor", "requestor", "Requester")
        self.odm = self.make_user("odm", "procurement-odm", "ODM")
        self.procurement = self.make_user(
            "procurement", "procurement-specialist", "Procurement Specialist"
        )
        self.site_lead = self.make_user(
            "sitelead", "procurement-site-lead", "Site Lead"
        )
        self.strategic_lead = self.make_user(
            "strategiclead", "procurement-strategic-lead", "Strategic Lead"
        )
        self.stockroom = self.make_user("store", "stockroom", "Stockroom")
        self.stockroom_lead = self.make_user(
            "stockroomlead", "stockroom-lead", "Stockroom Lead"
        )
        self.supplier = Supplier.objects.create(
            tenant=self.tenant,
            code="supplier-a",
            name="Supplier A",
            contact_email="supplier@example.test",
            payment_terms="30 days",
        )
        self.material = Material.objects.create(
            tenant=self.tenant,
            code="MAT-001",
            name="Bearing assembly",
            unit="pc",
        )
        self.requisition = Requisition.objects.create(
            tenant=self.tenant,
            requester=self.requester,
            justification="Sourcing test",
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
        self.client = Client()

    def make_user(self, username, role, full_name):
        user = User.objects.create_user(
            username=username,
            password="test-pass",
            email=f"{username}@example.test",
            first_name=full_name,
        )
        user.profile.tenant = self.tenant
        user.profile.site = self.site
        user.profile.department = "Procurement"
        user.profile.save()
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        return user

    def _award(self, actor=None):
        actor = actor or self.procurement
        rfq = create_rfq(
            actor=actor, requisition=self.requisition, due_at=date(2026, 12, 20)
        )
        quotation = record_quotation(
            actor=actor,
            rfq=rfq,
            supplier=self.supplier,
            reference="Q-001",
            line_data={
                self.line.id: {
                    "unit_price": "95.50",
                    "lead_time_days": 7,
                    "is_compliant": True,
                }
            },
        )
        return award_quotation(
            actor=actor,
            rfq=rfq,
            quotation=quotation,
            rationale="Best value",
        )

    def test_service_flow_creates_po_and_approves_in_sequence(self):
        award, po = self._award()
        self.assertEqual(award.status, award.Status.AWARDED)
        self.assertEqual(po.status, PurchaseOrder.Status.PENDING_SITE_LEAD)
        self.assertEqual(po.total, Decimal("382.0000"))
        self.requisition.refresh_from_db()
        self.assertEqual(self.requisition.status, Requisition.Status.CONVERTED)
        self.assertEqual(po.approvals.count(), 2)

        po = approve_po(actor=self.site_lead, purchase_order=po, note="Site ok")
        self.assertEqual(po.status, PurchaseOrder.Status.PENDING_STRATEGIC_LEAD)
        po = approve_po(
            actor=self.strategic_lead, purchase_order=po, note="Strategic ok"
        )
        self.assertEqual(po.status, PurchaseOrder.Status.APPROVED)
        po = send_po(actor=self.procurement, purchase_order=po)
        self.assertEqual(po.status, PurchaseOrder.Status.SENT)

    def test_rfq_and_quotation_views_use_procurement_specialist(self):
        self.client.login(username="procurement", password="test-pass")
        self.assertEqual(self.client.get(reverse("sourcing:home")).status_code, 200)
        response = self.client.get(
            reverse("sourcing:rfq_create")
            + f"?requisition={self.requisition.public_id}"
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("sourcing:rfq_create"),
            {
                "requisition": str(self.requisition.pk),
                "due_at": "2026-12-20",
                "notes": "RFQ from view",
            },
        )
        self.assertEqual(response.status_code, 302)
        rfq = RFQ.objects.get()
        response = self.client.post(
            reverse("sourcing:quotation_create", args=[rfq.public_id]),
            {
                "supplier": str(self.supplier.pk),
                "reference": "Q-VIEW-1",
                "currency": "PHP",
                "valid_until": "2027-01-31",
                "notes": "View quotation",
                f"unit_price_{self.line.id}": "110",
                f"lead_time_days_{self.line.id}": "5",
                f"warranty_{self.line.id}": "12 months",
                f"is_compliant_{self.line.id}": "on",
                f"notes_{self.line.id}": "",
            },
        )
        self.assertEqual(response.status_code, 302)
        quotation = Quotation.objects.get(reference="Q-VIEW-1")
        self.assertEqual(quotation.total_amount, Decimal("440.0000"))
        response = self.client.post(
            reverse("sourcing:award", args=[rfq.public_id]),
            {"quotation_id": str(quotation.pk), "rationale": "View award"},
        )
        self.assertEqual(response.status_code, 302)
        po = PurchaseOrder.objects.get()
        self.assertEqual(po.total, Decimal("440.0000"))
        self.assertEqual(
            self.client.get(po.get_absolute_url()).status_code, 200
        )

    def test_requestor_cannot_access_procurement_pages(self):
        self.client.login(username="requestor", password="test-pass")
        self.assertEqual(self.client.get(reverse("sourcing:home")).status_code, 403)
        self.assertEqual(self.client.get(reverse("purchasing:list")).status_code, 403)

    def test_leads_have_readonly_sourcing_and_cannot_award(self):
        for username in ["sitelead", "strategiclead"]:
            self.client.login(username=username, password="test-pass")
            self.assertEqual(
                self.client.get(reverse("sourcing:home")).status_code, 200
            )
            self.assertEqual(
                self.client.get(reverse("sourcing:rfq_create")).status_code, 403
            )
            self.assertEqual(
                self.client.get(reverse("purchasing:list")).status_code, 200
            )
        with self.assertRaises(ValidationError):
            create_rfq(actor=self.site_lead, requisition=self.requisition)
        with self.assertRaises(ValidationError):
            create_rfq(actor=self.strategic_lead, requisition=self.requisition)

    def test_po_approval_steps_are_separated_by_lead_role(self):
        _, po = self._award()
        with self.assertRaises(ValidationError):
            approve_po(actor=self.strategic_lead, purchase_order=po)
        with self.assertRaises(ValidationError):
            approve_po(actor=self.procurement, purchase_order=po)
        with self.assertRaises(ValidationError):
            send_po(actor=self.site_lead, purchase_order=po)

        po = approve_po(actor=self.site_lead, purchase_order=po)
        with self.assertRaises(ValidationError):
            approve_po(actor=self.site_lead, purchase_order=po)
        po = approve_po(actor=self.strategic_lead, purchase_order=po)
        self.assertEqual(po.status, PurchaseOrder.Status.APPROVED)
        with self.assertRaises(ValidationError):
            send_po(actor=self.site_lead, purchase_order=po)
        po = send_po(actor=self.procurement, purchase_order=po)
        self.assertEqual(po.status, PurchaseOrder.Status.SENT)

    def _draft_requisition(self, *, urgent=False, source=""):
        requisition = Requisition.objects.create(
            tenant=self.tenant,
            requester=self.requester,
            justification="Urgency test",
            needed_by=date(2026, 12, 31),
            is_urgent=urgent,
            urgency_source=source,
        )
        RequisitionLine.objects.create(
            requisition=requisition,
            line_no=1,
            item_type=RequisitionLine.ItemType.STANDARD,
            material=self.material,
            description=self.material.name,
            quantity=Decimal("2"),
            unit="pc",
            estimated_unit_price=Decimal("10"),
        )
        return requisition

    def test_urgent_end_user_requisition_bypasses_odm(self):
        requisition = self._draft_requisition(
            urgent=True, source=Requisition.UrgencySource.END_USER
        )
        submit_requisition(requisition, self.requester, "Urgent line stop")
        requisition.refresh_from_db()
        self.assertEqual(requisition.status, Requisition.Status.URGENT)
        self.assertTrue(requisition.approval_bypassed)
        self.assertFalse(
            WorkflowTask.objects.filter(
                entity_type="requisition",
                entity_id=str(requisition.id),
                role_name="procurement-odm",
            ).exists()
        )
        self.assertTrue(
            WorkflowTask.objects.filter(
                entity_type="requisition",
                entity_id=str(requisition.id),
                role_name="procurement-specialist",
                task_type="urgent_requisition",
            ).exists()
        )

    def test_normal_requisition_still_routes_to_odm(self):
        requisition = self._draft_requisition()
        submit_requisition(requisition, self.requester, "Normal request")
        requisition.refresh_from_db()
        self.assertEqual(requisition.status, Requisition.Status.SUBMITTED)
        self.assertFalse(requisition.approval_bypassed)
        self.assertTrue(
            WorkflowTask.objects.filter(
                entity_type="requisition",
                entity_id=str(requisition.id),
                role_name="procurement-odm",
            ).exists()
        )

    def test_stockroom_urgent_request_is_prioritized_over_end_user_urgency(self):
        end_user = self._draft_requisition(
            urgent=True, source=Requisition.UrgencySource.END_USER
        )
        submit_requisition(end_user, self.requester, "Urgent end user")
        stockroom = create_stockroom_urgency_request(
            actor=self.stockroom_lead,
            material=self.material,
            quantity=Decimal("1"),
            note="Stock below safety",
            urgent=True,
        )
        self.assertEqual(stockroom.status, Requisition.Status.URGENT)
        self.assertEqual(
            stockroom.urgency_source,
            Requisition.UrgencySource.STOCKROOM_LEAD,
        )
        self.client.login(username="sitelead", password="test-pass")
        response = self.client.get(reverse("sourcing:home"))
        self.assertEqual(response.status_code, 200)
        urgent = [
            item
            for item in list(response.context["approved_requisitions"])
            if item.is_urgent
        ]
        self.assertEqual(urgent[0].id, stockroom.id)
        self.assertEqual(urgent[1].id, end_user.id)

    def test_urgency_forms_only_offer_yes_and_no(self):
        expected = [("no", "No"), ("yes", "Yes")]
        self.assertEqual(
            list(RequisitionForm().fields["urgency"].choices), expected
        )
        self.assertEqual(
            list(StockUrgencyForm().fields["urgency"].choices), expected
        )

    def test_stockroom_request_requires_lead_approval(self):
        self.client.login(username="store", password="test-pass")
        response = self.client.get(reverse("inventory:stock_request"))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("inventory:stock_request"),
            {
                "material": str(self.material.pk),
                "quantity": "3",
                "note": "Critical spares",
            },
        )
        self.assertEqual(response.status_code, 302)
        replenishment = ReplenishmentRequest.objects.get()
        self.assertEqual(replenishment.status, ReplenishmentRequest.Status.PENDING)
        self.assertEqual(replenishment.requested_by, self.stockroom)
        self.assertFalse(
            Requisition.objects.filter(
                urgency_source=Requisition.UrgencySource.STOCKROOM_LEAD
            ).exists()
        )
        with self.assertRaises(ValidationError):
            create_stockroom_urgency_request(
                actor=self.stockroom,
                material=self.material,
                quantity=Decimal("3"),
                note="Direct bypass",
            )

        self.client.logout()
        self.client.login(username="stockroomlead", password="test-pass")
        response = self.client.get(reverse("inventory:replenishment_list"))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse(
                "inventory:replenishment_action", args=[replenishment.public_id]
            ),
            {"decision": "approve", "note": "Approved"},
        )
        self.assertEqual(response.status_code, 302)
        replenishment.refresh_from_db()
        self.assertEqual(
            replenishment.status, ReplenishmentRequest.Status.CONVERTED
        )
        self.assertIsNotNone(replenishment.requisition_id)
        requisition = replenishment.requisition
        self.assertEqual(requisition.requester, self.stockroom_lead)
        self.assertEqual(requisition.status, Requisition.Status.URGENT)
        self.assertEqual(
            requisition.urgency_source,
            Requisition.UrgencySource.STOCKROOM_LEAD,
        )

    def test_stockroom_cannot_approve_replenishment(self):
        self.client.login(username="store", password="test-pass")
        self.client.post(
            reverse("inventory:stock_request"),
            {
                "material": str(self.material.pk),
                "quantity": "2",
                "note": "Spares",
            },
        )
        replenishment = ReplenishmentRequest.objects.get()
        response = self.client.post(
            reverse(
                "inventory:replenishment_action", args=[replenishment.public_id]
            ),
            {"decision": "approve", "note": "Self approval"},
        )
        self.assertEqual(response.status_code, 302)
        replenishment.refresh_from_db()
        self.assertEqual(replenishment.status, ReplenishmentRequest.Status.PENDING)
        self.assertFalse(replenishment.requisition_id)

    def test_procurement_cannot_request_stock_replenishment(self):
        self.client.login(username="procurement", password="test-pass")
        self.assertEqual(
            self.client.get(reverse("inventory:stock_request")).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse("inventory:replenishment_list")).status_code,
            403,
        )

    def test_urgent_requisition_can_be_sourced_and_shows_create_rfq(self):
        urgent = self._draft_requisition(
            urgent=True, source=Requisition.UrgencySource.END_USER
        )
        submit_requisition(urgent, self.requester, "Urgent line stop")
        urgent.refresh_from_db()

        self.client.login(username="procurement", password="test-pass")
        detail_resp = self.client.get(urgent.get_absolute_url())
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(
            detail_resp,
            f'{reverse("sourcing:rfq_create")}?requisition={urgent.public_id}',
        )

        rfq = create_rfq(actor=self.procurement, requisition=urgent)
        urgent.refresh_from_db()
        self.assertEqual(urgent.status, Requisition.Status.SOURCING)
        self.assertEqual(rfq.requisition_id, urgent.id)

    def test_procurement_workspace_sidebar_and_unified_sections(self):
        warehouse = Warehouse.objects.create(
            tenant=self.tenant, site=self.site, code="wh", name="Main WH"
        )
        StockBalance.objects.create(
            tenant=self.tenant,
            warehouse=warehouse,
            material=self.material,
            quantity_on_hand=Decimal("12"),
            quantity_reserved=Decimal("2"),
        )

        self.client.login(username="procurement", password="test-pass")
        dash = self.client.get(reverse("dashboard:home"))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, ">Procurement</a>")
        self.assertNotContains(dash, f'href="{reverse("requisitions:list")}"')
        self.assertNotContains(dash, f'href="{reverse("purchasing:list")}"')
        self.assertNotContains(dash, f'href="{reverse("receiving:home")}"')
        self.assertNotContains(dash, f'href="{reverse("inventory:home")}"')

        home = self.client.get(reverse("sourcing:home"))
        self.assertEqual(home.status_code, 200)
        self.assertContains(home, "Create RFQ")
        self.assertContains(home, "Purchase orders")

        rfq = create_rfq(actor=self.procurement, requisition=self.requisition)
        home_after_rfq = self.client.get(reverse("sourcing:home"))
        self.assertNotIn(
            self.requisition, list(home_after_rfq.context["approved_requisitions"])
        )
        self.assertContains(home_after_rfq, "Record quotation")

        rfq_page = self.client.get(rfq.get_absolute_url())
        self.assertEqual(rfq_page.status_code, 200)
        self.assertContains(rfq_page, "10 pc")

        quotation = record_quotation(
            actor=self.procurement,
            rfq=rfq,
            supplier=self.supplier,
            reference="Q-UNIFIED",
            line_data={self.line.id: {"unit_price": "95"}},
        )
        _, po = award_quotation(
            actor=self.procurement,
            rfq=rfq,
            quotation=quotation,
            rationale="Best price",
        )
        approve_po(actor=self.site_lead, purchase_order=po, note="Site ok")
        approve_po(
            actor=self.strategic_lead, purchase_order=po, note="Strat ok"
        )
        po = send_po(actor=self.procurement, purchase_order=po)
        delivery = record_delivery(
            actor=self.stockroom,
            purchase_order=po,
            warehouse=warehouse,
            lines_data={po.lines.get().id: {"received": "4"}},
        )

        home_with_po = self.client.get(reverse("sourcing:home"))
        self.assertContains(home_with_po, po.reference)
        self.assertContains(home_with_po, "Acknowledge")

        po_page = self.client.get(po.get_absolute_url())
        self.assertEqual(po_page.status_code, 200)
        self.assertContains(po_page, "Deliveries")
        self.assertContains(po_page, delivery.reference)

    def test_new_rfq_page_shows_pr_lines_stock_check_and_excludes_sourcing_prs(self):
        warehouse = Warehouse.objects.create(
            tenant=self.tenant, site=self.site, code="wh-rfq", name="RFQ WH"
        )
        StockBalance.objects.create(
            tenant=self.tenant,
            warehouse=warehouse,
            material=self.material,
            quantity_on_hand=Decimal("10"),
            quantity_reserved=Decimal("2"),
        )
        self.line.specification = "6205-2RS sealed deep groove ball bearing"
        self.line.save(update_fields=["specification"])

        self.client.login(username="procurement", password="test-pass")
        response = self.client.get(
            reverse("sourcing:rfq_create")
            + f"?requisition={self.requisition.public_id}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Requisition &amp; stock check")
        self.assertContains(response, "6205-2RS sealed deep groove ball bearing")
        self.assertContains(response, "8 pc")
        self.assertContains(response, "₱100")
        self.assertContains(response, "₱400")
        self.assertContains(
            response,
            "Available stock covers the requested quantity on all standard items.",
        )

        # Once an RFQ is created, the SOURCING PR must no longer appear in the dropdown
        create_rfq(actor=self.procurement, requisition=self.requisition)
        form_after = response = self.client.get(reverse("sourcing:rfq_create"))
        self.assertNotIn(
            self.requisition,
            list(form_after.context["form"].fields["requisition"].queryset),
        )
