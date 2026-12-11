from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase

from apps.identity.models import Tenant
from common import access
from common.permissions import (
    ROLE_ADMIN,
    ROLE_FINANCE,
    ROLE_INVOICE_INTAKE,
    ROLE_ODM,
    ROLE_PROCUREMENT,
    ROLE_REQUESTOR,
    ROLE_SITE_LEAD,
    ROLE_STOCKROOM,
    ROLE_STOCKROOM_LEAD,
    ROLE_STRATEGIC_LEAD,
)

User = get_user_model()


class PermissionMatrixTests(TestCase):
    """Explicit Fix 11 matrix: capabilities, not UI visibility."""

    @classmethod
    def setUpTestData(cls):
        cls.tenant = Tenant.objects.create(code="matrix", name="Matrix Tenant")
        cls.users = {}
        for role in [
            ROLE_ADMIN,
            ROLE_REQUESTOR,
            ROLE_ODM,
            ROLE_PROCUREMENT,
            ROLE_SITE_LEAD,
            ROLE_STRATEGIC_LEAD,
            ROLE_STOCKROOM,
            ROLE_STOCKROOM_LEAD,
            ROLE_INVOICE_INTAKE,
            ROLE_FINANCE,
        ]:
            user = User.objects.create_user(
                username=f"matrix-{role}",
                password="test-pass",
                email=f"{role}@example.test",
            )
            user.groups.add(Group.objects.get_or_create(name=role)[0])
            cls.users[role] = user

        cls.staff = User.objects.create_user(
            username="matrix-staff",
            password="test-pass",
            is_staff=True,
        )
        cls.superuser = User.objects.create_user(
            username="matrix-superuser",
            password="test-pass",
            is_staff=True,
            is_superuser=True,
        )

    def assert_caps(self, role, **expected):
        user = self.users[role]
        checks = {
            "can_create_requisition": access.can_create_requisition,
            "can_approve_requisition": access.can_approve_requisition,
            "can_manage_sourcing": access.can_manage_sourcing,
            "can_view_sourcing": access.can_view_sourcing,
            "can_manage_po": access.can_manage_po,
            "can_record_delivery": access.can_record_delivery,
            "can_inspect_delivery": access.can_inspect_delivery,
            "can_manage_inventory": access.can_manage_inventory,
            "can_request_issue": access.can_request_issue,
            "can_record_issue": access.can_record_issue,
            "can_request_replenishment": access.can_request_replenishment,
            "can_approve_replenishment": access.can_approve_replenishment,
            "can_manage_invoice": access.can_manage_invoice,
            "can_review_finance": access.can_review_finance,
            "can_approve_payment": access.can_approve_payment,
            "can_record_payment": access.can_record_payment,
        }
        for name, expected_value in expected.items():
            with self.subTest(role=role, capability=name):
                self.assertEqual(
                    checks[name](user),
                    expected_value,
                    f"{role}: {name} should be {expected_value}",
                )

    def test_admin_is_system_administrator_not_operator(self):
        role = ROLE_ADMIN
        self.assert_caps(
            role,
            can_create_requisition=False,
            can_approve_requisition=False,
            can_manage_sourcing=False,
            can_view_sourcing=True,
            can_manage_po=False,
            can_record_delivery=False,
            can_inspect_delivery=False,
            can_manage_inventory=False,
            can_request_issue=False,
            can_record_issue=False,
            can_request_replenishment=False,
            can_approve_replenishment=False,
            can_manage_invoice=False,
            can_review_finance=False,
            can_approve_payment=False,
            can_record_payment=False,
        )
        self.assertNotIn(
            access.CAP_APPROVE_REQUISITION,
            access.user_capabilities(self.users[role]),
        )

    def test_requestor_capabilities(self):
        self.assert_caps(
            ROLE_REQUESTOR,
            can_create_requisition=True,
            can_approve_requisition=False,
            can_manage_sourcing=False,
            can_view_sourcing=False,
            can_manage_po=False,
            can_record_delivery=False,
            can_inspect_delivery=False,
            can_manage_inventory=False,
            can_request_issue=True,
            can_record_issue=False,
            can_request_replenishment=False,
            can_approve_replenishment=False,
            can_manage_invoice=False,
            can_review_finance=False,
            can_approve_payment=False,
            can_record_payment=False,
        )

    def test_odm_only_approves_prs(self):
        self.assert_caps(
            ROLE_ODM,
            can_create_requisition=False,
            can_approve_requisition=True,
            can_manage_sourcing=False,
            can_view_sourcing=False,
            can_manage_po=False,
            can_record_delivery=False,
            can_inspect_delivery=False,
            can_manage_inventory=False,
            can_request_issue=False,
            can_record_issue=False,
            can_request_replenishment=False,
            can_approve_replenishment=False,
            can_manage_invoice=False,
            can_review_finance=False,
            can_approve_payment=False,
            can_record_payment=False,
        )

    def test_procurement_specialist_sources_and_manages_pos(self):
        self.assert_caps(
            ROLE_PROCUREMENT,
            can_create_requisition=False,
            can_approve_requisition=False,
            can_manage_sourcing=True,
            can_view_sourcing=True,
            can_manage_po=True,
            can_record_delivery=False,
            can_inspect_delivery=False,
            can_manage_inventory=False,
            can_request_issue=False,
            can_record_issue=False,
            can_request_replenishment=False,
            can_approve_replenishment=False,
            can_manage_invoice=False,
            can_review_finance=False,
            can_approve_payment=False,
            can_record_payment=False,
        )

    def test_site_lead_reviews_po_only(self):
        self.assert_caps(
            ROLE_SITE_LEAD,
            can_create_requisition=False,
            can_approve_requisition=False,
            can_manage_sourcing=False,
            can_view_sourcing=True,
            can_manage_po=False,
            can_record_delivery=False,
            can_inspect_delivery=False,
            can_manage_inventory=False,
            can_request_issue=False,
            can_record_issue=False,
            can_request_replenishment=False,
            can_approve_replenishment=False,
            can_manage_invoice=False,
            can_review_finance=False,
            can_approve_payment=False,
            can_record_payment=False,
        )
        caps = access.user_capabilities(self.users[ROLE_SITE_LEAD])
        self.assertIn(access.CAP_REVIEW_PO, caps)
        self.assertNotIn(access.CAP_APPROVE_PO, caps)
        self.assertTrue(access.can_view_receiving(self.users[ROLE_SITE_LEAD]))

    def test_strategic_lead_finally_approves_po_only(self):
        self.assert_caps(
            ROLE_STRATEGIC_LEAD,
            can_create_requisition=False,
            can_approve_requisition=False,
            can_manage_sourcing=False,
            can_view_sourcing=True,
            can_manage_po=False,
            can_record_delivery=False,
            can_inspect_delivery=False,
            can_manage_inventory=False,
            can_request_issue=False,
            can_record_issue=False,
            can_request_replenishment=False,
            can_approve_replenishment=False,
            can_manage_invoice=False,
            can_review_finance=False,
            can_approve_payment=False,
            can_record_payment=False,
        )
        caps = access.user_capabilities(self.users[ROLE_STRATEGIC_LEAD])
        self.assertIn(access.CAP_APPROVE_PO, caps)
        self.assertNotIn(access.CAP_REVIEW_PO, caps)

    def test_stockroom_records_delivery_and_stock_only(self):
        self.assert_caps(
            ROLE_STOCKROOM,
            can_create_requisition=False,
            can_approve_requisition=False,
            can_manage_sourcing=False,
            can_view_sourcing=False,
            can_manage_po=False,
            can_record_delivery=True,
            can_inspect_delivery=True,
            can_manage_inventory=True,
            can_request_issue=False,
            can_record_issue=True,
            can_request_replenishment=False,
            can_approve_replenishment=False,
            can_manage_invoice=False,
            can_review_finance=False,
            can_approve_payment=False,
            can_record_payment=False,
        )

    def test_stockroom_lead_previews_inventory(self):
        self.assert_caps(
            ROLE_STOCKROOM_LEAD,
            can_create_requisition=False,
            can_approve_requisition=False,
            can_manage_sourcing=False,
            can_view_sourcing=False,
            can_manage_po=False,
            can_record_delivery=False,
            can_inspect_delivery=False,
            can_manage_inventory=False,
            can_request_issue=False,
            can_record_issue=False,
            can_request_replenishment=False,
            can_approve_replenishment=False,
            can_manage_invoice=False,
            can_review_finance=False,
            can_approve_payment=False,
            can_record_payment=False,
        )

    def test_invoice_intake_and_finance_separation(self):
        self.assert_caps(
            ROLE_INVOICE_INTAKE,
            can_create_requisition=False,
            can_approve_requisition=False,
            can_manage_sourcing=False,
            can_view_sourcing=False,
            can_manage_po=False,
            can_record_delivery=False,
            can_inspect_delivery=False,
            can_manage_inventory=False,
            can_request_issue=False,
            can_record_issue=False,
            can_request_replenishment=False,
            can_approve_replenishment=False,
            can_manage_invoice=True,
            can_review_finance=False,
            can_approve_payment=False,
            can_record_payment=False,
        )
        self.assert_caps(
            ROLE_FINANCE,
            can_create_requisition=False,
            can_approve_requisition=False,
            can_manage_sourcing=False,
            can_view_sourcing=False,
            can_manage_po=False,
            can_record_delivery=False,
            can_inspect_delivery=False,
            can_manage_inventory=False,
            can_request_issue=False,
            can_record_issue=False,
            can_request_replenishment=False,
            can_approve_replenishment=False,
            can_manage_invoice=False,
            can_review_finance=True,
            can_approve_payment=False,
            can_record_payment=False,
        )

    def test_staff_flags_never_grant_workflow_capabilities(self):
        for user in [self.staff, self.superuser]:
            self.assertEqual(access.user_capabilities(user), frozenset())
            self.assertFalse(access.can_create_requisition(user))
            self.assertFalse(access.can_approve_requisition(user))
            self.assertFalse(access.can_manage_sourcing(user))
            self.assertFalse(access.can_record_delivery(user))
            self.assertFalse(access.can_inspect_delivery(user))
            self.assertFalse(access.can_manage_invoice(user))
            self.assertFalse(access.can_review_finance(user))
            self.assertFalse(access.is_admin_user(user))

    def test_requisition_visibility_scoping(self):
        owner = self.users[ROLE_REQUESTOR]
        other = User.objects.create_user(
            username="matrix-other-requestor",
            password="test-pass",
            email="other-requestor@example.test",
        )
        other.groups.add(Group.objects.get_or_create(name=ROLE_REQUESTOR)[0])
        admin = self.users[ROLE_ADMIN]

        packed = type(
            "Packed",
            (),
            {
                "requester_id": owner.id,
            },
        )()
        self.assertTrue(access.can_view_requisition(owner, packed))
        self.assertFalse(access.can_view_requisition(other, packed))
        self.assertTrue(access.can_view_requisition(admin, packed))
        self.assertTrue(
            access.can_view_requisition(self.users[ROLE_PROCUREMENT], packed)
        )
        self.assertFalse(
            access.can_view_requisition(self.users[ROLE_FINANCE], packed)
        )
        self.assertFalse(
            access.can_view_requisition(self.users[ROLE_STOCKROOM], packed)
        )
