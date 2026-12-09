from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.identity.models import Tenant
from apps.integrations.models import OutboxEvent
from apps.integrations.supplier_demo import REVISED_QUOTE, process_supplier_demo


@override_settings(
    SAI_SUPPLIER_DEMO_TENANTS=("sandbox",),
    SAI_DEEPSEEK_ENDPOINT="https://demo.example.test/v1",
    SAI_DEEPSEEK_API_KEY="test-key",
)
class SupplierDemoTests(TestCase):
    @patch("apps.integrations.supplier_demo.HttpProvider")
    def test_only_demo_tenants_use_deepseek_and_validate_proposed_terms(self, provider):
        sandbox = Tenant.objects.create(code="sandbox", name="Supplier sandbox")
        operational = Tenant.objects.create(code="operations", name="Operations")
        events = [
            OutboxEvent.objects.create(
                tenant=tenant, event_type=REVISED_QUOTE, aggregate_type="purchase_order",
                aggregate_id="1", payload={"return_reason": "Confirm 5-day delivery"},
            )
            for tenant in (sandbox, operational)
        ]
        provider.return_value.complete.return_value = ({
            "supplier_note": "Proposed revised lead time",
            "lead_time_days": 5,
            "unit_price": "999",
        }, 0)
        self.assertFalse(process_supplier_demo(events[1]))
        provider.assert_not_called()
        self.assertTrue(process_supplier_demo(events[0]))
        events[0].refresh_from_db()
        self.assertEqual(events[0].payload["updates"], {"lead_time_days": 5})
        self.assertEqual(events[0].payload["source"], "DeepSeek demo")
