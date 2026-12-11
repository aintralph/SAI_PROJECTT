from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.catalog.models import Material, Supplier
from apps.identity.models import Site, Tenant
from apps.integrations.supplier_demo import INVOICE_DRAFT, queue_supplier_demo
from apps.inventory.models import Warehouse
from apps.invoicing.models import Invoice, InvoiceMatch
from apps.invoicing.services import (
    approve_invoice_for_payment,
    dispute_invoice,
    hand_off_invoice,
    hold_invoice,
    log_invoice,
    match_invoice,
    record_payment,
    release_invoice,
    start_review,
)
from apps.purchasing.models import PurchaseOrder
from apps.purchasing.services import approve_po, send_po
from apps.receiving.services import inspect_delivery, record_delivery
from apps.requisitions.models import Requisition, RequisitionLine
from apps.requisitions.services import approve_requisition, submit_requisition
from apps.sourcing.services import (
    award_quotation,
    create_rfq,
    record_quotation,
)
from apps.workflow.models import WorkflowTask

User = get_user_model()


@override_settings(SAI_STRATEGIC_PO_LIMITS={"test": {"PHP": "100000"}})
class InvoicingFlowTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(code="test", name="Test Tenant")
        self.site = Site.objects.create(
            tenant=self.tenant, code="site", name="Test Site"
        )
        self.warehouse = Warehouse.objects.create(
            tenant=self.tenant, site=self.site, code="wh", name="Main Warehouse"
        )
        self.requestor = self.make_user("requestor", "requestor")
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
        self.intake = self.make_user(
            "intake", "invoice-intake-coordinator"
        )
        self.finance = self.make_user("finance", "finance")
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
            requester=self.requestor,
            justification="Invoice test",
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
        submit_requisition(self.requisition, self.requestor, "Please review")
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
        approve_po(actor=self.site_lead, purchase_order=self.po)
        approve_po(actor=self.strategic_lead, purchase_order=self.po)
        self.po = send_po(actor=self.procurement, purchase_order=self.po)
        self.po_line = self.po.lines.get()
        self.delivery = record_delivery(
            actor=self.store,
            purchase_order=self.po,
            warehouse=self.warehouse,
            lines_data={self.po_line.id: {"received": "4"}},
        )
        self.delivery = inspect_delivery(
            actor=self.store,
            delivery=self.delivery,
            lines_data={
                self.delivery.lines.get().id: {
                    "accepted": "4",
                    "rejected": "0",
                }
            },
        )
        self.client = Client()

    def make_user(self, username, role, *, is_staff=False):
        user = User.objects.create_user(
            username=username,
            password="test-pass",
            email=f"{username}@example.test",
            is_staff=is_staff,
        )
        user.profile.tenant = self.tenant
        user.profile.site = self.site
        user.profile.save()
        if role:
            user.groups.add(Group.objects.get_or_create(name=role)[0])
        return user

    def _log(self, *, invoice_number="INV-001", amount="382.00", quantity="4"):
        return log_invoice(
            actor=self.intake,
            purchase_order=self.po,
            delivery=self.delivery,
            invoice_number=invoice_number,
            invoice_date=date(2026, 12, 1),
            amount=Decimal(amount),
            quantity_invoiced=Decimal(quantity),
            remarks="Supplier invoice",
        )

    def test_full_invoice_to_payment_flow(self):
        with self.settings(SAI_PAYMENT_OFFICERS={"test": [self.finance.pk]}):
            self._verified_payment_flow()

    def _verified_payment_flow(self):
        invoice = self._log()
        self.assertEqual(invoice.status, Invoice.Status.LOGGED)
        self.assertTrue(
            WorkflowTask.objects.filter(
                entity_type="invoice",
                entity_id=str(invoice.id),
                role_name="invoice-intake-coordinator",
            ).exists()
        )
        invoice = hand_off_invoice(actor=self.intake, invoice=invoice, note="To AP")
        self.assertEqual(invoice.status, Invoice.Status.HANDED_OFF)
        self.assertTrue(
            WorkflowTask.objects.filter(
                entity_type="invoice",
                entity_id=str(invoice.id),
                role_name="finance",
            ).exists()
        )
        invoice = start_review(actor=self.finance, invoice=invoice)
        self.assertEqual(invoice.status, Invoice.Status.UNDER_REVIEW)
        match = match_invoice(actor=self.finance, invoice=invoice)
        self.assertEqual(match.result, InvoiceMatch.Result.MATCHED)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.MATCHED)
        invoice = approve_invoice_for_payment(
            actor=self.finance, invoice=invoice, note="OK to pay"
        )
        self.assertEqual(invoice.status, Invoice.Status.APPROVED_FOR_PAYMENT)
        payment = record_payment(
            actor=self.finance,
            invoice=invoice,
            amount=Decimal("382.00"),
            reference="BANK-001",
            method="Bank transfer",
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.PAID)
        self.assertEqual(invoice.payment_reference, "BANK-001")
        self.assertEqual(payment.amount, Decimal("382.0000"))
        self.po.refresh_from_db()
        self.assertEqual(self.po.status, PurchaseOrder.Status.RECEIVED)

    def test_price_variance_disputes_invoice_and_tasks_intake(self):
        invoice = self._log(invoice_number="INV-002", amount="500.00")
        hand_off_invoice(actor=self.intake, invoice=invoice)
        match = match_invoice(actor=self.finance, invoice=invoice)
        self.assertEqual(match.result, InvoiceMatch.Result.PRICE_VARIANCE)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.DISPUTED)
        self.assertTrue(
            WorkflowTask.objects.filter(
                entity_type="invoice",
                entity_id=str(invoice.id),
                task_type="invoice_correction",
                owner=self.intake,
            ).exists()
        )

    def test_quantity_variance_is_reported(self):
        invoice = self._log(
            invoice_number="INV-003", amount="382.00", quantity="3"
        )
        hand_off_invoice(actor=self.intake, invoice=invoice)
        match = match_invoice(actor=self.finance, invoice=invoice)
        self.assertEqual(match.result, InvoiceMatch.Result.QUANTITY_VARIANCE)
        self.assertEqual(match.quantity_variance, Decimal("-1.0000"))

    def test_finance_hold_release_and_dispute(self):
        invoice = self._log(invoice_number="INV-004")
        hand_off_invoice(actor=self.intake, invoice=invoice)
        invoice = hold_invoice(
            actor=self.finance, invoice=invoice, note="Awaiting PO copy"
        )
        self.assertEqual(invoice.status, Invoice.Status.ON_HOLD)
        invoice = release_invoice(actor=self.finance, invoice=invoice)
        self.assertEqual(invoice.status, Invoice.Status.UNDER_REVIEW)
        invoice = dispute_invoice(
            actor=self.finance, invoice=invoice, note="Price mismatch"
        )
        self.assertEqual(invoice.status, Invoice.Status.DISPUTED)
        self.assertTrue(
            WorkflowTask.objects.filter(
                entity_type="invoice",
                entity_id=str(invoice.id),
                task_type="invoice_correction",
            ).exists()
        )

    def test_intake_and_finance_permissions_are_separated(self):
        invoice = self._log(invoice_number="INV-005")
        with self.assertRaises(ValidationError):
            start_review(actor=self.intake, invoice=invoice)
        with self.assertRaises(ValidationError):
            approve_invoice_for_payment(actor=self.intake, invoice=invoice)
        with self.assertRaises(ValidationError):
            log_invoice(
                actor=self.finance,
                purchase_order=self.po,
                delivery=self.delivery,
                invoice_number="INV-006",
                invoice_date=date(2026, 12, 1),
                amount=Decimal("382.00"),
                quantity_invoiced=Decimal("4"),
            )
        with self.assertRaises(ValidationError):
            hand_off_invoice(actor=self.finance, invoice=invoice)
        with self.assertRaises(ValidationError):
            record_payment(
                actor=self.intake,
                invoice=invoice,
                amount=Decimal("382.00"),
                reference="BANK-X",
            )

    def test_payment_requires_prior_approval(self):
        invoice = self._log(invoice_number="INV-007")
        hand_off_invoice(actor=self.intake, invoice=invoice)
        with self.assertRaises(ValidationError):
            record_payment(
                actor=self.finance,
                invoice=invoice,
                amount=Decimal("382.00"),
                reference="BANK-X",
            )
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.HANDED_OFF)
        self.po.refresh_from_db()
        self.assertEqual(self.po.status, PurchaseOrder.Status.RECEIVED)

    def test_invoicing_views_and_scope(self):
        for username in ["intake", "finance"]:
            self.client.login(username=username, password="test-pass")
            self.assertEqual(
                self.client.get(reverse("invoicing:home")).status_code, 200
            )
        for username in [
            "requestor",
            "procurement",
            "store",
            "stockroomlead",
            "sitelead",
            "strategiclead",
            "staffnorole",
        ]:
            self.client.login(username=username, password="test-pass")
            self.assertEqual(
                self.client.get(reverse("invoicing:home")).status_code, 403
            )
        self.client.login(username="intake", password="test-pass")
        self.assertEqual(
            self.client.get(reverse("invoicing:create")).status_code, 200
        )
        self.client.logout()
        self.client.login(username="finance", password="test-pass")
        self.assertEqual(
            self.client.get(reverse("invoicing:create")).status_code, 403
        )
        invoice = self._log(invoice_number="INV-008")
        self.assertEqual(
            self.client.get(invoice.get_absolute_url()).status_code, 200
        )

    def test_intake_view_action_matrix(self):
        invoice = self._log(invoice_number="INV-009")
        self.client.login(username="intake", password="test-pass")
        self.assertEqual(
            self.client.get(invoice.get_absolute_url()).status_code, 200
        )
        response = self.client.post(
            reverse("invoicing:action", args=[invoice.public_id]),
            {"action": "start_review"},
        )
        self.assertEqual(response.status_code, 302)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.LOGGED)
        response = self.client.post(
            reverse("invoicing:action", args=[invoice.public_id]),
            {"action": "hand_off", "note": "Hand off"},
        )
        self.assertEqual(response.status_code, 302)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.HANDED_OFF)

        self.client.logout()
        self.client.login(username="finance", password="test-pass")
        response = self.client.post(
            reverse("invoicing:action", args=[invoice.public_id]),
            {"action": "match", "note": "Match"},
        )
        self.assertEqual(response.status_code, 302)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.MATCHED)

    def test_finance_authority_and_intake_history_are_role_scoped(self):
        invoice = self._log(invoice_number="INV-SCOPE")
        invoice = hand_off_invoice(actor=self.intake, invoice=invoice)
        match_invoice(actor=self.finance, invoice=invoice)
        self.client.login(username="finance", password="test-pass")
        self.assertNotContains(self.client.get(invoice.get_absolute_url()), "Approve for payment")
        self.client.post(reverse("invoicing:action", args=[invoice.public_id]), {"action": "approve_payment"})
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.MATCHED)

        with self.settings(SAI_PAYMENT_OFFICERS={self.tenant.code: (self.finance.pk,)}):
            self.assertContains(self.client.get(invoice.get_absolute_url()), "Approve for payment")
            invoice = approve_invoice_for_payment(
                actor=self.finance, invoice=invoice, note="Internal Finance decision"
            )
            record_payment(
                actor=self.finance, invoice=invoice, amount=invoice.amount, reference="PRIVATE-REF"
            )
        self.client.login(username="intake", password="test-pass")
        response = self.client.get(invoice.get_absolute_url())
        for text in ("Match history", "PRIVATE-REF", "Internal Finance decision"):
            self.assertNotContains(response, text)

    def test_invoice_reference_views_require_an_accepted_receipt(self):
        self.client.login(username="intake", password="test-pass")
        self.assertContains(
            self.client.get(reverse("invoicing:create")), self.delivery.reference
        )
        self.assertEqual(self.client.get(self.delivery.get_absolute_url()).status_code, 200)

        self.delivery.status = self.delivery.Status.PENDING_INSPECTION
        self.delivery.save(update_fields=["status"])
        self.assertNotContains(
            self.client.get(reverse("invoicing:create")), self.delivery.reference
        )
        self.assertEqual(self.client.get(self.delivery.get_absolute_url()).status_code, 403)
        with self.assertRaisesMessage(ValidationError, "Choose an accepted receipt."):
            self._log(invoice_number="INV-PENDING")

    def test_intake_and_finance_open_different_queues(self):
        invoice = self._log(invoice_number="INV-HANDOFF")
        url = reverse("invoicing:home")
        self.client.login(username="intake", password="test-pass")
        intake = self.client.get(url)
        self.assertContains(intake, "INV-HANDOFF")
        self.assertContains(intake, "Prepare handoff")
        self.assertNotContains(intake, "Review queue")

        self.client.login(username="finance", password="test-pass")
        finance = self.client.get(url)
        self.assertContains(finance, "<h1>Invoice review</h1>", html=True)
        self.assertNotContains(finance, "INV-HANDOFF")
        self.assertNotContains(finance, "Log invoice")
        hand_off_invoice(actor=self.intake, invoice=invoice)
        self.assertContains(self.client.get(url), "INV-HANDOFF")

        self.client.login(username="intake", password="test-pass")
        self.assertNotContains(self.client.get(url), "INV-HANDOFF")
        self.assertContains(self.client.get(url, {"view": "all"}), "INV-HANDOFF")

    @override_settings(SAI_SUPPLIER_DEMO_TENANTS=("test",), SAI_DEEPSEEK_ENDPOINT="")
    def test_supplier_demo_invoice_opens_with_accepted_receipt_amount(self):
        with self.captureOnCommitCallbacks(execute=True):
            queue_supplier_demo(
                self.tenant, INVOICE_DRAFT, self.delivery, aggregate="delivery",
                data={"receipt": self.delivery.reference},
            )
        url = reverse("invoicing:create") + f"?demo_receipt={self.delivery.public_id}"
        self.client.login(username="intake", password="test-pass")
        home = self.client.get(reverse("invoicing:home"))
        self.assertContains(home, "Review demo invoice")
        page = self.client.get(url)
        self.assertContains(page, "Simulated supplier invoice")
        self.assertEqual(page.context["form"].initial["amount"], Decimal("382"))
        self.assertFalse(Invoice.objects.exists())
        self.client.login(username="finance", password="test-pass")
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_demo_payment_requires_demo_workspace_and_verified_finance(self):
        invoice = self._log(invoice_number="INV-EMULATOR")
        hand_off_invoice(actor=self.intake, invoice=invoice)
        match_invoice(actor=self.finance, invoice=invoice)
        url = reverse("invoicing:action", args=[invoice.public_id])
        self.client.login(username="finance", password="test-pass")
        with self.settings(SAI_PAYMENT_OFFICERS={self.tenant.code: (self.finance.pk,)}):
            invoice = approve_invoice_for_payment(actor=self.finance, invoice=invoice)
            self.assertEqual(self.client.post(url, {"action": "demo_payment"}).status_code, 403)
        with self.settings(SAI_SUPPLIER_DEMO_TENANTS=(self.tenant.code,)):
            self.client.post(url, {"action": "demo_payment"})
            invoice.refresh_from_db()
            self.assertEqual(invoice.status, Invoice.Status.APPROVED_FOR_PAYMENT)
            with self.settings(SAI_PAYMENT_OFFICERS={self.tenant.code: (self.finance.pk,)}):
                self.client.post(url, {"action": "demo_payment"})
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.PAID)
        self.assertTrue(invoice.payment_reference.startswith("SIM-PAY-"))
