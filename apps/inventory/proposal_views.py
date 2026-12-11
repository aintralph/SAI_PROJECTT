from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from common.access import can_create_requisition, has_role
from common.permissions import ROLE_STOCKROOM, ROLE_STOCKROOM_LEAD

from .models import ReplenishmentRequest
from .proposal_forms import CountVerificationForm, ProposalForm, ProposalQuantityForm
from .replenishment import (
    candidate_balances,
    create_proposal,
    prepare_draft,
    update_proposed_quantity,
    verify_count,
)
from .replenishment_estimates import quantity_estimate


def visible_proposals(user):
    if has_role(user, ROLE_STOCKROOM_LEAD):
        scope = {"requested_by": user}
    elif can_create_requisition(user):
        scope = {"assigned_requestor": user, "assignment_context__site_id": user.profile.site_id}
    elif has_role(user, ROLE_STOCKROOM):
        scope = {"assignment_context__site_id": user.profile.site_id}
    else:
        raise PermissionDenied("Replenishment proposal access is required.")
    return ReplenishmentRequest.objects.filter(
        tenant_id=user.profile.tenant_id,
        is_lead_proposal=True,
        **scope,
    ).select_related(
        "stock_balance__warehouse__site",
        "material",
        "assigned_requestor",
        "requisition",
    )


@login_required
def create(request):
    if not has_role(request.user, ROLE_STOCKROOM_LEAD):
        raise PermissionDenied("Only a Stockroom Lead can create a replenishment proposal.")
    tenant_id = request.user.profile.tenant_id
    data = request.POST if request.method == "POST" else None
    selected = request.POST.get("balance") if data is not None else request.GET.get("balance")
    form = ProposalForm(data, tenant_id=tenant_id, selected_balance=selected)
    estimate = None
    preview_error = None
    preview = data is not None and data.get("intent") == "estimate"
    if preview:
        initial = data.dict()
        initial["is_urgent"] = "is_urgent" in data
        if form.selected_balance is None:
            preview_error = "Select an eligible material and warehouse before calculating an estimate."
        else:
            try:
                count = form.fields["observed_count"].clean(data.get("observed_count"))
            except ValidationError as exc:
                preview_error = "Physical count: " + " ".join(exc.messages)
            else:
                estimate = quantity_estimate(form.selected_balance, count)
                suggested = estimate["suggested_quantity"]
                if suggested and not initial.get("quantity"):
                    try:
                        form.fields["quantity"].clean(suggested)
                    except ValidationError:
                        pass
                    else:
                        initial["quantity"] = suggested
        form = ProposalForm(tenant_id=tenant_id, selected_balance=selected, initial=initial)
    elif data is not None and form.is_valid():
        try:
            proposal = create_proposal(actor=request.user, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(
                request,
                f"{proposal.reference} assigned to {proposal.assigned_requestor.get_username()}.",
            )
            return redirect(proposal)
    return render(
        request,
        "inventory/proposal_create.html",
        {
            "form": form,
            "candidates": candidate_balances(tenant_id)[:200],
            "estimate": estimate,
            "preview_error": preview_error,
        },
        status=400 if preview_error or data is not None and not preview else 200,
    )


@login_required
def proposal_list(request):
    return render(
        request,
        "inventory/proposal_list.html",
        {
            "proposals": visible_proposals(request.user),
            "can_propose": has_role(request.user, ROLE_STOCKROOM_LEAD),
        },
    )


def _render_detail(request, proposal, *, verification_form=None, quantity_form=None, status=200):
    is_requestor = proposal.assigned_requestor_id == request.user.pk and can_create_requisition(request.user)
    is_lead = has_role(request.user, ROLE_STOCKROOM_LEAD) and proposal.requested_by_id == request.user.pk
    is_stockroom = has_role(request.user, ROLE_STOCKROOM)
    return render(
        request,
        "inventory/proposal_detail.html",
        {
            "proposal": proposal,
            "can_prepare_draft": is_requestor and not proposal.needs_verification,
            "can_edit_quantity": is_lead and not proposal.requisition_id,
            "quantity_form": quantity_form
            if quantity_form is not None
            else ProposalQuantityForm(initial={"quantity": proposal.quantity}),
            "estimate": proposal.stock_snapshot.get("estimate"),
            "verification_form": verification_form
            if verification_form is not None
            else CountVerificationForm(),
            "can_verify": is_stockroom and proposal.needs_verification,
        },
        status=status,
    )


@login_required
def proposal_detail(request, public_id):
    proposal = get_object_or_404(visible_proposals(request.user), public_id=public_id)
    return _render_detail(request, proposal)


@login_required
@require_POST
def proposal_quantity(request, public_id):
    proposal = get_object_or_404(visible_proposals(request.user), public_id=public_id)
    form = ProposalQuantityForm(request.POST)
    if form.is_valid():
        try:
            update_proposed_quantity(actor=request.user, proposal=proposal, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, f"{proposal.reference}: proposed quantity updated.")
            return redirect(proposal)
    return _render_detail(request, proposal, quantity_form=form, status=400)


@login_required
@require_POST
def proposal_draft(request, public_id):
    proposal = get_object_or_404(visible_proposals(request.user), public_id=public_id)
    try:
        requisition = prepare_draft(actor=request.user, proposal=proposal)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect(proposal)
    messages.success(request, f"{requisition.reference} is saved as a draft. Submit it when ready for ODM review.")
    return redirect(requisition)


@login_required
@require_POST
def proposal_verify(request, public_id):
    proposal = get_object_or_404(visible_proposals(request.user), public_id=public_id)
    form = CountVerificationForm(request.POST)
    if form.is_valid():
        try:
            matched = verify_count(actor=request.user, proposal=proposal, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            if matched:
                messages.success(request, "Count verified. The assigned Requestor can prepare the PR draft.")
            else:
                messages.warning(request, "Count evidence recorded. PR drafting remains blocked.")
            return redirect(proposal)
    return _render_detail(request, proposal, verification_form=form, status=400)
