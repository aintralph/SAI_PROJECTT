from decimal import Decimal

from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from operations import services
from operations._test_helpers import (
    make_delivery,
    make_department,
    make_invoice,
    make_issue,
    make_material,
    make_need,
    make_po,
    make_pr,
    make_quotation,
    make_supplier,
    make_user,
)
from operations.models import (
    Invoice,
    IssueSlip,
    MaterialNeed,
    PurchaseOrder,
    PurchaseRequest,
)


class AuditFixRegressionTests(TestCase):
    def setUp(self):
        self.department = make_department()
        self.material = make_material(stock="20")
        self.enduser = make_user("fix_enduser", "enduser-maintenance-lead", self.department)
        self.pr_creator = make_user("fix_pr", "pr-creator", self.department)
        self.odm = make_user("fix_odm", "odm", self.department)
        self.specialist = make_user(
            "fix_spec", "procurement-specialist", self.department
        )
        self.site = make_user("fix_site", "procurement-site-lead", self.department)
        self.strategic = make_user(
            "fix_strategic", "procurement-strategic-lead", self.department
        )
        self.sic = make_user("fix_sic", "sic-stockroom-gr-creator", self.department)
        self.stockroom = make_user("fix_stockroom", "stockroom-lead", self.department)
        self.dct = make_user("fix_dct", "dct", self.department)
        self.accounting = make_user(
            "fix_finance", "accounting-finance", self.department
        )
        self.supplier = make_supplier()

    def _approved_chain(self, quantity="10"):
        need = make_need(
            self.enduser, self.department, self.material, quantity=quantity
        )
        request = make_pr(
            self.pr_creator, need, status=PurchaseRequest.Status.APPROVED
        )
        quotation = make_quotation(
            self.specialist, request, self.supplier, selected=True
        )
        order = make_po(
            self.specialist,
            request,
            quotation,
            status=PurchaseOrder.Status.APPROVED,
        )
        return need, request, quotation, order

    def test_partially_rejected_delivery_allows_a_replacement_delivery(self):
        _need, _request, _quotation, order = self._approved_chain()
        first = services.record_delivery(
            self.sic,
            purchase_order=order,
            quantity_received="10",
            delivery_date="2026-12-01",
            gr_reference="GR-REJECT-1",
        )
        services.accept_delivery(
            self.stockroom,
            delivery=first,
            quantity_accepted="8",
            quantity_rejected="2",
        )
        replacement = services.record_delivery(
            self.sic,
            purchase_order=order,
            quantity_received="2",
            delivery_date="2026-12-02",
            gr_reference="GR-REJECT-2",
        )
        self.assertEqual(replacement.quantity_received, Decimal("2"))

    def test_rejected_quantity_disposition_is_recorded(self):
        _need, _request, _quotation, order = self._approved_chain()
        delivery = services.record_delivery(
            self.sic,
            purchase_order=order,
            quantity_received="10",
            delivery_date="2026-12-01",
            gr_reference="GR-DISP-1",
        )
        services.accept_delivery(
            self.stockroom,
            delivery=delivery,
            quantity_accepted="8",
            quantity_rejected="2",
        )
        services.record_rejection_disposition(
            self.stockroom,
            delivery=delivery,
            disposition="replacement",
            notes="Supplier will replace the rejected units.",
        )
        delivery.refresh_from_db()
        self.assertEqual(delivery.rejection_disposition, "replacement")

    def test_partial_dispute_only_restocks_the_disputed_quantity(self):
        need = make_need(self.enduser, self.department, self.material, quantity="5")
        before = self.material.stock_on_hand
        issue = services.record_issue(
            self.sic, material=self.material, quantity="5", material_need=need
        )
        services.acknowledge_issue(
            self.enduser,
            issue=issue,
            decision="flag",
            remark="Two units damaged",
            quantity_disputed="2",
        )
        issue.refresh_from_db()
        self.assertEqual(issue.quantity_disputed, Decimal("2"))
        services.resolve_issue_dispute(
            self.stockroom, issue=issue, resolution="restocked", notes="Returned damaged units"
        )
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_on_hand, before - Decimal("3"))

    def test_cannot_cancel_a_need_with_an_active_purchase_request(self):
        need = make_need(self.enduser, self.department, self.material)
        make_pr(self.pr_creator, need)
        with self.assertRaises(services.WorkflowError):
            services.cancel_material_need(
                self.enduser, material_need=need, reason="No longer required"
            )

    def test_requester_cannot_decide_their_own_purchase_request(self):
        need = make_need(self.enduser, self.department, self.material)
        request = make_pr(self.pr_creator, need)
        self.pr_creator.groups.add(Group.objects.get(name="odm"))
        with self.assertRaises(services.WorkflowError):
            services.decide_purchase_request(
                self.pr_creator,
                purchase_request=request,
                decision=PurchaseRequest.Status.APPROVED,
            )

    def test_order_creator_cannot_review_their_own_order(self):
        _need, request, quotation, order = self._approved_chain()
        order.created_by = self.site
        order.save(update_fields=["created_by"])
        with self.assertRaises(services.WorkflowError):
            services.review_purchase_order(
                self.site, purchase_order=order, decision="endorse"
            )

    def test_unlinked_issue_can_be_acknowledged_by_the_stockroom(self):
        issue = make_issue(
            self.sic,
            self.material,
            department=self.department,
            quantity="1",
            status=IssueSlip.Status.ISSUED,
        )
        services.acknowledge_issue(self.sic, issue=issue, decision="accept")
        issue.refresh_from_db()
        self.assertEqual(issue.status, IssueSlip.Status.ACKNOWLEDGED)

    def test_stockroom_lead_can_replace_a_disputed_issue(self):
        need = make_need(self.enduser, self.department, self.material, quantity="2")
        issue = services.record_issue(
            self.sic, material=self.material, quantity="2", material_need=need
        )
        services.acknowledge_issue(
            self.enduser, issue=issue, decision="flag", remark="Damaged"
        )
        resolved = services.resolve_issue_dispute(
            self.stockroom, issue=issue, resolution="replaced", notes="Replacement issued"
        )
        self.assertIsNotNone(resolved.replacement_issue)
        self.assertEqual(resolved.status, IssueSlip.Status.RESOLVED)

    def test_cancelling_an_issue_restores_stock(self):
        need = make_need(self.enduser, self.department, self.material, quantity="2")
        before = self.material.stock_on_hand
        issue = services.record_issue(
            self.sic, material=self.material, quantity="2", material_need=need
        )
        services.cancel_issue(
            self.stockroom, issue=issue, reason="Issued in error", restore_stock=True
        )
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_on_hand, before)

    def test_second_invoice_for_same_receipt_is_flagged(self):
        _need, _request, _quotation, order = self._approved_chain()
        make_delivery(self.sic, order, quantity="10")
        first = make_invoice(self.dct, order, amount="100")
        services.run_invoice_match(self.accounting, invoice=first)
        second = make_invoice(self.dct, order, amount="100")
        services.run_invoice_match(self.accounting, invoice=second)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.match_status, "matched")
        self.assertEqual(second.match_status, "quantity_variance")

    def test_payment_cannot_exceed_remaining_balance(self):
        _need, _request, _quotation, order = self._approved_chain()
        make_delivery(self.sic, order, quantity="10")
        invoice = make_invoice(self.dct, order, amount="100")
        invoice.status = Invoice.Status.MATCHED
        invoice.payment_status = "approved"
        invoice.approved_for_payment_by = self.accounting
        invoice.save(
            update_fields=[
                "status",
                "payment_status",
                "approved_for_payment_by",
            ]
        )
        payer = make_user("fix_payer", "accounting-finance", self.department)
        services.record_payment(
            payer, invoice=invoice, amount="50", reference="PAY-FIX-1"
        )
        with self.assertRaises(services.WorkflowError):
            services.record_payment(
                payer, invoice=invoice, amount="60", reference="PAY-FIX-2"
            )
        with self.assertRaises(services.WorkflowError):
            services.record_payment(
                payer, invoice=invoice, amount="50", reference="PAY-FIX-1"
            )

    def test_credit_notes_cannot_exceed_the_invoice_cumulatively(self):
        _need, _request, _quotation, order = self._approved_chain()
        invoice = make_invoice(self.dct, order, amount="100")
        services.record_credit_note(
            self.accounting,
            invoice=invoice,
            reference="CN-1",
            amount="60",
            reason="Short delivery",
        )
        with self.assertRaises(services.WorkflowError):
            services.record_credit_note(
                self.accounting,
                invoice=invoice,
                reference="CN-2",
                amount="60",
                reason="Additional credit",
            )

    def test_expired_quotation_cannot_be_selected(self):
        need = make_need(self.enduser, self.department, self.material)
        request = make_pr(
            self.pr_creator, need, status=PurchaseRequest.Status.APPROVED
        )
        quotation = make_quotation(self.specialist, request, self.supplier)
        quotation.valid_until = "2020-01-01"
        quotation.save(update_fields=["valid_until"])
        with self.assertRaises(services.WorkflowError):
            services.select_quotation(self.specialist, quotation=quotation)

    def test_success_message_renders_as_a_toast(self):
        self.client.force_login(self.enduser)
        response = self.client.post(reverse("notification_mark_all"), follow=True)
        self.assertContains(response, "toast-stack")
        self.assertContains(response, "All notifications marked as read.")

    def test_failed_action_renders_an_error_modal(self):
        need = make_need(self.enduser, self.department, self.material, quantity="2")
        issue = services.record_issue(
            self.sic, material=self.material, quantity="2", material_need=need
        )
        self.client.force_login(self.enduser)
        response = self.client.post(
            reverse("issue_acknowledge", args=[issue.reference]),
            {"decision": "not-a-valid-decision", "remark": ""},
            follow=True,
        )
        self.assertContains(response, "Action failed")
        self.assertContains(response, "feedback-dialog")
