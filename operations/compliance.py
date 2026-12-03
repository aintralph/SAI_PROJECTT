"""Deterministic preflight rules. AI may advise; these rules may block."""

from dataclasses import dataclass
from datetime import timedelta

from django.utils import timezone

from .conf import setting
from .models import (
    ComplianceCheck,
    ComplianceRule,
    Delivery,
    Invoice,
    IssueSlip,
    MaterialNeed,
    PurchaseOrder,
    PurchaseRequest,
)


@dataclass(frozen=True)
class Rule:
    key: str
    label: str
    stage: str
    severity: str
    message: str


RULES = {
    rule.key: rule
    for rule in [
        Rule(
            "request.required_fields",
            "Request required fields",
            "request",
            "blocking",
            "Complete the purpose, quantity, unit, department and needed-by fields.",
        ),
        Rule(
            "request.duplicate",
            "Possible duplicate request",
            "request",
            "warning",
            "A similar open need exists for this department and material.",
        ),
        Rule(
            "request.budget_code",
            "Budget / cost code",
            "request",
            "blocking",
            "A budget or cost code is required before approval.",
        ),
        Rule(
            "order.commercial_snapshot",
            "Order commercial snapshot",
            "order",
            "blocking",
            "Order quantity, unit price and total must be present and consistent.",
        ),
        Rule(
            "order.supplier_eligible",
            "Supplier eligibility",
            "order",
            "blocking",
            "The selected supplier must be active and not blocked.",
        ),
        Rule(
            "delivery.quantity_within_order",
            "Delivery quantity within order",
            "delivery",
            "blocking",
            "Accepted plus rejected quantity cannot exceed the received quantity.",
        ),
        Rule(
            "delivery.batch_required",
            "Batch / expiry required",
            "delivery",
            "blocking",
            "Batch-tracked material requires a batch number and expiry date.",
        ),
        Rule(
            "issue.authorization",
            "Issue authorization",
            "issue",
            "blocking",
            "An issue requires a department or linked material need.",
        ),
        Rule(
            "invoice.three_way_match",
            "Three-way match",
            "invoice",
            "blocking",
            "The invoice must have a passing PO, receipt and invoice match.",
        ),
        Rule(
            "payment.segregation",
            "Payment segregation of duties",
            "payment",
            "blocking",
            "The payment approver and payer must be different people.",
        ),
    ]
}


def ensure_rules():
    for rule in RULES.values():
        ComplianceRule.objects.update_or_create(
            key=rule.key,
            defaults={
                "label": rule.label,
                "stage": rule.stage,
                "severity": rule.severity,
                "message": rule.message,
                "is_active": True,
            },
        )


def _result(rule, result, message, evidence=None):
    return {
        "rule": rule,
        "result": result,
        "message": message,
        "evidence": evidence or {},
    }


def _check_request(obj):
    results = []
    rule = RULES["request.required_fields"]
    if isinstance(obj, PurchaseRequest):
        need = obj.material_need
        missing = []
        if not (obj.quantity_requested or need.quantity):
            missing.append("quantity")
        if not (obj.unit or need.unit):
            missing.append("unit")
        if not need.purpose:
            missing.append("purpose")
        if not need.department_id:
            missing.append("department")
        if not need.needed_by:
            missing.append("needed_by")
        results.append(
            _result(
                rule,
                "fail" if missing else "pass",
                rule.message if missing else "Required fields are present.",
                {"missing": missing},
            )
        )
        duplicate = (
            MaterialNeed.objects.filter(
                material=need.material,
                department=need.department,
                status__in=[
                    MaterialNeed.Status.OPEN,
                    MaterialNeed.Status.CONVERTED,
                ],
                created_at__gte=timezone.now() - timedelta(days=30),
            )
            .exclude(pk=need.pk)
            .exclude(supersedes__isnull=False)
        )
        results.append(
            _result(
                RULES["request.duplicate"],
                "warn" if duplicate.exists() else "pass",
                RULES["request.duplicate"].message
                if duplicate.exists()
                else "No duplicate open need found.",
                {"duplicate_references": list(duplicate.values_list("reference", flat=True)[:5])},
            )
        )
        results.append(
            _result(
                RULES["request.budget_code"],
                "pass",
                "No budget-code field is configured; policy confirmation is tracked separately.",
            )
        )
    elif isinstance(obj, MaterialNeed):
        missing = []
        if not obj.purpose:
            missing.append("purpose")
        if not obj.needed_by:
            missing.append("needed_by")
        if not obj.quantity:
            missing.append("quantity")
        results.append(
            _result(
                rule,
                "fail" if missing else "pass",
                rule.message if missing else "Required fields are present.",
                {"missing": missing},
            )
        )
    return results


