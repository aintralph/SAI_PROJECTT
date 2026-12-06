from django import forms
from django.forms import BaseInlineFormSet, inlineformset_factory

from apps.catalog.models import Material

from .models import Requisition, RequisitionLine


class RequisitionForm(forms.ModelForm):
    urgency = forms.ChoiceField(
        choices=[("no", "No"), ("yes", "Yes")],
        initial="no",
        required=True,
        label="Urgent requirement?",
        widget=forms.RadioSelect,
        help_text=(
            "Urgent requests bypass department approvals and go directly "
            "to Purchasing. Choose Yes only for a genuine urgency."
        ),
    )

    class Meta:
        model = Requisition
        fields = ["site", "department", "priority", "needed_by", "justification"]
        widgets = {
            "justification": forms.Textarea(attrs={"rows": 3}),
            "needed_by": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, tenant=None, **kwargs):
        super().__init__(*args, **kwargs)
        if tenant is not None:
            self.fields["site"].queryset = tenant.sites.filter(is_active=True)
        self.fields["urgency"].initial = (
            "yes" if self.instance and self.instance.is_urgent else "no"
        )
        for name, field in self.fields.items():
            field.required = name == "urgency"
            field.widget.attrs.setdefault("class", "input")
        # Priority is derived: urgent requests are always Urgent.
        self.fields["priority"].disabled = False


class RequisitionLineForm(forms.ModelForm):
    item_type = forms.ChoiceField(
        choices=RequisitionLine.ItemType.choices,
        initial=RequisitionLine.ItemType.STANDARD,
        label="Material type",
    )
    material = forms.ModelChoiceField(
        queryset=Material.objects.none(),
        required=False,
        label="Standard material",
        empty_label="— choose a standard material —",
    )

    class Meta:
        model = RequisitionLine
        fields = [
            "item_type",
            "material",
            "description",
            "quantity",
            "unit",
            "specification",
            "estimated_unit_price",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 2}),
            "specification": forms.Textarea(attrs={"rows": 2}),
            "estimated_unit_price": forms.NumberInput(
                attrs={"step": "0.01", "min": "0"}
            ),
            "quantity": forms.NumberInput(attrs={"step": "0.0001", "min": "0"}),
        }
        labels = {
            "description": "Material description (non-standard)",
            "unit": "Unit of measure (non-standard)",
            "specification": "Specification",
            "estimated_unit_price": "Estimated unit price",
        }

    def __init__(self, *args, tenant=None, **kwargs):
        super().__init__(*args, **kwargs)
        if tenant is not None:
            self.fields["material"].queryset = tenant.materials.filter(
                is_active=True, is_non_standard=False
            ).order_by("name")
        else:
            self.fields["material"].queryset = self.fields[
                "material"
            ].queryset.none()
        self.fields["description"].required = False
        self.fields["quantity"].required = True
        self.fields["unit"].required = False
        self.fields["specification"].required = False
        self.fields["estimated_unit_price"].required = False
        self.fields["estimated_unit_price"].initial = 0
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")

    def clean(self):
        cleaned = super().clean()
        item_type = cleaned.get("item_type")
        material = cleaned.get("material")
        description = (cleaned.get("description") or "").strip()
        unit = (cleaned.get("unit") or "").strip()

        if item_type == RequisitionLine.ItemType.STANDARD:
            if material is None:
                self.add_error("material", "Select an existing standard material.")
            else:
                cleaned["description"] = material.name
                cleaned["unit"] = material.unit
        elif item_type == RequisitionLine.ItemType.NON_STANDARD:
            if not description:
                self.add_error(
                    "description",
                    "Describe the non-standard material before submitting.",
                )
            if not unit:
                self.add_error(
                    "unit",
                    "Enter the unit of measure for the non-standard material.",
                )
            cleaned["material"] = None
        else:
            self.add_error("item_type", "Choose a standard or non-standard item.")

        quantity = cleaned.get("quantity")
        if quantity is not None and quantity <= 0:
            self.add_error("quantity", "Quantity must be greater than zero.")
        price = cleaned.get("estimated_unit_price")
        if price is not None and price < 0:
            self.add_error("estimated_unit_price", "Price cannot be negative.")
        return cleaned


class BaseRequisitionLineFormSet(BaseInlineFormSet):
    def __init__(self, *args, tenant=None, **kwargs):
        self.tenant = tenant
        super().__init__(*args, **kwargs)

    def get_form_kwargs(self, index):
        kwargs = super().get_form_kwargs(index)
        kwargs["tenant"] = self.tenant
        return kwargs


RequisitionLineFormSet = inlineformset_factory(
    Requisition,
    RequisitionLine,
    form=RequisitionLineForm,
    formset=BaseRequisitionLineFormSet,
    extra=3,
    min_num=1,
    validate_min=True,
    can_delete=True,
)
