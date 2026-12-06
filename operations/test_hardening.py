from decimal import Decimal

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import Department
from operations import ai, compliance, services
from operations._test_helpers import (
    make_delivery,
    make_department,
    make_invoice,
    make_material,
    make_need,
    make_po,
    make_pr,
    make_quotation,
    make_supplier,
    make_user,
)
from operations.models import (
    AIReview,
    ClientDecision,
    Delivery,
    Invoice,
    IssueSlip,
    MaterialNeed,
    PurchaseOrder,
    PurchaseRequest,
    SapPosting,
    StockReservation,
)
from operations.services import SapResult


class LifecycleHardeningTests(TestCase):
    def setUp(self):
        self.department = make_department()
        self.material = make_material(stock="20")
        self.enduser = make_user(
            "hard_enduser", "enduser-maintenance-lead", self.department
        )
        self.pr_creator = make_user("hard_pr", "pr-creator", self.department)
        self.odm = make_user("hard_odm", "odm", self.department)
        self.specialist = make_user(
            "hard_spec", "procurement-specialist", self.department
        )
        self.site = make_user(
            "hard_site", "procurement-site-lead", self.department
        )
        self.strategic = make_user(
            "hard_strategic", "procurement-strategic-lead", self.department
        )
        self.sic = make_user("hard_sic", "sic-stockroom-gr-creator", self.department)
        self.stockroom = make_user(
            "hard_stockroom", "stockroom-lead", self.department
        )
        self.dct = make_user("hard_dct", "dct", self.department)
        self.accounting = make_user(
            "hard_finance", "accounting-finance", self.department
        )
        self.supplier = make_supplier()

    def _pr(self, quantity="2", status=PurchaseRequest.Status.PENDING_ODM):
        need = make_need(
            self.enduser, self.department, self.material, quantity=quantity
        )
        return need, make_pr(self.pr_creator, need, status=status)

    def _order(self, approve=True):
        need, purchase_request = self._pr()
        purchase_request.status = PurchaseRequest.Status.APPROVED
        purchase_request.save(update_fields=["status"])
        quotation = make_quotation(
            self.specialist, purchase_request, self.supplier, total="20", selected=True
        )
        order = make_po(
            self.specialist,
            purchase_request,
            quotation,
            status=PurchaseOrder.Status.STRATEGIC_APPROVAL,
        )
        if approve:
            services.approve_purchase_order(
                self.strategic,
                purchase_order=order,
                decision=PurchaseOrder.Status.APPROVED,
            )
        return need, purchase_request, order

    def test_returned_request_can_be_revised(self):
        need, purchase_request = self._pr()
        services.decide_purchase_request(
            self.odm,
            purchase_request=purchase_request,
            decision=PurchaseRequest.Status.RETURNED,
            notes="Missing specification",
        )
        need.refresh_from_db()
        self.assertEqual(need.status, MaterialNeed.Status.OPEN)
        replacement = services.revise_purchase_request(
            self.pr_creator,
            purchase_request=purchase_request,
            reason="Add specification",
            notes="Corrected",
        )
        purchase_request.refresh_from_db()
        self.assertEqual(purchase_request.status, PurchaseRequest.Status.SUPERSEDED)
        self.assertEqual(replacement.revision_of_id, purchase_request.id)
        self.assertEqual(replacement.revision_number, 2)

    def test_rejected_order_can_be_revised(self):
        _, purchase_request, order = self._order(approve=False)
        services.approve_purchase_order(
            self.strategic,
            purchase_order=order,
            decision=PurchaseOrder.Status.REJECTED,
            notes="Price too high",
        )
        replacement = services.revise_purchase_order(
            self.specialist,
            purchase_order=order,
            reason="Approved corrected price",
            total_amount="20",
        )
        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.Status.SUPERSEDED)
        self.assertEqual(replacement.status, PurchaseOrder.Status.SITE_REVIEW)
        self.assertEqual(replacement.revision_of_id, order.id)

    def test_delivery_posts_only_on_acceptance_and_reverses_on_return(self):
        _, _, order = self._order()
        delivery = services.record_delivery(
            self.sic,
            purchase_order=order,
            quantity_received="2",
            delivery_date="2026-12-01",
            gr_reference="GR-HARD-1",
        )
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_on_hand, Decimal("20"))
        services.accept_delivery(
            self.stockroom, delivery=delivery, quantity_accepted="1", quantity_rejected="1"
        )
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_on_hand, Decimal("21"))
        services.return_delivery(
            self.stockroom,
            delivery=delivery,
            quantity="1",
            reason="Wrong specification",
        )
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_on_hand, Decimal("20"))

    def test_disputed_issue_can_be_restocked(self):
        need = make_need(self.enduser, self.department, self.material, quantity="2")
        issue = services.record_issue(
            self.sic, material=self.material, quantity="2", material_need=need
        )
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_on_hand, Decimal("18"))
        services.acknowledge_issue(
            self.enduser, issue=issue, decision="flag", remark="Damaged"
        )
        services.resolve_issue_dispute(
            self.stockroom,
            issue=issue,
            resolution="restocked",
            notes="Returned to stock",
        )
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_on_hand, Decimal("20"))

    def test_duplicate_invoice_is_rejected(self):
        _, _, order = self._order()
        make_invoice(self.dct, order)
        with self.assertRaises(services.WorkflowError):
            services.log_invoice(
                self.dct,
                purchase_order=order,
                invoice_number="DUP-1",
                amount="20",
            )
            services.log_invoice(
                self.dct,
                purchase_order=order,
                invoice_number="DUP-1",
                amount="20",
            )

    def test_invoice_match_and_payment_segregation(self):
        _, _, order = self._order()
        delivery = make_delivery(self.sic, order, quantity="2")
        delivery.status = Delivery.Status.ACCEPTED
        delivery.quantity_accepted = Decimal("2")
        delivery.save(update_fields=["status", "quantity_accepted"])
        invoice = services.log_invoice(
            self.dct,
            purchase_order=order,
            delivery=delivery,
            invoice_number="MATCH-1",
            quantity_invoiced="2",
            amount="20",
        )
        services.handoff_invoice(self.dct, invoice=invoice)
        services.review_invoice(
            self.accounting, invoice=invoice, outcome=Invoice.Status.MATCHED
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.match_status, "matched")
        with self.assertRaises(services.WorkflowError):
            services.approve_invoice_for_payment(self.accounting, invoice=invoice)
        finance2 = make_user(
            "hard_finance2", "accounting-finance", self.department
        )
        services.approve_invoice_for_payment(finance2, invoice=invoice)
        finance3 = make_user(
            "hard_finance3", "accounting-finance", self.department
        )
        payment = services.record_payment(
            finance3,
            invoice=invoice,
            amount="20",
            reference="PAY-1",
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.payment_status, "paid")
        self.assertEqual(payment.amount, Decimal("20"))

    def test_stock_reservation_blocks_double_allocation(self):
        need = make_need(self.enduser, self.department, self.material, quantity="12")
        services.reserve_stock(self.sic, material_need=need, quantity="6")
        with self.assertRaises(services.WorkflowError):
            services.reserve_stock(self.sic, material_need=need, quantity="15")
        self.assertEqual(
            StockReservation.objects.filter(
                material_need=need, status=StockReservation.Status.ACTIVE
            ).count(),
            1,
        )

    @override_settings(
        OPERATIONS={
            **settings.OPERATIONS,
            "SAP_OUTBOX_ENABLED": True,
            "SAP_MODE": "deferred",
        }
    )
    def test_sap_outbox_defers_then_confirms(self):
        _, _, order = self._order()
        posting = services.enqueue_sap_posting(
            self.specialist,
            kind=SapPosting.Kind.PO,
            obj=order,
            payload={"reference": order.reference},
        )
        self.assertEqual(posting.status, SapPosting.Status.DEFERRED)
        posting.status = SapPosting.Status.PENDING
        posting.save(update_fields=["status"])

        class FakeSap:
            def post(self, **kwargs):
                return SapResult(ok=True, document_number="SAP-PO-1")

        confirmed = services.process_sap_posting(posting.pk, client=FakeSap())
        self.assertEqual(confirmed.status, SapPosting.Status.CONFIRMED)
        self.assertEqual(confirmed.sap_document_number, "SAP-PO-1")

    @override_settings(
        OPERATIONS={
            **settings.OPERATIONS,
            "AI_REVIEW_ENABLED": True,
        }
    )
    def test_ai_review_is_advisory_and_decidable(self):
        need, purchase_request = self._pr()
        review = ai.request_review(
            self.pr_creator, obj=purchase_request, stage="request"
        )
        review = ai.process_review(review)
        self.assertEqual(review.status, AIReview.Status.COMPLETED)
        self.assertEqual(review.recommendation, "manual_review")
        decided = ai.decide_review(
            self.odm, review=review, decision="agree", reason=""
        )
        self.assertEqual(decided.status, AIReview.Status.DECIDED)

    def test_action_pages_render_for_authorised_roles(self):
        _, _, order = self._order()
        self.client.force_login(self.specialist)
        self.assertEqual(
            self.client.get(
                reverse("order_dispatch", args=[order.reference])
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                reverse("order_acknowledge", args=[order.reference])
            ).status_code,
            200,
        )

        delivery = services.record_delivery(
            self.sic,
            purchase_order=order,
            quantity_received="1",
            delivery_date="2026-12-02",
            gr_reference="GR-PAGE-1",
        )
        self.client.force_login(self.stockroom)
        self.assertEqual(
            self.client.get(
                reverse("delivery_accept", args=[delivery.reference])
            ).status_code,
            200,
        )

        self.client.force_login(self.sic)
        self.assertEqual(
            self.client.get(reverse("stock_adjustment_request")).status_code,
            200,
        )

        invoice = make_invoice(self.dct, order)
        self.client.force_login(self.accounting)
        self.assertEqual(
            self.client.get(
                reverse("invoice_payment_approve", args=[invoice.reference])
            ).status_code,
            200,
        )

        admin = make_user(
            "hard_admin2", "system-administrator", self.department
        )
        self.client.force_login(admin)
        decision = ClientDecision.objects.first()
        self.assertEqual(
            self.client.get(
                reverse("client_decision_confirm", args=[decision.pk])
            ).status_code,
            200,
        )

    def test_compliance_rules_report_blocking_and_warning(self):
        need, purchase_request = self._pr()
        checks = compliance.run_checks(
            self.odm, stage="request", obj=purchase_request
        )
        self.assertTrue(checks)
        self.assertTrue(all(check.result in {"pass", "warn", "fail", "na"} for check in checks))


