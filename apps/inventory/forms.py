from django import forms

from apps.catalog.models import Material
from apps.requisitions.models import Requisition

from .models import IssueRequest, StockAdjustment


class StockUrgencyForm(forms.Form):
    """Legacy form retained for compatibility; use ReplenishmentRequestForm."""

    material = forms.ModelChoiceField(
        queryset=Material.objects.none(),
        label="Material",
        empty_label="— choose a standard material —",
    )
    quantity = forms.DecimalField(
        max_digits=18, decimal_places=4, min_value=0.0001, label="Quantity"
    )
    urgency = forms.ChoiceField(
        choices=[("no", "No"), ("yes", "Yes")],
        initial="no",
        required=True,
        label="Urgent requirement?",
        widget=forms.RadioSelect,
        help_text=(
            "Priority replenishment requests follow the requisition approval process."
        ),
    )
    note = forms.CharField(
        required=False,
        label="Reason / note",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, tenant=None, **kwargs):
        super().__init__(*args, **kwargs)
        if tenant is not None:
            self.fields["material"].queryset = Material.objects.filter(
                tenant=tenant, is_active=True, is_non_standard=False
            ).order_by("name")
        for name, field in self.fields.items():
            if name != "urgency":
                field.widget.attrs.setdefault("class", "input")


class ReplenishmentRequestForm(forms.Form):
    material = forms.ModelChoiceField(
        queryset=Material.objects.none(),
        label="Material",
        empty_label="— choose a standard material —",
    )
    quantity = forms.DecimalField(
        max_digits=18, decimal_places=4, min_value=0.0001, label="Quantity"
    )
    note = forms.CharField(
        required=False,
        label="Reason / note",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, tenant=None, **kwargs):
        super().__init__(*args, **kwargs)
        if tenant is not None:
            self.fields["material"].queryset = Material.objects.filter(
                tenant=tenant, is_active=True, is_non_standard=False
            ).order_by("name")
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")


class IssueRequestForm(forms.Form):
    material = forms.ModelChoiceField(
        queryset=Material.objects.none(),
        label="Material",
        empty_label="— choose a standard material —",
    )
    quantity = forms.DecimalField(
        max_digits=18, decimal_places=4, min_value=0.0001, label="Quantity"
    )
    requisition = forms.ModelChoiceField(
        queryset=Requisition.objects.none(),
        required=False,
        label="Linked requisition (optional)",
        empty_label="— no linked requisition —",
    )
    note = forms.CharField(
        required=False,
        label="Purpose / note",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, tenant=None, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if tenant is not None:
            self.fields["material"].queryset = Material.objects.filter(
                tenant=tenant, is_active=True, is_non_standard=False
            ).order_by("name")
        if tenant is not None and user is not None:
            self.fields["requisition"].queryset = (
                Requisition.objects.filter(
                    tenant=tenant,
                    status__in=[
                        Requisition.Status.APPROVED,
                        Requisition.Status.SOURCING,
                        Requisition.Status.CONVERTED,
                        Requisition.Status.URGENT,
                    ],
                )
                .filter(requester=user)
                .order_by("-created_at")
            )
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")


class StockAdjustmentForm(forms.ModelForm):
    class Meta:
        model = StockAdjustment
        fields = ["warehouse", "material", "quantity_delta", "reason"]
        widgets = {
            "reason": forms.Textarea(attrs={"rows": 3}),
            "quantity_delta": forms.NumberInput(
                attrs={"step": "any", "inputmode": "decimal"}
            ),
        }

    def __init__(self, *args, tenant=None, **kwargs):
        super().__init__(*args, **kwargs)
        if tenant is not None:
            self.fields["warehouse"].queryset = tenant.warehouses.filter(
                is_active=True
            ).order_by("name")
            self.fields["material"].queryset = tenant.materials.filter(
                is_active=True
            ).order_by("name")
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")


class IssueDisputeForm(forms.Form):
    reason = forms.ChoiceField(choices=[("", "Choose a reason"), *IssueRequest.DisputeReason.choices])
    evidence = forms.CharField(max_length=2000, label="Evidence or document reference", widget=forms.Textarea(attrs={"rows": 2}))
    note = forms.CharField(max_length=2000, required=False, label="Additional details", widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "input"


class MinimumStockForm(forms.Form):
    minimum_stock = forms.DecimalField(required=False, min_value=0, max_digits=18, decimal_places=4)