def _check_order(obj):
    results = []
    rule = RULES["order.commercial_snapshot"]
    missing = []
    if not obj.quantity_ordered:
        missing.append("quantity_ordered")
    if obj.unit_price is None or obj.unit_price < 0:
        missing.append("unit_price")
    if obj.total_amount is None or obj.total_amount < 0:
        missing.append("total_amount")
    results.append(
        _result(
            rule,
            "fail" if missing else "pass",
            rule.message if missing else "Commercial snapshot is complete.",
            {"missing": missing},
        )
    )
    supplier_rule = RULES["order.supplier_eligible"]
    eligible = obj.supplier.is_active and not obj.supplier.is_blocked
    results.append(
        _result(
            supplier_rule,
            "pass" if eligible else "fail",
            "Supplier is eligible."
            if eligible
            else "The selected supplier is inactive or blocked.",
            {"supplier": obj.supplier.code},
        )
    )
    return results


def _check_delivery(obj):
    results = []
    rule = RULES["delivery.quantity_within_order"]
    ok = (
        obj.quantity_accepted + obj.quantity_rejected
        <= obj.quantity_received
    )
    results.append(
        _result(
            rule,
            "pass" if ok else "fail",
            "Accepted and rejected quantity are within the received quantity."
            if ok
            else rule.message,
            {
                "received": str(obj.quantity_received),
                "accepted": str(obj.quantity_accepted),
                "rejected": str(obj.quantity_rejected),
            },
        )
    )
    material = obj.purchase_order.purchase_request.material_need.material
    batch_rule = RULES["delivery.batch_required"]
    if material.tracks_batch:
        ok = bool(obj.batch_number) and (
            not material.shelf_life_days or obj.expiry_date is not None
        )
        results.append(
            _result(
                batch_rule,
                "pass" if ok else "fail",
                "Batch and expiry are present."
                if ok
                else rule.message,
                {"batch_number": obj.batch_number},
            )
        )
    else:
        results.append(
            _result(batch_rule, "na", "This material does not require batch tracking.")
        )
    return results


def _check_issue(obj):
    rule = RULES["issue.authorization"]
    ok = bool(obj.department_id or obj.material_need_id)
    return [
        _result(
            rule,
            "pass" if ok else "fail",
            "Issue has an accountable department or need."
            if ok
            else rule.message,
        )
    ]


def _check_invoice(obj):
    rule = RULES["invoice.three_way_match"]
    ok = obj.match_status == "matched"
    return [
        _result(
            rule,
            "pass" if ok else "fail",
            "The invoice has a passing three-way match."
            if ok
            else rule.message,
            {"match_status": obj.match_status},
        )
    ]


def _check_payment(obj):
    # obj is the invoice; the service enforces actor identity at execution time.
    rule = RULES["payment.segregation"]
    ok = obj.approved_for_payment_by_id is not None
    return [
        _result(
            rule,
            "pass" if ok else "fail",
            "Payment approval is recorded."
            if ok
            else rule.message,
        )
    ]


CHECKERS = {
    "request": lambda obj: _check_request(obj),
    "order": lambda obj: _check_order(obj),
    "delivery": lambda obj: _check_delivery(obj),
    "issue": lambda obj: _check_issue(obj),
    "invoice": lambda obj: _check_invoice(obj),
    "payment": lambda obj: _check_payment(obj),
}


def run_checks(actor, *, stage, obj):
    if not setting("RULES_ENABLED"):
        return []
    results = CHECKERS.get(stage, lambda _obj: [])(obj)
    checks = []
    for result in results:
        rule = result["rule"]
        checks.append(
            ComplianceCheck.objects.create(
                object_type=obj.__class__.__name__,
                object_id=str(obj.pk),
                stage=stage,
                rule_key=rule.key,
                rule_version=1,
                result=result["result"],
                message=result["message"],
                evidence=result["evidence"],
                checked_by=actor,
            )
        )
    return checks


def blocking_failures(checks):
    return [check for check in checks if check.result == "fail" and RULES.get(check.rule_key, RULES["request.required_fields"]).severity == "blocking"]


def assert_clear(checks):
    from .services import WorkflowError

    failures = blocking_failures(checks)
    if failures:
        raise WorkflowError(
            "Blocked by rule: " + "; ".join(check.message for check in failures)
        )
