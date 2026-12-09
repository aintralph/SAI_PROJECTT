from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse

from apps.catalog.models import Material
from apps.identity.models import Site, Tenant
from apps.requisitions.models import Requisition, RequisitionLine
from apps.requisitions.services import submit_requisition
from common.permissions import ROLE_ODM, ROLE_REQUESTOR

User = get_user_model()


class TaskQueueTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(code="wf", name="Workflow Tenant")
        self.site = Site.objects.create(
            tenant=self.tenant, code="site", name="Test Site"
        )
        self.material = Material.objects.create(
            tenant=self.tenant,
            code="MAT-001",
            name="Bearing assembly",
            unit="pc",
        )
        self.requestor = self._make_user("wf_req", ROLE_REQUESTOR)
        self.odm = self._make_user("wf_odm", ROLE_ODM)
        self.requisition = Requisition.objects.create(
            tenant=self.tenant,
            requester=self.requestor,
            justification="Task queue review test",
            needed_by=date(2026, 12, 31),
        )
        RequisitionLine.objects.create(
            requisition=self.requisition,
            line_no=1,
            item_type=RequisitionLine.ItemType.STANDARD,
            material=self.material,
            description=self.material.name,
            quantity=Decimal("1"),
            unit="pc",
            estimated_unit_price=Decimal("100"),
        )
        submit_requisition(self.requisition, self.requestor, "Please review")
        self.client = Client()

    def _make_user(self, username, role):
        user = User.objects.create_user(
            username=username, password="test-pass", email=f"{username}@example.test"
        )
        user.profile.tenant = self.tenant
        user.profile.site = self.site
        user.profile.save()
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        return user

    def test_task_queue_renders_action_column_with_review_button(self):
        self.client.force_login(self.odm)
        response = self.client.get(reverse("workflow:tasks"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<th>Action</th>", html=True)
        self.assertNotContains(response, "<th>Status</th>", html=True)
        self.assertContains(
            response,
            f'<a class="btn btn-sm" href="{self.requisition.get_absolute_url()}">Review requisition</a>',
            html=True,
        )
        detail = self.client.get(self.requisition.get_absolute_url())
        self.assertContains(detail, 'name="action" value="approve"')

        approval = self.client.post(
            reverse("requisitions:action", args=[self.requisition.public_id]),
            {"action": "approve", "note": "Approved after review"},
        )
        self.assertRedirects(approval, self.requisition.get_absolute_url())
        self.requisition.refresh_from_db()
        self.assertEqual(self.requisition.status, Requisition.Status.APPROVED)
        tasks = self.client.get(reverse("workflow:tasks"))
        self.assertNotContains(tasks, self.requisition.reference)