class HardeningPageTests(TestCase):
    def setUp(self):
        self.department = make_department()
        self.admin = make_user(
            "hard_admin", "system-administrator", self.department
        )

    def test_control_pages_render(self):
        self.client.force_login(self.admin)
        for name in [
            "sap_queue",
            "exceptions",
            "audit_log",
            "client_decisions",
            "account_health",
            "notifications",
        ]:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 200, name)


class PublicSchemaSecurityTests(TestCase):
    def test_hardening_is_noop_on_non_postgresql(self):
        from unittest.mock import patch

        from operations.db_security import harden_public_schema

        with patch("operations.db_security.connection") as connection:
            connection.vendor = "sqlite"
            harden_public_schema()

        connection.cursor.assert_not_called()

    def test_hardening_enables_rls_and_revokes_api_roles(self):
        from unittest.mock import patch

        from operations.db_security import harden_public_schema

        with patch("operations.db_security.connection") as connection:
            connection.vendor = "postgresql"
            connection.ops.quote_name.side_effect = lambda name: '"%s"' % name
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchall.side_effect = [
                [("operations_material",)],
                [("anon",), ("authenticated",)],
            ]

            harden_public_schema()

        statements = [
            str(call.args[0]) for call in cursor.execute.call_args_list
        ]
        self.assertTrue(
            any("enable row level security" in statement for statement in statements)
        )
        self.assertTrue(
            any(
                "revoke all privileges on all tables" in statement
                for statement in statements
            )
        )
        self.assertTrue(
            any(
                "revoke all privileges on all sequences" in statement
                for statement in statements
            )
        )
