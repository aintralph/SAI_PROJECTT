import json
from datetime import date
from decimal import Decimal
from unittest.mock import patch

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
        allowed = [self.requestor, self.odm]
        denied = [
            self.procurement, self.site_lead, self.strategic_lead, self.admin,
            self.stockroom, self.stockroom_lead, self.invoice_coord, self.finance, self.staff_no_role,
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
            self.admin,
            self.stockroom_lead,
        ]:
            self.client.force_login(user)
            self.assertEqual(
                self.client.get(reverse("requisitions:list")).status_code, 200
            )

        for user in [self.stockroom, self.invoice_coord, self.finance, self.staff_no_role]:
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

    def _urgent_create_data(self):
        return {
            "urgency": "yes",
            "needed_by": "2099-01-01",
            "justification": "Synthetic urgent requirement",
            "lines-TOTAL_FORMS": "1",
            "lines-INITIAL_FORMS": "0",
            "lines-0-item_type": "standard",
            "lines-0-material": str(self.material.pk),
            "lines-0-quantity": "1",
            "lines-0-unit": "pc",
            "lines-0-estimated_unit_price": "0",
        }

    def test_saving_an_urgent_draft_requires_a_separate_explicit_submission(self):
        self.client.force_login(self.requestor)
        create_url = reverse("requisitions:create")
        self.assertContains(self.client.get(create_url), "Urgency changes priority only.")
        response = self.client.post(create_url, {**self._urgent_create_data(), "save_action": "draft"})
        urgent = Requisition.objects.get(justification="Synthetic urgent requirement")
        self.assertRedirects(response, urgent.get_absolute_url())
        self.assertEqual(urgent.status, Requisition.Status.DRAFT)
        self.assertTrue(urgent.is_urgent)
        self.assertIsNone(urgent.submitted_at)
        self.assertFalse(urgent.events.filter(action="submitted").exists())
        tasks = WorkflowTask.objects.filter(
            tenant=self.tenant, entity_type="requisition", entity_id=str(urgent.pk),
        )
        self.assertFalse(tasks.exists())

        response = self.client.post(
            reverse("requisitions:action", args=[urgent.public_id]), {"action": "submit"}, follow=True,
        )
        self.assertContains(response, "ODM approval is required before sourcing.")
        urgent.refresh_from_db()
        self.assertEqual(urgent.status, Requisition.Status.SUBMITTED)
        self.assertEqual(tasks.get().priority, WorkflowTask.Priority.URGENT)

    def test_urgent_create_form_save_and_submit_enters_odm_review(self):
        self.client.force_login(self.requestor)
        response = self.client.post(
            reverse("requisitions:create"),
            {**self._urgent_create_data(), "save_action": "submit"},
            follow=True,
        )
        urgent = Requisition.objects.get(justification="Synthetic urgent requirement")

        self.assertRedirects(response, urgent.get_absolute_url())
        self.assertContains(response, "submitted to ODM for urgent review")
        self.assertEqual(urgent.requester, self.requestor)
        self.assertEqual(urgent.status, Requisition.Status.SUBMITTED)
        self.assertTrue(urgent.is_urgent)
        self.assertFalse(urgent.approval_bypassed)
        self.assertIsNotNone(urgent.submitted_at)
        self.assertEqual(urgent.events.get(action="submitted").actor, self.requestor)
        task = WorkflowTask.objects.get(
            tenant=self.tenant, entity_type="requisition", entity_id=str(urgent.pk),
        )
        self.assertEqual(task.task_type, "requisition_review")
        self.assertEqual(task.role_name, "procurement-odm")
        self.assertEqual(task.priority, WorkflowTask.Priority.URGENT)
        self.assertEqual(task.status, WorkflowTask.Status.OPEN)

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

    @patch("common.ai.get_provider")
    def test_requisition_ai_reports_repeat_format_failure_without_provider_text(self, get_provider):
        from common.ai import AIResponseFormatError

        self.client.force_login(self.requestor)
        provider = get_provider.return_value
        provider.complete.side_effect = AIResponseFormatError("Provider-only diagnostic")
        for route in ("api_spec_draft", "api_justification_draft"):
            with self.subTest(route=route):
                with self.assertLogs("apps.requisitions.views", level="WARNING") as logs:
                    response = self.client.post(
                        reverse(f"requisitions:{route}"),
                        {"current": "Confirm the seal"},
                        content_type="application/json",
                    )
                self.assertContains(response, "Your text is still here.", status_code=502)
                self.assertNotContains(response, "Provider-only diagnostic", status_code=502)
                self.assertIn("reason=response_format", logs.output[0])
                self.assertIn(f"request_id={response.headers['X-Request-ID']}", logs.output[0])
                self.assertNotIn("Provider-only diagnostic", logs.output[0])
                self.assertNotIn("Confirm the seal", logs.output[0])
        self.assertEqual(provider.complete.call_count, 4)

    @patch("common.ai.get_provider")
    def test_urgent_justification_refinement_retries_a_response_without_usable_text(self, get_provider):
        self.client.force_login(self.requestor)
        provider = get_provider.return_value
        provider.name = "test"
        current = "Packing supplies running low."
        refined = "Cartons are needed to replenish packing supplies by 2026-12-15."
        for incomplete in ({"text": refined}, {"justification": " "}):
            with self.subTest(incomplete=incomplete):
                provider.complete.reset_mock()
                provider.complete.side_effect = [
                    (incomplete, 100),
                    ({"justification": refined}, 100),
                ]
                response = self.client.post(
                    reverse("requisitions:api_justification_draft"),
                    {
                        "current": current,
                        "urgency": "yes",
                        "needed_by": "2026-12-15",
                        "lines": [{"item": "Cartons", "quantity": "10.0000", "unit": "pc"}],
                    },
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["justification"], refined)
                first, retry = [call.args for call in provider.complete.call_args_list]
                self.assertEqual(first[1], retry[1])
                self.assertIn('nonempty JSON string under the key "justification"', retry[0])
                self.assertEqual(
                    json.loads(retry[1].split("\n\n", 1)[1]),
                    {
                        "existing_justification": current,
                        "needed_by": "2026-12-15",
                        "lines": [{"item": "Cartons", "quantity": "10", "unit": "pc"}],
                    },
                )

    @patch("apps.requisitions.spec_ai.complete_json")
    def test_specification_ai_uses_item_context_to_complete_short_text(self, complete):
        self.client.force_login(self.requestor)
        url = reverse("requisitions:api_spec_draft")
        complete.return_value = (
            {
                "specification": "Premium-grade bearing assembly.",
                "details_to_confirm": ["applicable grade or standard", "bearing type and fit dimensions"],
            },
            "test",
        )
        response = self.client.post(
            url,
            {"current": "premium grade", "name": "Bearing assembly", "code": "MAT-001"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["specification"],
            "Premium-grade bearing assembly.\n\n"
            "Confirm applicable grade or standard, bearing type and fit dimensions.",
        )
        system, payload = complete.call_args.args
        self.assertIn("minimum detail needed", system)
        self.assertEqual(
            json.loads(payload),
            {
                "existing_specification": "premium grade",
                "item": {"item_name": "Bearing assembly", "item_code": "MAT-001"},
            },
        )

        current = "sealed bearing, bore 25.0000 mm and tolerance ±0.01 mm"
        refined = "Sealed bearing with a 25.0000 mm bore and ±0.01 mm tolerance."
        complete.return_value = ({"specification": refined, "details_to_confirm": []}, "test")

        response = self.client.post(
            url,
            {"current": current, "name": "Bearing assembly", "estimated_unit_price": "100"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["specification"], refined)
        _, payload = complete.call_args.args
        self.assertEqual(
            json.loads(payload),
            {"existing_specification": current, "item": {"item_name": "Bearing assembly"}},
        )

        response = self.client.post(
            url, {"current": current}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            url,
            {"current": " ", "name": "Bearing assembly", "code": "MAT-001"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        system, prompt = complete.call_args.args
        self.assertIn("short square-bracket placeholder", system)
        self.assertEqual(json.loads(prompt.split("\n\n", 1)[1])["item_code"], "MAT-001")

    @patch("apps.requisitions.spec_ai.complete_json")
    def test_specification_and_urgency_ai_can_draft_before_an_item_is_selected(self, complete):
        self.client.force_login(self.requestor)
        complete.return_value = (
            {"specification": "[Item or material] with [required specification]."}, "test"
        )
        specification = self.client.post(
            reverse("requisitions:api_spec_draft"), {}, content_type="application/json"
        )
        self.assertEqual(specification.status_code, 200)
        self.assertIn("[Item or material]", specification.json()["specification"])
        _, prompt = complete.call_args.args
        self.assertEqual(json.loads(prompt.split("\n\n", 1)[1])["item_name"], "")

        complete.return_value = (
            {"justification": "Needed by 2026-12-15 for [business need]."}, "test"
        )
        justification = self.client.post(
            reverse("requisitions:api_justification_draft"),
            {"urgency": "yes", "needed_by": "2026-12-15"},
            content_type="application/json",
        )
        self.assertEqual(justification.status_code, 200)
        self.assertIn("[business need]", justification.json()["justification"])
        _, prompt = complete.call_args.args
        self.assertEqual(
            json.loads(prompt.split("\n\n", 1)[1]),
            {"lines": [], "urgency": "urgent", "needed_by": "2026-12-15"},
        )

    @patch("apps.requisitions.spec_ai.complete_json")
    def test_urgency_ai_refines_typed_justification_without_items(self, complete):
        self.client.force_login(self.requestor)
        current = "Line 4 downtime started today."
        complete.return_value = ({"justification": "Line 4 stopped operating today."}, "test")
        response = self.client.post(
            reverse("requisitions:api_justification_draft"),
            {"current": current},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        _, prompt = complete.call_args.args
        self.assertEqual(
            json.loads(prompt.split("\n\n", 1)[1]),
            {"existing_justification": current},
        )

        complete.return_value = (
            {
                "justification": "Bearings are needed to repair Line 4.",
                "details_to_confirm": ["when Line 4 must restart"],
            },
            "test",
        )
        response = self.client.post(
            reverse("requisitions:api_justification_draft"),
            {"current": "Line 4 repair", "lines": [{"item": "Bearings"}], "needed_by": "2026-12-15"},
            content_type="application/json",
        )
        self.assertEqual(
            response.json()["justification"],
            "Bearings are needed to repair Line 4.\n\nConfirm when Line 4 must restart.",
        )
        _, prompt = complete.call_args.args
        self.assertEqual(
            json.loads(prompt.split("\n\n", 1)[1]),
            {
                "existing_justification": "Line 4 repair",
                "lines": [{"item": "Bearings"}],
                "needed_by": "2026-12-15",
            },
        )

    @patch("apps.requisitions.spec_ai.complete_json")
    def test_requestor_ai_uses_selected_catalog_details_and_entered_line_values(self, complete):
        self.client.force_login(self.requestor)
        self.material.description = "Sealed bearing assembly with a 25 mm bore."
        self.material.save(update_fields=["description"])
        line = {
            "material_id": str(self.material.pk),
            "name": "Stale item label",
            "unit": "kg",
            "quantity": "2.5000",
            "specification": "Nitrile seals",
        }
        complete.return_value = ({"specification": self.material.description}, "test")
        response = self.client.post(
            reverse("requisitions:api_spec_draft"), line, content_type="application/json"
        )
        self.assertEqual(response.json()["specification"], self.material.description)
        _, prompt = complete.call_args.args
        self.assertEqual(
            json.loads(prompt.split("\n\n", 1)[1]),
            {
                "item_name": self.material.name,
                "item_code": self.material.code,
                "requester_description": "",
                "catalog_description": self.material.description,
                "item_type": "standard",
                "quantity": "2.5",
                "unit": "pc",
            },
        )

        complete.return_value = ({"justification": "Needed by 2026-12-15."}, "test")
        for current in ["", "Repair Line 4"]:
            response = self.client.post(
                reverse("requisitions:api_justification_draft"),
                {"lines": [{**line, "quantity": "25e-1"}], "needed_by": "2026-12-15", "current": current},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)
            _, prompt = complete.call_args.args
            context = json.loads(prompt.split("\n\n", 1)[1])
            self.assertEqual(context["needed_by"], "2026-12-15")
            self.assertEqual(context.get("existing_justification", ""), current)
            self.assertEqual(
                context["lines"],
                [{
                    "item": str(self.material),
                    "quantity": "2.5",
                    "unit": "pc",
                    "specification": "Nitrile seals",
                    "catalog_description": self.material.description,
                }],
            )

    @patch("apps.requisitions.spec_ai.complete_json")
    def test_requestor_ai_rejects_catalog_ids_outside_the_requestors_tenant(self, complete):
        self.client.force_login(self.requestor)
        other_tenant = Tenant.objects.create(code="other", name="Other tenant")
        material = Material.objects.create(
            tenant=other_tenant, code="MAT-001", name="Other tenant material"
        )
        line = {"material_id": str(material.pk)}
        for endpoint, payload in [
            ("api_spec_draft", line), ("api_justification_draft", {"lines": [line]}),
        ]:
            response = self.client.post(
                reverse(f"requisitions:{endpoint}"), payload, content_type="application/json"
            )
            self.assertEqual(response.status_code, 400)
        complete.assert_not_called()

    @patch("common.writing_ai.complete_json")
    def test_shared_ai_writing_drafts_then_refines_in_the_workspace(self, complete):
        url = reverse("ai_writing_assist")
        self.assertEqual(
            self.client.post(url, {}, content_type="application/json").status_code, 302
        )
        self.client.force_login(self.requestor)
        self.assertContains(self.client.get(reverse("requisitions:create")), url)

        complete.return_value = ({"text": "Record [observed condition]."}, "test")
        draft = self.client.post(
            url, {"field": "Inspection note", "max_length": 255},
            content_type="application/json",
        )
        self.assertEqual(draft.json(), {"text": "Record [observed condition]."})
        system, payload = complete.call_args.args
        self.assertIn("short square-bracket placeholder", system)
        self.assertEqual(
            json.loads(payload), {"field": "Inspection note", "max_characters": 255}
        )

        complete.return_value = (
            {"text": "Bearing assembly at Main stockroom. Condition: [observed condition]."},
            "test",
        )
        draft = self.client.post(
            url,
            {
                "field": "Delivery line notes",
                "context": {
                    "material": "Bearing assembly",
                    "warehouse": "Main stockroom",
                    "received": "2.5",
                    "unit": "pc",
                    "private_note": "not needed",
                },
            },
            content_type="application/json",
        )
        self.assertEqual(draft.status_code, 200)
        self.assertIn("Bearing assembly", draft.json()["text"])
        self.assertEqual(
            json.loads(complete.call_args.args[1]),
            {
                "field": "Delivery line notes",
                "form_context": {
                    "material": "Bearing assembly",
                    "warehouse": "Main stockroom",
                    "received": "2.5",
                    "unit": "pc",
                },
            },
        )

        current = "2 pcs missing from PO-127 on 2026-12-09"
        refined = "2 pcs from PO-127 were missing on 2026-12-09."
        complete.return_value = (
            {"text": refined, "details_to_confirm": ["affected item"]}, "test"
        )
        response = self.client.post(
            url,
            {
                "field": "Inspection note",
                "current": current,
                "context": {"warehouse": "Main stockroom", "private_note": "not needed"},
            },
            content_type="application/json",
        )
        self.assertEqual(response.json(), {"text": refined + "\n\nConfirm affected item."})
        self.assertEqual(
            json.loads(complete.call_args.args[1]),
            {
                "field": "Inspection note",
                "existing_text": current,
                "form_context": {"warehouse": "Main stockroom"},
            },
        )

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

    def test_odm_sees_recent_requisitions_in_all_statuses(self):
        self.stockroom_requisition.status = Requisition.Status.URGENT
        self.stockroom_requisition.is_urgent = True
        self.stockroom_requisition.save(update_fields=["status", "is_urgent"])
        cancelled = Requisition.objects.create(
            tenant=self.tenant,
            requester=self.requestor,
            justification="Cancelled PR",
            status=Requisition.Status.CANCELLED,
        )
        approved = Requisition.objects.create(
            tenant=self.tenant,
            requester=self.other_requestor,
            status=Requisition.Status.APPROVED,
        )
        submit_requisition(self.requisition, self.requestor, "Ready for review")

        self.client.force_login(self.odm)
        expected = [approved, cancelled, self.stockroom_requisition, self.requisition]
        columns = (
            '<tr><th scope="col">Reference</th><th scope="col">Requester</th>'
            '<th scope="col">Created</th><th scope="col">Status</th></tr>'
        )
        for endpoint, context_key in [
            ("requisitions:list", "requisitions"), ("dashboard:home", "recent"),
        ]:
            response = self.client.get(reverse(endpoint))
            self.assertEqual(list(response.context[context_key]), expected)
            self.assertContains(response, columns, html=True)
            self.assertNotContains(response, "<th>Action</th>", html=True)
            self.assertContains(response, '<span class="badge badge-neutral">Approved</span>', html=True)
            for requisition in expected:
                self.assertNotContains(response, f'href="{requisition.get_absolute_url()}"')

        dashboard = self.client.get(reverse("dashboard:home"))
        tasks_url = reverse("workflow:tasks")
        self.assertContains(dashboard, "PRs awaiting ODM review")
        self.assertContains(dashboard, f'<a class="kpi workspace-tile" href="{tasks_url}">')

        filtered = self.client.get(reverse("requisitions:list"), {"status": "approved"})
        self.assertEqual(filtered.context["requisitions"], [approved])
        self.assertContains(filtered, '<option value="approved" selected>Approved</option>', html=True)

        self.client.force_login(self.requestor)
        req_response = self.client.get(reverse("requisitions:list"))
        self.assertEqual(req_response.status_code, 200)
        self.assertContains(req_response, cancelled.reference)
        self.assertContains(req_response, '<span class="badge badge-neutral">Submitted</span>', html=True)
        self.assertContains(req_response, '<option value="submitted">Submitted</option>', html=True)

    def test_requestor_requisition_list_uses_action_button(self):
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
