from html.parser import HTMLParser

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase
from django.urls import reverse

from apps.audit.models import AuditEvent
from apps.catalog.models import Supplier
from apps.identity.models import Tenant, UserProfile
from apps.workflow.models import WorkflowTask
from common.roles import ROLE_CODES


class Navigation(HTMLParser):
    def __init__(self, response):
        super().__init__()
        self.in_nav = False
        self.labels = []
        self.feed(response.content.decode())

    def handle_starttag(self, tag, attrs):
        if tag == "nav":
            self.in_nav = dict(attrs).get("aria-label") == "Primary navigation"

    def handle_endtag(self, tag):
        if tag == "nav":
            self.in_nav = False

    def handle_data(self, data):
        if self.in_nav and data.strip():
            self.labels.append(data.strip())


class WorkspaceLoginTests(TestCase):
    workspaces = {
        "system-administrator": (
            "Workspace administration", ["Audit trail", "Administration"], "Recent audit activity",
        ),
        "requestor": (
            "My requests", ["My tasks", "My requisitions", "Stock availability", "My stock issues"], "Recent requests",
        ),
        "procurement-odm": (
            "Requisition review", ["My tasks", "Requisitions"], "Recent requisitions",
        ),
        "procurement-specialist": (
            "Procurement workspace", ["My tasks", "Procurement"], "Requisitions ready to source",
        ),
        "procurement-site-lead": (
            "Purchase order endorsements", ["My tasks", "PO endorsements"], "Ready to endorse",
        ),
        "procurement-strategic-lead": (
            "Purchase order approvals", ["My tasks", "PO approvals"], "Awaiting confirmed authority",
        ),
        "stockroom": (
            "Stockroom operations", ["My tasks", "Receiving", "Stock issues", "Inventory"], "Pending inspection",
        ),
        "stockroom-lead": (
            "Stock balance overview", ["My tasks", "Stock balances", "Replenishment", "Stock issues"], "Browse balances",
        ),
        "invoice-intake-coordinator": (
            "Invoice intake", ["My tasks", "Invoice intake"], "Awaiting handoff",
        ),
        "finance": (
            "Finance review", ["My tasks", "Invoice review"], "Invoices to review",
        ),
    }

    @classmethod
    def setUpTestData(cls):
        cls.tenant = Tenant.objects.create(code="matrix", name="Workspace")
        cls.users = {}
        for role in ROLE_CODES:
            user = get_user_model().objects.create_user(
                role, password="test-pass", is_staff=(role == "system-administrator")
            )
            user.groups.add(Group.objects.get_or_create(name=role)[0])
            cls.users[role] = user

    def login(self, role):
        self.client.logout()
        response = self.client.post(reverse("identity:login"), {"username": role, "password": "test-pass"})
        self.assertRedirects(response, reverse("dashboard:home"), fetch_redirect_response=False)

    def test_all_logins_navigation_and_module_boundaries(self):
        self.assertEqual(set(ROLE_CODES), set(self.workspaces))
        buying_roles = {"procurement-specialist", "procurement-site-lead", "procurement-strategic-lead"}
        for role, (heading, tabs, main_panel) in self.workspaces.items():
            with self.subTest(role=role):
                self.login(role)
                dashboard = self.client.get(reverse("dashboard:home"))
                self.assertEqual(Navigation(dashboard).labels, ["Dashboard", *tabs, "History"])
                self.assertContains(dashboard, f"<h1>{heading}</h1>", html=True)
                self.assertContains(dashboard, main_panel)
                for other_role, (_, _, other_panel) in self.workspaces.items():
                    if other_role != role:
                        self.assertNotContains(dashboard, other_panel)
                self.assertEqual("New requisition" in dashboard.content.decode(), role == "requestor")
                for route, allowed in {
                    "workflow:tasks": True,
                    "requisitions:create": role == "requestor",
                    "requisitions:list": role in buying_roles | {"requestor", "procurement-odm", "system-administrator", "stockroom-lead"},
                    "receiving:my_deliveries": False,
                    "inventory:issue_create": role == "requestor",
                    "inventory:issue_list": role in {"stockroom", "stockroom-lead", "requestor"},
                    "receiving:home": role in buying_roles | {"stockroom", "system-administrator"},
                    "inventory:home": role in {"system-administrator", "requestor", "stockroom", "stockroom-lead", "procurement-specialist"},
                    "inventory:stock_request": role == "stockroom-lead",
                    "inventory:adjustment_create": False,
                    "inventory:replenishment_list": role == "stockroom-lead",
                    "sourcing:rfq_create": role == "procurement-specialist",
                    "sourcing:home": role in buying_roles | {"system-administrator"},
                    "purchasing:list": role in buying_roles | {"system-administrator"},
                    "invoicing:create": role == "invoice-intake-coordinator",
                    "invoicing:home": role in {"invoice-intake-coordinator", "finance", "system-administrator"},
                    "audit:list": role == "system-administrator",
                }.items():
                    with self.subTest(route=route):
                        self.assertEqual(self.client.get(reverse(route)).status_code, 200 if allowed else 403)
                self.assertEqual(self.client.get(reverse("admin:index")).status_code,
                                 200 if role == "system-administrator" else 302)

    def test_permission_drift_role_change_and_invalid_memberships(self):
        user = self.users["finance"]
        user.is_superuser = user.is_staff = True
        user.save()
        user.user_permissions.add(Permission.objects.get(codename="add_requisition"))
        self.login("finance")
        self.assertEqual(self.client.get(reverse("requisitions:create")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 302)
        user.groups.add(Group.objects.get(name="requestor"))
        self.assertEqual(Navigation(self.client.get(reverse("dashboard:home"))).labels, [])
        self.assertEqual(self.client.get(reverse("workflow:tasks")).status_code, 403)
        user.groups.set([Group.objects.get(name="requestor")])
        self.assertEqual(self.client.get(reverse("invoicing:home")).status_code, 403)
        self.assertEqual(self.client.get(reverse("requisitions:create")).status_code, 200)
        self.tenant.is_active = False
        self.tenant.save()
        self.assertEqual(self.client.get(reverse("requisitions:create")).status_code, 403)

    def test_history_is_personal_and_dashboard_limits_activity(self):
        requestor = self.users["requestor"]
        reviewer = self.users["procurement-odm"]
        for index in range(5):
            AuditEvent.objects.create(
                tenant=self.tenant, actor=requestor, action="test", summary=f"Request action {index}",
            )
        AuditEvent.objects.create(
            tenant=self.tenant, actor=reviewer, action="test", summary="ODM action",
        )
        other_tenant = Tenant.objects.create(code="other-log", name="Other workspace")
        AuditEvent.objects.create(tenant=other_tenant, action="test", summary="Outside workspace")

        self.login("requestor")
        dashboard = self.client.get(reverse("dashboard:home"))
        self.assertContains(dashboard, "Request action 4")
        self.assertNotContains(dashboard, "Request action 1")
        history = self.client.get(reverse("audit:history"))
        self.assertContains(history, "Request action 0")
        self.assertNotContains(history, "ODM action")

        self.login("system-administrator")
        history = self.client.get(reverse("audit:history"))
        self.assertContains(history, "Request action 0")
        self.assertContains(history, "ODM action")
        self.assertNotContains(history, "Outside workspace")

    def test_history_pager_returns_only_the_requested_page_fragment(self):
        requestor = self.users["requestor"]
        AuditEvent.objects.bulk_create([
            AuditEvent(tenant=self.tenant, actor=requestor, action="test", summary=f"Paged event {index:02d}")
            for index in range(31)
        ])
        AuditEvent.objects.create(
            tenant=self.tenant, actor=self.users["finance"], action="test", summary="Another user's event",
        )
        self.login("requestor")
        url = reverse("audit:history")
        headers = {"X-Requested-With": "XMLHttpRequest"}

        full_page = self.client.get(url, {"page": 2})
        self.assertContains(full_page, "My history")
        self.assertContains(full_page, "Page 2 of 2")
        self.assertIn("X-Requested-With", full_page.headers["Vary"])

        next_page = self.client.get(url, {"page": 2}, headers=headers)
        self.assertTemplateUsed(next_page, "audit/history_results.html")
        self.assertNotContains(next_page, "My history")
        self.assertNotContains(next_page, "Primary navigation")
        self.assertContains(next_page, "Page 2 of 2")
        self.assertContains(next_page, 'href="?page=1"')
        self.assertContains(next_page, "Paged event 00")
        self.assertNotContains(next_page, "Paged event 01")

        previous_page = self.client.get(url, {"page": 1}, headers=headers)
        self.assertContains(previous_page, "Page 1 of 2")
        self.assertContains(previous_page, 'href="?page=2"')
        self.assertContains(previous_page, "Paged event 01")
        self.assertNotContains(previous_page, "Paged event 00")
        self.assertNotContains(previous_page, "Another user's event")

    def test_admin_scope_and_misassigned_tasks(self):
        other = Tenant.objects.create(code="other", name="Other Workspace")
        other_user = get_user_model().objects.create_user("other-operator")
        UserProfile.objects.create(user=other_user, tenant=other)
        for tenant, name in [(self.tenant, "Local supplier"), (other, "Foreign supplier")]:
            Supplier.objects.create(tenant=tenant, name=name, code="a")
        self.login("system-administrator")
        listing = self.client.get(reverse("admin:catalog_supplier_changelist"))
        self.assertContains(listing, "Local supplier")
        self.assertNotContains(listing, "Foreign supplier")
        self.assertNotContains(listing, "Other Workspace")
        users = self.client.get(reverse("admin:auth_user_changelist"))
        self.assertContains(users, "requestor")
        self.assertNotContains(users, "other-operator")
        edit = self.client.get(
            reverse("admin:auth_user_change", args=[self.users["requestor"].pk])
        )
        self.assertContains(edit, 'name="groups"')
        for field in ("user_permissions", "is_staff", "is_superuser"):
            self.assertNotContains(edit, f'name="{field}"')
        foreign_user_page = self.client.get(
            reverse("admin:auth_user_change", args=[other_user.pk]), follow=True
        )
        self.assertNotContains(foreign_user_page, "other-operator")
        self.login("finance")
        for kind, tenant, title in [
            ("invoice_review", self.tenant, "Assigned review"),
            ("requisition_review", self.tenant, "Misassigned ODM review"),
            ("invoice_review", other, "Other tenant review"),
            ("payment_recording", self.tenant, "Undelegated payment"),
        ]:
            WorkflowTask.objects.create(tenant=tenant, role_name="finance", task_type=kind,
                                        entity_type="invoice", entity_id="0", title=title)
        tasks = self.client.get(reverse("workflow:tasks"))
        self.assertContains(tasks, "Assigned review")
        for title in ["Misassigned ODM review", "Other tenant review", "Undelegated payment"]:
            self.assertNotContains(tasks, title)

    def test_admin_role_changes_appear_in_workspace_history(self):
        operator = self.users["requestor"]
        self.login("system-administrator")
        response = self.client.post(
            reverse("admin:auth_user_change", args=[operator.pk]),
            {
                "username": operator.username,
                "is_active": "on",
                "groups": [Group.objects.get(name="finance").pk],
            },
        )
        self.assertEqual(response.status_code, 302)
        event = AuditEvent.objects.get(action="account.updated", entity_id=operator.username)
        self.assertEqual(event.after["roles"], ["finance"])
        self.assertContains(self.client.get(reverse("audit:history")), "Workspace account updated")
