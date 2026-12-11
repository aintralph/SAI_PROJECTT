from decimal import Decimal

from django import forms

from apps.purchasing.models import PurchaseOrder
from apps.receiving.models import Delivery

from .models import Invoice


class InvoiceForm(forms.ModelForm):
    purchase_order = forms.ModelChoiceField(
        queryset=PurchaseOrder.objects.none(),
        label="Purchase order",
        empty_label="— choose a purchase order —",
    )
    delivery = forms.ModelChoiceField(
        queryset=Delivery.objects.none(),
        required=False,
        label="Receipt / delivery (optional)",
        empty_label="— no specific delivery —",
    )

    class Meta:
        model = Invoice
        fields = [
            "invoice_number",
            "invoice_date",
            "currency",
            "amount",
            "quantity_invoiced",
            "evidence_reference",
            "remarks",
        ]
        widgets = {
            "invoice_date": forms.DateInput(attrs={"type": "date"}),
            "remarks": forms.Textarea(attrs={"rows": 3}),
            "amount": forms.NumberInput(
                attrs={"step": "0.0001", "inputmode": "decimal"}
            ),
            "quantity_invoiced": forms.NumberInput(
                attrs={"step": "0.0001", "inputmode": "decimal"}
            ),
        }

    def __init__(self, *args, tenant=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.tenant = tenant
        if tenant is not None:
            self.fields["purchase_order"].queryset = (
                PurchaseOrder.objects.filter(
                    tenant=tenant,
                    status__in=PurchaseOrder.APPROVED_STATUSES,
                )
                .select_related("supplier", "requisition")
                .order_by("-created_at")
            )
            self.fields["delivery"].queryset = (
                Delivery.objects.filter(tenant=tenant, status__in=Delivery.ACCEPTED_STATUSES)
                .select_related("purchase_order", "supplier")
                .order_by("-received_at")
            )
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")

    def clean(self):
        cleaned = super().clean()
        po = cleaned.get("purchase_order")
        delivery = cleaned.get("delivery")
        if po is not None and delivery is not None:
            if delivery.purchase_order_id != po.id:
                raise forms.ValidationError(
                    "The selected delivery does not belong to the purchase order."
                )
        if (
            po is not None
            and self.tenant is not None
            and po.tenant_id != self.tenant.id
        ):
            raise forms.ValidationError("The purchase order does not belong to this tenant.")
        return cleaned
