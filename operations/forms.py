from decimal import Decimal

from django import forms
from django.utils import timezone

from .models import (
    Attachment,
    ClientDecision,
    CreditNote,
    Delivery,
    Invoice,
    IssueSlip,
    Material,
    MaterialBatch,
    MaterialNeed,

    PurchaseOrder,
    PurchaseRequest,
    Quotation,
    StockAdjustment,
)
from .units import (
    UNIT_DECIMAL_PLACES,
    format_quantity,
    quantity_precision_error,
)


def _style(field):
    widget = field.widget
    if isinstance(widget, forms.CheckboxInput):
        widget.attrs["class"] = "checkbox"
    elif isinstance(widget, forms.Textarea):
        widget.attrs["class"] = "input"
        widget.attrs.setdefault("rows", 3)
    else:
        widget.attrs["class"] = "input"


def _style_all(form):
    for field in form.fields.values():
        _style(field)


def _material_label(material):
    return f"{material.code} · {material.name} ({material.unit})"


def _department_label(department):
    return f"{department.code} · {department.name}"


def _supplier_label(supplier):
    return f"{supplier.code} · {supplier.name}"


def _need_label(need):
    return (
        f"{need.reference} · {need.material.name} · "
        f"{format_quantity(need.quantity, need.unit or need.material.unit)}"
    )


def _purchase_request_label(purchase_request):
    return (
        f"{purchase_request.reference} · "
        f"{purchase_request.material_need.material.name}"
    )


def _quotation_label(quotation):
    return f"{quotation.reference} · {quotation.supplier.name} · {quotation.total_amount}"


def _purchase_order_label(purchase_order):
    return f"{purchase_order.reference} · {purchase_order.supplier.name}"


def _delivery_label(delivery):
    return f"{delivery.reference} · {delivery.purchase_order.reference}"


# ---------------------------------------------------------------------------
# Stage 1 - End User: Material Need
# ---------------------------------------------------------------------------
class MaterialUnitSelect(forms.Select):
    def create_option(
        self, name, value, label, selected, index, subindex=None, attrs=None
    ):
        option = super().create_option(
            name, value, label, selected, index, subindex=subindex, attrs=attrs
        )
        material = getattr(value, "instance", None)
        if material is not None:
            option["attrs"]["data-unit"] = material.unit
            option["attrs"]["data-stock"] = str(material.stock_on_hand)
            option["attrs"]["data-reorder"] = str(material.reorder_level)
        return option


