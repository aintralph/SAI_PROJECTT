from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.catalog.models import Material
from apps.identity.models import Site, Tenant
from apps.inventory.models import (
    IssueRequest,
    ReplenishmentRequest,
    StockAdjustment,
    StockBalance,
    StockMovement,
    Warehouse,
)
from apps.inventory.services import (
    acknowledge_issue_request,
    create_issue_request,
    create_replenishment_request,
    create_stock_adjustment,
    decide_replenishment,
    decide_stock_adjustment,
    dispute_issue_request,
    issue_requested_stock,
    post_movement,
    resolve_issue_request,
)
from apps.workflow.models import WorkflowTask

User = get_user_model()


@override_settings(SAI_STOCKROOM_APPROVAL_TENANTS=("test",))
class InventoryFlowTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(code="test", name="Test Tenant")
        self.site = Site.objects.create(
            tenant=self.tenant, code="site", name="Test Site"
        )
        self.warehouse = Warehouse.objects.create(
            tenant=self.tenant, site=self.site, code="wh", name="Main Warehouse"
        )
        self.material = Material.objects.create(
            tenant=self.tenant,
            code="MAT-001",
            name="Bearing assembly",
            unit="pc",
        )
        self.requestor = self.make_user("requestor", "requestor")
        self.other_requestor = self.make_user("requestor2", "requestor")
        self.store = self.make_user("store", "stockroom")
        self.lead = self.make_user("stockroomlead", "stockroom-lead")
        self.procurement = self.make_user(
            "procurement", "procurement-specialist"
        )
        self.finance = self.make_user("finance", "finance")
        self.client = Client()

    def make_user(self, username, role):
        user = User.objects.create_user(
            username=username,
            password="test-pass",
            email=f"{username}@example.test",
        )
        user.profile.tenant = self.tenant
        user.profile.site = self.site
        user.profile.save()
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        return user

    def _stock(self, quantity="10"):
        return post_movement(
            actor=self.store,
            warehouse=self.warehouse,
            material=self.material,
            movement_type=StockMovement.Type.RECEIPT,
            quantity=Decimal(quantity),
            reference="SEED",
        )

    def test_issue_request_full_lifecycle(self):
        self._stock("10")
        issue = create_issue_request(
            actor=self.requestor,
            material=self.material,
            quantity=Decimal("3"),
            note="Line repair",
        )
        self.assertEqual(issue.status, IssueRequest.Status.PENDING)
        self.assertTrue(
            WorkflowTask.objects.filter(
                entity_type="issue_request",
                entity_id=str(issue.id),
                role_name="stockroom",
            ).exists()
        )
        issue = issue_requested_stock(
            actor=self.store, issue_request=issue, warehouse=self.warehouse
        )
        self.assertEqual(issue.status, IssueRequest.Status.ISSUED)
        self.assertEqual(
            StockBalance.objects.get(
                warehouse=self.warehouse, material=self.material
            ).quantity_on_hand,
            Decimal("7"),
        )
        issue = acknowledge_issue_request(
            actor=self.requestor, issue_request=issue, note="Received"
        )
        self.assertEqual(issue.status, IssueRequest.Status.ACKNOWLEDGED)

    def test_stock_issue_can_only_use_unreserved_quantity(self):
        self._stock("105")
        balance = StockBalance.objects.get(warehouse=self.warehouse, material=self.material)
        balance.quantity_reserved = Decimal("100")
        balance.save(update_fields=["quantity_reserved"])

        issue = create_issue_request(actor=self.requestor, material=self.material, quantity=Decimal("6"))
        with self.assertRaisesMessage(ValidationError, "Insufficient available stock"):
            issue_requested_stock(actor=self.store, issue_request=issue, warehouse=self.warehouse)
        issue.refresh_from_db()
        self.assertEqual(issue.status, IssueRequest.Status.PENDING)
        self.assertEqual(StockMovement.objects.count(), 1)

        issue = create_issue_request(actor=self.requestor, material=self.material, quantity=Decimal("5"))
        issue_requested_stock(actor=self.store, issue_request=issue, warehouse=self.warehouse)
        balance.refresh_from_db()
        self.assertEqual(balance.quantity_on_hand, Decimal("100"))
        self.assertEqual(balance.quantity_reserved, Decimal("100"))
        self.assertEqual(balance.available, 0)

    def test_issue_dispute_and_lead_resolution(self):
        self._stock("5")
        issue = create_issue_request(
            actor=self.requestor,
            material=self.material,
            quantity=Decimal("1"),
        )
        issue = issue_requested_stock(
            actor=self.store, issue_request=issue, warehouse=self.warehouse
        )
        issue = dispute_issue_request(
            actor=self.requestor, issue_request=issue, note="Damaged seal"
        )
        self.assertEqual(issue.status, IssueRequest.Status.DISPUTED)
        self.assertTrue(
            WorkflowTask.objects.filter(
                entity_type="issue_request",
                entity_id=str(issue.id),
                role_name="stockroom-lead",
                task_type="issue_dispute",
            ).exists()
        )
        with self.assertRaises(ValidationError):
            resolve_issue_request(
                actor=self.store, issue_request=issue, note="Self resolve"
            )
        issue = resolve_issue_request(
            actor=self.lead, issue_request=issue, note="Replacement issued"
        )
        self.assertEqual(issue.status, IssueRequest.Status.RESOLVED)
        self.assertEqual(issue.resolved_by, self.lead)

    def test_issue_request_permissions_and_views(self):
        self._stock("5")
        self.client.login(username="requestor", password="test-pass")
        self.assertEqual(
            self.client.get(reverse("inventory:issue_create")).status_code, 200
        )
        self.assertEqual(
            self.client.get(reverse("inventory:home")).status_code, 200
        )
        self.client.logout()
        self.client.login(username="store", password="test-pass")
        self.assertEqual(
            self.client.get(reverse("inventory:issue_create")).status_code, 403
        )
        self.client.logout()
        self.client.login(username="finance", password="test-pass")
        self.assertEqual(
            self.client.get(reverse("inventory:home")).status_code, 403
        )

        issue = create_issue_request(
            actor=self.requestor,
            material=self.material,
            quantity=Decimal("1"),
        )
        self.client.logout()
        self.client.login(username="requestor2", password="test-pass")
        self.assertEqual(
            self.client.get(issue.get_absolute_url()).status_code, 403
        )
        self.client.logout()
        self.client.login(username="store", password="test-pass")
        self.assertEqual(
            self.client.get(issue.get_absolute_url()).status_code, 200
        )
        self.client.logout()
        self.client.login(username="stockroomlead", password="test-pass")
        self.assertEqual(
            self.client.get(issue.get_absolute_url()).status_code, 200
        )

    def test_view_issue_action_checks_service_permissions(self):
        self._stock("5")
        issue = create_issue_request(
            actor=self.requestor,
            material=self.material,
            quantity=Decimal("1"),
        )
        self.client.login(username="requestor", password="test-pass")
        response = self.client.post(
            reverse("inventory:issue_action", args=[issue.public_id]),
            {"action": "issue", "warehouse": str(self.warehouse.pk)},
        )
        self.assertEqual(response.status_code, 302)
        issue.refresh_from_db()
        self.assertEqual(issue.status, IssueRequest.Status.PENDING)

        self.client.logout()
        self.client.login(username="store", password="test-pass")
        response = self.client.post(
            reverse("inventory:issue_action", args=[issue.public_id]),
            {"action": "issue", "warehouse": str(self.warehouse.pk)},
        )
        self.assertEqual(response.status_code, 302)
        issue.refresh_from_db()
        self.assertEqual(issue.status, IssueRequest.Status.ISSUED)

    def test_replenishment_flow_and_hold(self):
        replenishment = create_replenishment_request(
            actor=self.store,
            material=self.material,
            quantity=Decimal("4"),
            note="Below safety stock",
        )
        self.assertEqual(
            replenishment.status, ReplenishmentRequest.Status.PENDING
        )
        self.assertTrue(
            WorkflowTask.objects.filter(
                entity_type="replenishment_request",
                entity_id=str(replenishment.id),
                role_name="stockroom-lead",
            ).exists()
        )
        with self.assertRaises(ValidationError):
            decide_replenishment(
                actor=self.store,
                request=replenishment,
                decision="approve",
            )
        decided = decide_replenishment(
            actor=self.lead,
            request=replenishment,
            decision="hold",
            note="Check consumption history",
        )
        self.assertEqual(decided.status, ReplenishmentRequest.Status.HELD)
        self.assertIsNone(decided.requisition_id)
        with self.assertRaises(ValidationError):
            decide_replenishment(
                actor=self.lead,
                request=replenishment,
                decision="approve",
            )

    def test_stock_adjustment_requires_lead_approval(self):
        self._stock("5")
        adjustment = create_stock_adjustment(
            actor=self.store,
            warehouse=self.warehouse,
            material=self.material,
            quantity_delta=Decimal("2"),
            reason="Cycle count correction",
        )
        self.assertEqual(adjustment.status, StockAdjustment.Status.PENDING)
        self.assertEqual(
            StockBalance.objects.get(
                warehouse=self.warehouse, material=self.material
            ).quantity_on_hand,
            Decimal("5"),
        )
        with self.assertRaises(ValidationError):
            decide_stock_adjustment(
                actor=self.store,
                adjustment=adjustment,
                decision="approve",
            )
        adjustment = decide_stock_adjustment(
            actor=self.lead,
            adjustment=adjustment,
            decision="approve",
            note="Count verified",
        )
        self.assertEqual(adjustment.status, StockAdjustment.Status.APPROVED)
        self.assertEqual(
            StockBalance.objects.get(
                warehouse=self.warehouse, material=self.material
            ).quantity_on_hand,
            Decimal("7"),
        )

    def test_replenishment_approval_creates_priority_requisition_for_review(self):
        replenishment = create_replenishment_request(
            actor=self.store,
            material=self.material,
            quantity=Decimal("4"),
            note="Below safety stock",
        )
        replenishment = decide_replenishment(
            actor=self.lead,
            request=replenishment,
            decision="approve",
            note="Approved",
        )
        self.assertEqual(
            replenishment.status, ReplenishmentRequest.Status.CONVERTED
        )
        self.assertIsNotNone(replenishment.requisition_id)
        requisition = replenishment.requisition
        self.assertEqual(requisition.requester, self.lead)
        self.assertEqual(requisition.status, "submitted")
        self.assertEqual(requisition.urgency_source, "stockroom_lead")

    @override_settings(SAI_STOCKROOM_APPROVAL_TENANTS=())
    def test_dispute_referral_and_minimum_levels_do_not_change_stock(self):
        self._stock("8")
        issue = create_issue_request(actor=self.requestor, material=self.material, quantity=Decimal("1"))
        issue = issue_requested_stock(actor=self.store, issue_request=issue, warehouse=self.warehouse)
        action = reverse("inventory:issue_action", args=[issue.public_id])
        self.client.login(username="requestor", password="test-pass")
        self.assertContains(
            self.client.post(action, {"action": "dispute", "reason": "missing"}),
            "This field is required.",
        )
        self.client.post(action, {
            "action": "dispute", "reason": "missing", "evidence": "Count sheet REF-123",
        })
        issue.refresh_from_db()
        self.assertEqual(issue.status, IssueRequest.Status.DISPUTED)
        self.assertEqual(issue.dispute_evidence, "Count sheet REF-123")
        balance = StockBalance.objects.get(warehouse=self.warehouse, material=self.material)
        self.client.login(username="stockroomlead", password="test-pass")
        self.client.post(
            reverse("inventory:minimum_stock", args=[balance.public_id]), {"minimum_stock": "10"},
        )
        self.client.post(action, {"action": "request_replenishment_review", "note": "Check missing unit"})
        balance.refresh_from_db()
        self.assertTrue(balance.below_minimum)
        self.assertEqual(balance.quantity_on_hand, Decimal("7"))
        self.client.login(username="store", password="test-pass")
        self.assertContains(
            self.client.get(reverse("inventory:issue_list"), {"view": "missing"}), issue.reference,
        )

    def test_stockroom_cannot_create_direct_purchasing_request(self):
        with self.assertRaises(ValidationError):
            create_replenishment_request(
                actor=self.requestor,
                material=self.material,
                quantity=Decimal("1"),
            )
        from apps.requisitions.services import create_stockroom_urgency_request

        with self.assertRaises(ValidationError):
            create_stockroom_urgency_request(
                actor=self.store,
                material=self.material,
                quantity=Decimal("1"),
            )
