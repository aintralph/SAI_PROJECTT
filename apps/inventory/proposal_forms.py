from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from .models import StockBalance
from .replenishment import candidate_balances, eligible_requestors


class ProposalQuantityForm(forms.Form):
    quantity = forms.DecimalField(
        min_value=Decimal("0.0001"),
        max_digits=18,
        decimal_places=4,
        label="Proposed quantity",
    )


class ProposalForm(ProposalQuantityForm):
    balance = forms.ModelChoiceField(
        queryset=StockBalance.objects.none(),
        to_field_name="public_id",
        widget=forms.HiddenInput,
        error_messages={"invalid_choice": "Select a candidate location."},
    )
    requestor = forms.ModelChoiceField(
        queryset=get_user_model().objects.none(),
        label="Assigned Requestor",
        error_messages={
            "required": "Select an active Requestor at this warehouse site.",
            "invalid_choice": "Select an active Requestor from the same tenant and warehouse site.",
        },
    )
    observed_count = forms.DecimalField(
        min_value=0,
        max_digits=18,
        decimal_places=4,
        label="Physical count",
    )
    needed_by = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    reason = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    is_urgent = forms.BooleanField(required=False, initial=True, label="Urgent priority")

    def __init__(self, *args, tenant_id, selected_balance=None, **kwargs):
        super().__init__(*args, **kwargs)
        balances = candidate_balances(tenant_id)
        self.fields["balance"].queryset = balances
        try:
            balance_id = forms.UUIDField(required=False).clean(selected_balance)
        except ValidationError:
            balance_id = None
        self.selected_balance = balances.filter(public_id=balance_id).first() if balance_id else None
        if self.selected_balance:
            self.fields["requestor"].queryset = eligible_requestors(
                tenant_id,
                self.selected_balance.warehouse.site_id,
            )
            self.initial["balance"] = self.selected_balance.public_id
        for field in self.visible_fields():
            if not isinstance(field.field.widget, forms.CheckboxInput):
                field.field.widget.attrs.setdefault("class", "input")


class CountVerificationForm(forms.Form):
    observed_count = forms.DecimalField(
        min_value=0,
        max_digits=18,
        decimal_places=4,
        label="Fresh physical count",
    )
    evidence = forms.CharField(max_length=255, label="Count evidence reference")
