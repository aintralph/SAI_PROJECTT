import json
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.audit.models import AuditEvent
from apps.catalog.models import Material, Supplier
from apps.identity.models import Site, Tenant
from apps.integrations.models import OutboxEvent
from apps.inventory.forms import StockUrgencyForm
from apps.inventory.models import ReplenishmentRequest, StockBalance, StockMovement, Warehouse
from apps.inventory.services import post_movement
from apps.purchasing.models import POApproval, PurchaseOrder
from apps.purchasing.services import approve_po, create_po_from_award, send_po
from apps.receiving.services import record_delivery
from apps.requisitions.forms import RequisitionForm
from apps.requisitions.models import Requisition, RequisitionLine
from apps.requisitions.services import (
    approve_requisition,
    create_stockroom_urgency_request,
    submit_requisition,
)
from apps.sourcing.models import Award, Quotation, QuotationLine, RFQ
from apps.sourcing.services import (
    award_quotation,
    create_rfq,
    record_quotation,
    record_rfq_outreach,
    update_rfq_criteria,
)
from apps.workflow.models import WorkflowTask
from common.ai import AIProviderError

User = get_user_model()


class SourcingFlowTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(code="test", name="Test Tenant")
        self.site = Site.objects.create(
            tenant=self.tenant, code="site", name="Test Site"
        )
        self.requester = self.make_user("requestor", "requestor", "Requester")
        self.odm = self.make_user("odm", "procurement-odm", "ODM")
        self.procurement = self.make_user(
            "procurement", "procurement-specialist", "Procurement Specialist"
        )
        self.site_lead = self.make_user(
            "sitelead", "procurement-site-lead", "Site Lead"
        )
        self.strategic_lead = self.make_user(
            "strategiclead", "procurement-strategic-lead", "Strategic Lead"
        )
        self.stockroom = self.make_user("store", "stockroom", "Stockroom")
        self.stockroom_lead = self.make_user(
            "stockroomlead", "stockroom-lead", "Stockroom Lead"
        )
        self.supplier = Supplier.objects.create(
            tenant=self.tenant,
            code="supplier-a",
            name="Supplier A",
            contact_email="supplier@example.test",
            payment_terms="30 days",
        )
        self.material = Material.objects.create(
            tenant=self.tenant,
            code="MAT-001",
            name="Bearing assembly",
            unit="pc",
        )
        self.requisition = Requisition.objects.create(
            tenant=self.tenant,
            requester=self.requester,
            justification="Sourcing test",
            needed_by=date(2026, 12, 31),
        )
        self.line = RequisitionLine.objects.create(
            requisition=self.requisition,
            line_no=1,
            item_type=RequisitionLine.ItemType.STANDARD,
            material=self.material,
            description=self.material.name,
            quantity=Decimal("4"),
            unit="pc",
            estimated_unit_price=Decimal("100"),
        )
        submit_requisition(self.requisition, self.requester, "Please review")
        approve_requisition(self.requisition, self.odm, "Approved")
        self.requisition.refresh_from_db()
        self.client = Client()

    def make_user(self, username, role, full_name):
        user = User.objects.create_user(
            username=username,
            password="test-pass",
            email=f"{username}@example.test",
            first_name=full_name,
        )
        user.profile.tenant = self.tenant
        user.profile.site = self.site
        user.profile.department = "Procurement"
        user.profile.save()
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        return user

    def _award(self, actor=None):
        actor = actor or self.procurement
        rfq = create_rfq(
            actor=actor, requisition=self.requisition, due_at=date(2026, 12, 20)
        )
        quotation = record_quotation(
            actor=actor,
            rfq=rfq,
            supplier=self.supplier,
            reference="Q-001",
            line_data={
                self.line.id: {
                    "unit_price": "95.50",
                    "lead_time_days": 7,
                    "is_compliant": True,
                }
            },
        )
        return award_quotation(
            actor=actor,
            rfq=rfq,
            quotation=quotation,
            rationale="Best value",
        )

    @override_settings(SAI_STRATEGIC_PO_LIMITS={"test": {"PHP": "100000"}})
    def test_service_flow_creates_po_and_approves_in_sequence(self):
        award, po = self._award()
        self.assertEqual(award.status, award.Status.AWARDED)
        self.assertEqual(po.status, PurchaseOrder.Status.PENDING_SITE_LEAD)
        self.assertEqual(po.total, Decimal("382.0000"))
        self.requisition.refresh_from_db()
        self.assertEqual(self.requisition.status, Requisition.Status.CONVERTED)
        self.assertEqual(po.approvals.count(), 2)

        po = approve_po(actor=self.site_lead, purchase_order=po, note="Site ok")
        self.assertEqual(po.status, PurchaseOrder.Status.PENDING_STRATEGIC_LEAD)
        po = approve_po(
            actor=self.strategic_lead, purchase_order=po, note="Strategic ok"
        )
        self.assertEqual(po.status, PurchaseOrder.Status.APPROVED)
        po = send_po(actor=self.procurement, purchase_order=po)
        self.assertEqual(po.status, PurchaseOrder.Status.SENT)

    def test_rfq_and_quotation_views_use_procurement_specialist(self):
        self.client.login(username="procurement", password="test-pass")
        self.assertEqual(self.client.get(reverse("sourcing:home")).status_code, 200)
        response = self.client.get(
            reverse("sourcing:rfq_create")
            + f"?requisition={self.requisition.public_id}"
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("sourcing:rfq_create"),
            {
                "requisition": str(self.requisition.pk),
                "due_at": "2026-12-20",
                "notes": "RFQ from view",
            },
        )
        self.assertEqual(response.status_code, 302)
        rfq = RFQ.objects.get()
        response = self.client.post(
            reverse("sourcing:quotation_create", args=[rfq.public_id]),
            {
                "supplier": str(self.supplier.pk),
                "reference": "Q-VIEW-1",
                "currency": "PHP",
                "valid_until": "2027-01-31",
                "notes": "View quotation",
                f"unit_price_{self.line.id}": "110",
                f"lead_time_days_{self.line.id}": "5",
                f"warranty_{self.line.id}": "12 months",
                f"notes_{self.line.id}": "",
            },
        )
        self.assertEqual(response.status_code, 302)
        quotation = Quotation.objects.get(reference="Q-VIEW-1")
        self.assertEqual(quotation.total_amount, Decimal("440.0000"))
        award_client = Client(enforce_csrf_checks=True)
        award_client.force_login(self.procurement)
        award_url = reverse("sourcing:award", args=[rfq.public_id])
        detail = award_client.get(rfq.get_absolute_url())
        self.assertEqual(detail.status_code, 200)
        award_form = detail.content.decode().partition(f'<form method="post" action="{award_url}"')[2]
        award_form = award_form.partition("</form>")[0]
        self.assertIn(f'name="quotation_id" value="{quotation.pk}"', award_form)
        token = award_form.partition('name="csrfmiddlewaretoken" value="')[2].partition('"')[0]
        self.assertTrue(token, "The award form must render its own CSRF input.")
        response = award_client.post(
            award_url,
            {"quotation_id": str(quotation.pk), "rationale": "View award", "csrfmiddlewaretoken": token},
        )
        self.assertEqual(response.status_code, 302)
        po = PurchaseOrder.objects.get()
        self.assertEqual(po.total, Decimal("440.0000"))
        self.assertEqual(
            self.client.get(po.get_absolute_url()).status_code, 200
        )

    def test_requestor_cannot_access_procurement_pages(self):
        self.client.login(username="requestor", password="test-pass")
        self.assertEqual(self.client.get(reverse("sourcing:home")).status_code, 403)
        self.assertEqual(self.client.get(reverse("purchasing:list")).status_code, 403)

    def test_rfq_creation_keeps_and_formats_the_full_multiline_rubric(self):
        self.client.force_login(self.procurement)
        url = reverse("sourcing:rfq_create")
        page = self.client.get(url)
        self.assertContains(page, '<textarea name="comparison_criteria"')
        self.assertIsNone(page.context["form"].fields["comparison_criteria"].max_length)

        criteria = (
            "## Evaluation criteria\n\n1. **Price (40%)** - Compare quote totals.\n"
            "2. **Technical compliance (25%)** - Verify the specification.\n\n"
            "- Use <em>supplier evidence</em> as supplied.\n\n"
            + "Verify the approved conditions against the full quotation. " * 20
            + "Final approval remarks."
        )
        self.assertGreater(len(criteria), 1000)
        response = self.client.post(
            url, {"requisition": self.requisition.pk, "comparison_criteria": criteria}
        )
        rfq = RFQ.objects.get(requisition=self.requisition)
        self.assertRedirects(response, rfq.get_absolute_url())
        self.assertEqual(rfq.comparison_criteria, criteria)
        detail = self.client.get(rfq.get_absolute_url())
        self.assertContains(detail, "<h4>Evaluation criteria</h4>", html=True)
        self.assertContains(
            detail, '<li value="1"><strong>Price (40%)</strong> - Compare quote totals.</li>', html=True
        )
        self.assertContains(detail, "<ul><li>Use &lt;em&gt;supplier evidence&lt;/em&gt; as supplied.</li></ul>")
        self.assertContains(detail, "Final approval remarks.")

    def test_open_rfq_criteria_can_be_restored_with_an_audit_record(self):
        legacy = (
            "**Comparison Criteria Approval** Evaluate supplier quotations:1.**Price (40%)** "
            "- Compare totals. 2. **Technical compliance (25%)** - Verify the specification. "
            "**Total Weight: 100%** **Approval Remarks:** All submitted quotatio"
        )
        rfq = create_rfq(actor=self.procurement, requisition=self.requisition, comparison_criteria=legacy)
        quotation = record_quotation(
            actor=self.procurement,
            rfq=rfq,
            supplier=self.supplier,
            reference="Q-CRITERIA",
            line_data={self.line.pk: {"unit_price": "100"}},
        )
        url = reverse("sourcing:rfq_edit_criteria", args=[rfq.public_id])
        self.client.force_login(self.site_lead)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"comparison_criteria": "Other criteria"}).status_code, 403)
        detail = self.client.get(rfq.get_absolute_url())
        self.assertContains(detail, "<strong>Comparison Criteria Approval</strong>", html=True)
        self.assertContains(detail, '<li value="1"><strong>Price (40%)</strong> - Compare totals.</li>', html=True)
        self.assertContains(detail, "<strong>Approval Remarks:</strong> All submitted quotatio")
        self.assertNotContains(detail, "Edit criteria")

        self.client.force_login(self.procurement)
        self.assertContains(self.client.get(rfq.get_absolute_url()), "Edit criteria")
        self.assertEqual(self.client.get(url).context["form"]["comparison_criteria"].value(), legacy)
        revised = "1. Compare the total price.\n2. Confirm the complete supplier terms."
        self.assertRedirects(self.client.post(url, {"comparison_criteria": revised}), rfq.get_absolute_url())
        rfq.refresh_from_db()
        self.assertEqual(rfq.comparison_criteria, revised)
        self.assertEqual(rfq.status, RFQ.Status.QUOTES_RECEIVED)
        self.client.post(url, {"comparison_criteria": revised})
        event = AuditEvent.objects.get(action="rfq.criteria_updated", entity_id=rfq.reference)
        self.assertEqual(event.before, {"comparison_criteria": legacy})
        self.assertEqual(event.after, {"comparison_criteria": revised})

        award_quotation(actor=self.procurement, rfq=rfq, quotation=quotation, rationale="Reviewed criteria")
        self.assertRedirects(
            self.client.post(url, {"comparison_criteria": "Changed after award"}), rfq.get_absolute_url()
        )
        rfq.refresh_from_db()
        self.assertEqual(rfq.comparison_criteria, revised)
        self.assertNotContains(self.client.get(rfq.get_absolute_url()), "Edit criteria")

    def test_quotation_entry_preserves_lines_and_requires_an_explicit_price(self):
        self.client.force_login(self.procurement)
        self.line.specification = "Sealed, 25 mm bore"
        self.line.save(update_fields=["specification"])
        second_line = RequisitionLine.objects.create(
            requisition=self.requisition,
            line_no=2,
            description="Oil",
            quantity=Decimal("0.5"),
            unit="L",
        )
        rfq = create_rfq(actor=self.procurement, requisition=self.requisition)
        url = reverse("sourcing:quotation_create", args=[rfq.public_id])

        page = self.client.get(url)
        self.assertContains(page, '<p class="muted">4 pc requested</p>', count=1, html=True)
        self.assertContains(page, "Sealed, 25 mm bore")
        self.assertContains(page, 'placeholder="e.g. ABC-QTN-2026-0148"')
        self.assertContains(page, 'aria-describedby="id_reference_helptext"')
        self.assertContains(page, "Copy the reference exactly as it appears on the supplier’s quote. Formats vary.")
        self.assertContains(page, 'placeholder="Supplier-stated warranty"')
        self.assertNotContains(page, "Meets specification")
        self.assertNotContains(page, 'name="is_compliant_')
        self.assertNotContains(page, "Line notes")
        self.assertNotContains(page, 'data-ai-writing="Warranty terms"')
        self.assertEqual(page.context["form"]["supplier"].value(), self.supplier.pk)
        self.assertIsNone(page.context["quotation_rows"][0]["form"]["unit_price"].value())

        first_price = f"unit_price_{self.line.pk}"
        second_price = f"unit_price_{second_line.pk}"
        data = {
            "supplier": str(self.supplier.pk),
            "reference": "Q-PRICING",
            "currency": "usd",
            "notes": "Supplier packaging confirmed",
            first_price: "",
            second_price: "0.0001",
            f"warranty_{self.line.pk}": "12 months",
        }
        invalid = self.client.post(url, data)
        first_form = invalid.context["quotation_rows"][0]["form"]
        second_form = invalid.context["quotation_rows"][1]["form"]
        self.assertIn("unit_price", first_form.errors)
        self.assertEqual(second_form["unit_price"].value(), "0.0001")
        self.assertContains(invalid, "12 months")
        self.assertContains(invalid, "Supplier packaging confirmed")
        self.assertFalse(Quotation.objects.exists())

        data[first_price] = "0"
        saved = self.client.post(url, data)
        self.assertRedirects(saved, rfq.get_absolute_url())
        quotation = Quotation.objects.get()
        self.assertEqual(quotation.currency, "USD")
        self.assertEqual(quotation.total_amount, Decimal("0.0001"))
        first_line = quotation.lines.get(requisition_line=self.line)
        self.assertEqual(first_line.unit_price, 0)
        self.assertEqual(first_line.warranty, "12 months")
        self.assertTrue(first_line.is_compliant)
        self.assertContains(self.client.get(rfq.get_absolute_url()), "USD 0.0001")

        duplicate = self.client.post(url, data)
        self.assertContains(duplicate, "This supplier quotation reference already exists.")
        self.assertContains(duplicate, "Supplier packaging confirmed")
        self.assertEqual(Quotation.objects.count(), 1)

    def test_rfq_comparison_displays_each_suppliers_material_terms(self):
        self.line.specification = "Sealed, 25 mm bore"
        self.line.save(update_fields=["specification"])
        bracket = RequisitionLine.objects.create(
            requisition=self.requisition,
            line_no=2,
            item_type=RequisitionLine.ItemType.NON_STANDARD,
            description="Mounting bracket",
            quantity=Decimal("2"),
            unit="pc",
            specification="304 stainless steel",
        )
        supplier_b = Supplier.objects.create(tenant=self.tenant, code="supplier-b", name="Supplier B")
        rfq = create_rfq(actor=self.procurement, requisition=self.requisition)
        quotation_a = record_quotation(
            actor=self.procurement,
            rfq=rfq,
            supplier=self.supplier,
            reference="Q-A",
            currency="USD",
            valid_until=date(2027, 1, 31),
            evidence_reference="QUOTE-DOC-A",
            notes="Freight is included",
            line_data={
                self.line.pk: {"unit_price": "95.50", "lead_time_days": 0, "warranty": "18 months"},
                bracket.pk: {
                    "unit_price": "17.25",
                    "warranty": "6 months",
                    "is_compliant": False,
                    "notes": "Offered in aluminum",
                },
            },
        )
        record_quotation(
            actor=self.procurement,
            rfq=rfq,
            supplier=supplier_b,
            reference="Q-B",
            line_data={
                self.line.pk: {"unit_price": "1100", "lead_time_days": 2, "warranty": "24 months"},
                bracket.pk: {"unit_price": "20", "warranty": "12"},
            },
        )

        self.client.force_login(self.procurement)
        response = self.client.get(rfq.get_absolute_url())
        self.assertContains(response, '<details class="quotation-offer"', count=2)
        html = response.content.decode()
        offer_a, offer_b = (
            html.split(f'data-ai-context-quotation="{reference}"', 1)[1].split("</details>", 1)[0]
            for reference in ("Q-A", "Q-B")
        )
        for value in (
            "Supplier A", "18 months", "6 months", "QUOTE-DOC-A", "Freight is included",
            "2027-01-31", "Sealed, 25 mm bore", "304 stainless steel", "Offered in aluminum",
            "Does not meet specification", f'name="quotation_id" value="{quotation_a.pk}"',
            "<dt>Unit price</dt><dd>USD 95.5</dd>", "<dt>Line total</dt><dd>USD 34.5</dd>", "<dd>0 days</dd>",
        ):
            self.assertIn(value, offer_a)
        self.assertNotIn("24 months", offer_a)
        self.assertIn("Supplier B", offer_b)
        self.assertIn("24 months", offer_b)
        self.assertIn("<dd>Unspecified</dd>", offer_b)
        self.assertIn("<dd>12<small>Unit unspecified</small></dd>", offer_b)
        self.assertIn("<dt>Unit price</dt><dd>₱1,100</dd>", offer_b)
        self.assertIn("<strong>₱4,440</strong>", offer_b)
        self.assertNotIn("18 months", offer_b)

        self.client.force_login(self.site_lead)
        read_only = self.client.get(rfq.get_absolute_url())
        self.assertContains(read_only, "24 months")
        self.assertNotContains(read_only, 'name="quotation_id"')

    def test_quotation_supplier_search_uses_the_active_workspace_catalog(self):
        self.client.force_login(self.procurement)
        rfq = create_rfq(actor=self.procurement, requisition=self.requisition)
        url = reverse("sourcing:quotation_create", args=[rfq.public_id])
        Supplier.objects.create(tenant=self.tenant, name="Supplier B", code="b-200")
        inactive = Supplier.objects.create(
            tenant=self.tenant, name="Inactive Supplier", code="inactive", is_active=False
        )
        other = Tenant.objects.create(code="other", name="Other workspace")
        outside = Supplier.objects.create(tenant=other, name="Outside Supplier", code="outside")

        page = self.client.get(url)
        self.assertContains(page, 'role="combobox"')
        self.assertContains(page, 'placeholder="Search or choose a supplier"')
        self.assertContains(page, "Supplier A")
        self.assertContains(page, "Supplier B · b-200")
        self.assertNotContains(page, "Inactive Supplier")
        self.assertNotContains(page, "Outside Supplier")
        self.assertIsNone(page.context["form"]["supplier"].value())
        for supplier in [inactive, outside]:
            rejected = self.client.post(url, {
                "supplier": supplier.pk,
                "reference": "Q-SUPPLIER",
                "currency": "PHP",
                f"unit_price_{self.line.pk}": "125",
            })
            self.assertIn("supplier", rejected.context["form"].errors)
        self.assertFalse(Quotation.objects.filter(rfq=rfq).exists())

    def test_create_rfq_action_locks_requisition_and_allows_blank_deadline(self):
        self.client.force_login(self.procurement)
        other_requisition = self._draft_requisition()
        submit_requisition(other_requisition, self.requester, "Please review")
        approve_requisition(other_requisition, self.odm, "Approved")
        action_url = (
            f'{reverse("sourcing:rfq_create")}?requisition={self.requisition.public_id}'
        )

        home = self.client.get(reverse("sourcing:home"))
        self.assertContains(home, f'href="{action_url}">Create RFQ')
        response = self.client.get(action_url)
        self.assertContains(response, self.requisition.reference)
        self.assertNotContains(response, 'name="requisition"')
        self.assertContains(response, "Quotation due date (optional)")
        self.assertContains(response, "Deadline for suppliers to submit quotes.")
        self.assertContains(response, "Items needed by")

        invalid = self.client.post(action_url, {"due_at": "invalid", "notes": "Samples"})
        self.assertContains(invalid, "Enter a valid date.")
        self.assertNotContains(invalid, 'name="requisition"')
        self.assertEqual(invalid.context["selected_requisition"], self.requisition)

        response = self.client.post(
            action_url,
            {"requisition": str(other_requisition.pk), "notes": "Samples"},
        )
        rfq = RFQ.objects.get()
        self.assertRedirects(response, rfq.get_absolute_url())
        self.assertEqual(rfq.requisition, self.requisition)
        self.assertIsNone(rfq.due_at)
        self.assertEqual(rfq.notes, "Samples")
        self.assertRedirects(self.client.get(action_url), reverse("sourcing:home"))

    @patch("apps.sourcing.notes_ai.complete_json")
    def test_rfq_notes_ai_uses_items_for_drafting_and_refinement(self, complete):
        self.client.force_login(self.procurement)
        self.line.specification = "Sealed bearing, 25 mm bore"
        self.line.save(update_fields=["specification"])
        url = reverse("sourcing:api_rfq_notes_draft")
        requisition_id = str(self.requisition.public_id)
        form_url = f'{reverse("sourcing:rfq_create")}?requisition={requisition_id}'
        self.assertContains(self.client.get(form_url), f'data-notes-ai-url="{url}"')

        complete.return_value = (
            {
                "notes": (
                    "Quote 4.0000 pcs and 2.5000 units. Show prices in PHP, like ₱250.0000 "
                    "or PHP 1,250.5000. Keep the 25.0000 mm bore and model MAT-4.0000 pcs."
                )
            },
            "test",
        )
        response = self.client.post(
            url, {"requisition": requisition_id, "due_at": "2026-12-15"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "notes": (
                    "Quote 4 pcs and 2.5 units. Show prices in PHP, like ₱250 "
                    "or PHP 1,250.5. Keep the 25.0000 mm bore and model MAT-4.0000 pcs."
                )
            },
        )
        payload = json.loads(complete.call_args.args[1])
        self.assertEqual(payload["existing_notes"], "")
        self.assertEqual(payload["quotation_deadline"], "2026-12-15")
        self.assertEqual(payload["items"][0]["specification"], self.line.specification)
        self.assertEqual(payload["items"][0]["quantity"], "4")
        self.assertNotIn("estimated_unit_price", payload["items"][0])

        current = "pls include packing details and material test cert"
        refined = "Please include packing details and the material test certificate."
        complete.return_value = (
            {"notes": refined, "details_to_confirm": ["the proposed packaging method"]},
            "test",
        )
        response = self.client.post(
            url, {"requisition": requisition_id, "current": current},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(), {"notes": refined + "\n\nPlease confirm the proposed packaging method."}
        )
        payload = json.loads(complete.call_args.args[1])
        self.assertEqual(payload["existing_notes"], current)
        self.assertEqual(payload["items"][0]["specification"], self.line.specification)
        self.assertNotIn("estimated_unit_price", payload["items"][0])
        self.assertFalse(RFQ.objects.exists())

    @patch("apps.sourcing.notes_ai.complete_json")
    def test_rfq_notes_ai_checks_access_and_handles_provider_failure(self, complete):
        url = reverse("sourcing:api_rfq_notes_draft")
        self.client.force_login(self.odm)
        response = self.client.post(url, {}, content_type="application/json")
        self.assertEqual(response.status_code, 403)

        self.client.force_login(self.procurement)
        other_tenant = Tenant.objects.create(code="other", name="Other tenant")
        other_request = Requisition.objects.create(
            tenant=other_tenant,
            requester=self.requester,
            status=Requisition.Status.APPROVED,
        )
        response = self.client.post(
            url, {"requisition": str(other_request.public_id)},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 404)
        complete.assert_not_called()

        complete.side_effect = AIProviderError("Provider diagnostic")
        response = self.client.post(
            url, {"current": "Include packing details"}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 502)
        self.assertNotContains(response, "Provider diagnostic", status_code=502)

    def test_leads_have_readonly_sourcing_and_cannot_award(self):
        for username in ["sitelead", "strategiclead"]:
            self.client.login(username=username, password="test-pass")
            self.assertEqual(
                self.client.get(reverse("sourcing:home")).status_code, 200
            )
            self.assertEqual(
                self.client.get(reverse("sourcing:rfq_create")).status_code, 403
            )
            self.assertEqual(
                self.client.get(reverse("purchasing:list")).status_code, 200
            )
        with self.assertRaises(ValidationError):
            create_rfq(actor=self.site_lead, requisition=self.requisition)
        with self.assertRaises(ValidationError):
            create_rfq(actor=self.strategic_lead, requisition=self.requisition)

    @override_settings(SAI_STRATEGIC_PO_LIMITS={"test": {"PHP": "100000"}})
    def test_po_approval_steps_are_separated_by_lead_role(self):
        _, po = self._award()
        with self.assertRaises(ValidationError):
            approve_po(actor=self.strategic_lead, purchase_order=po)
        with self.assertRaises(ValidationError):
            approve_po(actor=self.procurement, purchase_order=po)
        with self.assertRaises(ValidationError):
            send_po(actor=self.site_lead, purchase_order=po)

        po = approve_po(actor=self.site_lead, purchase_order=po)
        with self.assertRaises(ValidationError):
            approve_po(actor=self.site_lead, purchase_order=po)
        po = approve_po(actor=self.strategic_lead, purchase_order=po)
        self.assertEqual(po.status, PurchaseOrder.Status.APPROVED)
        with self.assertRaises(ValidationError):
            send_po(actor=self.site_lead, purchase_order=po)
        po = send_po(actor=self.procurement, purchase_order=po)
        self.assertEqual(po.status, PurchaseOrder.Status.SENT)

    def test_strategic_approval_controls_and_queue_require_confirmed_limit(self):
        _, po = self._award()
        po = approve_po(actor=self.site_lead, purchase_order=po)
        self.client.login(username="strategiclead", password="test-pass")
        under_limit = str(po.total - Decimal("0.01"))
        for limits in ({}, {po.currency: under_limit}, {"JPY": str(po.total)}):
            with self.subTest(limits=limits), self.settings(
                SAI_STRATEGIC_PO_LIMITS={self.tenant.code: limits}
            ):
                detail = self.client.get(po.get_absolute_url())
                self.assertNotContains(detail, 'value="approve"')
                self.assertContains(detail, "Awaiting confirmed authority")
                self.assertContains(detail, f'{reverse("purchasing:list")}?queue=authority')
                if po.currency in limits:
                    self.assertContains(detail, "exceeds the Strategic Lead limit")
                else:
                    self.assertContains(detail, f"no {po.currency} approval limit configured")
                self.assertNotContains(self.client.get(reverse("workflow:tasks")), po.reference)
                self.client.post(
                    reverse("purchasing:action", args=[po.public_id]),
                    {"action": "approve"},
                )
                po.refresh_from_db()
                self.assertEqual(po.status, PurchaseOrder.Status.PENDING_STRATEGIC_LEAD)
        with self.settings(SAI_STRATEGIC_PO_LIMITS={self.tenant.code: {po.currency: str(po.total)}}):
            detail = self.client.get(po.get_absolute_url())
            self.assertContains(detail, 'value="approve"')
            self.assertNotContains(detail, "Awaiting confirmed authority")
            self.assertContains(self.client.get(reverse("workflow:tasks")), po.reference)

    @override_settings(SAI_STRATEGIC_PO_LIMITS={})
    def test_authority_queue_and_po_history_select_only_the_list_fields(self):
        _, po = self._award()
        po = approve_po(actor=self.site_lead, purchase_order=po)
        reference = po.requisition.reference
        supplier = po.supplier.name
        self.client.login(username="strategiclead", password="test-pass")
        for filters in ({"queue": "authority"}, {"view": "all"}):
            with self.subTest(filters=filters), CaptureQueriesContext(connection) as queries:
                response = self.client.get(reverse("purchasing:list"), filters)
                self.assertContains(response, po.reference)
                self.assertContains(response, reference)
                self.assertContains(response, supplier)
                self.assertFalse(any(
                    '"evidence_reference"' in query["sql"] for query in queries
                ))

    def _draft_requisition(self, *, urgent=False, source=""):
        requisition = Requisition.objects.create(
            tenant=self.tenant,
            requester=self.requester,
            justification="Urgency test",
            needed_by=date(2026, 12, 31),
            is_urgent=urgent,
            urgency_source=source,
        )
        RequisitionLine.objects.create(
            requisition=requisition,
            line_no=1,
            item_type=RequisitionLine.ItemType.STANDARD,
            material=self.material,
            description=self.material.name,
            quantity=Decimal("2"),
            unit="pc",
            estimated_unit_price=Decimal("10"),
        )
        return requisition

    def test_urgent_end_user_requisition_enters_odm_review_with_urgent_priority(self):
        requisition = self._draft_requisition(
            urgent=True, source=Requisition.UrgencySource.END_USER
        )
        submit_requisition(requisition, self.requester, "Urgent line stop")
        requisition.refresh_from_db()
        self.assertEqual(requisition.status, Requisition.Status.SUBMITTED)
        self.assertTrue(requisition.is_urgent)
        self.assertFalse(requisition.approval_bypassed)
        submitted = requisition.events.get(action="submitted")
        self.assertEqual(submitted.actor, self.requester)
        self.assertEqual(submitted.from_status, Requisition.Status.DRAFT)
        self.assertEqual(submitted.to_status, Requisition.Status.SUBMITTED)
        task = WorkflowTask.objects.get(
            tenant=self.tenant, entity_type="requisition", entity_id=str(requisition.pk)
        )
        self.assertEqual(task.role_name, "procurement-odm")
        self.assertEqual(task.task_type, "requisition_review")
        self.assertEqual(task.priority, WorkflowTask.Priority.URGENT)
        self.assertTrue(AuditEvent.objects.filter(
            tenant=self.tenant, action="requisition.submitted", entity_id=requisition.reference,
        ).exists())

    def test_normal_requisition_still_routes_to_odm(self):
        requisition = self._draft_requisition()
        submit_requisition(requisition, self.requester, "Normal request")
        requisition.refresh_from_db()
        self.assertEqual(requisition.status, Requisition.Status.SUBMITTED)
        self.assertFalse(requisition.approval_bypassed)
        self.assertTrue(
            WorkflowTask.objects.filter(
                entity_type="requisition",
                entity_id=str(requisition.id),
                role_name="procurement-odm",
            ).exists()
        )

    @override_settings(SAI_STOCKROOM_APPROVAL_TENANTS=("test",))
    def test_priority_replenishment_stays_out_of_sourcing_until_reviewed(self):
        end_user = self._draft_requisition(
            urgent=True, source=Requisition.UrgencySource.END_USER
        )
        submit_requisition(end_user, self.requester, "Urgent end user")
        stockroom = create_stockroom_urgency_request(
            actor=self.stockroom_lead,
            material=self.material,
            quantity=Decimal("1"),
            note="Stock below safety",
            urgent=True,
        )
        self.assertEqual(stockroom.status, Requisition.Status.SUBMITTED)
        self.assertEqual(
            stockroom.urgency_source,
            Requisition.UrgencySource.STOCKROOM_LEAD,
        )
        self.client.login(username="sitelead", password="test-pass")
        response = self.client.get(reverse("sourcing:home"))
        self.assertEqual(response.status_code, 200)
        urgent = [
            item
            for item in list(response.context["approved_requisitions"])
            if item.is_urgent
        ]
        self.assertEqual(urgent, [])

        approve_requisition(end_user, self.odm)
        response = self.client.get(reverse("sourcing:home"))
        self.assertIn(end_user, response.context["approved_requisitions"])
        self.assertNotIn(stockroom, response.context["approved_requisitions"])

    def test_urgency_forms_only_offer_yes_and_no(self):
        expected = [("no", "No"), ("yes", "Yes")]
        self.assertEqual(
            list(RequisitionForm().fields["urgency"].choices), expected
        )
        self.assertEqual(
            list(StockUrgencyForm().fields["urgency"].choices), expected
        )

    @override_settings(SAI_STOCKROOM_APPROVAL_TENANTS=("test",))
    def test_stockroom_request_requires_lead_approval(self):
        self.client.login(username="store", password="test-pass")
        response = self.client.get(reverse("inventory:stock_request"))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("inventory:stock_request"),
            {
                "material": str(self.material.pk),
                "quantity": "3",
                "note": "Critical spares",
            },
        )
        self.assertEqual(response.status_code, 302)
        replenishment = ReplenishmentRequest.objects.get()
        self.assertEqual(replenishment.status, ReplenishmentRequest.Status.PENDING)
        self.assertEqual(replenishment.requested_by, self.stockroom)
        self.assertFalse(
            Requisition.objects.filter(
                urgency_source=Requisition.UrgencySource.STOCKROOM_LEAD
            ).exists()
        )
        with self.assertRaises(ValidationError):
            create_stockroom_urgency_request(
                actor=self.stockroom,
                material=self.material,
                quantity=Decimal("3"),
                note="Direct bypass",
            )

        self.client.logout()
        self.client.login(username="stockroomlead", password="test-pass")
        response = self.client.get(reverse("inventory:replenishment_list"))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse(
                "inventory:replenishment_action", args=[replenishment.public_id]
            ),
            {"decision": "approve", "note": "Approved"},
        )
        self.assertEqual(response.status_code, 302)
        replenishment.refresh_from_db()
        self.assertEqual(
            replenishment.status, ReplenishmentRequest.Status.CONVERTED
        )
        self.assertIsNotNone(replenishment.requisition_id)
        requisition = replenishment.requisition
        self.assertEqual(requisition.requester, self.stockroom_lead)
        self.assertEqual(requisition.status, Requisition.Status.SUBMITTED)
        self.assertEqual(
            requisition.urgency_source,
            Requisition.UrgencySource.STOCKROOM_LEAD,
        )

    @override_settings(SAI_STOCKROOM_APPROVAL_TENANTS=("test",))
    def test_stockroom_cannot_approve_replenishment(self):
        self.client.login(username="store", password="test-pass")
        self.client.post(
            reverse("inventory:stock_request"),
            {
                "material": str(self.material.pk),
                "quantity": "2",
                "note": "Spares",
            },
        )
        replenishment = ReplenishmentRequest.objects.get()
        response = self.client.post(
            reverse(
                "inventory:replenishment_action", args=[replenishment.public_id]
            ),
            {"decision": "approve", "note": "Self approval"},
        )
        self.assertEqual(response.status_code, 302)
        replenishment.refresh_from_db()
        self.assertEqual(replenishment.status, ReplenishmentRequest.Status.PENDING)
        self.assertFalse(replenishment.requisition_id)

    def test_procurement_cannot_request_stock_replenishment(self):
        self.client.login(username="procurement", password="test-pass")
        self.assertEqual(
            self.client.get(reverse("inventory:stock_request")).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse("inventory:replenishment_list")).status_code,
            403,
        )

    def _seed_gate_test_stock(self):
        warehouse = Warehouse.objects.create(
            tenant=self.tenant, site=self.site, code="gate-stock", name="Synthetic gate test warehouse",
        )
        post_movement(
            actor=self.stockroom, warehouse=warehouse, material=self.material,
            movement_type=StockMovement.Type.RECEIPT, quantity=Decimal("7"),
            reference="SYNTHETIC-GATE-RECEIPT",
        )

    def _stock_state(self):
        return (
            list(StockBalance.objects.order_by("pk").values()),
            list(StockMovement.objects.order_by("pk").values()),
        )

    def test_urgent_requisition_can_be_sourced_only_after_odm_approval(self):
        urgent = self._draft_requisition(
            urgent=True, source=Requisition.UrgencySource.END_USER
        )
        submit_requisition(urgent, self.requester, "Urgent line stop")
        rfq_url = reverse("sourcing:rfq_create")
        rfq_link = f"{rfq_url}?requisition={urgent.public_id}"
        self.client.force_login(self.procurement)
        detail = self.client.get(urgent.get_absolute_url())
        self.assertNotContains(detail, rfq_link)
        self.assertContains(detail, "Urgency changes priority only. ODM approval is required before sourcing.")
        self.assertNotContains(detail, "Approvals were bypassed")

        data = {"requisition": str(urgent.pk)}
        self.assertEqual(self.client.post(rfq_url, data).status_code, 200)
        self.assertRedirects(self.client.post(rfq_link, data), reverse("sourcing:home"))
        self.assertEqual(self.client.post(
            reverse("sourcing:api_rfq_notes_draft"),
            {"requisition": str(urgent.public_id)},
            content_type="application/json",
        ).status_code, 404)
        with self.assertRaisesMessage(ValidationError, "ODM approval is required"):
            create_rfq(actor=self.procurement, requisition=urgent)
        self.assertFalse(RFQ.objects.filter(requisition=urgent).exists())

        self._seed_gate_test_stock()
        before_stock = self._stock_state()
        review = WorkflowTask.objects.get(
            tenant=self.tenant, entity_type="requisition", entity_id=str(urgent.pk),
            task_type="requisition_review",
        )
        self.assertEqual(review.status, WorkflowTask.Status.OPEN)
        other = self._draft_requisition()
        submit_requisition(other, self.requester)
        other_review = WorkflowTask.objects.get(
            tenant=self.tenant, entity_type="requisition", entity_id=str(other.pk),
            task_type="requisition_review",
        )

        self.client.force_login(self.odm)
        action_url = reverse("requisitions:action", args=[urgent.public_id])
        self.assertRedirects(
            self.client.post(action_url, {"action": "approve", "note": "Approved"}),
            urgent.get_absolute_url(),
        )
        urgent.refresh_from_db()
        self.assertTrue(urgent.is_urgent)
        self.assertFalse(urgent.approval_bypassed)
        self.assertEqual(urgent.status, Requisition.Status.APPROVED)
        self.assertEqual(urgent.events.get(action="approved").actor, self.odm)
        review.refresh_from_db()
        self.assertEqual(review.status, WorkflowTask.Status.DONE)
        self.assertEqual(review.owner, self.odm)
        self.assertIsNotNone(review.completed_at)
        other_review.refresh_from_db()
        self.assertEqual(other_review.status, WorkflowTask.Status.OPEN)
        self.assertIsNone(other_review.completed_at)
        approval = AuditEvent.objects.get(
            tenant=self.tenant, entity_type="requisition", entity_id=urgent.reference,
            action="requisition.approved",
        )
        self.assertEqual(approval.actor, self.odm)
        self.assertEqual(approval.after["status"], Requisition.Status.APPROVED)
        self.assertEqual(self._stock_state(), before_stock)

        self.client.force_login(self.procurement)
        self.assertContains(self.client.get(urgent.get_absolute_url()), rfq_link)
        response = self.client.post(rfq_link, data)
        rfq = RFQ.objects.get(requisition=urgent)
        self.assertRedirects(response, rfq.get_absolute_url())
        urgent.refresh_from_db()
        self.assertEqual(urgent.status, Requisition.Status.SOURCING)

    def test_urgent_pr_submission_and_odm_decision_keep_tenant_and_role_boundaries(self):
        urgent = self._draft_requisition(urgent=True, source=Requisition.UrgencySource.END_USER)
        other_requestor = self.make_user("other-requestor", "requestor", "Other Requestor")
        with self.assertRaisesMessage(ValidationError, "Only the requester"):
            submit_requisition(urgent, other_requestor)
        self.assertEqual(urgent.status, Requisition.Status.DRAFT)

        stale_draft = Requisition.objects.get(pk=urgent.pk)
        submit_requisition(urgent, self.requester)
        with self.assertRaisesMessage(ValidationError, "Only the requester"):
            submit_requisition(stale_draft, self.requester)
        for actor in (self.requester, self.stockroom_lead, self.site_lead, self.procurement):
            with self.subTest(role=actor.username):
                with self.assertRaisesMessage(ValidationError, "ODM approval role"):
                    approve_requisition(urgent, actor)

        foreign_odm = self.make_user("foreign-odm", "procurement-odm", "Foreign ODM")
        foreign_odm.profile.tenant = Tenant.objects.create(code="foreign", name="Foreign Tenant")
        foreign_odm.profile.site = None
        foreign_odm.profile.save(update_fields=["tenant", "site"])
        with self.assertRaisesMessage(ValidationError, "outside your workspace"):
            approve_requisition(urgent, foreign_odm)
        self.client.force_login(foreign_odm)
        action_url = reverse("requisitions:action", args=[urgent.public_id])
        self.assertEqual(self.client.post(action_url, {"action": "approve"}).status_code, 404)
        urgent.refresh_from_db()
        self.assertEqual(urgent.status, Requisition.Status.SUBMITTED)
        self.assertFalse(urgent.events.filter(action="approved").exists())

    def test_unapproved_urgent_rfq_posts_preserve_sourcing_and_stock_state(self):
        self._seed_gate_test_stock()
        # An existing RFQ must still be gated if the urgent PR has no recorded approval.
        urgent = self._draft_requisition(urgent=True, source=Requisition.UrgencySource.END_USER)
        urgent.status = Requisition.Status.SOURCING
        urgent.save(update_fields=["status"])
        line = urgent.lines.get()
        rfq = RFQ.objects.create(
            tenant=self.tenant, requisition=urgent, buyer=self.procurement,
            status=RFQ.Status.QUOTES_RECEIVED, comparison_criteria="Existing criteria",
            outreach_reference="EXISTING-OUTREACH", created_by=self.procurement,
        )
        quote = Quotation.objects.create(
            tenant=self.tenant, rfq=rfq, supplier=self.supplier, reference="EXISTING-QUOTE",
            total_amount=line.quantity * Decimal("8"), created_by=self.procurement,
        )
        QuotationLine.objects.create(
            quotation=quote, requisition_line=line, quantity=line.quantity, unit_price=Decimal("8"),
        )

        foreign_buyer = self.make_user("foreign-buyer", "procurement-specialist", "Foreign Buyer")
        foreign_tenant = Tenant.objects.create(code="other-gate-tenant", name="Other synthetic tenant")
        foreign_buyer.profile.tenant = foreign_tenant
        foreign_buyer.profile.site = Site.objects.create(
            tenant=foreign_tenant, code="foreign", name="Foreign synthetic site",
        )
        foreign_buyer.profile.save(update_fields=["tenant", "site"])

        posts = (
            ("rfq_edit_criteria", {"comparison_criteria": "Replacement criteria"}, False),
            ("record_outreach", {"reference": "REPLACEMENT-OUTREACH"}, True),
            ("quotation_create", {
                "supplier": str(self.supplier.pk), "reference": "NEW-QUOTE", "currency": "PHP",
                f"unit_price_{line.pk}": "9",
            }, False),
            ("award", {"quotation_id": str(quote.pk), "rationale": "Synthetic award"}, True),
        )
        models = (RFQ, Quotation, QuotationLine, Award, PurchaseOrder, POApproval)
        before_sourcing = {model: list(model.objects.order_by("pk").values()) for model in models}
        before_stock = self._stock_state()
        for buyer in (self.procurement, foreign_buyer):
            self.client.force_login(buyer)
            for endpoint, data, redirects in posts:
                with self.subTest(buyer=buyer.username, endpoint=endpoint):
                    response = self.client.post(reverse(f"sourcing:{endpoint}", args=[rfq.public_id]), data, follow=True)
                    if buyer == foreign_buyer:
                        self.assertEqual(response.status_code, 404)
                    elif redirects:
                        self.assertRedirects(response, rfq.get_absolute_url())
                        self.assertContains(response, "ODM approval is required before sourcing")
                    else:
                        self.assertEqual(response.status_code, 200)
                        self.assertIn(
                            "ODM approval is required before sourcing this requisition.",
                            response.context["form"].non_field_errors(),
                        )
                    for model, expected in before_sourcing.items():
                        self.assertEqual(list(model.objects.order_by("pk").values()), expected, model.__name__)
                    self.assertEqual(self._stock_state(), before_stock)

    def test_legacy_unapproved_urgent_pr_cannot_continue_sourcing(self):
        urgent = self._draft_requisition(urgent=True, source=Requisition.UrgencySource.END_USER)
        urgent.status = Requisition.Status.APPROVED
        urgent.save(update_fields=["status"])
        # A state alone is insufficient without a recorded approval for an urgent PR.
        with self.assertRaisesMessage(ValidationError, "ODM approval is required"):
            create_rfq(actor=self.procurement, requisition=urgent)
        urgent.status = Requisition.Status.SOURCING
        urgent.approval_bypassed = True
        urgent.save(update_fields=["status", "approval_bypassed"])
        rfq = RFQ.objects.create(
            tenant=self.tenant, requisition=urgent, status=RFQ.Status.ISSUED, created_by=self.procurement,
        )
        self.client.force_login(self.procurement)
        self.assertEqual(self.client.get(
            reverse("sourcing:supplier_brief", args=[rfq.public_id])
        ).status_code, 403)
        quote = Quotation.objects.create(
            tenant=self.tenant, rfq=rfq, supplier=self.supplier, reference="LEGACY-QUOTE",
            created_by=self.procurement,
        )
        actions = (
            lambda: update_rfq_criteria(actor=self.procurement, rfq=rfq, comparison_criteria="Criteria"),
            lambda: record_rfq_outreach(actor=self.procurement, rfq=rfq, reference="Synthetic outreach"),
            lambda: record_quotation(
                actor=self.procurement, rfq=rfq, supplier=self.supplier, reference="BLOCKED-QUOTE",
            ),
            lambda: award_quotation(
                actor=self.procurement, rfq=rfq, quotation=quote, rationale="Synthetic award",
            ),
        )
        for action in actions:
            with self.assertRaisesMessage(ValidationError, "ODM approval is required"):
                action()
        rfq.refresh_from_db()
        self.assertEqual(rfq.status, RFQ.Status.ISSUED)
        self.assertFalse(Award.objects.filter(rfq=rfq).exists())

        award = Award.objects.create(tenant=self.tenant, rfq=rfq, quotation=quote, awarded_by=self.procurement)
        with self.assertRaisesMessage(ValidationError, "ODM approval is required"):
            create_po_from_award(actor=self.procurement, award=award)
        self.assertFalse(PurchaseOrder.objects.filter(requisition=urgent).exists())

    @override_settings(SAI_STRATEGIC_PO_LIMITS={"test": {"PHP": "100000"}})
    def test_procurement_workspace_sidebar_and_unified_sections(self):
        warehouse = Warehouse.objects.create(
            tenant=self.tenant, site=self.site, code="wh", name="Main WH"
        )
        StockBalance.objects.create(
            tenant=self.tenant,
            warehouse=warehouse,
            material=self.material,
            quantity_on_hand=Decimal("12"),
            quantity_reserved=Decimal("2"),
        )

        self.client.login(username="procurement", password="test-pass")
        dash = self.client.get(reverse("dashboard:home"))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, "<h1>Procurement workspace</h1>", html=True)
        self.assertContains(dash, "Create RFQ")
        self.assertNotContains(dash, f'href="{reverse("requisitions:list")}"')
        self.assertNotContains(dash, f'href="{reverse("purchasing:list")}"')
        self.assertNotContains(dash, f'href="{reverse("receiving:home")}"')
        self.assertNotContains(dash, f'href="{reverse("inventory:home")}"')

        home = self.client.get(reverse("sourcing:home"))
        self.assertEqual(home.status_code, 200)
        self.assertContains(home, "Create RFQ")
        self.assertContains(home, "Purchase orders")

        rfq = create_rfq(actor=self.procurement, requisition=self.requisition)
        home_after_rfq = self.client.get(reverse("sourcing:home"))
        self.assertNotIn(
            self.requisition, list(home_after_rfq.context["approved_requisitions"])
        )
        self.assertContains(home_after_rfq, "Record quotation")

        rfq_page = self.client.get(rfq.get_absolute_url())
        self.assertEqual(rfq_page.status_code, 200)
        self.assertContains(rfq_page, "10 pc")

        quotation = record_quotation(
            actor=self.procurement,
            rfq=rfq,
            supplier=self.supplier,
            reference="Q-UNIFIED",
            line_data={self.line.id: {"unit_price": "95"}},
        )
        _, po = award_quotation(
            actor=self.procurement,
            rfq=rfq,
            quotation=quotation,
            rationale="Best price",
        )
        approve_po(actor=self.site_lead, purchase_order=po, note="Site ok")
        approve_po(
            actor=self.strategic_lead, purchase_order=po, note="Strat ok"
        )
        po = send_po(actor=self.procurement, purchase_order=po)
        delivery = record_delivery(
            actor=self.stockroom,
            purchase_order=po,
            warehouse=warehouse,
            lines_data={po.lines.get().id: {"received": "4"}},
        )

        home_with_po = self.client.get(reverse("sourcing:home"))
        self.assertContains(home_with_po, po.reference)
        self.assertContains(home_with_po, "Acknowledge")

        po_page = self.client.get(po.get_absolute_url())
        self.assertEqual(po_page.status_code, 200)
        self.assertContains(po_page, "Deliveries")
        self.assertContains(po_page, delivery.reference)

    @override_settings(SAI_STRATEGIC_PO_LIMITS={"test": {"PHP": "100000"}})
    def test_lead_workspaces_follow_the_po_handoff(self):
        _, po = self._award()
        self.client.login(username="sitelead", password="test-pass")
        site_queue = self.client.get(reverse("purchasing:list"))
        self.assertContains(site_queue, "<h1>PO endorsements</h1>", html=True)
        self.assertContains(site_queue, po.reference)
        detail = self.client.get(po.get_absolute_url())
        self.assertContains(detail, "View quotation comparison")
        self.assertContains(detail, ">Endorse</button>")

        self.client.login(username="strategiclead", password="test-pass")
        self.assertNotContains(self.client.get(reverse("purchasing:list")), po.reference)
        po = approve_po(actor=self.site_lead, purchase_order=po)
        strategic_queue = self.client.get(reverse("purchasing:list"))
        self.assertContains(strategic_queue, "<h1>PO approvals</h1>", html=True)
        self.assertContains(strategic_queue, po.reference)
        self.assertContains(self.client.get(po.get_absolute_url()), ">Approve</button>")

        self.client.login(username="sitelead", password="test-pass")
        self.assertNotContains(self.client.get(reverse("purchasing:list")), po.reference)
        self.assertContains(
            self.client.get(reverse("purchasing:list"), {"view": "all"}), po.reference
        )

    @override_settings(
        SAI_SUPPLIER_DEMO_TENANTS=("test",),
        SAI_DEEPSEEK_ENDPOINT="",
        SAI_DEEPSEEK_API_KEY="",
    )
    def test_returned_po_routes_demo_revision_and_requires_new_review(self):
        _, po = self._award()
        self.client.login(username="sitelead", password="test-pass")
        url = reverse("purchasing:action", args=[po.public_id])
        self.client.post(url, {"action": "return"})
        po.refresh_from_db()
        self.assertEqual(po.status, PurchaseOrder.Status.PENDING_SITE_LEAD)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url, {"action": "return", "note": "Clarify warranty terms"})
        po.refresh_from_db()
        self.assertEqual(po.status, PurchaseOrder.Status.RETURNED)
        self.assertTrue(OutboxEvent.objects.filter(
            event_type="demo.supplier.revised_quote", status=OutboxEvent.Status.PUBLISHED,
        ).exists())
        with self.assertRaises(ValidationError):
            send_po(actor=self.procurement, purchase_order=po)
        self.client.login(username="procurement", password="test-pass")
        self.assertContains(self.client.get(reverse("workflow:tasks")), po.reference)
        self.assertContains(self.client.get(po.get_absolute_url()), "Simulated supplier response")
        rfq = create_rfq(actor=self.procurement, requisition=po.requisition)
        quote_url = reverse("sourcing:quotation_create", args=[rfq.public_id])
        self.assertContains(self.client.get(quote_url, {"demo": "1"}), "Simulated revised quotation")
        response = self.client.get(reverse("sourcing:supplier_brief", args=[rfq.public_id]))
        self.assertContains(response, rfq.reference)
        self.assertNotContains(response, po.award.quotation.reference)

    def test_new_rfq_page_shows_pr_lines_stock_check_and_excludes_sourcing_prs(self):
        warehouse = Warehouse.objects.create(
            tenant=self.tenant, site=self.site, code="wh-rfq", name="RFQ WH"
        )
        StockBalance.objects.create(
            tenant=self.tenant,
            warehouse=warehouse,
            material=self.material,
            quantity_on_hand=Decimal("10"),
            quantity_reserved=Decimal("2"),
        )
        self.line.specification = "6205-2RS sealed deep groove ball bearing"
        self.line.save(update_fields=["specification"])

        self.client.login(username="procurement", password="test-pass")
        response = self.client.get(
            reverse("sourcing:rfq_create")
            + f"?requisition={self.requisition.public_id}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Requisition &amp; stock check")
        self.assertContains(response, "6205-2RS sealed deep groove ball bearing")
        self.assertContains(response, "8 pc")
        self.assertContains(response, "₱100")
        self.assertContains(response, "₱400")
        self.assertContains(
            response,
            "Available stock covers the requested quantity on all standard items.",
        )

        # The standalone form can preview a requisition and still change the selection.
        form_url = reverse("sourcing:rfq_create")
        preview = self.client.get(form_url, {"preview": self.requisition.pk})
        self.assertContains(preview, 'name="requisition"')
        self.assertContains(preview, "6205-2RS sealed deep groove ball bearing")

        # Once an RFQ is created, the SOURCING PR must no longer appear in the dropdown
        create_rfq(actor=self.procurement, requisition=self.requisition)
        form_after = self.client.get(form_url)
        self.assertNotIn(
            self.requisition,
            list(form_after.context["form"].fields["requisition"].queryset),
        )
