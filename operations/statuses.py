"""Single status registry used by templates and action guards."""

from dataclasses import dataclass

from .models import (
    AIReview,
    ClientDecision,
    Delivery,
    Invoice,
    IssueSlip,
    MaterialNeed,
    PurchaseOrder,
    PurchaseRequest,
    SapPosting,
    StockAdjustment,
)


@dataclass(frozen=True)
class StatusMeta:
    label: str
    tone: str
    terminal: bool = False
    description: str = ""


_STATUS = {
    MaterialNeed: {
        "open": StatusMeta("Open", "info", description="Available for request preparation."),
        "converted": StatusMeta("Converted to PR", "info", description="Linked to an active request."),
        "partially_issued": StatusMeta("Partially issued", "warning", description="Some quantity has been issued."),
        "issued": StatusMeta("Issued", "success", terminal=True, description="Issued and acknowledged."),
        "closed": StatusMeta("Closed", "neutral", terminal=True, description="Closed with an audit reason."),
        "cancelled": StatusMeta("Cancelled", "danger", terminal=True, description="Cancelled with an audit reason."),
    },
    PurchaseRequest: {
        "draft": StatusMeta("Draft", "neutral"),
        "pending_odm": StatusMeta("Pending ODM", "warning"),
        "approved": StatusMeta("Approved", "success"),
        "returned": StatusMeta("Returned", "warning", description="Correction required."),
        "rejected": StatusMeta("Rejected", "danger", terminal=True),
        "superseded": StatusMeta("Superseded", "neutral", terminal=True),
        "cancelled": StatusMeta("Cancelled", "danger", terminal=True),
    },
    PurchaseOrder: {
        "draft": StatusMeta("Draft", "neutral"),
        "site_review": StatusMeta("Pending Site Lead", "warning"),
        "strategic_approval": StatusMeta("Pending Strategic Lead", "warning"),
        "approved": StatusMeta("Approved", "success"),
        "rejected": StatusMeta("Rejected", "danger"),
        "partially_delivered": StatusMeta("Partially delivered", "warning"),
        "delivered": StatusMeta("Delivered", "success"),
        "cancelled": StatusMeta("Cancelled", "danger", terminal=True),
        "superseded": StatusMeta("Superseded", "neutral", terminal=True),
    },
    Delivery: {
        "pending_inspection": StatusMeta("Pending inspection", "warning"),
        "accepted": StatusMeta("Accepted", "success"),
        "partially_accepted": StatusMeta("Partially accepted", "warning"),
        "rejected": StatusMeta("Rejected", "danger"),
        "returned": StatusMeta("Returned", "danger", terminal=True),
    },
    IssueSlip: {
        "issued": StatusMeta("Awaiting acknowledgement", "warning"),
        "acknowledged": StatusMeta("Acknowledged", "success", terminal=True),
        "disputed": StatusMeta("Disputed", "danger"),
        "resolved": StatusMeta("Resolved", "success", terminal=True),
        "cancelled": StatusMeta("Cancelled", "neutral", terminal=True),
    },
    Invoice: {
        "logged": StatusMeta("Logged", "info"),
        "handed_off": StatusMeta("Handed off", "warning"),
        "matched": StatusMeta("Matched", "success"),
        "disputed": StatusMeta("Disputed", "danger"),
        "on_hold": StatusMeta("On hold", "warning"),
        "returned": StatusMeta("Returned", "warning"),
        "cancelled": StatusMeta("Cancelled", "danger", terminal=True),
    },
    SapPosting: {
        "pending": StatusMeta("Pending", "warning"),
        "deferred": StatusMeta("Deferred", "warning"),
        "sent": StatusMeta("Sent", "info"),
        "confirmed": StatusMeta("Confirmed", "success"),
        "failed": StatusMeta("Failed", "danger"),
        "cancelled": StatusMeta("Cancelled", "neutral", terminal=True),
        "reconciled": StatusMeta("Reconciled", "success", terminal=True),
    },
    StockAdjustment: {
        "pending": StatusMeta("Pending approval", "warning"),
        "approved": StatusMeta("Approved", "info"),
        "rejected": StatusMeta("Rejected", "danger", terminal=True),
        "posted": StatusMeta("Posted", "success", terminal=True),
        "cancelled": StatusMeta("Cancelled", "neutral", terminal=True),
    },
    ClientDecision: {
        "open": StatusMeta("Decision required", "warning"),
        "confirmed": StatusMeta("Confirmed", "success", terminal=True),
        "rejected": StatusMeta("Rejected", "danger", terminal=True),
        "deferred": StatusMeta("Deferred", "neutral"),
    },
    AIReview: {
        "pending": StatusMeta("Pending", "warning"),
        "completed": StatusMeta("Completed", "info"),
        "failed": StatusMeta("Failed", "danger"),
        "stale": StatusMeta("Stale", "warning"),
        "decided": StatusMeta("Decided", "success", terminal=True),
    },
}


def status_meta(model, status):
    return _STATUS.get(model, {}).get(
        status, StatusMeta(str(status).replace("_", " ").title(), "neutral")
    )