class MaterialNeedForm(forms.ModelForm):
    material = forms.ModelChoiceField(
        queryset=Material.objects.none(),
        required=False,
        label="Standard material",
        empty_label="-- choose a standard material --",
        widget=MaterialUnitSelect,
    )
    unit = forms.CharField(
        max_length=30,
        required=False,
        label="Unit",
        help_text="Required for non-standard items. Standard items use the selected material's unit.",
    )

    class Meta:
        model = MaterialNeed
        fields = [
            "item_type",
            "material",
            "department",
            "area",
            "description",
            "unit",
            "specification",
            "quantity",
            "needed_by",
            "purpose",
        ]
        widgets = {
            "item_type": forms.RadioSelect,
            "needed_by": forms.DateInput(attrs={"type": "date"}),
            "quantity": forms.NumberInput(attrs={"step": "0.01"}),
        }
        labels = {
            "item_type": "Item type",
            "material": "Standard material",
            "department": "Department",
            "area": "Area / Machine",
            "description": "Material description (required for non-standard items)",
            "unit": "Unit",
            "specification": "Specification",
            "quantity": "Quantity needed",
            "needed_by": "Required by",
            "purpose": "Purpose / justification",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)
        self.initial.setdefault("item_type", None)
        self.fields["item_type"].initial = None
        self.fields["item_type"].help_text = (
            "Choose a standard item to select an existing material, or a "
            "non-standard item to describe a new material without an SAP code."
        )
        self.fields["department"].queryset = self.fields[
            "department"
        ].queryset.order_by("name")
        self.fields["material"].queryset = Material.objects.filter(
            is_non_standard=False
        ).order_by("name")
        self.fields["material"].label_from_instance = _material_label
        self.fields["area"].required = True
        self.fields["description"].required = False
        self.fields["specification"].required = False
        self.fields["unit"].required = False
        self.fields["needed_by"].required = True
        self.fields["purpose"].required = True
        self.fields["material"].help_text = (
            "Search by material code or name. Standard items use an existing material record."
        )
        self.count_unit_values = ",".join(
            unit for unit, places in UNIT_DECIMAL_PLACES.items() if places == 0
        )

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        if quantity <= 0:
            raise forms.ValidationError("Quantity must be greater than zero.")
        return quantity

    def clean_needed_by(self):
        needed_by = self.cleaned_data["needed_by"]
        if needed_by is not None and needed_by < timezone.localdate():
            raise forms.ValidationError("Required-by date cannot be in the past.")
        return needed_by

    def clean(self):
        cleaned = super().clean()
        item_type = cleaned.get("item_type")
        material = cleaned.get("material")
        description = (cleaned.get("description") or "").strip()
        unit = (cleaned.get("unit") or "").strip()

        if item_type == MaterialNeed.ItemType.STANDARD:
            if material is None:
                self.add_error(
                    "material",
                    "Select an existing standard material.",
                )
            else:
                cleaned["unit"] = material.unit
                cleaned["description"] = ""
        elif item_type == MaterialNeed.ItemType.NON_STANDARD:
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

        quantity = cleaned.get("quantity")
        if quantity is not None:
            error = quantity_precision_error(quantity, cleaned.get("unit", ""))
            if error:
                self.add_error("quantity", error)
        return cleaned


# ---------------------------------------------------------------------------
# Stage 2 - PR Creator: Purchase Request
# ---------------------------------------------------------------------------
class PurchaseRequestForm(forms.ModelForm):
    material_need = forms.ModelChoiceField(
        queryset=MaterialNeed.objects.none(),
        label="Source material need",
        empty_label="-- choose an open need --",
    )

    class Meta:
        model = PurchaseRequest
        fields = ["material_need", "sap_pr_number", "decision_notes"]
        labels = {
            "sap_pr_number": "PR reference (optional)",
            "decision_notes": "Notes / remarks",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)
        self.fields["material_need"].queryset = MaterialNeed.objects.filter(
            status=MaterialNeed.Status.OPEN
        ).select_related("material", "department").order_by("-created_at")
        self.fields["material_need"].label_from_instance = _need_label
        self.fields["sap_pr_number"].required = False
        self.fields["sap_pr_number"].help_text = (
            "Filled from SAP when connected; leave blank otherwise."
        )
        self.fields["decision_notes"].required = False


