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
            "Urgent requests bypass approvals and go directly "
            "to Purchasing. Choose Yes only for a genuine urgency."
        ),
    )

    class Meta:
        model = Requisition
        fields = ["needed_by", "justification", "evidence_reference"]
        widgets = {
            "justification": forms.Textarea(attrs={"rows": 3, "data-ai-writing-custom": ""}),
            "needed_by": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, tenant=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["urgency"].initial = (
            "yes" if self.instance and self.instance.is_urgent else "no"
        )
        for name, field in self.fields.items():
            field.required = name == "urgency"
            if name != "urgency":
                field.widget.attrs.setdefault("class", "input")


class MaterialSelect(forms.Select):
    """Catalog select with unit/name hints used by the row calculator."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(
            name, value, label, selected, index, subindex=subindex, attrs=attrs
        )
        if value and hasattr(value, "instance"):
            option["attrs"]["data-unit"] = value.instance.unit
            option["attrs"]["data-name"] = value.instance.name
            option["attrs"]["data-code"] = value.instance.code
        return option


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
        widget=MaterialSelect(),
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
            "description": forms.TextInput(
                attrs={
                    "placeholder": "Describe the non-standard item",
                    "data-ai-writing": "Non-standard material description",
                }
            ),
            "specification": forms.Textarea(
                attrs={
                    "placeholder": "Grade, dimensions, finish, or other details (optional)",
                    "rows": 3,
                    "data-ai-writing-custom": "",
                }
            ),
            "unit": forms.TextInput(attrs={"placeholder": "pc"}),
            "estimated_unit_price": forms.NumberInput(
                attrs={"step": "0.01", "min": "0", "inputmode": "decimal"}
            ),
            "quantity": forms.NumberInput(
                attrs={"step": "any", "min": "0", "inputmode": "decimal"}
            ),
        }
        labels = {
            "description": "Material description (non-standard)",
            "unit": "Unit of measure",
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
        # Drafts can hold partially completed rows; validation happens on the server.
        self.use_required_attribute = False
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")
            field.widget.attrs.setdefault("autocomplete", "off")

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
    extra=0,
    min_num=1,
    validate_min=True,
    can_delete=True,
)
