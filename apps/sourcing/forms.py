from django import forms

from apps.catalog.models import Supplier
from apps.requisitions.models import Requisition
from apps.requisitions.services import odm_approved_requisitions

from .models import RFQ


def eligible_rfq_requisitions(tenant):
    return odm_approved_requisitions().filter(tenant=tenant, status=Requisition.Status.APPROVED)


class RFQCriteriaForm(forms.ModelForm):
    class Meta:
        model = RFQ
        fields = ["comparison_criteria"]
        labels = {"comparison_criteria": "Approved comparison criteria"}
        help_texts = {
            "comparison_criteria": "Enter the client-approved criteria or policy reference. "
            "Put each criterion on its own line for a readable list."
        }
        widgets = {
            "comparison_criteria": forms.Textarea(
                attrs={"class": "input", "rows": 7, "data-ai-writing-custom": ""}
            )
        }


class RFQForm(RFQCriteriaForm):
    class Meta(RFQCriteriaForm.Meta):
        fields = ["requisition", "due_at", "notes", "comparison_criteria"]
        widgets = {
            **RFQCriteriaForm.Meta.widgets,
            "due_at": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3, "data-ai-writing-custom": ""}),
        }

    def __init__(self, *args, tenant=None, **kwargs):
        super().__init__(*args, **kwargs)
        if tenant is not None:
            self.fields["requisition"].queryset = eligible_rfq_requisitions(
                tenant
            ).select_related("requester").order_by(
                "-is_urgent", "-urgency_source", "-created_at"
            )
        self.fields["requisition"].label = "Requisition"
        self.fields["requisition"].empty_label = "— choose an ODM-approved requisition —"
        self.fields["due_at"].label = "Quotation due date (optional)"
        self.fields["due_at"].help_text = "Deadline for suppliers to submit quotes."
        self.fields["notes"].label = "Notes / supplier instructions"
        self.fields["notes"].widget.attrs.setdefault(
            "placeholder",
            "Include delivery terms, sample requirements, or food-safety/technical documents.",
        )
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")


class QuotationSupplierField(forms.ModelChoiceField):
    def label_from_instance(self, supplier):
        return f"{supplier.name} · {supplier.code}"


class QuotationForm(forms.Form):
    supplier = QuotationSupplierField(
        queryset=Supplier.objects.none(),
        label="Supplier",
        widget=forms.Select(attrs={"class": "input entity-picker-native"}),
        empty_label="— choose a supplier —",
    )
    reference = forms.CharField(
        max_length=60,
        label="Supplier quotation reference",
        help_text="Copy the reference exactly as it appears on the supplier’s quote. Formats vary.",
        widget=forms.TextInput(attrs={"placeholder": "e.g. ABC-QTN-2026-0148"}),
    )
    currency = forms.CharField(
        max_length=3, initial="PHP", widget=forms.TextInput(attrs={"spellcheck": "false"})
    )
    evidence_reference = forms.CharField(max_length=255, required=False, label="Quote evidence reference")
    valid_until = forms.DateField(
        required=False, widget=forms.DateInput(attrs={"type": "date"})
    )
    notes = forms.CharField(
        label="Quote notes", required=False, widget=forms.Textarea(attrs={"rows": 2})
    )

    def __init__(self, *args, tenant=None, **kwargs):
        super().__init__(*args, **kwargs)
        if tenant is not None:
            suppliers = Supplier.objects.filter(
                tenant=tenant, is_active=True
            ).order_by("name", "code")
            self.fields["supplier"].queryset = suppliers
            self.initial.setdefault("currency", tenant.default_currency or "PHP")
            if not self.is_bound and "supplier" not in self.initial:
                supplier_ids = list(suppliers.values_list("pk", flat=True)[:2])
                if len(supplier_ids) == 1:
                    self.initial["supplier"] = supplier_ids[0]
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")

    def clean_currency(self):
        currency = self.cleaned_data["currency"].upper()
        self.fields["currency"].run_validators(currency)
        return currency


class QuotationLineForm(forms.Form):
    unit_price = forms.DecimalField(
        max_digits=18,
        decimal_places=4,
        min_value=0,
        widget=forms.NumberInput(attrs={"class": "input", "inputmode": "decimal"}),
    )
    lead_time_days = forms.IntegerField(
        label="Lead time (days)",
        min_value=0,
        max_value=2_147_483_647,
        required=False,
        widget=forms.NumberInput(attrs={"class": "input", "inputmode": "numeric"}),
    )
    warranty = forms.CharField(
        max_length=160,
        required=False,
        widget=forms.TextInput(attrs={"class": "input", "placeholder": "Supplier-stated warranty"}),
    )

    def add_prefix(self, field_name):
        # Keep the existing POST names keyed by requisition line ID.
        return f"{field_name}_{self.prefix}"
