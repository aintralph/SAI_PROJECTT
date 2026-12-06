from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse

from apps.catalog.models import Material, Supplier
from apps.identity.models import Site, Tenant
from apps.inventory.forms import StockUrgencyForm
from apps.purchasing.models import PurchaseOrder
from apps.purchasing.services import approve_po, send_po
from apps.requisitions.forms import RequisitionForm
from apps.requisitions.models import Requisition, RequisitionLine
from apps.requisitions.services import (
    approve_requisition,
    create_stockroom_urgency_request,
    submit_requisition,
)
from apps.sourcing.models import Award, Quotation, RFQ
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
        self.requester = self.make_user(
            "requestor", "requestor", "Requester"
        )
        self.odm = self.make_user("odm", "procurement-odm", "ODM")
        self.site_lead = self.make_user(
            "sitelead", "procurement-site-lead", "Site Lead"
        )
        self.strategic_lead = self.make_user(
            "strategiclead", "procurement-strategic-lead", "Strategic Lead"
        )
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
            site=self.site,
            department="Maintenance",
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

    def test_service_flow_creates_po_and_approves_in_sequence(self):
        rfq = create_rfq(
            actor=self.site_lead,
            requisition=self.requisition,
            due_at=date(2026, 12, 20),
        )
        quotation = record_quotation(
            actor=self.site_lead,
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
        self.assertEqual(quotation.total_amount, Decimal("382.0000"))
        award, po = award_quotation(
            actor=self.site_lead,
            rfq=rfq,
            quotation=quotation,
            rationale="Best value",
        )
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
        po = send_po(actor=self.strategic_lead, purchase_order=po)
        self.assertEqual(po.status, PurchaseOrder.Status.SENT)

    def test_rfq_and_quotation_views(self):
        self.client.login(username="sitelead", password="test-pass")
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

    def _draft_requisition(self, *, urgent=False, source=""):
        requisition = Requisition.objects.create(
            tenant=self.tenant,
            requester=self.requester,
            site=self.site,
            department="Maintenance",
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
        self.assertEqual(requisition.priority, Requisition.Priority.URGENT)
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

    def test_stockroom_urgency_form_creates_urgent_request(self):
        self.client.login(username="stockroomlead", password="test-pass")
        response = self.client.get(reverse("inventory:stock_request"))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("inventory:stock_request"),
            {
                "material": str(self.material.pk),
                "quantity": "3",
                "urgency": "yes",
                "note": "Critical spares",
            },
        )
        self.assertEqual(response.status_code, 302)
        requisition = Requisition.objects.get(
            is_urgent=True, urgency_source=Requisition.UrgencySource.STOCKROOM_LEAD
        )
        self.assertEqual(requisition.status, Requisition.Status.URGENT)
        self.assertEqual(requisition.requester, self.stockroom_lead)
