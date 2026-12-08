from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse

from apps.catalog.models import Material
from apps.identity.models import Site, Tenant
from apps.requisitions.models import Requisition, RequisitionLine
from common.permissions import (
    ROLE_FINANCE,
    ROLE_INVOICE_INTAKE,
    ROLE_ODM,
    ROLE_PR_CREATOR,
    ROLE_PROCUREMENT,
    ROLE_REQUESTOR,
    ROLE_SITE_LEAD,
    ROLE_STOCKROOM,
    ROLE_STOCKROOM_LEAD,
    ROLE_STRATEGIC_LEAD,
)

User = get_user_model()


class RequisitionAccessTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(code="test", name="Test Tenant")
        self.site = Site.objects.create(
            tenant=self.tenant, code="site", name="Test Site"
        )
        self.material = Material.objects.create(
            tenant=self.tenant,
            code="MAT-001",
            name="Bearing assembly",
            unit="pc",
        )
        self.requestor = self.make_user("requestor", ROLE_REQUESTOR)
        self.pr_creator = self.make_user("prcreator", ROLE_PR_CREATOR)
        self.odm = self.make_user("odm", ROLE_ODM)
        self.procurement = self.make_user("procurement", ROLE_PROCUREMENT)
        self.site_lead = self.make_user("sitelead", ROLE_SITE_LEAD)
        self.strategic_lead = self.make_user("strategiclead", ROLE_STRATEGIC_LEAD)
        self.stockroom = self.make_user("store", ROLE_STOCKROOM)
        self.stockroom_lead = self.make_user("stockroomlead", ROLE_STOCKROOM_LEAD)
        self.invoice_coord = self.make_user("invoicecoord", ROLE_INVOICE_INTAKE)
        self.finance = self.make_user("finance", ROLE_FINANCE)
        self.admin = self.make_user("admin", "system-administrator", is_staff=True)

        self.requisition = Requisition.objects.create(
            tenant=self.tenant,
            requester=self.requestor,
            justification="Access control test",
            needed_by=date(2026, 12, 31),
        )
        RequisitionLine.objects.create(
            requisition=self.requisition,
            line_no=1,
            item_type=RequisitionLine.ItemType.STANDARD,
            material=self.material,
            description=self.material.name,
            quantity=Decimal("2"),
            unit="pc",
            estimated_unit_price=Decimal("100"),
        )
        self.stockroom_requisition = Requisition.objects.create(
            tenant=self.tenant,
            requester=self.stockroom_lead,
            justification="Replenish stock",
            needed_by=date(2026, 12, 31),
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
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        return user

    def test_sidebar_shows_requisitions_only_to_allowed_roles(self):
        allowed = [self.requestor, self.pr_creator, self.odm, self.admin]
        denied = [
            self.procurement,
            self.site_lead,
            self.strategic_lead,
            self.stockroom,
            self.stockroom_lead,
            self.invoice_coord,
            self.finance,
        ]
        nav_link = f'href="{reverse("requisitions:list")}"'
        for user in allowed:
            self.client.force_login(user)
            response = self.client.get(reverse("dashboard:home"))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, nav_link)
        for user in denied:
            self.client.force_login(user)
            response = self.client.get(reverse("dashboard:home"))
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, nav_link)

    def test_requisition_list_access_is_restricted(self):
        for user in [self.requestor, self.pr_creator, self.odm, self.admin]:
            self.client.force_login(user)
            response = self.client.get(reverse("requisitions:list"))
            self.assertEqual(response.status_code, 200)

        for user in [
            self.procurement,
            self.site_lead,
            self.strategic_lead,
            self.stockroom,
            self.stockroom_lead,
            self.invoice_coord,
            self.finance,
        ]:
            self.client.force_login(user)
            response = self.client.get(reverse("requisitions:list"))
            self.assertEqual(response.status_code, 403)

    def test_requisition_create_and_ai_endpoints_restricted_to_creators(self):
        create_url = reverse("requisitions:create")
        spec_url = reverse("requisitions:api_spec_draft")
        just_url = reverse("requisitions:api_justification_draft")

        for user in [self.requestor, self.pr_creator, self.admin]:
            self.client.force_login(user)
            self.assertEqual(self.client.get(create_url).status_code, 200)

        for user in [
            self.odm,
            self.procurement,
            self.site_lead,
            self.strategic_lead,
            self.stockroom,
            self.stockroom_lead,
            self.invoice_coord,
            self.finance,
        ]:
            self.client.force_login(user)
            self.assertEqual(self.client.get(create_url).status_code, 403)
            self.assertEqual(
                self.client.post(
                    spec_url, data="{}", content_type="application/json"
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    just_url, data="{}", content_type="application/json"
                ).status_code,
                403,
            )

    def test_new_requisition_button_hidden_for_odm(self):
        create_href = f'href="{reverse("requisitions:create")}"'
        self.client.force_login(self.odm)
        dash = self.client.get(reverse("dashboard:home"))
        req_list = self.client.get(reverse("requisitions:list"))
        self.assertNotContains(dash, create_href)
        self.assertNotContains(req_list, create_href)

        self.client.force_login(self.requestor)
        dash_req = self.client.get(reverse("dashboard:home"))
        req_list_req = self.client.get(reverse("requisitions:list"))
        self.assertContains(dash_req, create_href)
        self.assertContains(req_list_req, create_href)

    def test_requisition_detail_allows_procurement_and_own_requester_only(self):
        detail_url = self.requisition.get_absolute_url()
        for user in [
            self.requestor,
            self.pr_creator,
            self.odm,
            self.procurement,
            self.site_lead,
            self.strategic_lead,
            self.admin,
        ]:
            self.client.force_login(user)
            self.assertEqual(self.client.get(detail_url).status_code, 200)

        for user in [
            self.stockroom,
            self.stockroom_lead,
            self.invoice_coord,
            self.finance,
        ]:
            self.client.force_login(user)
            self.assertEqual(self.client.get(detail_url).status_code, 403)

        # Stockroom lead can still view their own stock urgency requisition.
        self.client.force_login(self.stockroom_lead)
        self.assertEqual(
            self.client.get(self.stockroom_requisition.get_absolute_url()).status_code,
            200,
        )
