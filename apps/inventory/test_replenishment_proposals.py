from datetime import datetime, time, timedelta
from decimal import Decimal

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.state import ProjectState
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.catalog.models import Material, Supplier
from apps.identity.models import Site, Tenant, UserProfile
from apps.inventory.models import (
    IssueRequest,
    ReplenishmentRequest,
    StockBalance,
    StockMovement,
    Warehouse,
)
from apps.inventory.replenishment import candidate_balances
from apps.inventory.replenishment_estimates import quantity_estimate
from apps.inventory.services import create_issue_request, issue_requested_stock, post_movement
from apps.purchasing.models import PurchaseOrder
from apps.receiving.models import Delivery, DeliveryLine
from apps.requisitions.models import Requisition, RequisitionLine
from apps.sourcing.models import Award, Quotation, RFQ
from apps.workflow.models import WorkflowTask

User = get_user_model()


class ReplenishmentMigrationTests(SimpleTestCase):
    def test_inventory_migration_graph_matches_models_without_applying_migrations(self):
        loader = MigrationLoader(None)
        self.assertFalse(loader.detect_conflicts())
        self.assertEqual(loader.graph.leaf_nodes("inventory"), [("inventory", "0004_replenishment_proposal")])
        changes = MigrationAutodetector(loader.project_state(), ProjectState.from_apps(apps)).changes(
            graph=loader.graph,
            trim_to_apps={"inventory"},
        )
        self.assertFalse(changes)


class ReplenishmentProposalTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(code="proposal-test", name="Synthetic proposal tenant")
        self.site = Site.objects.create(tenant=self.tenant, code="site-a", name="Site A")
        self.other_site = Site.objects.create(tenant=self.tenant, code="site-b", name="Site B")
        self.warehouse = Warehouse.objects.create(
            tenant=self.tenant,
            site=self.site,
            code="wh-a",
            name="Warehouse A",
        )
        self.other_warehouse = Warehouse.objects.create(
            tenant=self.tenant,
            site=self.other_site,
            code="wh-b",
            name="Warehouse B",
        )
        self.material = Material.objects.create(
            tenant=self.tenant,
            code="SYN-01",
            name="Synthetic standard material",
            unit="pc",
        )
        self.lead = self._user("lead", "stockroom-lead")
        self.stockroom = self._user("stockroom", "stockroom")
        self.requestor = self._user("requestor", "requestor")
        self.other_requestor = self._user("other-requestor", "requestor")
        post_movement(
            actor=self.stockroom,
            warehouse=self.warehouse,
            material=self.material,
            movement_type=StockMovement.Type.RECEIPT,
            quantity=Decimal("5"),
            reference="SYN-OPENING",
        )
        self.balance = StockBalance.objects.get(warehouse=self.warehouse, material=self.material)
        self.balance.minimum_stock = Decimal("6")
        self.balance.save(update_fields=["minimum_stock"])
        self.create_url = reverse("inventory:proposal_create")

    def _user(self, name, role, *, site=None, active=True):
        user = User.objects.create_user(username=name, is_active=active)
        UserProfile.objects.update_or_create(
            user=user,
            defaults={"tenant": self.tenant, "site": site or self.site},
        )
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        return user

    def _proposal_data(self, **overrides):
        return {
            "balance": str(self.balance.public_id),
            "requestor": str(self.requestor.pk),
            "quantity": "4",
            "observed_count": "5",
            "needed_by": str(timezone.localdate() + timedelta(days=1)),
            "reason": "Synthetic need",
            "is_urgent": "on",
            **overrides,
        }

    def _proposal(self, **overrides):
        self.client.force_login(self.lead)
        response = self.client.post(self.create_url, self._proposal_data(**overrides), follow=True)
        proposal = ReplenishmentRequest.objects.get(is_lead_proposal=True)
        self.assertRedirects(response, proposal.get_absolute_url())
        return proposal

    def _stock_state(self):
        return (
            list(StockBalance.objects.order_by("pk").values()),
            list(StockMovement.objects.order_by("pk").values()),
        )

    def _issue_history(self, when, *, quantity="90", warehouse=None):
        warehouse = warehouse or self.warehouse
        issue = IssueRequest.objects.create(
            tenant=self.tenant,
            material=self.material,
            warehouse=warehouse,
            requester=self.requestor,
            quantity=quantity,
            issued_quantity=quantity,
            issued_at=when,
            acknowledged_at=when,
            status=IssueRequest.Status.ACKNOWLEDGED,
        )
        movement = StockMovement.objects.create(
            tenant=self.tenant,
            material=self.material,
            warehouse=warehouse,
            quantity=-Decimal(quantity),
            movement_type=StockMovement.Type.ISSUE,
            source_type="issue_request",
            source_id=str(issue.pk),
            reference=issue.reference,
        )
        StockMovement.objects.filter(pk=movement.pk).update(created_at=when)

    def _receipt_history(self, sent, accepted, *, warehouse=None):
        warehouse = warehouse or self.warehouse
        requisition = Requisition.objects.create(
            tenant=self.tenant,
            requester=self.requestor,
            status=Requisition.Status.CONVERTED,
        )
        requisition_line = RequisitionLine.objects.create(
            requisition=requisition,
            material=self.material,
            quantity=10,
        )
        supplier = Supplier.objects.create(
            tenant=self.tenant,
            code=f"SYN-{warehouse.code}",
            name="Synthetic history supplier",
        )
        rfq = RFQ.objects.create(tenant=self.tenant, requisition=requisition, created_by=self.lead)
        quote = Quotation.objects.create(
            tenant=self.tenant,
            rfq=rfq,
            supplier=supplier,
            created_by=self.lead,
            reference=f"SYN-{warehouse.code}",
        )
        award = Award.objects.create(
            tenant=self.tenant,
            rfq=rfq,
            quotation=quote,
            awarded_by=self.lead,
        )
        purchase_order = PurchaseOrder.objects.create(
            tenant=self.tenant,
            requisition=requisition,
            award=award,
            supplier=supplier,
            site=warehouse.site,
            status=PurchaseOrder.Status.RECEIVED,
            sent_at=sent,
            created_by=self.lead,
        )
        purchase_order_line = purchase_order.lines.create(
            line_no=1,
            requisition_line=requisition_line,
            material=self.material,
            quantity=10,
            received_quantity=10,
        )
        delivery = Delivery.objects.create(
            tenant=self.tenant,
            purchase_order=purchase_order,
            supplier=supplier,
            warehouse=warehouse,
            status=Delivery.Status.ACCEPTED,
            inspected_at=accepted,
            created_by=self.stockroom,
        )
        return DeliveryLine.objects.create(
            delivery=delivery,
            purchase_order_line=purchase_order_line,
            quantity_expected=10,
            quantity_received=10,
            quantity_accepted=10,
        )

    def test_estimate_uses_90_days_same_site_lead_time_and_excludes_inbound_po(self):
        now = timezone.make_aware(datetime(2026, 11, 30, 12))
        first_day = timezone.localdate(now) - timedelta(days=89)
        first_instant = timezone.make_aware(datetime.combine(first_day, time.min))
        self._issue_history(first_instant, quantity="90")
        self._issue_history(now, quantity="180")
        self._issue_history(first_instant - timedelta(microseconds=1))
        self._issue_history(now + timedelta(microseconds=1))
        self._receipt_history(now - timedelta(days=6), now - timedelta(days=1))
        self._receipt_history(
            now - timedelta(days=12),
            now - timedelta(days=2),
            warehouse=self.other_warehouse,
        )
        self.balance.quantity_reserved = Decimal("2")
        self.balance.minimum_stock = Decimal("100")
        self.balance.save(update_fields=["quantity_reserved", "minimum_stock"])
        stock = self._stock_state()

        estimate = quantity_estimate(self.balance, Decimal("5"), now=now)

        self.assertEqual(estimate["window_start"], first_day.isoformat())
        self.assertEqual(estimate["window_end"], timezone.localdate(now).isoformat())
        self.assertEqual(estimate["issue_samples"], 2)
        self.assertEqual(Decimal(estimate["issued_quantity"]), Decimal("270"))
        self.assertEqual(Decimal(estimate["average_daily_issues"]), Decimal("3"))
        self.assertEqual(estimate["lead_time_samples"], 1)
        self.assertEqual(Decimal(estimate["average_lead_days"]), Decimal("5"))
        self.assertEqual(Decimal(estimate["available_position"]), Decimal("3"))
        self.assertEqual(Decimal(estimate["suggested_quantity"]), Decimal("12"))
        self.assertTrue(candidate_balances(self.tenant.pk).filter(pk=self.balance.pk).exists())
        self.assertEqual(self._stock_state(), stock)

    def test_proposal_audits_suggestion_and_final_quantity_without_stock_change(self):
        stock = self._stock_state()
        self.client.force_login(self.lead)
        preview = self.client.post(
            self.create_url,
            self._proposal_data(intent="estimate", quantity=""),
            follow=True,
        )
        self.assertContains(preview, "Estimate unavailable")
        self.assertContains(preview, "No completed issue records")
        self.assertContains(preview, "No accepted receipts")
        self.assertEqual(self._stock_state(), stock)

        proposal = self._proposal(quantity="6")
        self.assertEqual(proposal.requested_by, self.lead)
        self.assertEqual(proposal.assigned_requestor, self.requestor)
        self.assertEqual(proposal.quantity, Decimal("6"))
        self.assertIsNone(proposal.stock_snapshot["estimate"]["suggested_quantity"])
        self.assertEqual(Decimal(proposal.stock_snapshot["final_quantity"]), Decimal("6"))
        event = AuditEvent.objects.get(action="replenishment_proposal.created")
        self.assertEqual(event.actor, self.lead)
        self.assertIsNotNone(event.after["estimate_calculated_at"])
        self.assertIsNone(event.after["suggested_quantity"])
        self.assertEqual(Decimal(event.after["final_quantity"]), Decimal("6"))
        self.assertIsNotNone(event.after["final_quantity_entered_at"])

        quantity_url = reverse("inventory:proposal_quantity", args=[proposal.public_id])
        self.client.force_login(self.requestor)
        self.assertContains(
            self.client.post(quantity_url, {"quantity": "7"}),
            "Only the proposing",
            status_code=400,
        )
        self.client.force_login(self.lead)
        self.client.post(quantity_url, {"quantity": "8"})
        proposal.refresh_from_db()
        self.assertEqual(proposal.quantity, Decimal("8"))
        update_event = AuditEvent.objects.get(action="replenishment_proposal.quantity_updated")
        self.assertEqual(update_event.actor, self.lead)
        self.assertEqual(Decimal(update_event.after["final_quantity"]), Decimal("8"))
        self.assertIsNotNone(update_event.after["final_quantity_entered_at"])
        self.assertEqual(self._stock_state(), stock)

    def test_count_mismatch_blocks_draft_until_same_site_stockroom_verifies(self):
        proposal = self._proposal(observed_count="4")
        self.assertTrue(proposal.needs_verification)
        draft_url = reverse("inventory:proposal_draft", args=[proposal.public_id])
        self.client.force_login(self.requestor)
        self.assertContains(
            self.client.post(draft_url, follow=True),
            "Stockroom must verify",
        )
        self.assertIsNone(proposal.requisition_id)

        verify_url = reverse("inventory:proposal_verify", args=[proposal.public_id])
        wrong_site = self._user("wrong-stockroom", "stockroom", site=self.other_site)
        self.client.force_login(wrong_site)
        response = self.client.post(verify_url, {"observed_count": "5", "evidence": "SYN-COUNT"})
        self.assertEqual(response.status_code, 404)
        self.client.force_login(self.lead)
        self.assertContains(
            self.client.post(verify_url, {"observed_count": "5", "evidence": "SYN-COUNT"}),
            "Stockroom verification access",
            status_code=400,
        )

        stock = self._stock_state()
        self.client.force_login(self.stockroom)
        response = self.client.post(
            verify_url,
            {"observed_count": "5", "evidence": "SYN-COUNT"},
            follow=True,
        )
        self.assertContains(response, "Count verified")
        proposal.refresh_from_db()
        self.assertFalse(proposal.needs_verification)
        self.assertEqual(proposal.site_verification["verified_by"], self.stockroom.pk)
        event = AuditEvent.objects.get(action="replenishment_proposal.count_checked")
        self.assertEqual(event.actor, self.stockroom)
        self.assertTrue(event.after["matched"])

        self.balance.quantity_on_hand = Decimal("6")
        self.balance.save(update_fields=["quantity_on_hand"])
        proposal.refresh_from_db()
        self.client.force_login(self.requestor)
        self.assertContains(
            self.client.post(draft_url, follow=True),
            "recorded stock changed",
        )
        proposal.refresh_from_db()
        self.assertTrue(proposal.needs_verification)
        self.client.force_login(self.stockroom)
        self.assertContains(
            self.client.post(
                verify_url,
                {"observed_count": "6", "evidence": "SYN-COUNT-FRESH"},
                follow=True,
            ),
            "Count verified",
        )
        proposal.refresh_from_db()
        self.assertFalse(proposal.needs_verification)
        stock = self._stock_state()

        self.client.force_login(self.requestor)
        response = self.client.post(draft_url)
        proposal.refresh_from_db()
        self.assertRedirects(response, proposal.requisition.get_absolute_url())
        self.assertEqual(proposal.requisition.status, Requisition.Status.DRAFT)
        self.assertEqual(proposal.requisition.lines.get().quantity, Decimal("4"))
        self.assertFalse(
            WorkflowTask.objects.filter(
                entity_type="requisition",
                entity_id=str(proposal.requisition_id),
                task_type="requisition_review",
            ).exists()
        )
        self.assertEqual(self._stock_state(), stock)

    def test_issue_stock_enforces_actor_warehouse_and_audit_without_policy_changes(self):
        issue = create_issue_request(
            actor=self.requestor,
            material=self.material,
            quantity=Decimal("2"),
        )
        stock = self._stock_state()

        with self.assertRaisesMessage(ValidationError, "Stockroom issue access is required"):
            issue_requested_stock(actor=self.requestor, issue_request=issue, warehouse=self.warehouse)
        self.assertEqual(self._stock_state(), stock)

        self.warehouse.is_active = False
        self.warehouse.save(update_fields=["is_active"])
        with self.assertRaisesMessage(ValidationError, "active warehouse"):
            issue_requested_stock(actor=self.stockroom, issue_request=issue, warehouse=self.warehouse)
        self.assertEqual(self._stock_state(), stock)

        self.warehouse.is_active = True
        self.warehouse.save(update_fields=["is_active"])
        issue_requested_stock(actor=self.stockroom, issue_request=issue, warehouse=self.warehouse)
        issue.refresh_from_db()
        self.balance.refresh_from_db()
        self.assertEqual(issue.status, IssueRequest.Status.ISSUED)
        self.assertEqual(issue.issued_by, self.stockroom)
        self.assertEqual(self.balance.quantity_on_hand, Decimal("3"))
        event = AuditEvent.objects.get(action="issue.issued", entity_id=issue.reference)
        self.assertEqual(event.actor, self.stockroom)
        self.assertEqual(event.tenant, self.tenant)
