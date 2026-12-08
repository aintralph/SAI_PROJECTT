from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse

from apps.catalog.models import Material
from apps.identity.models import Site, Tenant
from apps.requisitions.models import Requisition, RequisitionLine
from apps.requisitions.services import return_requisition, submit_requisition
from apps.workflow.models import WorkflowTask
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
        self.other_requestor = self.make_user("requestor2", ROLE_REQUESTOR)
        self.odm = self.make_user("odm", ROLE_ODM)
        self.procurement = self.make_user("procurement", ROLE_PROCUREMENT)
        self.site_lead = self.make_user("sitelead", ROLE_SITE_LEAD)
        self.strategic_lead = self.make_user("strategiclead", ROLE_STRATEGIC_LEAD)
        self.stockroom = self.make_user("store", ROLE_STOCKROOM)
        self.stockroom_lead = self.make_user("stockroomlead", ROLE_STOCKROOM_LEAD)
        self.invoice_coord = self.make_user("invoicecoord", ROLE_INVOICE_INTAKE)
        self.finance = self.make_user("finance", ROLE_FINANCE)
        self.staff_no_role = self.make_user(
            "staffnorole", None, is_staff=True
        )
        self.admin = self.make_user("admin", ROLE_ADMIN, is_staff=True)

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
        if role:
            user.groups.add(Group.objects.get_or_create(name=role)[0])
        return user

    def test_sidebar_shows_requisitions_to_scoped_and_readonly_roles(self):
        allowed = [
            self.requestor,
            self.odm,
            self.site_lead,
            self.strategic_lead,
            self.stockroom,
            self.stockroom_lead,
            self.admin,
        ]
        denied = [
            self.procurement,
            self.invoice_coord,
            self.finance,
            self.staff_no_role,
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

    def test_requisition_list_access_matrix(self):
        for user in [
            self.requestor,
            self.odm,
            self.procurement,
            self.site_lead,
            self.strategic_lead,
            self.stockroom,
            self.stockroom_lead,
            self.admin,
        ]:
            self.client.force_login(user)
            self.assertEqual(
                self.client.get(reverse("requisitions:list")).status_code, 200
            )

        for user in [self.invoice_coord, self.finance, self.staff_no_role]:
            self.client.force_login(user)
            self.assertEqual(
                self.client.get(reverse("requisitions:list")).status_code, 403
            )

    def test_requisition_list_is_scoped_to_requester(self):
        self.client.force_login(self.requestor)
        response = self.client.get(reverse("requisitions:list"))
        self.assertContains(response, self.requisition.reference)
        self.assertNotContains(response, self.stockroom_requisition.reference)

        self.client.force_login(self.other_requestor)
        response = self.client.get(reverse("requisitions:list"))
        self.assertNotContains(response, self.requisition.reference)

        self.client.force_login(self.admin)
        response = self.client.get(reverse("requisitions:list"))
        self.assertContains(response, self.requisition.reference)
        self.assertContains(response, self.stockroom_requisition.reference)

    def test_requisition_create_restricted_to_requestor(self):
        create_url = reverse("requisitions:create")
        spec_url = reverse("requisitions:api_spec_draft")
        just_url = reverse("requisitions:api_justification_draft")

        self.client.force_login(self.requestor)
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
            self.admin,
            self.staff_no_role,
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

    def test_new_requisition_button_hidden_for_odm_and_staff_without_role(self):
        create_href = f'href="{reverse("requisitions:create")}"'
        self.client.force_login(self.odm)
        dash = self.client.get(reverse("dashboard:home"))
        req_list = self.client.get(reverse("requisitions:list"))
        self.assertNotContains(dash, create_href)
        self.assertNotContains(req_list, create_href)

        self.client.force_login(self.staff_no_role)
        dash = self.client.get(reverse("dashboard:home"))
        self.assertNotContains(dash, create_href)

        self.client.force_login(self.requestor)
        dash_req = self.client.get(reverse("dashboard:home"))
        req_list_req = self.client.get(reverse("requisitions:list"))
        self.assertContains(dash_req, create_href)
        self.assertContains(req_list_req, create_href)
        self.assertNotContains(
            dash_req, f'<div class="topbar-right">\n        \n          <a class="btn btn-ghost" {create_href}>New requisition</a>'
        )
        self.assertIn(
            f'<div class="actions">\n      <a class="btn" {create_href}>New requisition</a>',
            req_list_req.content.decode(),
        )
        topbar_html = req_list_req.content.decode().split("</header>")[0]
        self.assertNotIn(create_href, topbar_html)
        dash_topbar_html = dash_req.content.decode().split("</header>")[0]
        self.assertNotIn(create_href, dash_topbar_html)

    def test_requisition_detail_scoped_to_requester(self):
        detail_url = self.requisition.get_absolute_url()
        for user in [
            self.requestor,
            self.odm,
            self.procurement,
            self.site_lead,
            self.strategic_lead,
            self.admin,
        ]:
            self.client.force_login(user)
            self.assertEqual(self.client.get(detail_url).status_code, 200)

        for user in [
            self.other_requestor,
            self.stockroom,
            self.stockroom_lead,
            self.invoice_coord,
            self.finance,
            self.staff_no_role,
        ]:
            self.client.force_login(user)
            self.assertEqual(self.client.get(detail_url).status_code, 403)

        self.client.force_login(self.stockroom_lead)
        self.assertEqual(
            self.client.get(
                self.stockroom_requisition.get_absolute_url()
            ).status_code,
            200,
        )

    def test_readonly_roles_get_no_requisition_actions(self):
        self.requisition.status = Requisition.Status.SUBMITTED
        self.requisition.save(update_fields=["status"])
        for user in [self.procurement, self.site_lead, self.strategic_lead]:
            self.client.force_login(user)
            response = self.client.get(self.requisition.get_absolute_url())
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.context["can_approve"])
            self.assertFalse(response.context["can_edit"])
            self.assertFalse(response.context["can_submit"])
            self.assertFalse(response.context["can_cancel"])

        self.client.force_login(self.odm)
        response = self.client.get(self.requisition.get_absolute_url())
        self.assertTrue(response.context["can_approve"])

    def test_returned_correction_task_targets_requestor(self):
        submit_requisition(self.requisition, self.requestor, "Please review")
        return_requisition(self.requisition, self.odm, "Fix the specification")
        task = WorkflowTask.objects.get(
            entity_type="requisition",
            entity_id=str(self.requisition.id),
            task_type="requisition_correction",
        )
        self.assertEqual(task.owner, self.requestor)

    def test_odm_sees_only_open_and_hides_cancelled_in_requisition_list(self):
        cancelled = Requisition.objects.create(
            tenant=self.tenant,
            requester=self.requestor,
            justification="Cancelled PR",
            status=Requisition.Status.CANCELLED,
        )
        submit_requisition(self.requisition, self.requestor, "Ready for review")

        self.client.force_login(self.odm)
        odm_response = self.client.get(reverse("requisitions:list"))
        self.assertEqual(odm_response.status_code, 200)
        self.assertContains(odm_response, self.requisition.reference)
        self.assertNotContains(odm_response, cancelled.reference)
        self.assertNotContains(odm_response, self.stockroom_requisition.reference)
        self.assertContains(odm_response, '<span class="badge badge-neutral">\n                \n                  Open', html=True)
        self.assertContains(odm_response, '<option value="submitted">Open</option>', html=True)
        self.assertNotContains(odm_response, '<option value="cancelled">Cancelled</option>', html=True)

        self.client.force_login(self.requestor)
        req_response = self.client.get(reverse("requisitions:list"))
        self.assertEqual(req_response.status_code, 200)
        self.assertContains(req_response, cancelled.reference)
        self.assertContains(req_response, '<span class="badge badge-neutral">Submitted</span>', html=True)
        self.assertContains(req_response, '<option value="submitted">Submitted</option>', html=True)

    def test_requisition_list_uses_action_button_instead_of_reference_link(self):
        submit_requisition(self.requisition, self.requestor, "Ready for review")

        self.client.force_login(self.requestor)
        req_response = self.client.get(reverse("requisitions:list"))
        self.assertContains(req_response, "<th>Action</th>", html=True)
        self.assertContains(
            req_response,
            f'<span class="mono">{self.requisition.reference}</span>',
            html=True,
        )
        self.assertContains(
            req_response,
            f'<a class="btn btn-sm" href="{self.requisition.get_absolute_url()}">View</a>',
            html=True,
        )

        self.client.force_login(self.odm)
        odm_response = self.client.get(reverse("requisitions:list"))
        self.assertContains(
            odm_response,
            f'<a class="btn btn-sm" href="{self.requisition.get_absolute_url()}">Review</a>',
            html=True,
        )

    def test_requisition_detail_strips_trailing_zeros_from_numbers(self):
        from common.templatetags.formatting import clean_number, peso

        self.assertEqual(clean_number(Decimal("2.0000")), "2")
        self.assertEqual(clean_number(Decimal("2.5000")), "2.5")
        self.assertEqual(clean_number(Decimal("500.00000000")), "500")
        self.assertEqual(clean_number(Decimal("0.0000")), "0")
        self.assertEqual(peso(Decimal("250.0000")), "₱250")
        self.assertEqual(peso(Decimal("-50.5000")), "-₱50.5")

        self.client.force_login(self.requestor)
        response = self.client.get(self.requisition.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<td>2 pc</td>", html=True)
        self.assertContains(response, "<td>₱100</td>", html=True)
        self.assertContains(response, "<td>₱200</td>", html=True)
        self.assertContains(response, "<th>₱200</th>", html=True)
        self.assertNotContains(response, "2.0000")
        self.assertNotContains(response, "100.0000")
        self.assertNotContains(response, "200.00000000")
