from django import forms

from apps.catalog.models import Material


class StockUrgencyForm(forms.Form):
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
            "Urgent stockroom requests bypass approvals and go "
            "directly to Purchasing."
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