# ---------------------------------------------------------------------------
# Stage 3 - ODM: PR Decision
# ---------------------------------------------------------------------------
class ODMDecisionForm(forms.Form):
    DECISION_CHOICES = [
        (PurchaseRequest.Status.APPROVED, "Approve"),
        (PurchaseRequest.Status.RETURNED, "Return for correction"),
        (PurchaseRequest.Status.REJECTED, "Reject"),
    ]
    decision = forms.ChoiceField(choices=DECISION_CHOICES, widget=forms.RadioSelect)
    decision_notes = forms.CharField(
        label="Reason / notes (required when returning or rejecting)",
        widget=forms.Textarea(attrs={"rows": 3}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["decision_notes"])

    def clean(self):
        cleaned = super().clean()
        decision = cleaned.get("decision")
        notes = cleaned.get("decision_notes", "").strip()
        if decision in (
            PurchaseRequest.Status.RETURNED,
            PurchaseRequest.Status.REJECTED,
        ) and not notes:
            raise forms.ValidationError(
                "A reason is required when returning or rejecting a request."
            )
        return cleaned


# ---------------------------------------------------------------------------
# Stage 4 - Specialist: Quotation
# ---------------------------------------------------------------------------
class QuotationForm(forms.ModelForm):
    purchase_request = forms.ModelChoiceField(
        queryset=PurchaseRequest.objects.none(),
        label="Approved purchase request",
        empty_label="-- choose an approved request --",
    )

    class Meta:
        model = Quotation
        fields = [
            "purchase_request",
            "supplier",
            "unit_price",
            "total_amount",
            "currency",
            "valid_until",
            "lead_time_days",
            "payment_terms",
            "warranty",
            "score",
            "notes",
        ]
        labels = {
            "supplier": "Supplier",
            "unit_price": "Unit price",
            "total_amount": "Total amount",
            "currency": "Currency",
            "valid_until": "Quote valid until",
            "lead_time_days": "Lead time (days)",
            "payment_terms": "Payment terms",
            "warranty": "Warranty",
            "score": "Weighted score (optional)",
            "notes": "Notes",
        }
        widgets = {"valid_until": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)
        self.fields["purchase_request"].queryset = PurchaseRequest.objects.filter(
            status=PurchaseRequest.Status.APPROVED
        ).select_related("material_need__material").order_by("-created_at")
        self.fields["purchase_request"].label_from_instance = _purchase_request_label
        self.fields["supplier"].label_from_instance = _supplier_label
        self.fields["lead_time_days"].required = False
        self.fields["payment_terms"].required = False
        self.fields["warranty"].required = False
        self.fields["score"].required = False
        self.fields["notes"].required = False
        self.fields["valid_until"].required = False
        self.fields["currency"].initial = self.fields["currency"].initial or "USD"

    def clean_valid_until(self):
        value = self.cleaned_data.get("valid_until")
        if value is not None and value < timezone.localdate():
            raise forms.ValidationError("The quote validity date cannot be in the past.")
        return value

    def clean_unit_price(self):
        value = self.cleaned_data["unit_price"]
        if value < 0:
            raise forms.ValidationError("Unit price cannot be negative.")
        return value

    def clean_total_amount(self):
        value = self.cleaned_data["total_amount"]
        if value < 0:
            raise forms.ValidationError("Total amount cannot be negative.")
        return value


class QuotationSelectionForm(forms.Form):
    notes = forms.CharField(
        label="Selection justification",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["notes"])


class SelectQuotationForm(forms.Form):
    """Specialist picks the winning quotation before creating the PO."""

    quotation = forms.ModelChoiceField(
        queryset=Quotation.objects.none(),
        label="Select the winning quotation",
        empty_label="-- choose one --",
    )
    notes = forms.CharField(
        label="Selection justification (required if scores are tied)",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, purchase_request, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["quotation"].queryset = Quotation.objects.filter(
            purchase_request=purchase_request
        ).select_related("supplier")
        self.fields["quotation"].label_from_instance = _quotation_label
        _style_all(self)


# ---------------------------------------------------------------------------
# Stage 5 - Specialist: Purchase Order
# ---------------------------------------------------------------------------
class PurchaseOrderForm(forms.ModelForm):
    purchase_request = forms.ModelChoiceField(
        queryset=PurchaseRequest.objects.none(),
        label="Approved purchase request",
        empty_label="-- choose an approved request --",
    )
    quotation = forms.ModelChoiceField(
        queryset=Quotation.objects.none(),
        label="Selected quotation",
        empty_label="-- choose a selected quotation --",
    )
    total_amount = forms.DecimalField(
        label="Total order amount",
        min_value=Decimal("0"),
        required=False,
        max_digits=12,
        decimal_places=2,
    )
    amount_override_reason = forms.CharField(
        label="Reason for overriding the quotation total",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )

    class Meta:
        model = PurchaseOrder
        fields = [
            "purchase_request",
            "quotation",
            "sap_po_number",
            "total_amount",
            "amount_override_reason",
        ]
        labels = {
            "sap_po_number": "PO reference (optional)",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)
        self.fields["purchase_request"].queryset = PurchaseRequest.objects.filter(
            status=PurchaseRequest.Status.APPROVED
        ).select_related("material_need__material").order_by("-created_at")
        self.fields["purchase_request"].label_from_instance = _purchase_request_label
        self.fields["quotation"].queryset = Quotation.objects.filter(
            is_selected=True,
            purchase_request__status=PurchaseRequest.Status.APPROVED,
        ).select_related("purchase_request", "supplier").order_by("-created_at")
        self.fields["quotation"].label_from_instance = _quotation_label
        self.fields["sap_po_number"].required = False
        self.fields["sap_po_number"].help_text = (
            "Filled from SAP when connected; leave blank otherwise."
        )

    def clean(self):
        cleaned = super().clean()
        purchase_request = cleaned.get("purchase_request")
        quotation = cleaned.get("quotation")
        if purchase_request and quotation:
            if quotation.purchase_request_id != purchase_request.id:
                self.add_error(
                    "quotation",
                    "The selected quotation does not belong to this request.",
                )
            elif not quotation.is_selected:
                self.add_error("quotation", "Select the winning quotation first.")
            elif not cleaned.get("total_amount"):
                cleaned["total_amount"] = quotation.total_amount
        return cleaned


class POReviewForm(forms.Form):
    """Site Lead endorses or returns the PO."""
    CHOICES = [
        ("endorse", "Endorse (send to Strategic Lead)"),
        ("return", "Return to Specialist"),
    ]
    decision = forms.ChoiceField(choices=CHOICES, widget=forms.RadioSelect)
    notes = forms.CharField(
        label="Notes (required when returning)",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["notes"])

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("decision") == "return" and not cleaned.get("notes", "").strip():
            raise forms.ValidationError("A reason is required when returning.")
        return cleaned


class POApprovalForm(forms.Form):
    """Strategic Lead approves or rejects the PO."""
    CHOICES = [
        (PurchaseOrder.Status.APPROVED, "Approve"),
        (PurchaseOrder.Status.REJECTED, "Reject"),
    ]
    decision = forms.ChoiceField(choices=CHOICES, widget=forms.RadioSelect)
    notes = forms.CharField(
        label="Notes (required when rejecting)",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["notes"])

    def clean(self):
        cleaned = super().clean()
        if (
            cleaned.get("decision") == PurchaseOrder.Status.REJECTED
            and not cleaned.get("notes", "").strip()
        ):
            raise forms.ValidationError("A reason is required when rejecting.")
        return cleaned


# ---------------------------------------------------------------------------
# Stage 6 - SIC: Delivery / Goods Receipt
# ---------------------------------------------------------------------------
class DeliveryForm(forms.ModelForm):
    purchase_order = forms.ModelChoiceField(
        queryset=PurchaseOrder.objects.none(),
        label="Approved purchase order",
        empty_label="-- choose an approved order --",
    )
    sap_gr_number = forms.CharField(
        label="GR reference (optional, may be deferred)",
        max_length=50,
        required=False,
        help_text="Leave blank if the GR reference will be entered later. Stock posts only after acceptance.",
    )

    class Meta:
        model = Delivery
        fields = [
            "purchase_order",
            "delivery_date",
            "quantity_received",
            "sap_gr_number",
            "remarks",
        ]
        widgets = {
            "delivery_date": forms.DateInput(attrs={"type": "date"}),
        }
        labels = {
            "delivery_date": "Delivery date",
            "quantity_received": "Quantity received",
            "remarks": "Condition / remarks",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)
        self.fields["purchase_order"].queryset = PurchaseOrder.objects.filter(
            status__in=[
                PurchaseOrder.Status.APPROVED,
                PurchaseOrder.Status.PARTIALLY_DELIVERED,
            ]
        ).select_related("supplier").order_by("-created_at")
        self.fields["purchase_order"].label_from_instance = _purchase_order_label
        self.fields["remarks"].required = False

    def clean_quantity_received(self):
        quantity = self.cleaned_data["quantity_received"]
        if quantity <= 0:
            raise forms.ValidationError("Quantity received must be greater than zero.")
        return quantity


# ---------------------------------------------------------------------------
# Stage 7 - DCT: Invoice logging
# ---------------------------------------------------------------------------
class InvoiceForm(forms.ModelForm):
    purchase_order = forms.ModelChoiceField(
        queryset=PurchaseOrder.objects.none(),
        label="Purchase order",
        empty_label="-- choose an approved order --",
    )
    delivery = forms.ModelChoiceField(
        queryset=Delivery.objects.none(),
        label="Delivery / GR record (optional)",
        required=False,
        empty_label="-- no specific delivery --",
    )

    class Meta:
        model = Invoice
        fields = [
            "purchase_order",
            "delivery",
            "invoice_number",
            "invoice_date",
            "amount",
            "currency",
            "quantity_invoiced",
            "remarks",
        ]
        widgets = {
            "invoice_date": forms.DateInput(attrs={"type": "date"}),
        }
        labels = {
            "invoice_number": "Supplier invoice number",
            "invoice_date": "Invoice date",
            "amount": "Invoice amount",
            "currency": "Currency",
            "quantity_invoiced": "Quantity invoiced",
            "remarks": "Remarks",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)
        self.fields["purchase_order"].queryset = PurchaseOrder.objects.filter(
            status__in=[
                PurchaseOrder.Status.APPROVED,
                PurchaseOrder.Status.PARTIALLY_DELIVERED,
                PurchaseOrder.Status.DELIVERED,
            ]
        ).select_related("supplier").order_by("-created_at")
        self.fields["purchase_order"].label_from_instance = _purchase_order_label
        self.fields["delivery"].queryset = Delivery.objects.select_related(
            "purchase_order"
        ).order_by("-created_at")
        self.fields["delivery"].label_from_instance = _delivery_label
        self.fields["remarks"].required = False
        self.fields["invoice_date"].required = False
        self.fields["quantity_invoiced"].required = False
        self.fields["currency"].required = False
        self.fields["currency"].initial = "USD"

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount < 0:
            raise forms.ValidationError("The invoice amount cannot be negative.")
        return amount

    def clean(self):
        cleaned = super().clean()
        purchase_order = cleaned.get("purchase_order")
        delivery = cleaned.get("delivery")
        if purchase_order and delivery and delivery.purchase_order_id != purchase_order.id:
            self.add_error(
                "delivery",
                "The selected delivery does not belong to this purchase order.",
            )
        return cleaned


class InvoiceCorrectionForm(forms.Form):
    invoice_number = forms.CharField(label="Supplier invoice number", max_length=80)
    invoice_date = forms.DateField(
        label="Invoice date",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    quantity_invoiced = forms.DecimalField(
        label="Quantity invoiced",
        max_digits=12,
        decimal_places=2,
        required=False,
    )
    amount = forms.DecimalField(
        label="Invoice amount",
        max_digits=12,
        decimal_places=2,
    )
    remarks = forms.CharField(
        label="Correction notes",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount < 0:
            raise forms.ValidationError("The invoice amount cannot be negative.")
        return amount


class AccountingReviewForm(forms.Form):
    """Accounting records one of four outcomes."""
    OUTCOME_CHOICES = [
        (Invoice.Status.MATCHED, "Matched - ordered, received and invoiced agree"),
        (Invoice.Status.DISPUTED, "Disputed - price or quantity differs"),
        (Invoice.Status.ON_HOLD, "On hold - invoice received but goods not yet in"),
        (Invoice.Status.RETURNED, "Returned - sent back to DCT or Procurement"),
    ]
    outcome = forms.ChoiceField(choices=OUTCOME_CHOICES, widget=forms.RadioSelect)
    remarks = forms.CharField(
        label="Remarks (required for disputed, on hold, or returned)",
        widget=forms.Textarea(attrs={"rows": 3}),
        required=False,
    )
    override_match = forms.BooleanField(
        label="Override a failed three-way match (requires a reason)",
        required=False,
    )
    override_reason = forms.CharField(
        label="Override reason",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["remarks"])
        _style(self.fields["override_reason"])

    def clean(self):
        cleaned = super().clean()
        outcome = cleaned.get("outcome")
        if outcome in (
            Invoice.Status.DISPUTED,
            Invoice.Status.ON_HOLD,
            Invoice.Status.RETURNED,
        ) and not cleaned.get("remarks", "").strip():
            raise forms.ValidationError("Remarks are required for this outcome.")
        if cleaned.get("override_match") and not cleaned.get(
            "override_reason", ""
        ).strip():
            raise forms.ValidationError(
                "An override reason is required when overriding the match."
            )
        return cleaned


# ---------------------------------------------------------------------------
# Stage 8 - SIC: Issue Slip
# ---------------------------------------------------------------------------
class IssueSlipForm(forms.ModelForm):
    class Meta:
        model = IssueSlip
        fields = ["material", "department", "quantity_issued", "material_need"]
        labels = {
            "material": "Material to issue",
            "department": "Requesting department",
            "quantity_issued": "Quantity to issue",
            "material_need": "Linked material need (recommended)",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)
        self.fields["material"].queryset = Material.objects.order_by("name")
        self.fields["material"].label_from_instance = _material_label
        self.fields["department"].label_from_instance = _department_label
        self.fields["material_need"].queryset = MaterialNeed.objects.exclude(
            status=MaterialNeed.Status.CLOSED
        ).select_related("material", "department").order_by("-created_at")
        self.fields["material_need"].label_from_instance = _need_label
        self.fields["material_need"].required = False
        self.fields["department"].required = False

    def clean_quantity_issued(self):
        quantity = self.cleaned_data["quantity_issued"]
        if quantity <= 0:
            raise forms.ValidationError("Quantity must be greater than zero.")
        return quantity

    def clean(self):
        cleaned = super().clean()
        material = cleaned.get("material")
        need = cleaned.get("material_need")
        department = cleaned.get("department")
        if need:
            if material and need.material_id != material.id:
                self.add_error(
                    "material",
                    "The selected material does not match the linked need.",
                )
            if department and need.department_id != department.id:
                self.add_error(
                    "department",
                    "The department does not match the linked need.",
                )
        elif not department:
            self.add_error(
                "department",
                "Select a department when no material need is linked.",
            )
        return cleaned


class AcknowledgeIssueForm(forms.Form):
    """End user accepts or flags a condition issue."""
    CHOICES = [
        ("accept", "Acknowledge - received in good condition"),
        ("flag", "Dispute - condition issue noted"),
    ]
    decision = forms.ChoiceField(choices=CHOICES, widget=forms.RadioSelect)
    remark = forms.CharField(
        label="Condition remark (required when disputing)",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )
    quantity_disputed = forms.DecimalField(
        label="Disputed quantity (leave blank for the full issue)",
        max_digits=12,
        decimal_places=2,
        required=False,
        min_value=0,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["remark"])
        _style(self.fields["quantity_disputed"])

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("decision") == "flag" and not cleaned.get("remark", "").strip():
            raise forms.ValidationError("Please describe the condition issue.")
        return cleaned


# ---------------------------------------------------------------------------
# Stock adjustment
# ---------------------------------------------------------------------------
class StockAdjustmentForm(forms.Form):
    material = forms.ModelChoiceField(
        queryset=Material.objects.none(),
        label="Material",
    )
    delta = forms.DecimalField(
        label="Quantity change (+ receipt / - issue)",
        max_digits=12,
        decimal_places=2,
    )
    reason = forms.CharField(
        label="Reason for the adjustment",
        max_length=200,
    )
    note = forms.CharField(
        label="Additional note (optional)",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)
        self.fields["material"].queryset = Material.objects.order_by("name")
        self.fields["material"].label_from_instance = _material_label

    def clean_delta(self):
        delta = self.cleaned_data["delta"]
        if delta == 0:
            raise forms.ValidationError("The quantity change cannot be zero.")
        return delta


# Keep the old DemonstrationForm so nothing breaks in imports.
class DemonstrationForm(forms.Form):
    demonstration_value = forms.CharField(
        label="Demonstration field",
        help_text="Not connected to a database.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "input"


# ---------------------------------------------------------------------------
# Lifecycle / exception-path forms
# ---------------------------------------------------------------------------
class ReasonForm(forms.Form):
    reason = forms.CharField(
        label="Reason",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["reason"])


class CancelIssueForm(forms.Form):
    reason = forms.CharField(
        label="Reason",
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    restore_stock = forms.ChoiceField(
        label="Stock treatment",
        choices=[
            ("yes", "Return the issued quantity to stock"),
            ("no", "Write off the issued quantity (do not restore stock)"),
        ],
        initial="yes",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)


class OptionalReasonForm(forms.Form):
    reason = forms.CharField(
        label="Reason (optional)",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["reason"])


class RequestRevisionForm(forms.Form):
    reason = forms.CharField(
        label="Why is this revision needed?",
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    notes = forms.CharField(
        label="Notes for ODM",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)


class OrderRevisionForm(forms.Form):
    reason = forms.CharField(
        label="Why is this order being revised?",
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    total_amount = forms.DecimalField(
        label="Revised total amount",
        min_value=Decimal("0"),
        max_digits=12,
        decimal_places=2,
    )
    notes = forms.CharField(
        label="Notes",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)


class DeliveryAcceptanceForm(forms.Form):
    quantity_accepted = forms.DecimalField(
        label="Quantity accepted",
        max_digits=12,
        decimal_places=2,
    )
    quantity_rejected = forms.DecimalField(
        label="Quantity rejected",
        max_digits=12,
        decimal_places=2,
        initial=Decimal("0"),
    )
    gr_reference = forms.CharField(
        label="GR reference (optional)",
        max_length=50,
        required=False,
    )
    batch_number = forms.CharField(
        label="Batch / lot number (required for batch-tracked material)",
        max_length=60,
        required=False,
    )
    expiry_date = forms.DateField(
        label="Expiry date",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    notes = forms.CharField(
        label="Inspection notes",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)


class DeliveryRejectionForm(forms.Form):
    reason = forms.CharField(
        label="Why is the delivery rejected?",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["reason"])


class DeliveryReturnForm(forms.Form):
    quantity = forms.DecimalField(
        label="Quantity to return",
        max_digits=12,
        decimal_places=2,
    )
    reason = forms.CharField(
        label="Return reason",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)


class RejectionDispositionForm(forms.Form):
    disposition = forms.ChoiceField(
        label="Rejected quantity disposition",
        choices=Delivery.RejectionDisposition.choices,
    )
    notes = forms.CharField(
        label="Disposition notes",
        widget=forms.Textarea(attrs={"rows": 3}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)


class IssueResolutionForm(forms.Form):
    resolution = forms.ChoiceField(
        label="Resolution",
        choices=[
            ("restocked", "Return to stock"),
            ("replaced", "Replace the issued material"),
            ("written_off", "Write off"),
            ("accepted", "Accepted as-is"),
        ],
        widget=forms.RadioSelect,
    )
    notes = forms.CharField(
        label="Resolution notes",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["notes"])


class PaymentApprovalForm(forms.Form):
    notes = forms.CharField(
        label="Payment approval notes",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["notes"])


class PaymentRecordForm(forms.Form):
    amount = forms.DecimalField(
        label="Amount paid",
        max_digits=12,
        decimal_places=2,
    )
    reference = forms.CharField(label="Payment reference", max_length=80)
    method = forms.CharField(label="Payment method", max_length=30, required=False)
    paid_at = forms.DateTimeField(
        label="Paid at",
        required=False,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
    )
    notes = forms.CharField(
        label="Notes",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)


class PaymentReversalForm(forms.Form):
    reason = forms.CharField(
        label="Reversal reason",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["reason"])


class CreditNoteForm(forms.Form):
    reference = forms.CharField(label="Credit note reference", max_length=80)
    amount = forms.DecimalField(
        label="Credit amount",
        max_digits=12,
        decimal_places=2,
    )
    reason = forms.CharField(
        label="Credit note reason",
        widget=forms.Textarea(attrs={"rows": 2}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)


class StockAdjustmentRequestForm(forms.Form):
    material = forms.ModelChoiceField(
        queryset=Material.objects.none(),
        label="Material",
    )
    delta = forms.DecimalField(
        label="Quantity change (+ receipt / - issue)",
        max_digits=12,
        decimal_places=2,
    )
    batch = forms.ModelChoiceField(
        label="Batch (required for batch-tracked material)",
        queryset=MaterialBatch.objects.none(),
        required=False,
    )
    reason_code = forms.CharField(

        label="Reason code",
        max_length=40,
        help_text="For example: count_variance, damage, expiry, correction.",
    )
    note = forms.CharField(
        label="Additional note",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)
        self.fields["material"].queryset = Material.objects.order_by("name")
        self.fields["material"].label_from_instance = _material_label
        self.fields["batch"].queryset = MaterialBatch.objects.select_related(
            "material"
        ).order_by("material__code", "expiry_date", "batch_number")

    def clean(self):
        cleaned = super().clean()
        material = cleaned.get("material")
        batch = cleaned.get("batch")
        if material and material.tracks_batch and batch is None:
            self.add_error("batch", "Select the batch for this tracked material.")
        if material and batch and batch.material_id != material.id:
            self.add_error("batch", "The batch does not belong to this material.")
        return cleaned

    def clean_delta(self):
        delta = self.cleaned_data["delta"]
        if delta == 0:
            raise forms.ValidationError("The quantity change cannot be zero.")
        return delta


class StockAdjustmentDecisionForm(forms.Form):

    decision = forms.ChoiceField(
        choices=[
            (StockAdjustment.Status.APPROVED, "Approve"),
            (StockAdjustment.Status.REJECTED, "Reject"),
        ],
        widget=forms.RadioSelect,
    )
    notes = forms.CharField(
        label="Decision notes",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["notes"])


class SapReconcileForm(forms.Form):
    document_number = forms.CharField(
        label="SAP document number",
        max_length=60,
    )
    notes = forms.CharField(
        label="Reconciliation notes",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)


class ClientDecisionForm(forms.Form):
    status = forms.ChoiceField(
        label="Decision",
        choices=[
            (ClientDecision.Status.CONFIRMED, "Confirm"),
            (ClientDecision.Status.REJECTED, "Reject"),
            (ClientDecision.Status.DEFERRED, "Defer"),
        ],
        widget=forms.RadioSelect,
    )
    decision = forms.CharField(
        label="Decision / policy text",
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    evidence = forms.CharField(
        label="Evidence / reference",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)


class AttachmentForm(forms.ModelForm):
    class Meta:
        model = Attachment
        fields = ["file", "description"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)
        self.fields["description"].required = False

    def clean_file(self):
        upload = self.cleaned_data["file"]
        if upload.size > 10 * 1024 * 1024:
            raise forms.ValidationError("Attachments are limited to 10 MB.")
        allowed = {
            "application/pdf",
            "image/png",
            "image/jpeg",
            "text/plain",
        }
        if getattr(upload, "content_type", "") not in allowed:
            raise forms.ValidationError(
                "Upload a PDF, PNG, JPEG, or plain-text file."
            )
        return upload



class AIDecisionForm(forms.Form):
    decision = forms.ChoiceField(
        label="What did you do with the AI review?",
        choices=[
            ("agree", "Agree with the recommendation"),
            ("override", "Override the recommendation"),
            ("dismiss", "Dismiss the review"),
        ],
        widget=forms.RadioSelect,
    )
    reason = forms.CharField(
        label="Reason (required for override or dismissal)",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["reason"])

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("decision") in {"override", "dismiss"} and not cleaned.get(
            "reason", ""
        ).strip():
            raise forms.ValidationError("A reason is required for this decision.")
        return cleaned


class ComplianceOverrideForm(forms.Form):
    reason = forms.CharField(
        label="Why is the warning being overridden?",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self.fields["reason"])


class PODispatchForm(forms.Form):
    method = forms.ChoiceField(
        label="Dispatch method",
        choices=[
            ("email", "Email"),
            ("portal", "Supplier portal"),
            ("manual", "Manual / hand delivery"),
        ],
    )
    reference = forms.CharField(
        label="Dispatch reference",
        max_length=80,
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_all(self)
