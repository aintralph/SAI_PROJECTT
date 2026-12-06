from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.catalog.models import Material, Supplier
from apps.correspondence.ai.anonymizer import SupplierAnonymizer
from apps.correspondence.ai.gateway import (
    AnthropicProvider,
    HttpProvider,
    NullProvider,
    get_provider,
)
from apps.correspondence.ai.validator import validate_correspondence
from apps.correspondence.models import (
    AIGeneration,
    AIReview,
    Correspondence,
    SupplierAlias,
)
from apps.correspondence.services import (
    approve_correspondence,
    compose_correspondence,
    compose_for_requisition,
    review_correspondence,
    send_correspondence,
)
from apps.identity.models import Site, Tenant
from apps.integrations.models import OutboxEvent
from apps.requisitions.models import Requisition, RequisitionLine
from apps.requisitions.services import approve_requisition, submit_requisition
from apps.workflow.models import WorkflowTask

User = get_user_model()


class PlatformTestBase(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(code="test", name="Test Tenant")
        self.site = Site.objects.create(
            tenant=self.tenant, code="site", name="Test Site"
        )
        self.requestor = User.objects.create_user(
            username="requestor",
            password="test-pass",
            email="requestor@example.test",
            first_name="Test",
            last_name="Requestor",
        )
        self.requestor.profile.tenant = self.tenant
        self.requestor.profile.site = self.site
        self.requestor.profile.department = "Maintenance"
        self.requestor.profile.save()
        self.requestor.groups.add(Group.objects.get_or_create(name="requestor")[0])
        self.odm = User.objects.create_user(
            username="odm",
            password="test-pass",
            email="odm@example.test",
            is_staff=True,
        )
        self.odm.profile.tenant = self.tenant
        self.odm.profile.site = self.site
        self.odm.profile.save()
        self.odm.groups.add(
            Group.objects.get_or_create(name="procurement-odm")[0]
        )
        self.supplier = Supplier.objects.create(
            tenant=self.tenant,
            code="bidder-a",
            name="Confidential Bidder Incorporated",
            contact_name="Jane Bidder",
            contact_email="jane@bidder.example",
            contact_phone="+63 917 123 4567",
        )
        self.material = Material.objects.create(
            tenant=self.tenant,
            code="MAT-001",
            name="Bearing assembly",
            unit="pc",
        )
        self.requisition = Requisition.objects.create(
            tenant=self.tenant,
            requester=self.requestor,
            site=self.site,
            department="Maintenance",
            justification="Line maintenance",
            needed_by=date(2026, 12, 20),
        )
        RequisitionLine.objects.create(
            requisition=self.requisition,
            line_no=1,
            material=self.material,
            description="Bearing assembly",
            quantity=Decimal("2.0000"),
            unit="pc",
            estimated_unit_price=Decimal("150.0000"),
        )
        self.client = Client()


class ProviderSelectionTests(TestCase):
    @override_settings(
        AI_CORRESPONDENCE_ENABLED=True,
        AI_CORRESPONDENCE_PROVIDER="https://api.deepseek.com",
        AI_CORRESPONDENCE_ENDPOINT="https://api.deepseek.com/anthropic",
        AI_CORRESPONDENCE_API_KEY="test-key",
        AI_CORRESPONDENCE_MODEL="deepseek-flash",
    )
    def test_url_provider_with_anthropic_endpoint_selects_anthropic(self):
        provider = get_provider()
        self.assertIsInstance(provider, AnthropicProvider)
        self.assertTrue(provider.endpoint.endswith("/anthropic/v1/messages"))

    @override_settings(
        AI_CORRESPONDENCE_ENABLED=True,
        AI_CORRESPONDENCE_PROVIDER="http",
        AI_CORRESPONDENCE_ENDPOINT="https://api.deepseek.com",
        AI_CORRESPONDENCE_API_KEY="test-key",
        AI_CORRESPONDENCE_MODEL="deepseek-chat",
    )
    def test_openai_compatible_provider_appends_chat_completions(self):
        provider = get_provider()
        self.assertIsInstance(provider, HttpProvider)
        self.assertTrue(provider.endpoint.endswith("/chat/completions"))

    @override_settings(
        AI_CORRESPONDENCE_ENABLED=True,
        AI_CORRESPONDENCE_PROVIDER="anthropic",
        AI_CORRESPONDENCE_ENDPOINT="https://api.anthropic.com",
        AI_CORRESPONDENCE_API_KEY="test-key",
    )
    def test_explicit_anthropic_provider(self):
        provider = get_provider()
        self.assertIsInstance(provider, AnthropicProvider)
        self.assertTrue(provider.endpoint.endswith("/v1/messages"))

    @override_settings(
        AI_CORRESPONDENCE_ENABLED=True,
        AI_CORRESPONDENCE_PROVIDER="http",
        AI_CORRESPONDENCE_ENDPOINT="https://api.example.test",
        AI_CORRESPONDENCE_API_KEY="",
    )
    def test_missing_key_falls_back_to_null_provider(self):
        self.assertIsInstance(get_provider(), NullProvider)


class SupplierAnonymizationTests(PlatformTestBase):
    def test_identity_is_removed_but_reference_and_date_are_preserved(self):
        anonymizer = SupplierAnonymizer(self.tenant)
        text = (
            "Reference REQ-2026-ABC123 for Confidential Bidder Incorporated; "
            "contact Jane Bidder at jane@bidder.example or +63 917 123 4567 "
            "by 2026-12-20."
        )
        redacted, notes = anonymizer.redact(text, supplier=self.supplier)
        self.assertIn("REQ-2026-ABC123", redacted)
        self.assertIn("2026-12-20", redacted)
        self.assertIn("Supplier A", redacted)
        self.assertNotIn("Confidential Bidder", redacted)
        self.assertNotIn("Jane Bidder", redacted)
        self.assertNotIn("jane@bidder.example", redacted)
        self.assertNotIn("917 123 4567", redacted)
        self.assertTrue(notes)
        self.assertTrue(
            SupplierAlias.objects.filter(
                tenant=self.tenant, supplier=self.supplier, alias="Supplier A"
            ).exists()
        )

    def test_ai_compose_never_persists_supplier_identity(self):
        correspondence = compose_correspondence(
            tenant=self.tenant,
            actor=self.requestor,
            entity_type="requisition",
            entity_id=self.requisition.id,
            template_key="supplier_follow_up",
            facts={
                "reference": self.requisition.reference,
                "supplier_alias": "",
                "contact": self.supplier.contact_name,
                "note": "Please confirm.",
                "needed_by": "2026-12-20",
            },
            supplier=self.supplier,
        )
        self.assertNotIn("Confidential Bidder", correspondence.body)
        self.assertNotIn("jane@bidder.example", correspondence.body)
        self.assertNotIn("Confidential Bidder", str(correspondence.metadata))
        self.assertEqual(correspondence.metadata["supplier_alias"], "Supplier A")
        generation = correspondence.ai_generations.first()
        self.assertIsNotNone(generation)
        self.assertNotIn("Confidential Bidder", str(generation.context))


class CorrespondenceWorkflowTests(PlatformTestBase):
    def test_requisition_compose_creates_version_generation_and_review(self):
        correspondence = compose_for_requisition(
            requisition=self.requisition,
            actor=self.requestor,
            action="approved",
            note="Approved",
        )
        self.assertEqual(correspondence.status, Correspondence.Status.AI_DRAFTED)
        self.assertIn(self.requisition.reference, correspondence.body)
        self.assertEqual(correspondence.versions.count(), 1)
        self.assertEqual(
            AIGeneration.objects.filter(correspondence=correspondence).count(), 1
        )
        review = AIReview.objects.filter(
            correspondence_version=correspondence.latest_version
        ).first()
        self.assertIsNotNone(review)
        self.assertIn(review.verdict, {"pass", "warn"})

    def test_api_draft_review_approve_send(self):
        self.client.login(username="requestor", password="test-pass")
        response = self.client.post(
            reverse("correspondence:api_draft"),
            data={
                "entity_type": "requisition",
                "entity_id": str(self.requisition.public_id),
                "template_key": "requisition_approved",
                "tone": "professional",
                "channel": "email",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        payload = response.json()
        correspondence_id = payload["id"]
        self.assertIn(self.requisition.reference, payload["subject"])

        for name in ("review", "approve", "send"):
            response = self.client.post(
                reverse(f"correspondence:api_{name}"),
                data={"correspondence_id": correspondence_id},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200, response.content)
            payload = response.json()
        self.assertEqual(payload["status"], "sent")
        self.assertEqual(len(mail.outbox), 1)
        self.assertNotIn("Confidential Bidder", mail.outbox[0].body)

    def test_validator_blocks_supplier_identity_leak(self):
        verdict, issues = validate_correspondence(
            subject="Reference REQ-2026-ABC123",
            body="We spoke with Confidential Bidder Incorporated.",
            facts={"reference": "REQ-2026-ABC123"},
            forbidden_terms=["Confidential Bidder Incorporated"],
        )
        self.assertEqual(verdict, "fail")
        self.assertTrue(
            any(issue["code"] == "supplier_identity_leak" for issue in issues)
        )


class RequisitionWorkflowTests(PlatformTestBase):
    def test_submit_creates_task_and_approval_creates_correspondence(self):
        submit_requisition(self.requisition, self.requestor, "Please review")
        self.requisition.refresh_from_db()
        self.assertEqual(self.requisition.status, Requisition.Status.SUBMITTED)
        self.assertTrue(
            WorkflowTask.objects.filter(
                entity_type="requisition",
                entity_id=str(self.requisition.id),
                role_name="procurement-odm",
                status=WorkflowTask.Status.OPEN,
            ).exists()
        )
        approve_requisition(self.requisition, self.odm, "Approved")
        self.requisition.refresh_from_db()
        self.assertEqual(self.requisition.status, Requisition.Status.APPROVED)
        self.assertTrue(
            Correspondence.objects.filter(
                entity_type="requisition",
                entity_id=str(self.requisition.id),
            ).exists()
        )
        self.assertFalse(
            WorkflowTask.objects.filter(
                entity_type="requisition",
                entity_id=str(self.requisition.id),
                status=WorkflowTask.Status.OPEN,
            ).exists()
        )

    def test_non_owner_cannot_submit(self):
        other = User.objects.create_user(
            username="other", password="test-pass", email="other@example.test"
        )
        other.profile.tenant = self.tenant
        other.profile.site = self.site
        other.profile.save()
        self.client.login(username="other", password="test-pass")
        response = self.client.post(
            reverse("requisitions:action", args=[self.requisition.public_id]),
            {"action": "submit"},
        )
        self.assertEqual(response.status_code, 302)
        self.requisition.refresh_from_db()
        self.assertEqual(self.requisition.status, Requisition.Status.DRAFT)

    def test_requester_can_submit_and_get_detail(self):
        self.client.login(username="requestor", password="test-pass")
        response = self.client.post(
            reverse("requisitions:action", args=[self.requisition.public_id]),
            {"action": "submit", "note": "Please review"},
        )
        self.assertEqual(response.status_code, 302)
        self.requisition.refresh_from_db()
        self.assertEqual(self.requisition.status, Requisition.Status.SUBMITTED)
        detail = self.client.get(self.requisition.get_absolute_url())
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, self.requisition.reference)

    def test_create_requisition_form(self):
        self.client.login(username="requestor", password="test-pass")
        response = self.client.get(reverse("requisitions:create"))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("requisitions:create"),
            {
                "site": str(self.site.id),
                "department": "Maintenance",
                "priority": "normal",
                "needed_by": "2026-12-31",
                "justification": "Created through the form",
                "urgency": "no",
                "lines-TOTAL_FORMS": "1",
                "lines-INITIAL_FORMS": "0",
                "lines-MIN_NUM_FORMS": "1",
                "lines-MAX_NUM_FORMS": "1000",
                "lines-0-item_type": "standard",
                "lines-0-material": str(self.material.id),
                "lines-0-description": "Bearing assembly",
                "lines-0-quantity": "3",
                "lines-0-unit": "pc",
                "lines-0-estimated_unit_price": "99.50",
            },
        )
        self.assertEqual(response.status_code, 302)
        requisition = Requisition.objects.get(justification="Created through the form")
        self.assertEqual(requisition.lines.count(), 1)
        self.assertEqual(requisition.lines.first().quantity, Decimal("3.0000"))

    def test_create_non_standard_requisition_line(self):
        self.client.login(username="requestor", password="test-pass")
        response = self.client.post(
            reverse("requisitions:create"),
            {
                "site": str(self.site.id),
                "department": "Maintenance",
                "priority": "normal",
                "needed_by": "2026-12-31",
                "justification": "Non-standard request",
                "urgency": "no",
                "lines-TOTAL_FORMS": "1",
                "lines-INITIAL_FORMS": "0",
                "lines-MIN_NUM_FORMS": "1",
                "lines-MAX_NUM_FORMS": "1000",
                "lines-0-item_type": "non_standard",
                "lines-0-description": "Custom mounting bracket",
                "lines-0-specification": "Stainless steel, 4 mm",
                "lines-0-quantity": "1",
                "lines-0-unit": "set",
                "lines-0-estimated_unit_price": "500.00",
            },
        )
        self.assertEqual(response.status_code, 302)
        requisition = Requisition.objects.get(justification="Non-standard request")
        line = requisition.lines.get()
        self.assertEqual(line.item_type, RequisitionLine.ItemType.NON_STANDARD)
        self.assertEqual(line.description, "Custom mounting bracket")
        self.assertEqual(line.specification, "Stainless steel, 4 mm")
        self.assertEqual(line.unit, "set")
        self.assertIsNotNone(line.material)
        self.assertTrue(line.material.is_non_standard)
        self.assertEqual(line.material.name, "Custom mounting bracket")

    def test_multiple_lines_get_sequential_line_numbers(self):
        self.client.login(username="requestor", password="test-pass")
        response = self.client.post(
            reverse("requisitions:create"),
            {
                "site": str(self.site.id),
                "department": "Maintenance",
                "priority": "normal",
                "needed_by": "2026-12-31",
                "justification": "Multi-line request",
                "urgency": "no",
                "lines-TOTAL_FORMS": "2",
                "lines-INITIAL_FORMS": "0",
                "lines-MIN_NUM_FORMS": "1",
                "lines-MAX_NUM_FORMS": "1000",
                "lines-0-item_type": "standard",
                "lines-0-material": str(self.material.id),
                "lines-0-quantity": "2",
                "lines-0-unit": "pc",
                "lines-0-estimated_unit_price": "10.00",
                "lines-1-item_type": "non_standard",
                "lines-1-description": "Custom seal",
                "lines-1-quantity": "4",
                "lines-1-unit": "pc",
                "lines-1-estimated_unit_price": "25.00",
            },
        )
        self.assertEqual(response.status_code, 302)
        requisition = Requisition.objects.get(justification="Multi-line request")
        self.assertEqual(
            list(requisition.lines.values_list("line_no", flat=True)), [1, 2]
        )

    @override_settings(AI_CORRESPONDENCE_ASYNC=True)
    def test_async_correspondence_queued_and_processed(self):
        submit_requisition(self.requisition, self.requestor, "Please review")
        approve_requisition(self.requisition, self.odm, "Approved")
        self.assertFalse(
            Correspondence.objects.filter(
                entity_type="requisition",
                entity_id=str(self.requisition.id),
            ).exists()
        )
        event = OutboxEvent.objects.get(
            event_type="correspondence.requisition_action"
        )
        self.assertEqual(event.status, OutboxEvent.Status.PENDING)
        call_command("process_outbox", verbosity=0)
        event.refresh_from_db()
        self.assertEqual(event.status, OutboxEvent.Status.PUBLISHED)
        self.assertTrue(
            Correspondence.objects.filter(
                entity_type="requisition",
                entity_id=str(self.requisition.id),
            ).exists()
        )
