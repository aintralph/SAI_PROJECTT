from django import forms

from apps.catalog.models import Supplier
from apps.requisitions.models import Requisition

from .models import RFQ


class RFQForm(forms.ModelForm):
    class Meta:
        model = RFQ
        fields = ["requisition", "due_at", "notes"]
        widgets = {
            "due_at": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, tenant=None, **kwargs):
        super().__init__(*args, **kwargs)
        if tenant is not None:
            self.fields["requisition"].queryset = Requisition.objects.filter(
                tenant=tenant,
                status__in=[
                    Requisition.Status.APPROVED,
                    Requisition.Status.URGENT,
                ],
            ).select_related("requester").order_by(
                "-is_urgent", "-urgency_source", "-created_at"
            )
        self.fields["requisition"].label = "Requisition"
        self.fields["requisition"].empty_label = "— choose an approved or urgent requisition —"
        self.fields["due_at"].label = "Quotation due date"
        self.fields["notes"].label = "Notes / supplier instructions"
        self.fields["notes"].widget.attrs.setdefault(
            "placeholder",
            "Include delivery terms, sample requirements, or food-safety/technical documents.",
        )
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")


class QuotationForm(forms.Form):
    supplier = forms.ModelChoiceField(
        queryset=Supplier.objects.none(),
        label="Supplier",
        empty_label="— choose a supplier —",
    )
    reference = forms.CharField(max_length=60, label="Supplier quotation reference")
    currency = forms.CharField(max_length=3, initial="PHP")
    valid_until = forms.DateField(
        required=False, widget=forms.DateInput(attrs={"type": "date"})
    )
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, tenant=None, **kwargs):
        super().__init__(*args, **kwargs)
        if tenant is not None:
            self.fields["supplier"].queryset = Supplier.objects.filter(
                tenant=tenant, is_active=True
            ).order_by("name")
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")
