from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from apps.audit.models import AuditEvent
from apps.identity.models import Tenant
from apps.inventory.models import StockBalance, Warehouse
from apps.requisitions.forms import RequisitionLineForm
from apps.requisitions.models import Requisition, RequisitionLine
from common.access import ROLE_ADMIN

from .models import Material


class MaterialAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.tenant = Tenant.objects.create(code="materials", name="Materials test")
        cls.user = get_user_model().objects.create_user("catalog-admin", is_staff=True)
        cls.user.profile.tenant = cls.tenant
        cls.user.profile.save(update_fields=["tenant"])
        cls.user.groups.add(Group.objects.get_or_create(name=ROLE_ADMIN)[0])
        cls.first = cls.tenant.materials.create(code="NS-1", name="Flour", unit="kg", is_non_standard=True)
        cls.duplicate = cls.tenant.materials.create(code="NS-2", name=" flour ", unit="kg", is_non_standard=True)
        other = Tenant.objects.create(code="other", name="Other tenant")
        cls.foreign_material = other.materials.create(code="NS-OTHER", name="Flour", unit="kg", is_non_standard=True)

    def setUp(self):
        self.client.force_login(self.user)
        self.list_url = reverse("admin:catalog_material_changelist")

    def save_material(self, material, **extra):
        return self.client.post(reverse("admin:catalog_material_change", args=[material.pk]), {
            "tenant": self.tenant.pk,
            "name": material.name,
            "code": material.code,
            "unit": material.unit,
            "is_active": "on",
            "_save": "Save",
            **extra,
        })

    def test_names_are_grouped_before_pagination_and_remain_searchable_by_code(self):
        self.tenant.materials.create(code="MAT-1", name="Bearings")
        response = self.client.get(self.list_url)
        self.assertContains(response, '<details class="material-group">', count=1)
        self.assertContains(response, "2 records")
        self.assertContains(response, self.first.code)
        self.assertContains(response, self.duplicate.code)
        self.assertNotContains(response, self.foreign_material.code)
        self.assertEqual(response.context["cl"].result_count, 2)

        search = self.client.get(self.list_url, {"q": self.duplicate.code, "_facets": ""})
        self.assertContains(search, self.duplicate.code)
        self.assertNotContains(search, f'>{self.first.code}<')
        self.assertEqual(search.context["cl"].result_count, 1)

    def test_clearing_non_standard_archives_duplicates_and_preserves_references(self):
        requisition = Requisition.objects.create(tenant=self.tenant, requester=self.user)
        line = RequisitionLine.objects.create(
            requisition=requisition, material=self.duplicate, quantity=4,
            item_type=RequisitionLine.ItemType.NON_STANDARD, unit="kg",
        )
        warehouse = Warehouse.objects.create(tenant=self.tenant, code="MAIN", name="Main warehouse")
        balance = StockBalance.objects.create(
            tenant=self.tenant, warehouse=warehouse, material=self.duplicate, quantity_on_hand=4,
        )

        self.assertRedirects(self.save_material(self.first), self.list_url)
        self.first.refresh_from_db()
        self.duplicate.refresh_from_db()
        self.foreign_material.refresh_from_db()
        self.assertFalse(self.first.is_non_standard)
        self.assertTrue(self.first.is_active)
        self.assertEqual(self.duplicate.consolidated_into, self.first)
        self.assertFalse(self.duplicate.is_active)
        self.assertTrue(self.foreign_material.is_active)
        self.assertIsNone(self.foreign_material.consolidated_into_id)
        line.refresh_from_db()
        balance.refresh_from_db()
        self.assertEqual(line.material, self.duplicate)
        self.assertEqual(line.item_type, RequisitionLine.ItemType.NON_STANDARD)
        self.assertEqual(balance.material, self.duplicate)
        self.assertEqual(balance.quantity_on_hand, 4)

        standard_choices = RequisitionLineForm(tenant=self.tenant).fields["material"].queryset
        self.assertEqual(list(standard_choices), [self.first])
        current = self.client.get(self.list_url)
        self.assertContains(current, self.first.code)
        self.assertNotContains(current, f'>{self.duplicate.code}<')
        archived = self.client.get(self.list_url, {"catalog_view": "archived"})
        self.assertContains(archived, self.duplicate.code)
        readonly = self.client.get(reverse("admin:catalog_material_change", args=[self.duplicate.pk]))
        self.assertContains(readonly, "Standard catalog material")
        self.assertContains(readonly, str(self.first))
        event = AuditEvent.objects.get(action="material.group_consolidated", tenant=self.tenant)
        self.assertEqual(event.after["archived_codes"], [self.duplicate.code])

    def test_different_units_require_review_before_consolidation(self):
        self.duplicate.unit = "lb"
        self.duplicate.save(update_fields=["unit"])
        response = self.save_material(self.first)
        self.assertContains(response, "These entries use different units.")
        self.first.refresh_from_db()
        self.duplicate.refresh_from_db()
        self.assertTrue(self.first.is_non_standard)
        self.assertIsNone(self.duplicate.consolidated_into_id)

    def test_an_existing_standard_can_archive_matching_entries_from_its_editor(self):
        standard = self.tenant.materials.create(code="MAT-FLOUR", name="Flour", unit="kg")
        response = self.save_material(self.first)
        self.assertContains(response, "MAT-FLOUR is already standard.")
        editor = self.client.get(reverse("admin:catalog_material_change", args=[standard.pk]))
        self.assertContains(editor, "Archive matching non-standard entries")
        self.assertRedirects(self.save_material(standard, archive_matching_materials="on"), self.list_url)
        self.assertEqual(standard.archived_duplicates.count(), 2)
        self.assertEqual(Material.objects.filter(tenant=self.tenant, is_active=True).count(), 1)
