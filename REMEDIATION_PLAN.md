# Remediation Plan — Indirect Material Procurement and Inventory

| Field | Value |
|---|---|
| Repository | `SAI_PROJECTT` (Django) |
| Baseline commit | `b76852f` |
| Plan date | 2026-12-02 |
| Status | Implementation-ready; Phase 0 starts on approval |
| Primary subject | Django procurement and inventory workflow in `operations/` and `accounts/` |
| Comparison reference | `mercaid` — **pending**, path or repository URL not yet supplied |
| Document owner | Engineering lead |
| Decision owner | Product owner and backend/security owner |

This document is the durable remediation plan for the Django indirect material procurement and inventory system. It replaces the earlier flowchart review that referenced diagram node identifiers. Every stage below is named by its business function, not by a diagram identifier.

The plan is deliberately sequenced. Do not ship Phase 2 work before Phase 1 closes the dead ends, and do not describe the system as "flow-complete" until Phase 1 is released. The AI layer is Phase 4 and is advisory only. No AI path may change a record status, approve a purchase order, release stock, or replace a human capability check.

---

## 0. How to use this plan

1. Work phases in order. Each phase has a release gate and a rollback point.
2. Treat every migration number, model field, service signature, URL name, form class, template name, capability string, audit event, and test name in this document as the implementation contract.
3. If an implementation detail must change, update this document in the same pull request. The plan is the source of truth for scope.
4. Any item marked **Decision** in Phase 0 is resolved with a recommended default. The product owner may override it before Phase 0 exits, but the override must be recorded in this file.
5. The `mercaid` comparison is not part of the critical path. When the reference is supplied, add a comparison appendix; do not delay Phases 0–4 for it.

### 0.1 Non-negotiable invariants

| ID | Invariant |
|---|---|
| INV-01 | Stock increases only after a delivery is accepted. Recording a delivery never posts stock. |
| INV-02 | Stock decreases only through an issue, an approved adjustment, or a return/reversal that references the original movement. |
| INV-03 | A rejected purchase request or purchase order never blocks the material need or the request forever. A structured revision or cancellation path always exists. |
| INV-04 | A disputed issue always has a resolution path that either restores stock, replaces the item, or records an explicit acceptance with a reason. |
| INV-05 | Every invoice outcome after Accounting review can be reopened by an authorised finance user with a reason. Payment is a separate, auditable state. |
| INV-06 | Every SAP-bound action is represented by a `SapPosting` row with an idempotency key and an explicit status. "Deferred" is visible and never rendered as posted. |
| INV-07 | Every irreversible POST action requires a server-validated confirmation and an idempotency key. Client-side `data-once` is not a control. |
| INV-08 | AI output is advisory. It is stored, displayed, and audited, but it cannot change a status or bypass a capability check. |
| INV-09 | Deterministic policy rules may block an action; AI recommendations may not. |
| INV-10 | Every status change writes an `AuditLog` row inside the same database transaction, with actor, role snapshot, old status, new status, correlation ID, and structured details. |
| INV-11 | List screens are paginated at the database layer. No screen loads an unbounded record set into Python. |
| INV-12 | A record that cannot proceed must show a "blocked because" reason and the exact action that unblocks it. |

### 0.2 Phase overview

| Phase | Name | Primary outcome | Release gate |
|---|---|---|---|
| 0 | Foundations | Decisions resolved, audit/idempotency primitives, capability map, UI primitives, migration baseline | All Phase 0 tests pass; no behaviour regression |
| 1 | Close dead ends | Returned/rejected PR and PO loops, delivery acceptance, issue dispute resolution, invoice reopening, need closure | Every terminal state has a tested exit |
| 2 | Financial and SAP integrity | SAP outbox, three-way invoice match, payment states, stock reservations, reconciliation | No financial or stock action is untracked |
| 3 | Control and UI | Pagination, filters, confirmation sheets, deferred/confirmation visual language, exception queues, account health | Operators can see and control every exception |
| 4 | AI advisory and rules engine | Deterministic compliance checks plus an advisory AI review layer with human authority | AI cannot mutate status; rules are auditable |
| 5 | Release and operations | Sequenced rollout, data reconciliation, feature flags, observability, pilot, and final release gate | Pilot is clean; every exception is visible and reversible |

---

## 1. Executive summary

The system has a coherent happy path and meaningful service-layer guards, but it is **not flow-complete**. Seven conditions can strand a record, corrupt the meaning of stock, or hide a financial obligation:

1. **Returned or rejected purchase requests are dead ends.** The linked material need remains `CONVERTED` forever, the one-request-per-need constraint prevents a replacement request, and the "corrected copy" flow creates a new need with only an audit-text reference to the old one.
2. **Rejected purchase orders are dead ends.** Final approval sets `REJECTED`; the one-order-per-request constraint plus the absence of revise/cancel services means the request can never be ordered again.
3. **Stock is posted before acceptance.** `record_delivery` immediately moves stock, validates against the need quantity rather than the order quantity, and stores the goods receipt reference as free text. There is no inspection, acceptance, rejection, or return state.
4. **Disputed issues are dead ends.** A dispute sets `DISPUTED` but does not restore stock, does not update the need, and has no resolution service. An issue with no linked need can never be acknowledged at all.
5. **Invoice outcomes are terminal.** `MATCHED`, `DISPUTED`, `ON_HOLD`, and `RETURNED` cannot be reopened. There is no payment state, no three-way match, no duplicate-invoice control, and no supplier-level uniqueness.
6. **SAP is a set of text fields, not an integration.** There is no posting record, queue, retry, idempotency key, or deferred status. A SAP reference typed by a user is indistinguishable from a posted document.
7. **Irreversible actions have no server-side confirmation or idempotency.** The `data-once` attribute is a client-side convenience; a double submit or a replayed POST can duplicate records or repeat a stock movement.

The correct fix order is: **stop the dead ends → protect financial and stock integrity → add control and UI → add AI advisories and deterministic rules.** Phase 1 is the release blocker. Phases 2 and 3 make the system operable at scale. Phase 4 makes it smarter without making it less accountable.

---

## 2. As-is system map

### 2.1 Actors and handoffs

| Actor role | Capabilities today | Operational handoff |
|---|---|---|
| System Administrator | `manage_users`, `view_audit` | Provisions users; no operational module access |
| End-user / Maintenance Lead | `view_needs_own`, `create_need`, `acknowledge_issue` | Creates material needs; acknowledges or disputes issued items |
| PR Creator | `view_needs_own`, `prepare_pr`, `record_pr_reference` | Converts an open need into a purchase request and records the SAP PR reference |
| ODM | `view_needs_own`, `record_pr_decision` | Approves, returns, or rejects the purchase request |
| Procurement Specialist | `manage_quotations`, `record_po_reference` | Records quotations, selects the winner, creates the purchase order |
| Procurement Site Lead | `review_po` | First-stage purchase order review |
| Procurement Strategic Lead | `approve_po` | Final purchase order approval |
| SIC / Stockroom / GR Creator | `record_delivery`, `record_gr`, `manage_stock`, `record_issue` | Receives goods, records the GR, manages stock, issues material |
| DCT | `log_invoice`, `record_handoff` | Logs the supplier invoice and hands it to Accounting |
| Accounting & Finance | `review_invoice` | Reviews the invoice and records the outcome |

The critical separation failure is in the stockroom: one role holds receiving, goods-receipt recording, stock adjustment, and issuing. There is no second approver for acceptance or for negative stock adjustments.

### 2.2 Record lifecycle today

| Business stage | Record | Status model | Side effect at creation or transition | Exit paths today |
|---|---|---|---|---|
| Material need | `MaterialNeed` | `OPEN`, `CONVERTED`, `ISSUED`, `CLOSED` | None | `OPEN` → `CONVERTED` on request creation; `CLOSED` is never set |
| Purchase request | `PurchaseRequest` | `DRAFT`, `PENDING_ODM`, `APPROVED`, `RETURNED`, `REJECTED` | Need becomes `CONVERTED` | Created directly as `PENDING_ODM`; ODM decision is terminal for return/reject |
| Quotation | `Quotation` | No status; `is_selected` flag | None | Select one quotation; cannot change after a purchase order exists |
| Purchase order | `PurchaseOrder` | `DRAFT`, `SITE_REVIEW`, `STRATEGIC_APPROVAL`, `APPROVED`, `REJECTED`, `PARTIALLY_DELIVERED`, `DELIVERED` | None | Reject is terminal; resubmit only from `DRAFT` |
| Delivery | `Delivery` | No status | Stock increases immediately | No acceptance, rejection, or return |
| Stock | `Material.stock_on_hand` + `StockMovement` | N/A | Positive on delivery, negative on issue/adjustment | Adjustments only |
| Issue slip | `IssueSlip` | `ISSUED`, `ACKNOWLEDGED`, `DISPUTED` | Stock decreases immediately | Acknowledge or dispute; dispute has no resolution |
| Invoice | `Invoice` | `LOGGED`, `HANDED_OFF`, `MATCHED`, `DISPUTED`, `ON_HOLD`, `RETURNED` | None | Review outcomes are terminal; no payment state |
| SAP | Text fields on need, request, order, delivery | None | None | Manual typing only |

### 2.3 Where the current code lives

| Concern | File | Current shape |
|---|---|---|
| Models and statuses | `operations/models.py` | 10 models; statuses as `TextChoices`; constraints inline |
| Workflow services | `operations/services.py` | 21 functions, all `@transaction.atomic` where they mutate |
| Views and detail rendering | `operations/views.py` | Dashboard, list, detail, form handlers, 8 POST action endpoints |
| Forms and validation | `operations/forms.py` | 17 form classes; stage-gating querysets |
| Routes | `operations/urls.py` | 12 named routes |
| Capabilities and roles | `accounts/roles.py` | 19 capabilities, 10 roles, `ROLE_ACCESS` |
| Module visibility | `operations/modules.py` | 8 modules; `modules_for_user()` |
| Access policy | `operations/policies.py` | Deny-by-default, module scope, broad-read roles |
| Audit | `operations/audit.py` | `record_audit(...)` with 7 fields |
| Migrations | `operations/migrations/0001`–`0005` | Next migration is `0006` |
| Tests | `operations/test_workflow.py`, `operations/test_operational_ui.py` | Happy-path and UI coverage; exception paths thin |

### 2.4 Data-integrity observations that drive the design

- `MaterialNeed.material` is a non-nullable foreign key, so every non-standard need creates a placeholder `Material`. The `standard_need_requires_material` check is therefore redundant.
- `MaterialNeed.CLOSED` exists in the choices but no service assigns it.
- `PurchaseRequest` has a unique constraint on `material_need`, so a returned or rejected request permanently consumes the need.
- `PurchaseOrder` has a unique constraint on `purchase_request`, so a rejected order permanently consumes the request.
- `PurchaseOrder.quotation` is a nullable one-to-one; `PurchaseOrder` has no quantity snapshot. Delivery validation uses `need.quantity`, not an order quantity.
- `Delivery.sap_gr_number` is a free-text `CharField(max_length=50)` with no uniqueness or format validation.
- `IssueSlip.material_need` is optional. Acknowledgement requires a linked need owned by the actor, so an unlinked issue can never be acknowledged.
- `Invoice.invoice_number` is a free-text `CharField(max_length=60)` with no uniqueness. There is no supplier foreign key on `Invoice`; the supplier is reachable only through the purchase order.
- `StockMovement` has `delivery` and `issue` links but no reversal link, no reservation link, and no opening-balance reason.
- `AuditLog` has no correlation ID, role snapshot, object type, before/after payload, or request metadata.

---

## 3. Findings register

Findings are grouped by severity. Each finding names the business stage in full, the evidence, the operational impact, and the phase that fixes it. Finding identifiers are audit references, not diagram node identifiers.

### 3.1 Critical findings

#### F-C01 — Material Need to Purchase Request to ODM Decision: returned and rejected requests strand the need

**Stage:** Material Need creation → Purchase Request preparation → ODM decision.

**Evidence:** `operations/services.py:162-188` sets the need to `CONVERTED` when the request is created. `operations/services.py:192-227` records `RETURNED` or `REJECTED` but never changes the need. `operations/models.py:177-181` enforces one purchase request per need. `operations/views.py:1069` implements the "corrected copy" as a new material need; the original reference is written only into `AuditLog.details` at `operations/services.py:136-144`.

**Impact:** A returned request cannot be corrected in place. A rejected request cannot be replaced. The original need remains permanently `CONVERTED`, so it cannot be re-prepared, closed, or cancelled. Reporting shows a need that is neither open nor fulfilled. The audit trail has no structured parent-child link between the replacement need and the original.

**Fix phase:** Phase 1, section 7.1.

#### F-C02 — Purchase Order Site Review to Strategic Approval: rejection is terminal and blocks the request forever

**Stage:** Purchase Order creation → Site Lead Review → Strategic Approval.

**Evidence:** `operations/services.py:449-489` sets `REJECTED` on final rejection. `operations/models.py:315-319` enforces one purchase order per request. There is no revise, cancel, or reopen service. `resubmit_purchase_order` at `operations/services.py:427-447` only moves `DRAFT` back to `SITE_REVIEW`.

**Impact:** A rejected order permanently consumes the request. The only recovery is direct database manipulation. A rejected order also leaves `reviewed_by`, `reviewed_at`, and `review_notes` populated after resubmission, so the next reviewer sees stale review metadata.

**Fix phase:** Phase 1, section 7.2.

#### F-C03 — Delivery Receipt to Stock: stock posts before inspection and against the wrong quantity

**Stage:** Purchase Order approval → Delivery receipt → Goods receipt → Stock.

**Evidence:** `operations/services.py:508-578` validates `quantity_received` against `need.quantity` and calls `_move_stock` immediately. `operations/models.py:325-354` has no delivery status, accepted quantity, rejected quantity, inspection notes, or acceptance actor. `operations/forms.py:490` requires a manually typed GR reference.

**Impact:** Damaged, short, or wrong goods increase available stock before anyone accepts them. A delivery can exceed the ordered quantity if the need quantity is larger than the order quantity, or be capped incorrectly if the need changed. The GR reference can be duplicated. Stock errors require a manual adjustment with no link to the delivery. The same role can receive, accept, adjust, and issue, so there is no separation of duties.

**Fix phase:** Phase 1, section 7.3; Phase 2, section 8.3.

#### F-C04 — Stock Issue to Requester Acknowledgement: a dispute has no resolution and an unlinked issue can never be acknowledged

**Stage:** Stock issue → Requester acknowledgement or dispute.

**Evidence:** `operations/services.py:609-658` posts stock at issue creation. `operations/services.py:660-706` sets the issue to `DISPUTED` and the need to `DISPUTED` without restoring stock or updating the need quantity. `operations/models.py:357-416` has no resolution fields. `operations/services.py:660-706` requires a linked need owned by the actor.

**Impact:** Disputed stock is physically in the requester's hands but financially still issued. There is no way to record a return, a replacement, or an acceptance after dispute. An issue created without a linked need is permanently unacknowledgeable, which produces a stuck issue slip and an inaccurate need history.

**Fix phase:** Phase 1, section 7.4.

#### F-C05 — Invoice Logging to DCT Handoff to Accounting Review: outcomes are terminal and payment is not modelled

**Stage:** Invoice logging → DCT handoff → Accounting review.

**Evidence:** `operations/services.py:779-818` allows `MATCHED`, `DISPUTED`, `ON_HOLD`, and `RETURNED` but no transition out of them. `operations/models.py:419-485` has no payment status, payment reference, paid timestamp, supplier foreign key, or duplicate-invoice constraint. `operations/services.py:708-751` never compares the invoice amount to the purchase order or accepted delivery value.

**Impact:** A disputed invoice can never be corrected and re-reviewed. A matched invoice cannot be approved for payment or marked paid. The same supplier invoice number can be logged repeatedly against the same or different orders. Finance has no aged-payables view and no three-way match evidence.

**Fix phase:** Phase 1, section 7.5; Phase 2, section 8.2.

#### F-C06 — All stages to SAP: no posting record, no queue, no retry, no deferred state

**Stage:** Purchase Request creation, Purchase Order creation, Goods Receipt, Invoice posting, and Payment posting to SAP.

**Evidence:** SAP references are plain text fields: `MaterialNeed.sap_material_code`, `PurchaseRequest.sap_pr_number`, `PurchaseOrder.sap_po_number`, `Delivery.sap_gr_number`. There is no `SapPosting` model, no adapter, no queue, no retry, and no status. `Invoice` has no SAP invoice number field at all.

**Impact:** A user-typed SAP number is indistinguishable from a confirmed SAP document. A failed or deferred posting is invisible. Replays can create duplicate SAP documents. There is no reconciliation between the Django record and the SAP document.

**Fix phase:** Phase 2, section 8.1.

#### F-C07 — All irreversible actions: no server-side confirmation and no idempotency

**Stage:** ODM rejection, purchase order rejection, delivery recording, issue dispute, invoice review, and all cancel/revise actions.

**Evidence:** All action endpoints in `operations/views.py:1358-1520` are `@require_POST` and capability-gated, but none accepts an idempotency token. `operations/templates/operations/need_detail.html` uses a single `action_form` and a submit button with `data-once`, which is client-side only.

**Impact:** A double click, a browser retry, or a replayed request can create two deliveries, two issues, two invoices, or repeat a stock movement. There is no confirmation sheet that explains the consequence of an irreversible action.

**Fix phase:** Phase 0 primitives; Phase 3, section 9.2.

### 3.2 High findings

#### F-H01 — Record lists: no pagination, filtering, sorting, or export

**Stage:** All queue and record list screens.

**Evidence:** `operations/views.py:558-582` calls `_rows_for_module`, materialises every row in Python, and passes `record_count=len(rows)`. `operations/templates/operations/records.html` renders the table with no pagination controls.

**Impact:** The screen degrades linearly with data volume and will time out once the tables grow. Operators cannot find a record by status, supplier, department, or date.

**Fix phase:** Phase 3, section 9.1.

#### F-H02 — Stock issue: no reservation or need-remaining check

**Stage:** Stock issue against a material need.

**Evidence:** `operations/services.py:609-658` checks only `material.stock_on_hand < quantity`. It does not subtract active reservations and does not compare the issue quantity to the remaining quantity on the linked need.

**Impact:** Two requesters can be promised the same stock. A need can be over-issued. There is no allocation record to explain why an issue was refused.

**Fix phase:** Phase 2, section 8.3.

#### F-H03 — Quotation comparison: selection is manual and unconstrained

**Stage:** Quotation recording → Quotation selection → Purchase Order creation.

**Evidence:** `operations/services.py:235-279` records any number of quotations. `operations/services.py:283-326` selects one. `operations/services.py:334-383` creates an order from the selected quotation without checking quotation count, price reasonableness, lead time against the needed-by date, or supplier status.

**Impact:** A purchase order can be created from a single quotation with no competitive evidence. The score field is free-form and not used in selection. There is no record of why the selected quotation was chosen beyond optional notes.

**Fix phase:** Phase 4 rules engine; Phase 3 UI comparison panel.

#### F-H04 — Purchase Order: no line items, no quantity snapshot, no partial cancellation

**Stage:** Purchase Order creation and delivery matching.

**Evidence:** `operations/models.py:245-322` stores a single supplier, a single quotation, and a total amount. There is no quantity ordered, unit price snapshot, currency, or line model. `operations/services.py:508-578` reads `need.quantity` at delivery time.

**Impact:** If the need quantity is edited, delivery validation changes retroactively. A partial cancellation or a multi-line order cannot be represented. Currency is implicit.

**Fix phase:** Phase 1, section 7.2 (quantity and currency snapshot); Phase 2, section 8.2 (value matching).

#### F-H05 — Audit trail: insufficient context and no audit screen

**Stage:** All stages.

**Evidence:** `operations/audit.py` writes `actor`, `module`, `record_reference`, `action`, `old_status`, `new_status`, and `details`. `operations/models.py:562-582` has no correlation ID, role snapshot, object type, object ID, before/after payload, IP address, or user agent. The `view_audit` capability exists but there is no audit route or template.

**Impact:** An investigator cannot reconstruct a transaction across records. A role change after the fact changes the interpretation of an old action. The System Administrator has a capability with no screen to use it.

**Fix phase:** Phase 0 schema; Phase 2, section 8.4; Phase 3, section 9.4.

#### F-H06 — Capability model: no separation of duties for receiving, acceptance, and payment

**Stage:** Goods receipt, delivery acceptance, stock adjustment, invoice payment.

**Evidence:** `accounts/roles.py:81-93` grants `record_delivery`, `record_gr`, `manage_stock`, and `record_issue` to one role. There is no `accept_delivery`, `approve_invoice_payment`, or `mark_invoice_paid` capability. There is no AI override capability because there is no AI layer.

**Impact:** One compromised stockroom account can receive, accept, adjust, and issue stock. Finance can review an invoice but cannot approve or record payment. There is no auditable separation between the person who records a delivery and the person who accepts it.

**Fix phase:** Phase 0 capability map; Phase 1, section 7.3; Phase 2, section 8.2.

#### F-H07 — Approvals: no queue ageing, notification, or escalation

**Stage:** ODM decision, Site Lead Review, Strategic Approval, Accounting Review.

**Evidence:** `operations/views.py:138-262` builds dashboard queues from counts. There is no ageing bucket, no assignment, no notification, and no escalation. `records()` shows all rows without a "days waiting" column.

**Impact:** Approvals can sit indefinitely with no operational signal. Managers cannot see which approval is oldest or who owns it.

**Fix phase:** Phase 3, section 9.4.

#### F-H08 — Stock adjustment: precision gap and no approval threshold

**Stage:** Stock adjustment.

**Evidence:** `operations/forms.py:715` implements `StockAdjustmentForm`; the service at `operations/services.py:580-607` accepts any non-zero delta and a free-text reason. There is no reason code, no approval, and no link to a count or reconciliation.

**Impact:** Large negative adjustments can be posted by the stockroom without a second pair of eyes. Adjustment reasons are inconsistent and hard to report.

**Fix phase:** Phase 2, section 8.3.

#### F-H09 — Material Need closure and cancellation: `CLOSED` is a dead status

**Stage:** Material Need lifecycle after issue.

**Evidence:** `operations/models.py:53-57` defines `CLOSED`; no service assigns it. There is no cancel path for an open need, a converted need, or a need whose request was rejected.

**Impact:** Needs accumulate forever. Reporting cannot distinguish an fulfilled need from an abandoned one. The `CLOSED` status misleads anyone reading the model.

**Fix phase:** Phase 1, section 7.1 and 7.4.

#### F-H10 — Non-standard material: placeholder material rows and redundant constraints

**Stage:** Non-standard material need creation.

**Evidence:** `operations/models.py:71-75` makes `material` non-nullable. `operations/services.py:91-113` creates or reuses a flagged `Material` for a non-standard item. `operations/models.py:110-116` adds a check that is always true because `material` cannot be null.

**Impact:** The material master is polluted with placeholder rows. A non-standard item can be selected later as if it were a standard material unless the form filters it. The check constraint provides false assurance.

**Fix phase:** Phase 1, section 7.1 (structured non-standard link and form filtering); Phase 3 (material master cleanup report).

#### F-H11 — Invoice linkage: any delivery can be selected and duplicates are possible

**Stage:** Invoice logging against a purchase order and delivery.

**Evidence:** `operations/forms.py:543` allows any delivery in the dropdown. `operations/services.py:708-751` checks that the delivery belongs to the order but does not require it, does not require acceptance, and does not enforce unique invoice numbers.

**Impact:** An invoice can be logged before goods are accepted, against a delivery that was rejected, or twice with the same number. Finance cannot trust the invoice register.

**Fix phase:** Phase 1, section 7.5; Phase 2, section 8.2.

#### F-H12 — Dates and amounts: weak temporal and monetary validation

**Stage:** Need creation, delivery recording, invoice logging, quotation recording.

**Evidence:** `needed_by` accepts past dates; `delivery_date` accepts future dates; quotation `total_amount` is not checked against `unit_price × quantity`; invoice amount is not checked against the order or delivery. Currency is absent.

**Impact:** Backdated and future-dated records distort ageing and lead-time reporting. Amount inconsistencies pass silently.

**Fix phase:** Phase 1, section 7.3 and 7.5; Phase 2, section 8.2; Phase 4 rules.

### 3.3 Medium and low findings

| ID | Stage | Finding | Impact | Phase |
|---|---|---|---|---|
| F-M01 | Record list | `records()` hard-codes `records_connected=True` and `data_source="PostgreSQL"` | The UI can claim connectivity when the query failed or the database is not the source | Phase 3 |
| F-M02 | Record list | No search, sort, column selection, or CSV export | Operators cannot work at volume | Phase 3 |
| F-M03 | Record list | Empty state does not explain why a module is empty or what unblocks it | Users cannot distinguish "no records" from "no permission" or "blocked" | Phase 3 |
| F-M04 | All detail screens | No accessible confirmation dialog; `data-once` only | Keyboard and screen-reader users cannot review consequences | Phase 3 |
| F-M05 | Forms | Inconsistent help text, unit display, and max-length alignment between model and form | Data entry errors and confusing validation | Phase 3 |
| F-M06 | All stages | Free-text reasons with no reason codes | Reporting and rule evaluation are unreliable | Phase 1–2 |
| F-M07 | All records | No soft delete or archive; `PROTECT` everywhere | Historical data cannot be retired without database work | Phase 3 |
| F-M08 | Quotation, delivery, invoice | No document attachments (quotation PDF, delivery note, invoice scan) | Evidence lives outside the system | Phase 3 |
| F-M09 | Quotation, order, invoice | No currency field | Multi-currency suppliers cannot be represented | Phase 1–2 |
| F-M10 | Dashboard | No ageing, SLA, or trend metrics | Managers cannot see backlog health | Phase 3 |
| F-M11 | Tests | Exception paths, permission matrix, concurrency, and idempotency are untested | Regressions will reach production | All phases |
| F-M12 | Operations | No structured logging, metrics, or alerting | Failures are discovered by users | Phase 2–3 |

---

## 4. Missing functions and features inventory

This is the implementation backlog. "Current state" is what the repository does at baseline `b76852f`. "Target state" is the contract for this plan.

| # | Feature or function | Current state | Target state | Phase |
|---|---|---|---|---|
| 1 | Revise a returned or rejected purchase request | Not possible; corrected copy creates a new need | `revise_purchase_request` creates a new revision linked by `supersedes`; old request becomes `SUPERSEDED`; need stays `CONVERTED` | 1 |
| 2 | Cancel a purchase request | Not possible | `cancel_purchase_request` sets `CANCELLED`, reopens the need when no active request remains | 1 |
| 3 | Reopen or cancel a material need | Only `OPEN`/`CONVERTED`; `CLOSED` never set | `reopen_material_need`, `cancel_material_need`, `close_material_need` with reasons and audit | 1 |
| 4 | Structured corrected-copy link | Audit text only | `MaterialNeed.source_reference` and `supersedes` foreign key | 1 |
| 5 | Revise a rejected purchase order | Not possible | `revise_purchase_order` creates a new revision; old order becomes `SUPERSEDED` | 1 |
| 6 | Cancel a purchase order | Not possible | `cancel_purchase_order` with delivery/invoice guards and reason | 1 |
| 7 | Clear stale review metadata on resubmission | `reviewed_by`/`reviewed_at`/`review_notes` persist | Resubmission clears review fields and records `resubmitted_at` | 1 |
| 8 | Delivery inspection and acceptance | Stock posts immediately | `PENDING_INSPECTION` → `ACCEPTED`/`PARTIALLY_ACCEPTED`/`REJECTED`; stock posts only on acceptance | 1 |
| 9 | Delivery rejection and return | Not possible | `reject_delivery`, `return_delivery` with reversal stock movements | 1 |
| 10 | Order quantity and currency snapshot | Delivery checks need quantity; no currency | `PurchaseOrder.quantity_ordered`, `unit_price`, `currency` | 1 |
| 11 | Unique GR reference | Free text, duplicates allowed | Conditional unique constraint on non-empty `sap_gr_number` | 1 |
| 12 | Issue dispute resolution | `DISPUTED` is terminal; stock not restored | `resolve_issue_dispute` with accept, return-to-stock, or replace outcomes | 1 |
| 13 | Unlinked issue handling | Can never be acknowledged | Walk-in issues auto-acknowledge; linked issues require a need | 1 |
| 14 | Need quantity tracking across issues | Need set to `ISSUED` only on accept | `PARTIALLY_ISSUED` and cumulative acknowledged quantity; auto-close | 1 |
| 15 | Invoice reopening | Terminal after review | `reopen_invoice` from `DISPUTED`/`ON_HOLD`/`RETURNED` back to `HANDED_OFF` with reason | 1 |
| 16 | Invoice payment lifecycle | No payment state | `APPROVED_FOR_PAYMENT`, `PAID`, `CANCELLED`, `CREDITED` with references | 1–2 |
| 17 | Duplicate supplier invoice control | No uniqueness | `Invoice.supplier` plus unique `(supplier, invoice_number)` | 1 |
| 18 | SAP posting outbox | Text fields only | `SapPosting` with kind, payload, idempotency key, status, attempts, errors | 2 |
| 19 | SAP adapter and retry | None | `SapClient` protocol, `NullSapClient`, HTTP adapter, retry command | 2 |
| 20 | Three-way invoice match | Amount never compared | `InvoiceMatch` compares PO value, accepted delivery value, invoice amount with tolerance | 2 |
| 21 | Payment approval and marking | None | `approve_invoice_for_payment`, `mark_invoice_paid` with references | 2 |
| 22 | Credit notes | None | `record_credit_note` linked to the original invoice | 2 |
| 23 | Stock reservations | None | `StockReservation` with active quantity and release/fulfil services | 2 |
| 24 | Stock reconciliation | None | `reconcile_stock` compares ledger sum to `stock_on_hand`; management command | 2 |
| 25 | Stock adjustment reason codes and approval | Free text, no approval | Reason code enum; threshold approval capability | 2 |
| 26 | Audit enrichment and audit screen | 7 fields, no screen | Correlation ID, role snapshot, object type/id, before/after JSON, IP; `/audit/` with filters | 0, 2 |
| 27 | Pagination, filters, search, export | None | Database pagination, query filters, CSV export | 3 |
| 28 | Confirmation sheets | None | Accessible `<dialog>` with consequence summary and required reason | 3 |
| 29 | Idempotency keys | None | `IdempotencyKey` model and `@idempotent_action` decorator | 0 |
| 30 | Deferred and confirmation visual language | None | Status badge taxonomy, SAP deferred banner, confirmation-required callout | 3 |
| 31 | Exception queue | None | `/exceptions/` aggregating blocked records with reasons and next actions | 3 |
| 32 | Approval ageing and SLA | None | Age buckets, oldest-first sorting, dashboard cards | 3 |
| 33 | Account health screen | Missing | `/account/` with role, capabilities, last login, password change | 3 |
| 34 | Deterministic rules engine | None | `ComplianceCheck` with pass/warn/fail, hard blocks, acknowledgement | 4 |
| 35 | AI advisory review | None | `AIReview` with recommendation, confidence, findings, human decision | 4 |
| 36 | AI override and audit | None | `decide_ai_review`, `override_ai_review`, mandatory reason | 4 |
| 37 | Role separation for acceptance and payment | Single stockroom role; finance cannot pay | `receiving-inspector` role; `approve_invoice_payment` and `mark_invoice_paid` capabilities | 1–2 |
| 38 | Notification and escalation | None | Email/in-app queue notifications with escalation after SLA | 3 |
| 39 | Document attachments | None | `Attachment` model with content type, size, uploader, object link | 3 |
| 40 | Structured observability | None | JSON logs, request correlation ID, metrics for queue depth and failures | 2–3 |

---

## 5. Phase 0 — Foundations

### 5.1 Goal and exit criteria

Phase 0 changes no business rule. It makes every later change safe by fixing the contracts that the rest of the plan depends on: one service shape, one audit shape, one capability map, one idempotency mechanism, one status vocabulary, and one set of accessible UI primitives.

Phase 0 is complete only when all of the following are true:

1. `AuditLog` carries the enriched fields in section 5.4, existing rows are backfilled with an `event` slug, and the Django admin is read-only for audit rows.
2. `IdempotencyKey` exists and every state-changing POST endpoint in `operations/urls.py` is wrapped by `@idempotent_action`.
3. Every request, log line, audit row, and error page carries a correlation ID.
4. `operations/statuses.py` is the only place that maps a stored status to a label, tone, terminal flag, and operator description. Templates do not contain status `if` chains.
5. The capability list is frozen at the set in section 5.3, `accounts/roles.py` is updated, and the capability matrix in Appendix B matches the code.
6. The shared partials in section 5.8 render in isolation tests with no template variables missing.
7. `settings.OPERATIONS` exists with the keys in section 5.9 and safe defaults; `.env.example` documents every environment variable.
8. `operations/_test_helpers.py` exposes the factories and assertions in section 5.10.
9. `python manage.py check`, `python manage.py makemigrations --check --dry-run`, and the full test suite pass.
10. Migration `0006_foundations` applies forward and backward on a copy of production data.

### 5.2 Engineering rules for every phase

These rules are mandatory. A pull request that violates one is rejected even if the feature works.

| Rule | Requirement |
|---|---|
| R-01 | Views never write business state. A view validates a form, calls exactly one service, catches `WorkflowError`, emits a message, and redirects. |
| R-02 | Every service is decorated with `@transaction.atomic`, locks the aggregate root with `select_for_update()`, re-reads the status after the lock, and validates guards against the locked row. |
| R-03 | Every state change writes exactly one audit event in the same transaction. If the audit write fails, the business write rolls back. |
| R-04 | Capabilities are checked inside the service, not only in the view. A management command or shell caller must receive the same denial. |
| R-05 | Business records are never deleted. Cancellation, rejection, return, supersession, and closure are status changes with reasons. |
| R-06 | Money is `Decimal`, quantized to `0.01`. Quantities are `Decimal`, quantized to `0.01`. Floats are forbidden in services and forms. |
| R-07 | Dates use `django.utils.timezone.localdate()`. Datetimes use `timezone.now()`. Naive datetimes are forbidden. |
| R-08 | No external HTTP call runs inside a database transaction. SAP and AI work is enqueued in the transaction and executed after commit or by a worker. |
| R-09 | Every list view is paginated at the database level. Python slicing of full tables is forbidden after Phase 3. |
| R-10 | Every exception path has a named service, a visible status, a reason field, and a next action. A status that cannot be left is a defect. |
| R-11 | AI output is advisory data. No AI result may call a transition service or change a status. |
| R-12 | A destructive or irreversible action requires a confirmation token and, where stated, a reason. |
| R-13 | New user-facing status text comes from `operations/statuses.py`. New audit actions come from `operations/audit.py` constants. |
| R-14 | Every new route is added to `operations/modules.py`, `operations/policies.py`, and Appendix A in the same change. |
| R-15 | Every new service has at least one happy-path test, one guard test, one permission test, and one audit assertion. |

### 5.3 Capability and role changes

The baseline has 19 capabilities and 10 roles. Phase 0 adds the following capabilities. Names are exact strings stored in `accounts/roles.py`; they are not Django model permissions.

| Capability | Purpose | First used |
|---|---|---|
| `revise_request` | Create a new revision of a returned or rejected purchase request | Phase 1 |
| `cancel_request` | Cancel a request that has not produced an order | Phase 1 |
| `reopen_need` | Move a closed or cancelled need back to open | Phase 1 |
| `close_need` | Close a fulfilled or abandoned need with a reason | Phase 1 |
| `cancel_need` | Cancel an open need with a reason | Phase 1 |
| `revise_order` | Create a new revision of a rejected purchase order | Phase 1 |
| `cancel_order` | Cancel an order with no deliveries and no invoices | Phase 1 |
| `accept_delivery` | Inspect a delivery and accept all or part of it | Phase 1 |
| `reject_delivery` | Reject a delivery at inspection | Phase 1 |
| `return_delivery` | Return previously accepted goods and reverse stock | Phase 1 |
| `resolve_issue_dispute` | Resolve a disputed issue as accepted, returned, replaced, or cancelled | Phase 1 |
| `reopen_invoice` | Return a reviewed invoice to Accounting for re-review | Phase 1 |
| `cancel_invoice` | Cancel an invoice that will not be paid | Phase 1 |
| `approve_invoice_payment` | Approve a matched invoice for payment | Phase 2 |
| `mark_invoice_paid` | Record payment against an approved invoice | Phase 2 |
| `approve_stock_adjustment` | Approve or reject a stock adjustment above the threshold | Phase 2 |
| `manage_sap` | Retry, cancel, or manually resolve SAP postings | Phase 2 |
| `view_sap_queue` | Read the SAP posting queue and posting detail | Phase 2 |
| `export_records` | Export a filtered record list to CSV | Phase 3 |
| `view_exceptions` | Read the cross-module exception queue | Phase 3 |
| `acknowledge_compliance` | Acknowledge a warning-level rule result with a reason | Phase 4 |
| `request_ai_review` | Request or refresh an advisory AI review | Phase 4 |
| `decide_ai_review` | Record agreement, override, or dismissal of an AI review | Phase 4 |
| `manage_attachments` | Upload and remove attachments on records the actor can edit | Phase 3 |
| `manage_client_decisions` | Confirm or defer client policy decisions in the decision register | Phase 3 |

`accounts/roles.py` changes:

| Role slug | Added capabilities | Removed capabilities | Module access changes |
|---|---|---|---|
| `system-administrator` | `view_audit`, `manage_sap`, `view_sap_queue`, `view_exceptions`, `export_records`, `manage_client_decisions` | None | Add `sap` and `exceptions` read modules; no business approval modules |
| `enduser-maintenance-lead` | `request_ai_review` | None | No change |
| `pr-creator` | `revise_request`, `cancel_request`, `request_ai_review` | None | No change |
| `odm` | `acknowledge_compliance`, `request_ai_review`, `decide_ai_review`, `view_exceptions` | None | Add `exceptions` |
| `procurement-specialist` | `revise_order`, `cancel_order`, `request_ai_review`, `decide_ai_review`, `export_records` | None | No change |
| `procurement-site-lead` | `acknowledge_compliance`, `decide_ai_review`, `view_exceptions` | None | Add `exceptions` |
| `procurement-strategic-lead` | `acknowledge_compliance`, `decide_ai_review`, `view_exceptions` | None | Add `exceptions` |
| `sic-stockroom-gr-creator` | `view_sap_queue` | `accept_delivery` is not granted | Add `sap` read module |
| `receiving-inspector` (new) | `record_delivery` is not granted; `accept_delivery`, `reject_delivery`, `return_delivery`, `acknowledge_compliance` | None | `deliveries`, `exceptions` |
| `stockroom-lead` (new) | `resolve_issue_dispute`, `close_need`, `reopen_need`, `cancel_need`, `manage_stock`, `approve_stock_adjustment`, `record_issue`, `record_delivery`, `record_gr` | None | `needs`, `deliveries`, `stock`, `issues`, `exceptions` |
| `sap-integration-operator` (new) | `manage_sap`, `view_sap_queue`, `view_exceptions`, `export_records` | None | `sap`, `exceptions` |
| `dct` | `reopen_invoice`, `cancel_invoice`, `manage_attachments` | None | No change |
| `accounting-finance` | `approve_invoice_payment`, `mark_invoice_paid`, `view_exceptions`, `decide_ai_review`, `export_records`, `manage_attachments` | None | Add `exceptions` |

Separation-of-duties rules enforced in services, not only by role design:

1. The actor who records a delivery cannot accept the same delivery. `accept_delivery` rejects `delivery.received_by_id == actor.id` unless the actor also holds `manage_sap` and a reason is recorded in `inspection_notes`.
2. The actor who reviews an order at Site Lead stage cannot approve it at Strategic stage. `approve_purchase_order` rejects `purchase_order.reviewed_by_id == actor.id`.
3. The actor who logs an invoice cannot review it. `review_invoice` rejects `invoice.logged_by_id == actor.id`.
4. The actor who approves an invoice for payment cannot mark it paid. `mark_invoice_paid` rejects `invoice.approved_for_payment_by_id == actor.id`.
5. The actor who requests a stock adjustment above the threshold cannot approve it. `decide_stock_adjustment` rejects `adjustment.requested_by_id == actor.id`.

### 5.4 Model changes and migration `0006_foundations`

`operations/models.py` additions:

```python
class AuditLog(models.Model):
    class Severity(models.TextChoices):
        INFO = "info", "Info"
        WARNING = "warning", "Warning"
        CRITICAL = "critical", "Critical"

    event = models.CharField(max_length=80, blank=True, default="", db_index=True)
    correlation_id = models.UUIDField(null=True, blank=True, db_index=True)
    object_type = models.CharField(max_length=60, blank=True, default="")
    object_id = models.CharField(max_length=40, blank=True, default="")
    role_snapshot = models.JSONField(default=dict, blank=True)
    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True, default="")
    severity = models.CharField(
        max_length=10,
        choices=Severity.choices,
        default=Severity.INFO,
    )


class IdempotencyKey(models.Model):
    key = models.CharField(max_length=64)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="idempotency_keys",
    )
    action = models.CharField(max_length=80)
    object_type = models.CharField(max_length=60)
    object_id = models.CharField(max_length=40)
    request_hash = models.CharField(max_length=64)
    response_url = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["actor", "key"],
                name="unique_idempotency_key_per_actor",
            ),
        ]
        indexes = [
            models.Index(
                fields=["action", "object_type", "object_id"],
                name="idempotency_action_object_idx",
            ),
        ]
```

Migration `0006_foundations` operations, in order:

1. `AddField` for all eleven `AuditLog` fields.
2. `AddField` for all eight `IdempotencyKey` fields.
3. `AddConstraint` `unique_idempotency_key_per_actor`.
4. `AddIndex` `idempotency_action_object_idx`.
5. `RunPython(backfill_audit_events, reverse_code=migrations.RunPython.noop)` mapping the existing action strings to event slugs:

| Existing `action` | Backfilled `event` |
|---|---|
| `Need created` | `need.created` |
| `Non-standard material created` | `need.material_created` |
| `PR created` | `request.created` |
| `ODM decision` | `request.decided` |
| `Quotation recorded` | `quotation.created` |
| `Quotation selected` | `quotation.selected` |
| `PO created and sent for first review` | `order.submitted` |
| `Site Lead review` | `order.site_reviewed` |
| `PO resubmitted for first review` | `order.resubmitted` |
| `Strategic Lead decision` | `order.strategic_decided` |
| `Delivery recorded` | `delivery.recorded` |
| `Stock adjusted` | `stock.adjusted` |
| `Issue slip created` | `issue.created` |
| `Issue acknowledged` | `issue.acknowledged` |
| `Issue disputed` | `issue.disputed` |
| `Invoice logged` | `invoice.logged` |
| `Handed off to Accounting` | `invoice.handed_off` |
| `Accounting review` | `invoice.reviewed` |

6. `RunPython(backfill_audit_objects, ...)` sets `object_type` from `module` using the map `needs→materialneed`, `requests→purchaserequest`, `quotations→quotation`, `orders→purchaseorder`, `deliveries→delivery`, `issues→issueslip`, `invoices→invoice`, `stock→material`. It sets `object_id` to the resolved primary key when exactly one match exists and leaves it blank otherwise.
7. `AlterField` on `AuditLog.action` to `max_length=100` (already 100; no-op retained for migration symmetry only if the historical model differs).

The `AuditLog` admin class sets `has_add_permission`, `has_change_permission`, and `has_delete_permission` to `False` for every user, including superusers. Audit rows are append-only.

### 5.5 Audit contract

`operations/audit.py` becomes the only writer. It exposes:

```python
class AuditEvent:
    NEED_CREATED = "need.created"
    NEED_MATERIAL_CREATED = "need.material_created"
    NEED_REOPENED = "need.reopened"
    NEED_CLOSED = "need.closed"
    NEED_CANCELLED = "need.cancelled"
    REQUEST_CREATED = "request.created"
    REQUEST_DECIDED = "request.decided"
    REQUEST_REVISED = "request.revised"
    REQUEST_SUPERSEDED = "request.superseded"
    REQUEST_CANCELLED = "request.cancelled"
    QUOTATION_CREATED = "quotation.created"
    QUOTATION_SELECTED = "quotation.selected"
    ORDER_SUBMITTED = "order.submitted"
    ORDER_SITE_REVIEWED = "order.site_reviewed"
    ORDER_RESUBMITTED = "order.resubmitted"
    ORDER_STRATEGIC_DECIDED = "order.strategic_decided"
    ORDER_REVISED = "order.revised"
    ORDER_SUPERSEDED = "order.superseded"
    ORDER_CANCELLED = "order.cancelled"
    DELIVERY_RECORDED = "delivery.recorded"
    DELIVERY_ACCEPTED = "delivery.accepted"
    DELIVERY_PARTIALLY_ACCEPTED = "delivery.partially_accepted"
    DELIVERY_REJECTED = "delivery.rejected"
    DELIVERY_RETURNED = "delivery.returned"
    ISSUE_CREATED = "issue.created"
    ISSUE_WALK_IN = "issue.walk_in"
    ISSUE_ACKNOWLEDGED = "issue.acknowledged"
    ISSUE_DISPUTED = "issue.disputed"
    ISSUE_DISPUTE_RESOLVED = "issue.dispute_resolved"
    INVOICE_LOGGED = "invoice.logged"
    INVOICE_HANDED_OFF = "invoice.handed_off"
    INVOICE_REVIEWED = "invoice.reviewed"
    INVOICE_REOPENED = "invoice.reopened"
    INVOICE_CANCELLED = "invoice.cancelled"
    INVOICE_MATCHED = "invoice.matched"
    INVOICE_PAYMENT_APPROVED = "invoice.payment_approved"
    INVOICE_PAID = "invoice.paid"
    CREDIT_NOTE_RECORDED = "invoice.credit_note_recorded"
    SAP_ENQUEUED = "sap.enqueued"
    SAP_SENT = "sap.sent"
    SAP_CONFIRMED = "sap.confirmed"
    SAP_FAILED = "sap.failed"
    SAP_CANCELLED = "sap.cancelled"
    STOCK_ADJUSTED = "stock.adjusted"
    STOCK_ADJUSTMENT_REQUESTED = "stock.adjustment_requested"
    STOCK_ADJUSTMENT_APPROVED = "stock.adjustment_approved"
    STOCK_ADJUSTMENT_REJECTED = "stock.adjustment_rejected"
    STOCK_RECONCILED = "stock.reconciled"
    RESERVATION_CREATED = "stock.reservation_created"
    RESERVATION_RELEASED = "stock.reservation_released"
    RESERVATION_FULFILLED = "stock.reservation_fulfilled"
    RULE_BLOCKED = "compliance.blocked"
    RULE_WARNING_ACKNOWLEDGED = "compliance.warning_acknowledged"
    AI_REQUESTED = "ai.requested"
    AI_COMPLETED = "ai.completed"
    AI_FAILED = "ai.failed"
    AI_DECIDED = "ai.decided"
    ATTACHMENT_ADDED = "attachment.added"
    ATTACHMENT_REMOVED = "attachment.removed"
    NOTIFICATION_SENT = "notification.sent"
```

The writer signature is backward compatible:

```python
def record_audit(
    actor,
    module,
    record_reference,
    action,
    old_status="",
    new_status="",
    details="",
    *,
    event="",
    object_type="",
    object_id="",
    before=None,
    after=None,
    severity=AuditLog.Severity.INFO,
    request=None,
):
```

Behavior:

1. `event` defaults to `""`; new call sites must pass a constant.
2. `correlation_id` comes from `request.correlation_id` when `request` is supplied, otherwise from `contextvars` set by the middleware.
3. `role_snapshot` is `{"roles": [slug, ...], "capabilities": [name, ...]}` from `accounts.roles.roles_for_user` and `capabilities_for_user`.
4. `ip_address` uses `request.META.get("REMOTE_ADDR")`; `user_agent` is truncated to 300 characters.
5. `before` and `after` are JSON-safe snapshots produced by `snapshot(instance, fields)`; decimals become strings, dates become ISO strings, users become `{"id": ..., "username": ...}`.
6. `record_transition(actor, instance, from_status, to_status, event, details="", request=None)` writes the audit row and updates the status field in one call. Services use it for every status change.
7. `record_audit` never catches exceptions. A failed audit write propagates and rolls back the transaction.

### 5.6 Idempotency contract

`operations/idempotency.py` provides:

```python
def idempotent_action(action_name):
    """Wrap a POST view so a repeated submission returns the first result."""
```

Rules:

1. Every state-changing form renders `{% csrf_token %}` plus `<input type="hidden" name="idempotency_key" value="{{ idempotency_key }}">`.
2. `idempotency_key` is a UUID4 generated per rendered form, stored in the template context by `_action_form` and `_render_form`.
3. The decorator computes `request_hash = sha256(request.body)`. A repeat with the same actor, key, and hash redirects to `response_url` without calling the view. A repeat with the same key and a different hash returns HTTP 409 with the message "This action was already submitted with different data."
4. A missing key returns HTTP 400 with "This form expired. Reload the page and try again."
5. `get_or_create` is wrapped in `try/except IntegrityError` and re-fetches on race.
6. Keys are retained for 30 days. Management command `purge_idempotency_keys --days 30` deletes older rows.
7. The decorator is applied to every endpoint listed in Appendix A with method POST. GET confirmation pages are not wrapped.

### 5.7 Status registry

`operations/statuses.py`:

```python
@dataclass(frozen=True)
class StatusStyle:
    label: str
    tone: str
    terminal: bool
    description: str


STATUS_STYLES: dict[tuple[str, str], StatusStyle] = {
    ("materialneed", "open"): StatusStyle(
        "Open", "progress", False, "Waiting for a purchase request."
    ),
    ("materialneed", "converted"): StatusStyle(
        "Converted to PR", "progress", False, "An active purchase request exists."
    ),
    ("materialneed", "partially_issued"): StatusStyle(
        "Partially issued", "warning", False, "Some quantity has been issued."
    ),
    ("materialneed", "issued"): StatusStyle(
        "Issued", "success", False, "The full quantity has been acknowledged."
    ),
    ("materialneed", "closed"): StatusStyle(
        "Closed", "neutral", True, "No further action is expected."
    ),
    ("materialneed", "cancelled"): StatusStyle(
        "Cancelled", "danger", True, "The need was withdrawn."
    ),
    # ... one entry for every status in section 6.1
}


def style_for(instance) -> StatusStyle:
    key = (instance._meta.model_name, instance.status)
    return STATUS_STYLES.get(
        key,
        StatusStyle(instance.get_status_display(), "neutral", False, ""),
    )
```

Tone vocabulary and CSS class:

| Tone | Meaning | CSS class | Icon text |
|---|---|---|---|
| `neutral` | Draft, closed, archived | `badge--neutral` | `•` |
| `progress` | Waiting, in review, converted | `badge--progress` | `→` |
| `success` | Approved, accepted, matched, paid | `badge--success` | `✓` |
| `warning` | Returned, partially delivered, on hold, variance | `badge--warning` | `!` |
| `danger` | Rejected, disputed, cancelled, failed | `badge--danger` | `×` |
| `deferred` | SAP posting deferred or queued | `badge--deferred` | `…` |
| `advisory` | AI review present | `badge--advisory` | `i` |

Every badge includes visible text plus `<span class="sr-only">: {{ style.description }}</span>`. Color is never the only signal.

### 5.8 Shared templates and UI primitives

New partials, all under `operations/templates/operations/partials/`:

| File | Contract |
|---|---|
| `status_badge.html` | Context: `record`. Renders `<span class="badge {{ style.tone }}" title="{{ style.description }}">{{ style.label }}</span>`. |
| `page_header.html` | Context: `title`, `reference`, `status`, `owner`, `age_days`, `subtitle`. |
| `action_bar.html` | Context: `primary_actions`, `secondary_actions`, `danger_actions`. Each action is `{"label", "url", "method", "confirm", "disabled_reason"}`. |
| `filter_bar.html` | Context: `filters`, `action_url`, `reset_url`, `export_url`. Renders GET form with `q`, `status`, `owner`, `date_from`, `date_to`, `sort`. |
| `pagination.html` | Context: `page_obj`, `querystring`. Preserves all filters. |
| `empty_state.html` | Context: `title`, `reason`, `next_action_label`, `next_action_url`. Never says only "No records". |
| `confirm_dialog.html` | Context: none; generic `<dialog id="confirm-dialog">` populated by JS from `data-confirm-*` attributes. |
| `confirm_page.html` | Full-page no-JS confirmation with consequence list, reason field, and signed token. |
| `deferred_banner.html` | Context: `posting` or `postings`. Renders the SAP deferred callout in section 11.4. |
| `advisory_panel.html` | Context: `review`. Renders the AI advisory panel in section 11.5. |
| `rules_checklist.html` | Context: `checks`, `stage`. Renders pass, warn, and block rows in section 11.6. |
| `blocked_callout.html` | Context: `reason`, `next_action_label`, `next_action_url`. Explains why an action is unavailable. |
| `attachment_list.html` | Context: `attachments`, `can_manage`. |
| `notification_bell.html` | Context: `unread_count`, `notifications`. |

`templates/base.html` gains:

1. `<a class="skip-link" href="#main">Skip to content</a>`.
2. A `<div id="flash-region" role="status" aria-live="polite">` around `partials/messages.html`.
3. `partials/notification_bell.html` in the topbar.
4. `{% block page_js %}` keeps `defer` on `js/app.js`; the confirmation and filter modules are separate files loaded only on pages that need them: `js/confirm.js`, `js/filters.js`, `js/advisory.js`.

### 5.9 Settings and environment

`config/settings.py` adds:

```python
from decimal import Decimal
import os

OPERATIONS = {
    "DEFAULT_CURRENCY": os.environ.get("OPERATIONS_DEFAULT_CURRENCY", "USD"),
    "INVOICE_AMOUNT_TOLERANCE": Decimal(
        os.environ.get("OPERATIONS_INVOICE_TOLERANCE", "0.01")
    ),
    "STOCK_ADJUSTMENT_APPROVAL_THRESHOLD": Decimal(
        os.environ.get("OPERATIONS_STOCK_ADJUSTMENT_THRESHOLD", "500.00")
    ),
    "PAGE_SIZE": int(os.environ.get("OPERATIONS_PAGE_SIZE", "25")),
    "EXPORT_ROW_LIMIT": int(os.environ.get("OPERATIONS_EXPORT_ROW_LIMIT", "10000")),
    "SAP_MODE": os.environ.get("OPERATIONS_SAP_MODE", "deferred"),
    "SAP_BASE_URL": os.environ.get("OPERATIONS_SAP_BASE_URL", ""),
    "SAP_TOKEN": os.environ.get("OPERATIONS_SAP_TOKEN", ""),
    "SAP_TIMEOUT_SECONDS": int(os.environ.get("OPERATIONS_SAP_TIMEOUT", "15")),
    "AI_REVIEW_ENABLED": os.environ.get("OPERATIONS_AI_ENABLED", "0") == "1",
    "AI_REVIEW_BASE_URL": os.environ.get("OPERATIONS_AI_BASE_URL", ""),
    "AI_REVIEW_API_KEY": os.environ.get("OPERATIONS_AI_API_KEY", ""),
    "AI_REVIEW_MODEL": os.environ.get("OPERATIONS_AI_MODEL", ""),
    "AI_REVIEW_TIMEOUT_SECONDS": int(os.environ.get("OPERATIONS_AI_TIMEOUT", "20")),
    "AI_REVIEW_MAX_INPUT_CHARS": int(
        os.environ.get("OPERATIONS_AI_MAX_INPUT", "12000")
    ),
    "APPROVAL_SLA_DAYS": {
        "pending_odm": 2,
        "site_review": 3,
        "strategic_approval": 5,
        "handed_off": 5,
    },
}
```

`operations/conf.py` exposes typed getters so code never indexes a missing key:

```python
def operations_setting(name):
    return getattr(settings, "OPERATIONS", {}).get(name, DEFAULTS[name])
```

Middleware order in `config/settings.py`:

```python
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "operations.middleware.RequestCorrelationMiddleware",
]
```

`RequestCorrelationMiddleware`:

1. Reads `X-Request-ID` or generates `uuid.uuid4()`.
2. Stores it on `request.correlation_id`, in a `ContextVar`, and in the response header.
3. Adds it to every log record through a logging filter.
4. Never trusts a client-supplied ID longer than 64 characters; it regenerates instead.

Logging configuration adds a JSON formatter with fields `timestamp`, `level`, `logger`, `message`, `correlation_id`, `user_id`, `path`, `method`, `status_code`, `duration_ms`. The existing console handler is retained for development.

### 5.10 Test foundations

`operations/_test_helpers.py` additions:

| Helper | Contract |
|---|---|
| `make_user(username, role_slug, department=None)` | Creates a user, assigns the role, returns the user. |
| `make_need(**overrides)` | Creates a standard need with a material and department. |
| `make_non_standard_need(**overrides)` | Creates a non-standard need with `material=None`. |
| `make_request(need, status=...)` | Creates a request in the requested status. |
| `make_quotation(request, **overrides)` | Creates a selected quotation with a consistent total. |
| `make_order(request, status=...)` | Creates an order with quantity, unit price, and currency snapshots. |
| `make_delivery(order, status=...)` | Creates a delivery in the requested status. |
| `make_issue(need, **overrides)` | Creates an issue slip and posts stock. |
| `make_invoice(order, **overrides)` | Creates an invoice with supplier and unique number. |
| `assert_transition(service, *, actor, obj, from_status, to_status)` | Calls the service, refreshes the object, asserts the status, and asserts exactly one audit row with the expected event. |
| `assert_blocked(service, *, actor, obj, message)` | Asserts `WorkflowError` with the exact message and asserts no status change and no audit row. |
| `assert_stock(material, expected)` | Asserts `stock_on_hand` and the ledger sum. |
| `login_with_capabilities(client, *capabilities)` | Creates a user whose role has exactly the named capabilities for permission tests. |

Factory rules:

1. Every factory uses `get_or_create` for shared `Department`, `Material`, and `Supplier` rows keyed by code.
2. Every factory accepts `**overrides` and passes them to `objects.create`.
3. Factories never call services unless the test explicitly asks for a workflow state; they create rows directly to keep tests fast and independent.
4. `assert_transition` accepts a callable so it works with services that take keyword arguments.

### 5.11 Phase 0 acceptance criteria

| ID | Given | When | Then |
|---|---|---|---|
| P0-AC-01 | An existing audit row with action `Need created` | Migration `0006` runs | The row has `event="need.created"`, `object_type="materialneed"`, and its original action text unchanged. |
| P0-AC-02 | A POST action form rendered once | The same form is submitted twice with the same key and body | The second response redirects to the first result and no second audit row exists. |
| P0-AC-03 | The same key with a different body | The form is submitted | HTTP 409 and the message "This action was already submitted with different data." |
| P0-AC-04 | A request through the test client | Any view runs | The response has `X-Request-ID` and the audit row written by the view carries the same `correlation_id`. |
| P0-AC-05 | A status with no registry entry | A template renders it | The fallback label is `get_status_display()` and the tone is `neutral`; no template exception occurs. |
| P0-AC-06 | A user with only `record_delivery` | The user calls `accept_delivery` | `WorkflowError("You do not have permission to accept a delivery.")` and no status change. |
| P0-AC-07 | A failed audit write | A service runs | The business row and stock movement roll back; the exception propagates. |
| P0-AC-08 | The full suite | `python manage.py test` runs | All baseline tests pass after the audit action mapping and the new required form context are applied. |

---

## 6. Cross-cutting contracts

### 6.1 State machine

The table below is the complete allowed-transition contract. Any transition not listed is rejected with `WorkflowError`. "New" means the row is created in that state.

#### Material need

| From | To | Service | Capability | Audit event |
|---|---|---|---|---|
| New | `open` | `create_material_need` | `create_need` | `need.created` |
| `open` | `converted` | `create_purchase_request` | `prepare_pr` + `record_pr_reference` | `request.created` |
| `converted` | `open` | `cancel_purchase_request` | `cancel_request` | `request.cancelled` |
| `converted` | `partially_issued` | `record_issue` | `record_issue` | `issue.created` |
| `partially_issued` | `issued` | `acknowledge_issue` or `resolve_issue_dispute` | `acknowledge_issue` or `resolve_issue_dispute` | `issue.acknowledged` or `issue.dispute_resolved` |
| `open`, `converted`, `partially_issued`, `issued` | `closed` | `close_material_need` | `close_need` | `need.closed` |
| `closed`, `cancelled` | `open` | `reopen_material_need` | `reopen_need` | `need.reopened` |
| `open` | `cancelled` | `cancel_material_need` | `cancel_need` | `need.cancelled` |

#### Purchase request

| From | To | Service | Capability | Audit event |
|---|---|---|---|---|
| New | `pending_odm` | `create_purchase_request` | `prepare_pr` + `record_pr_reference` | `request.created` |
| `pending_odm` | `approved` | `decide_purchase_request` (`approve`) | `record_pr_decision` | `request.decided` |
| `pending_odm` | `returned` | `decide_purchase_request` (`return`) | `record_pr_decision` | `request.decided` |
| `pending_odm` | `rejected` | `decide_purchase_request` (`reject`) | `record_pr_decision` | `request.decided` |
| `returned`, `rejected` | `superseded` | `revise_purchase_request` | `revise_request` | `request.superseded` |
| New revision | `pending_odm` | `revise_purchase_request` | `revise_request` | `request.revised` |
| `pending_odm`, `returned` | `cancelled` | `cancel_purchase_request` | `cancel_request` | `request.cancelled` |

#### Quotation

| From | To | Service | Capability | Audit event |
|---|---|---|---|---|
| New | Recorded | `create_quotation` | `manage_quotations` | `quotation.created` |
| Recorded | Selected | `select_quotation` | `manage_quotations` | `quotation.selected` |

A quotation has no stored status. Selection is represented by `is_selected`, `selected_by`, and `selected_at`. Selecting one quotation deselects the previous one in the same transaction.

#### Purchase order

| From | To | Service | Capability | Audit event |
|---|---|---|---|---|
| New | `site_review` | `create_purchase_order` | `record_po_reference` | `order.submitted` |
| `site_review` | `strategic_approval` | `review_purchase_order` (`approve`) | `review_po` | `order.site_reviewed` |
| `site_review` | `draft` | `review_purchase_order` (`return`) | `review_po` | `order.site_reviewed` |
| `site_review` | `rejected` | `review_purchase_order` (`reject`) | `review_po` | `order.site_reviewed` |
| `draft` | `site_review` | `resubmit_purchase_order` | `record_po_reference` | `order.resubmitted` |
| `strategic_approval` | `approved` | `approve_purchase_order` (`approve`) | `approve_po` | `order.strategic_decided` |
| `strategic_approval` | `rejected` | `approve_purchase_order` (`reject`) | `approve_po` | `order.strategic_decided` |
| `approved` | `partially_delivered` | `accept_delivery` (partial) | `accept_delivery` | `delivery.partially_accepted` |
| `approved`, `partially_delivered` | `delivered` | `accept_delivery` (full) | `accept_delivery` | `delivery.accepted` |
| `rejected` | `superseded` | `revise_purchase_order` | `revise_order` | `order.superseded` |
| New revision | `site_review` | `revise_purchase_order` | `revise_order` | `order.revised` |
| `draft`, `site_review`, `strategic_approval` | `cancelled` | `cancel_purchase_order` | `cancel_order` | `order.cancelled` |
| `approved` | `cancelled` | `cancel_purchase_order` | `cancel_order` | `order.cancelled` |

`approved` can move to `cancelled` only when the order has zero deliveries and zero non-cancelled invoices. `partially_delivered` and `delivered` cannot be cancelled.

#### Delivery

| From | To | Service | Capability | Audit event |
|---|---|---|---|---|
| New | `pending_inspection` | `record_delivery` | `record_delivery` | `delivery.recorded` |
| `pending_inspection` | `accepted` | `accept_delivery` (full acceptance) | `inspect_delivery` | `delivery.accepted` |
| `pending_inspection` | `partially_accepted` | `accept_delivery` (partial acceptance) | `inspect_delivery` | `delivery.partially_accepted` |
| `pending_inspection` | `rejected` | `reject_delivery` | `inspect_delivery` | `delivery.rejected` |
| `accepted`, `partially_accepted` | `returned` | `return_delivery` | `return_delivery` | `delivery.returned` |

#### Issue slip

| From | To | Service | Capability | Audit event |
|---|---|---|---|---|
| New linked | `issued` | `record_issue` | `record_issue` | `issue.created` |
| New unlinked | `acknowledged` | `record_issue` | `record_issue` | `issue.walk_in` |
| `issued` | `acknowledged` | `acknowledge_issue` (`accept`) | `acknowledge_issue` | `issue.acknowledged` |
| `issued` | `disputed` | `acknowledge_issue` (`flag`) | `acknowledge_issue` | `issue.disputed` |
| `disputed` | `acknowledged` | `resolve_issue_dispute` (`accept`) | `resolve_issue_dispute` | `issue.dispute_resolved` |
| `disputed` | `returned` | `resolve_issue_dispute` (`return`) | `resolve_issue_dispute` | `issue.dispute_resolved` |
| `disputed` | `replaced` | `resolve_issue_dispute` (`replace`) | `resolve_issue_dispute` | `issue.dispute_resolved` |
| `issued`, `disputed` | `cancelled` | `resolve_issue_dispute` (`cancel`) | `resolve_issue_dispute` | `issue.dispute_resolved` |

#### Invoice

| From | To | Service | Capability | Audit event |
|---|---|---|---|---|
| New | `logged` | `log_invoice` | `log_invoice` | `invoice.logged` |
| `logged` | `handed_off` | `handoff_invoice` | `record_handoff` | `invoice.handed_off` |
| `handed_off` | `matched` | `review_invoice` (`match`) | `review_invoice` | `invoice.reviewed` |
| `handed_off` | `disputed` | `review_invoice` (`dispute`) | `review_invoice` | `invoice.reviewed` |
| `handed_off` | `on_hold` | `review_invoice` (`hold`) | `review_invoice` | `invoice.reviewed` |
| `handed_off` | `returned` | `review_invoice` (`return`) | `review_invoice` | `invoice.reviewed` |
| `disputed`, `on_hold`, `returned` | `handed_off` | `reopen_invoice` | `reopen_invoice` | `invoice.reopened` |
| `logged`, `handed_off`, `disputed`, `on_hold`, `returned`, `matched` | `cancelled` | `cancel_invoice` | `cancel_invoice` | `invoice.cancelled` |

Invoice payment is a separate field, not the review status:

| Payment from | Payment to | Service | Capability | Audit event |
|---|---|---|---|---|
| `not_ready` | `awaiting_approval` | `run_invoice_match` when matched | none (system) | `invoice.matched` |
| `awaiting_approval` | `approved` | `approve_invoice_for_payment` | `approve_invoice_payment` | `invoice.payment_approved` |
| `approved` | `paid` | `mark_invoice_paid` | `mark_invoice_paid` | `invoice.paid` |
| `not_ready`, `awaiting_approval`, `approved` | `cancelled` | `cancel_invoice` | `cancel_invoice` | `invoice.cancelled` |

#### SAP posting

| From | To | Service | Capability | Audit event |
|---|---|---|---|---|
| New | `pending` | `enqueue_sap_posting` | none (system) | `sap.enqueued` |
| New | `deferred` | `enqueue_sap_posting` when `SAP_MODE != "live"` | none (system) | `sap.enqueued` |
| `pending`, `deferred`, `failed` | `sent` | `process_sap_posting` | `manage_sap` or worker | `sap.sent` |
| `sent` | `confirmed` | `process_sap_posting` on success | worker | `sap.confirmed` |
| `sent` | `failed` | `process_sap_posting` on error | worker | `sap.failed` |
| `pending`, `deferred`, `failed` | `cancelled` | `cancel_sap_posting` | `manage_sap` | `sap.cancelled` |

#### Stock reservation and adjustment

| Model | From | To | Service | Capability |
|---|---|---|---|---|
| Stock reservation | New | `active` | `reserve_stock` | `manage_stock` |
| Stock reservation | `active` | `fulfilled` | `record_issue` | `record_issue` |
| Stock reservation | `active` | `released` | `release_reservation` | `manage_stock` |
| Stock reservation | `active` | `expired` | `expire_reservations` command | none |
| Stock adjustment | New | `pending` | `request_stock_adjustment` | `manage_stock` |
| Stock adjustment | `pending` | `approved` | `decide_stock_adjustment` (`approve`) | `approve_stock_adjustment` |
| Stock adjustment | `pending` | `rejected` | `decide_stock_adjustment` (`reject`) | `approve_stock_adjustment` |
| Stock adjustment | `approved` | `posted` | `post_stock_adjustment` | `manage_stock` |

#### AI review

| From | To | Service | Capability |
|---|---|---|---|
| New | `pending` | `request_ai_review` | `request_ai_review` |
| `pending` | `completed` | `complete_ai_review` | none (worker) |
| `pending` | `failed` | `fail_ai_review` | none (worker) |
| `completed` | `stale` | `mark_stale_ai_reviews` command | none |
| `completed`, `stale` | `decided` | `decide_ai_review` | `decide_ai_review` |

### 6.2 Service contract

Every service follows this shape:

```python
@transaction.atomic
def service_name(actor, *, aggregate, reason="", request=None):
    _require(actor, "capability.one", "capability.two")
    aggregate = (
        Model.objects.select_for_update()
        .select_related("...")
        .get(pk=aggregate.pk)
    )
    if aggregate.status != Model.Status.EXPECTED:
        raise WorkflowError("...")
    reason = _required(reason, "...")
    old_status = aggregate.status
    # mutate aggregate and related rows
    record_transition(
        actor,
        aggregate,
        old_status,
        new_status,
        AuditEvent.SOMETHING,
        details=reason,
        request=request,
    )
    return aggregate
```

Contract requirements:

1. The function name is a verb phrase: `revise_purchase_request`, not `request_revision`.
2. Keyword-only arguments after `actor`.
3. `request=None` is accepted by every service called from a view so the audit row receives the correlation ID and IP.
4. Guards run in this order: capability, lock, existence, status, ownership/scope, business rule, reason.
5. Error messages are complete sentences ending in a period and name the blocking condition and the next action where possible.
6. The service returns the refreshed aggregate or a documented result object. It never returns `None` on success.
7. The service never catches `WorkflowError`. Views catch it and convert it to a message.
8. The service never calls `messages`, `redirect`, or any HTTP object.
9. The service never calls another service that opens its own transaction unless the inner service is marked `@transaction.atomic` and the outer transaction is the intended unit of work. Nested atomic blocks are allowed only when the inner block is a savepoint.
10. The service writes one primary audit event. Secondary rows (for example the old and new revision) each receive their own event in the same transaction.

### 6.3 Error taxonomy

`WorkflowError` gains a `code` attribute:

```python
class WorkflowError(Exception):
    def __init__(self, message, code="invalid_state"):
        super().__init__(message)
        self.code = code
```

| Code | HTTP mapping | UI treatment |
|---|---|---|
| `permission_denied` | 403 | Error summary: "You do not have permission for this action." |
| `invalid_state` | 409 | Error summary plus current status badge and next action. |
| `validation` | 400 | Field-level error when a field is known; otherwise error summary. |
| `conflict` | 409 | "This record changed while you were working. Reload and try again." |
| `blocked_by_rule` | 422 | Rules checklist with the blocking rule expanded. |
| `confirmation_expired` | 400 | "This confirmation expired. Review the action again." |
| `not_found` | 404 | Standard 404 page. |

`operations/views.py` adds `_handle_workflow_error(request, exc)` that maps the code to a message level and, for `blocked_by_rule`, redirects back to the detail page with the rule code in the query string so the checklist opens the failing row.

### 6.4 Concurrency and integrity

1. Reference generation uses `ReferenceCounter.objects.select_for_update().get_or_create(prefix=..., year=...)` inside the same transaction as the record insert. On `IntegrityError` from a duplicate reference, the service retries the whole transaction at most three times.
2. Every aggregate root transition locks the root row. Related rows are locked in a fixed order: need, request, quotation, order, delivery, issue, invoice. This order prevents deadlocks.
3. Unique constraints are the final authority: one active request per need, one active order per request, one selected quotation per request, one GR per non-empty SAP GR number, one supplier invoice number.
4. Stock updates lock `Material` with `select_for_update()` before reading `stock_on_hand`.
5. `_move_stock` re-reads the material after the lock, computes `new_balance = stock_on_hand + delta`, rejects a negative balance with `WorkflowError("Stock cannot go negative...")`, saves the material, and creates the movement.
6. No service uses `Model.objects.update()` on a status field without a lock. Bulk status updates are allowed only in management commands that process one aggregate at a time.

### 6.5 Money, quantity, and date contract

1. `quantize_money(value)` returns `Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)`.
2. `quantize_quantity(value)` returns `Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)`.
3. Currency is an ISO 4217 code stored as three uppercase letters. The default comes from `OPERATIONS["DEFAULT_CURRENCY"]`.
4. A quotation's `total_amount` must equal `unit_price × need.quantity` within `0.01`. If the supplier quotes a lump sum, the form requires `unit_price = total_amount / need.quantity` rounded to two decimals and stores a note.
5. A purchase order snapshots `quantity_ordered`, `unit_price`, and `currency` at creation. Later quotation edits do not change the order.
6. `needed_by` must be today or later at creation. `delivery_date` must be today or earlier and not earlier than the order's approval date. `invoice_date` must be today or earlier and not earlier than the linked delivery date.
7. Ageing uses `localdate()` differences, not datetime arithmetic.

### 6.6 Pagination and query contract

1. Page size is `OPERATIONS["PAGE_SIZE"]`, default 25.
2. Every list view accepts `page`, `q`, `status`, `owner`, `date_from`, `date_to`, `sort`, and `export`.
3. `q` searches the fields declared in `TableSpec.search_fields` with `icontains`. An empty `q` is ignored.
4. `status` accepts a comma-separated list of valid statuses for the module. An invalid status is ignored with a message, not a 500.
5. `sort` accepts a whitelist per table. The default is `-created_at`; the secondary sort is always `-id` for stable pagination.
6. `export=csv` requires `export_records`, streams rows, and stops at `EXPORT_ROW_LIMIT` with a final row `# truncated at 10000 rows`. The export writes the same columns as the table.
7. Query count per list page is bounded: one count query, one page query, and at most two queries for filter choices. `select_related` and `prefetch_related` are mandatory for every foreign key rendered in a column.

### 6.7 Audit event naming

1. Event slugs are lowercase, dot-separated, and past tense: `order.approved`, not `approve_order`.
2. The first segment is the module key used in `operations/modules.py` where one exists: `need`, `request`, `quotation`, `order`, `delivery`, `issue`, `invoice`, `stock`, `sap`, `compliance`, `ai`, `attachment`, `notification`.
3. The second segment is the action. A state change uses the target state when the action is unambiguous (`order.approved`); a decision uses the decision (`request.decided`).
4. `action` remains a human-readable sentence for display. `event` is the machine key. Reports and filters use `event`.
5. Every event has a severity. `critical` is reserved for financial reversals, separation-of-duties overrides, AI overrides, and SAP failures that block payment.
6. Appendix C is the authoritative catalog. Adding an event requires updating the catalog and the test that asserts the catalog has no duplicates.

### 6.8 Definition of done for any workflow change

A workflow change is done only when all of the following exist:

1. A model status or field change with a migration.
2. A service with guards, lock, audit, and return value.
3. A form with validation that mirrors the service guards.
4. A view with `@require_POST`, `@require_capability`, `@idempotent_action`, and `@confirmed_action` where destructive.
5. A URL in `operations/urls.py` and a module entry in `operations/modules.py`.
6. A detail-page action with a visible disabled reason when unavailable.
7. An audit event in Appendix C.
8. A permission test, a guard test, a happy-path test, and an audit assertion.
9. A line in the migration ledger in Appendix D.
10. A line in the route map in Appendix A.

---

## 7. Phase 1 — Close dead ends

### 7.0 Objective, scope, and migrations

Phase 1 makes every terminal state reachable and every rejection reversible by a named, audited action. No financial matching, no SAP integration, and no AI work is included. The test for this phase is simple: from any record in any status, an operator can see at least one legal next action or a written explanation of why the record is finished.

Phase 1 exit criteria:

1. `MaterialNeed.Status.CLOSED` and `MaterialNeed.Status.CANCELLED` are reachable through services and visible in the UI.
2. A returned or rejected purchase request can be revised without creating a second material need.
3. A rejected purchase order can be revised or cancelled; a returned order can be resubmitted without stale review metadata.
4. A delivery has an inspection lifecycle; stock posts on acceptance, not on recording.
5. A disputed issue can be resolved as accepted, returned, replaced, or cancelled; stock is restored where required.
6. A reviewed invoice can be reopened or cancelled; invoices carry a supplier and a supplier-scoped unique number.
7. No record in the database is in a status that the UI cannot explain.
8. Every new action has a capability, an audit event, a permission test, and a guard test.

Phase 1 migrations:

| Migration | Contents |
|---|---|
| `0007_need_request_exceptions` | Need close/cancel/reopen fields, need status `cancelled`, request status `superseded` and `cancelled`, request revision fields, conditional unique constraint replacing `one_purchase_request_per_need`. |
| `0008_order_delivery_exceptions` | Order snapshot fields, order status `superseded` and `cancelled`, order revision fields, conditional unique constraints, delivery status/inspection/return fields, GR uniqueness and deferral, `StockMovement.Reason.RETURN_TO_SUPPLIER`. |
| `0009_issue_invoice_exceptions` | Issue statuses `returned`, `replaced`, `cancelled`, issue `replaces` link, invoice supplier, supplier-scoped invoice uniqueness, invoice reopen/cancel fields, invoice status `cancelled`. |

Data migrations in `0007`–`0009` are forward-only except for the constraint reversal, which is written so the old constraint can be restored only when no duplicate active rows exist. The reverse function raises `IrreversibleError` with an explanatory message if duplicates exist; this is deliberate, because silently deleting revisions is worse than a failed rollback.

### 7.1 Material needs and purchase requests

#### 7.1.1 Defect being closed

The baseline has no service that sets `MaterialNeed.Status.CLOSED`. `MaterialNeed.Status` has five values, but only `OPEN`, `CONVERTED`, `PARTIALLY_ISSUED`, and `ISSUED` are written. A need that is no longer required, or whose request was returned or rejected, stays `CONVERTED` forever. The only recovery path is `pr_corrected_copy`, which creates a brand-new need, writes `source_reference` into audit details only, and leaves the original need `CONVERTED` with no structured link. The result is duplicate needs, broken traceability, and a permanent dead end.

`PurchaseRequest.Status` has `PENDING_ODM`, `APPROVED`, `RETURNED`, and `REJECTED`. `RETURNED` and `REJECTED` are terminal because `one_purchase_request_per_need` forbids a second request and no revise service exists.

#### 7.1.2 Model changes in `0007_need_request_exceptions`

`MaterialNeed` additions:

```python
class Status(models.TextChoices):
    OPEN = "open", "Open"
    CONVERTED = "converted", "Converted to PR"
    PARTIALLY_ISSUED = "partially_issued", "Partially issued"
    ISSUED = "issued", "Issued"
    CLOSED = "closed", "Closed"
    CANCELLED = "cancelled", "Cancelled"

closed_at = models.DateTimeField(null=True, blank=True)
closed_by = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="closed_needs",
)
close_reason = models.TextField(blank=True, default="")
cancelled_at = models.DateTimeField(null=True, blank=True)
cancelled_by = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="cancelled_needs",
)
cancel_reason = models.TextField(blank=True, default="")
reopened_at = models.DateTimeField(null=True, blank=True)
reopen_count = models.PositiveIntegerField(default=0)
```

`PurchaseRequest` additions:

```python
class Status(models.TextChoices):
    PENDING_ODM = "pending_odm", "Pending ODM"
    APPROVED = "approved", "Approved"
    RETURNED = "returned", "Returned"
    REJECTED = "rejected", "Rejected"
    SUPERSEDED = "superseded", "Superseded"
    CANCELLED = "cancelled", "Cancelled"

revision_of = models.ForeignKey(
    "self",
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="revisions",
)
revision_number = models.PositiveIntegerField(default=1)
revision_reason = models.TextField(blank=True, default="")
superseded_at = models.DateTimeField(null=True, blank=True)
cancelled_at = models.DateTimeField(null=True, blank=True)
cancelled_by = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="cancelled_prs",
)
cancel_reason = models.TextField(blank=True, default="")
```

Constraint change:

```python
# Remove
models.UniqueConstraint(
    fields=["material_need"],
    name="one_purchase_request_per_need",
)

# Add
models.UniqueConstraint(
    fields=["material_need"],
    condition=~models.Q(status__in=["superseded", "cancelled"]),
    name="one_active_purchase_request_per_need",
)
```

`PurchaseRequest` also gains a `quantity_requested` snapshot copied from the need at creation. This is required because a need can be revised after a request is returned; the request must retain the quantity it was approved for. Add `quantity_requested = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))` and backfill from `material_need.quantity`.

#### 7.1.3 Services

All services live in `operations/services.py` and follow the contract in section 6.2.

`close_material_need(actor, *, need, reason, request=None)`:

1. Requires `close_need`.
2. Locks the need.
3. Allows `OPEN`, `CONVERTED`, `PARTIALLY_ISSUED`, and `ISSUED`.
4. Rejects `CLOSED` and `CANCELLED` with `WorkflowError("This need is already closed or cancelled.")`.
5. Rejects `CONVERTED` when an active purchase request exists, with `WorkflowError("Cancel or supersede the purchase request before closing this need.")`.
6. Requires a reason of at least 10 characters.
7. Sets `status=CLOSED`, `closed_at=timezone.now()`, `closed_by=actor`, `close_reason=reason`.
8. Writes `need.closed`.

`cancel_material_need(actor, *, need, reason, request=None)`:

1. Requires `cancel_need`.
2. Allows only `OPEN`. A converted need must first have its request cancelled, which returns it to `OPEN`.
3. Requires a reason of at least 10 characters.
4. Sets `status=CANCELLED`, `cancelled_at`, `cancelled_by`, `cancel_reason`.
5. Writes `need.cancelled`.

`reopen_material_need(actor, *, need, reason, request=None)`:

1. Requires `reopen_need`.
2. Allows `CLOSED` and `CANCELLED`.
3. Rejects when the need has an active request.
4. Requires a reason.
5. Sets `status=OPEN`, `reopened_at`, increments `reopen_count`, clears `closed_at`, `closed_by`, `close_reason`, `cancelled_at`, `cancelled_by`, `cancel_reason`. The cleared values are preserved in the audit `before` snapshot.
6. Writes `need.reopened`.

`revise_purchase_request(actor, *, purchase_request, quantity, specification, purpose, needed_by, sap_pr_number, reason, request=None)`:

1. Requires `revise_request`.
2. Locks the request and its need in the fixed order need → request.
3. Allows `RETURNED` and `REJECTED`.
4. Rejects when a newer non-superseded revision already exists.
5. Requires a reason.
6. Creates a new `PurchaseRequest` with `revision_of=old`, `revision_number=old.revision_number + 1`, `status=PENDING_ODM`, `created_by=actor`, `quantity_requested=quantity`, `sap_pr_number=sap_pr_number`.
7. Sets the old request to `SUPERSEDED`, `superseded_at=now`.
8. Updates the need's `quantity`, `specification`, `purpose`, and `needed_by` to the revised values so the need and the active request agree.
9. Returns the new request.
10. Writes `request.superseded` on the old row and `request.revised` on the new row.

`cancel_purchase_request(actor, *, purchase_request, reason, request=None)`:

1. Requires `cancel_request`.
2. Allows `PENDING_ODM` and `RETURNED`.
3. Rejects when a non-cancelled purchase order exists.
4. Requires a reason.
5. Sets request `status=CANCELLED`, `cancelled_at`, `cancelled_by`, `cancel_reason`.
6. Sets the linked need from `CONVERTED` back to `OPEN` and writes `need.reopened` with details `cause=request_cancelled`.
7. Writes `request.cancelled`.

`pr_corrected_copy` becomes a compatibility shim. The view keeps its URL name but calls `revise_purchase_request` and redirects to the new request detail page. The template label changes from "Create corrected copy" to "Revise request". The shim is removed in Phase 3 after one release.

#### 7.1.4 Forms

New forms in `operations/forms.py`:

| Form | Fields | Validation |
|---|---|---|
| `CloseNeedForm` | `reason` | Minimum 10 characters; strips whitespace. |
| `CancelNeedForm` | `reason` | Minimum 10 characters; requires the exact phrase `CANCEL` in a second field `confirm_word`. |
| `ReopenNeedForm` | `reason` | Minimum 10 characters. |
| `ReviseRequestForm` | `quantity`, `specification`, `purpose`, `needed_by`, `sap_pr_number`, `reason` | `quantity > 0`; `needed_by >= localdate()`; `reason` minimum 10 characters; `sap_pr_number` required and matching `^[A-Za-z0-9-]{4,20}$`. |
| `CancelRequestForm` | `reason`, `confirm_word` | Minimum 10 characters; `confirm_word == "CANCEL"`. |

`ReviseRequestForm.__init__` accepts `need` and sets `initial` from the need. It does not accept a new `material`; changing the material of an existing need requires a new need. The form explains this in `help_text`.

#### 7.1.5 Views, URLs, and templates

New routes in `operations/urls.py`:

| Name | Path | Method | Handler |
|---|---|---|---|
| `need_close` | `needs/<int:pk>/close/` | POST | `need_close` |
| `need_cancel` | `needs/<int:pk>/cancel/` | POST | `need_cancel` |
| `need_reopen` | `needs/<int:pk>/reopen/` | POST | `need_reopen` |
| `request_revise` | `requests/<int:pk>/revise/` | GET, POST | `request_revise` |
| `request_cancel` | `requests/<int:pk>/cancel/` | POST | `request_cancel` |

Each POST view is decorated with `@login_required`, `@require_POST`, `@require_capability(...)`, and `@idempotent_action(...)`. `request_revise` is a `form_page` handler registered in `_FORM_HANDLERS`; the GET renders the form, the POST calls the service.

`_detail_need` gains an `exception_actions` list:

| Current status | Action | Capability | Confirmation |
|---|---|---|---|
| `open` | Close need | `close_need` | Reason sheet |
| `open` | Cancel need | `cancel_need` | Typed `CANCEL` |
| `converted` | Close need (disabled with reason "Cancel or supersede the request first") | `close_need` | None |
| `partially_issued` | Close need | `close_need` | Reason sheet |
| `issued` | Close need | `close_need` | Reason sheet |
| `closed` | Reopen need | `reopen_need` | Reason sheet |
| `cancelled` | Reopen need | `reopen_need` | Reason sheet |

`_detail_pr` gains:

| Current status | Action | Capability | Confirmation |
|---|---|---|---|
| `returned` | Revise request | `revise_request` | Full form |
| `rejected` | Revise request | `revise_request` | Full form |
| `pending_odm` | Cancel request | `cancel_request` | Typed `CANCEL` |
| `returned` | Cancel request | `cancel_request` | Typed `CANCEL` |
| `superseded` | View replacement | none | Link only |
| `cancelled` | View linked need | none | Link only |

The need detail page shows a "Request history" table with one row per request: reference, revision number, status, decided by, decided at, and a link. The active request is marked with a badge. This table is the structured replacement for the audit-only `source_reference`.

#### 7.1.6 Permissions

`accounts/roles.py` adds `close_need`, `cancel_need`, `reopen_need`, `revise_request`, and `cancel_request` to the roles listed in section 5.3. The `pr-creator` role receives `revise_request` and `cancel_request`. `enduser-maintenance-lead` receives `close_need` and `cancel_need` for their own department only; `policies.py` enforces department scope for `close_need` and `cancel_need` when the actor is not a stockroom lead.

#### 7.1.7 Audit events

| Event | Old status | New status | Details |
|---|---|---|---|
| `need.closed` | current | `closed` | `reason` |
| `need.cancelled` | current | `cancelled` | `reason` |
| `need.reopened` | current | `open` | `reason`, `reopen_count` |
| `request.superseded` | `returned` or `rejected` | `superseded` | `reason`, `replacement=<new reference>` |
| `request.revised` | none | `pending_odm` | `revision_of=<old reference>`, `reason` |
| `request.cancelled` | `pending_odm` or `returned` | `cancelled` | `reason` |

#### 7.1.8 Tests

Add to `operations/test_workflow.py`:

1. `test_close_need_sets_status_and_audit`.
2. `test_close_need_blocks_when_active_request_exists`.
3. `test_cancel_need_requires_typed_confirmation`.
4. `test_cancel_need_returns_converted_need_to_open_only_after_request_cancel`.
5. `test_reopen_need_clears_closure_fields_and_increments_count`.
6. `test_reopen_need_blocks_when_active_request_exists`.
7. `test_revise_returned_request_creates_revision_and_supersedes_old`.
8. `test_revise_request_rejects_second_active_revision`.
9. `test_revise_request_updates_need_quantity_and_specification`.
10. `test_cancel_request_returns_need_to_open`.
11. `test_cancel_request_blocks_when_order_exists`.
12. `test_revision_number_increments_from_previous`.
13. `test_pr_corrected_copy_calls_revision_not_new_need`.
14. `test_need_detail_shows_request_history`.

Add to `operations/test_operational_ui.py`:

15. `test_need_detail_renders_disabled_close_reason_when_converted`.
16. `test_returned_request_detail_shows_revise_action`.
17. `test_cancel_need_confirmation_page_requires_typed_word`.

### 7.2 Purchase orders

#### 7.2.1 Defect being closed

`review_purchase_order` with `reject` sets the order to `REJECTED`. `one_purchase_order_per_request` forbids a second order for the same request. No revise or cancel service exists. A rejected order is therefore permanent, and the linked request cannot be re-ordered without a new request, which in turn requires a new need. The rejection path destroys the chain.

`resubmit_purchase_order` moves `DRAFT` to `SITE_REVIEW` but does not clear `reviewed_by`, `reviewed_at`, or `review_notes`. The next reviewer sees the previous reviewer's decision attached to a new submission, which is misleading and breaks the two-stage approval record.

#### 7.2.2 Model changes in `0008_order_delivery_exceptions`

`PurchaseOrder` additions:

```python
class Status(models.TextChoices):
    DRAFT = "draft", "Draft"
    SITE_REVIEW = "site_review", "Site review"
    STRATEGIC_APPROVAL = "strategic_approval", "Strategic approval"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    PARTIALLY_DELIVERED = "partially_delivered", "Partially delivered"
    DELIVERED = "delivered", "Delivered"
    SUPERSEDED = "superseded", "Superseded"
    CANCELLED = "cancelled", "Cancelled"

quantity_ordered = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
unit_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
currency = models.CharField(max_length=3, default="USD")
revision_of = models.ForeignKey(
    "self",
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="revisions",
)
revision_number = models.PositiveIntegerField(default=1)
revision_reason = models.TextField(blank=True, default="")
superseded_at = models.DateTimeField(null=True, blank=True)
cancelled_at = models.DateTimeField(null=True, blank=True)
cancelled_by = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="cancelled_pos",
)
cancel_reason = models.TextField(blank=True, default="")
```

`quotation` changes from `OneToOneField` to `ForeignKey` with `related_name="purchase_orders"`, because a revision may reuse the same selected quotation only if the original order was rejected before approval. The conditional unique constraint enforces the real rule:

```python
models.UniqueConstraint(
    fields=["purchase_request"],
    condition=~models.Q(status__in=["superseded", "cancelled", "rejected"]),
    name="one_active_purchase_order_per_request",
)
models.UniqueConstraint(
    fields=["quotation"],
    condition=~models.Q(status__in=["superseded", "cancelled", "rejected"]),
    name="one_active_order_per_quotation",
)
```

Backfill `quantity_ordered` from `purchase_request.quantity_requested` and `unit_price` from the selected quotation. Orders with no selected quotation are left at `0.00` and flagged by the Phase 2 data-quality report; they cannot pass delivery acceptance until corrected.

#### 7.2.3 Services

`revise_purchase_order(actor, *, purchase_order, supplier, quantity_ordered, unit_price, currency, sap_po_number, reason, request=None)`:

1. Requires `revise_order`.
2. Locks the order and its request.
3. Allows `REJECTED`.
4. Requires no deliveries and no non-cancelled invoices on the old order.
5. Requires a reason.
6. Creates a new order with `revision_of=old`, `revision_number=old.revision_number + 1`, `status=SITE_REVIEW`, `purchase_request=old.purchase_request`, `quotation=old.quotation`, `created_by=actor`, and the new commercial values.
7. Sets the old order to `SUPERSEDED` and `superseded_at=now`.
8. Returns the new order.
9. Writes `order.superseded` and `order.revised`.

`cancel_purchase_order(actor, *, purchase_order, reason, request=None)`:

1. Requires `cancel_order`.
2. Allows `DRAFT`, `SITE_REVIEW`, `STRATEGIC_APPROVAL`, and `APPROVED`.
3. Rejects `PARTIALLY_DELIVERED` and `DELIVERED` with `WorkflowError("This order has stock movements and cannot be cancelled. Use a return or a credit note.")`.
4. Rejects `APPROVED` when any delivery exists or any non-cancelled invoice exists.
5. Requires a reason.
6. Sets `status=CANCELLED`, `cancelled_at`, `cancelled_by`, `cancel_reason`.
7. Returns the linked request to `APPROVED`? No. The request remains `APPROVED`; cancellation of an order does not reopen the request, because the request may produce a replacement order. The request detail page shows "No active order" and offers "Create order" when the request is `APPROVED` and has a selected quotation.
8. Writes `order.cancelled`.

`resubmit_purchase_order` is amended:

1. It requires `record_po_reference` and a new `sap_po_number`.
2. It clears `reviewed_by`, `reviewed_at`, and `review_notes` before moving to `SITE_REVIEW`. The cleared values are written to the audit `before` snapshot.
3. It rejects resubmission when the order is not `DRAFT`.
4. It writes `order.resubmitted` with `previous_reviewer` and `previous_notes` in details.

`create_purchase_order` is amended to copy `quantity_ordered`, `unit_price`, and `currency` from the form and to validate that `total_amount == quantity_ordered * unit_price` within `0.01`.

#### 7.2.4 Forms

| Form | Fields | Validation |
|---|---|---|
| `ReviseOrderForm` | `supplier`, `quantity_ordered`, `unit_price`, `currency`, `sap_po_number`, `reason` | `quantity_ordered > 0`; `unit_price >= 0`; `total == quantity * price` within `0.01`; `currency` is three uppercase letters; `sap_po_number` matches `^[A-Za-z0-9-]{4,20}$`. |
| `CancelOrderForm` | `reason`, `confirm_word` | Minimum 10 characters; `confirm_word == "CANCEL"`. |

`PurchaseOrderForm` gains `quantity_ordered`, `unit_price`, and `currency`. `total_amount` becomes a computed read-only field in the template, not an editable input. The form's `clean()` computes the total and raises a field error on `unit_price` when the product does not match.

#### 7.2.5 Views and templates

New routes:

| Name | Path | Method |
|---|---|---|
| `order_revise` | `orders/<int:pk>/revise/` | GET, POST |
| `order_cancel` | `orders/<int:pk>/cancel/` | POST |

`_detail_po` gains an `exception_actions` list:

| Current status | Action | Capability |
|---|---|---|
| `rejected` | Revise order | `revise_order` |
| `draft` | Cancel order | `cancel_order` |
| `site_review` | Cancel order | `cancel_order` |
| `strategic_approval` | Cancel order | `cancel_order` |
| `approved` with no deliveries/invoices | Cancel order | `cancel_order` |
| `approved` with deliveries | Cancel disabled, reason "Deliveries exist" | none |
| `superseded` | View replacement | none |
| `cancelled` | View request | none |

The order detail page adds a "Revision history" table and a "Commercial snapshot" panel showing quantity, unit price, currency, and total. The panel is read-only after creation.

#### 7.2.6 Audit events

| Event | Details |
|---|---|
| `order.superseded` | `reason`, `replacement=<new reference>` |
| `order.revised` | `revision_of=<old reference>`, `reason`, `quantity`, `unit_price`, `currency` |
| `order.cancelled` | `reason` |
| `order.resubmitted` | `previous_reviewer`, `previous_notes`, `sap_po_number` |

#### 7.2.7 Tests

1. `test_revise_rejected_order_creates_revision_and_supersedes_old`.
2. `test_revise_order_blocks_when_delivery_exists`.
3. `test_revise_order_copies_quotation_and_request`.
4. `test_cancel_draft_order_succeeds`.
5. `test_cancel_approved_order_blocks_when_delivery_exists`.
6. `test_cancel_order_requires_typed_confirmation`.
7. `test_resubmit_clears_review_fields_and_audits_previous_reviewer`.
8. `test_create_order_rejects_total_mismatch`.
9. `test_order_snapshot_does_not_change_when_quotation_changes`.
10. `test_order_detail_shows_commercial_snapshot`.
11. `test_revision_number_increments`.

---

### 7.3 Deliveries

#### 7.3.1 Defect being closed

`record_delivery` posts stock immediately. There is no inspection, no acceptance decision, and no way to reject a delivery after the truck has left. The quantity is validated against `need.quantity`, not against the order's ordered quantity, so a supplier can deliver more than was ordered and the system will accept it. `sap_gr_number` is free text, not unique, and typed by the same person who records the receipt. If the material is damaged, the only correction is a manual stock adjustment, which loses the link to the delivery.

The receiving role (`sic-stockroom-gr-creator`) holds `record_delivery`, `record_gr`, `manage_stock`, and `record_issue` together. One person can record the receipt, enter the GR, adjust the stock, and issue the material without a second check.

#### 7.3.2 Model changes in `0008_order_delivery_exceptions`

`Delivery` additions:

```python
class Status(models.TextChoices):
    DRAFT = "draft", "Draft receipt"
    ACCEPTED = "accepted", "Accepted"
    PARTIALLY_ACCEPTED = "partially_accepted", "Partially accepted"
    REJECTED = "rejected", "Rejected"
    PARTIALLY_RETURNED = "partially_returned", "Partially returned"
    RETURNED = "returned", "Returned"

status = models.CharField(
    max_length=32,
    choices=Status.choices,
    default=Status.DRAFT,
)
supplier_delivery_note = models.CharField(max_length=60, blank=True, default="")
quantity_accepted = models.DecimalField(
    max_digits=12, decimal_places=2, default=Decimal("0.00")
)
quantity_rejected = models.DecimalField(
    max_digits=12, decimal_places=2, default=Decimal("0.00")
)
quantity_returned = models.DecimalField(
    max_digits=12, decimal_places=2, default=Decimal("0.00")
)
inspection_notes = models.TextField(blank=True, default="")
inspected_by = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="inspected_deliveries",
)
inspected_at = models.DateTimeField(null=True, blank=True)
rejection_reason = models.TextField(blank=True, default="")
return_reason = models.TextField(blank=True, default="")
returned_by = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="returned_deliveries",
)
returned_at = models.DateTimeField(null=True, blank=True)
gr_deferred = models.BooleanField(default=False)
gr_deferred_reason = models.TextField(blank=True, default="")
gr_recorded_by = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="recorded_grs",
)
gr_recorded_at = models.DateTimeField(null=True, blank=True)
```

`sap_gr_number` changes to `models.CharField(max_length=40, blank=True, default="")`. The existing `delivery_quantity_positive` constraint remains.

New constraints:

```python
models.CheckConstraint(
    condition=Q(quantity_accepted__gte=0)
    & Q(quantity_rejected__gte=0)
    & Q(quantity_returned__gte=0)
    & Q(quantity_accepted__lte=F("quantity_received") - F("quantity_rejected"))
    & Q(quantity_returned__lte=F("quantity_accepted")),
    name="delivery_quantities_consistent",
),
models.CheckConstraint(
    condition=Q(status__in=["draft", "rejected"])
    | ~Q(sap_gr_number="")
    | Q(gr_deferred=True),
    name="accepted_delivery_requires_gr_or_deferral",
),
models.UniqueConstraint(
    fields=["sap_gr_number"],
    condition=~Q(sap_gr_number=""),
    name="unique_sap_gr_number",
),
```

`StockMovement.Reason` gains `RETURN_TO_SUPPLIER = "return_to_supplier", "Return to supplier"`. No reservation reason is added in Phase 1; reservations arrive with the Phase 2 allocation model.

Data migration:

1. Every existing `Delivery` becomes `status=ACCEPTED`, `quantity_accepted=quantity_received`, `quantity_rejected=0`, `quantity_returned=0`, `inspected_at=created_at`, `inspected_by=received_by`. Stock was already posted by the old `record_delivery`, so the migration does not post again.
2. Existing rows with `sap_gr_number=""` become `gr_deferred=True` with `gr_deferred_reason="Legacy delivery migrated in 0008"`.
3. Duplicate non-empty GR numbers are resolved deterministically: the oldest delivery keeps the number; each later duplicate is cleared to `""` and marked deferred with `gr_deferred_reason="Duplicate GR <value> cleared during 0008 migration"`. The Phase 2 data-quality command reports every row whose reason starts with `Duplicate GR`.
4. `quantity_ordered` is backfilled before delivery validation is enabled. If the order has no selected quotation, `quantity_ordered` is set to the sum of its existing deliveries and the order is flagged in the Phase 2 data-quality report.

#### 7.3.3 Services

`record_delivery(actor, *, purchase_order, quantity_received, delivery_date, supplier_delivery_note="", remarks="", request=None)`:

1. Requires `record_delivery`.
2. Locks the order.
3. Allows order status `APPROVED` and `PARTIALLY_DELIVERED`. Rejects `DRAFT`, `SITE_REVIEW`, `STRATEGIC_APPROVAL`, `REJECTED`, `DELIVERED`, `SUPERSEDED`, and `CANCELLED`.
4. Rejects a `delivery_date` later than `timezone.localdate()`.
5. Computes committed quantity as the sum of `quantity_received - quantity_returned` for deliveries in `DRAFT`, `ACCEPTED`, `PARTIALLY_ACCEPTED`, and `PARTIALLY_RETURNED`. Rejected and fully returned deliveries contribute zero.
6. Rejects when `committed + quantity_received > purchase_order.quantity_ordered`, with `WorkflowError(f"Only {remaining} units remain on this order.")`.
7. Creates the delivery with `status=DRAFT`, `received_by=actor`. Stock is **not** moved.
8. Writes `delivery.recorded` with `quantity_received`, `order_remaining`, and `supplier_delivery_note`.
9. Returns the delivery.

`accept_delivery(actor, *, delivery, quantity_accepted, sap_gr_number="", gr_deferred=False, gr_deferred_reason="", inspection_notes="", request=None)`:

1. Requires `inspect_delivery`.
2. Locks the order, then the delivery. This is the fixed lock order for all delivery services.
3. Allows delivery status `DRAFT`.
4. Rejects `delivery.received_by_id == actor.id` unless the actor also holds `manage_sap`; the override and the reason must be written into `inspection_notes` (separation-of-duties rule R-06).
5. Requires `0 < quantity_accepted <= quantity_received`.
6. Sets `quantity_rejected = quantity_received - quantity_accepted`.
7. Sets `status=PARTIALLY_ACCEPTED` when `quantity_rejected > 0`, otherwise `status=ACCEPTED`.
8. GR rule: when `sap_gr_number` is supplied, it must match `^[A-Za-z0-9-]{4,40}$` and be unique. When it is blank, `gr_deferred` must be true and `gr_deferred_reason` must be at least 10 characters. A duplicate number raises `WorkflowError("This GR number is already recorded on another delivery.")`, not a raw `IntegrityError`.
9. Moves stock: `_move_stock(material=order.purchase_request.material_need.material, delta=quantity_accepted, reason=StockMovement.Reason.DELIVERY_RECEIPT, reference=delivery.reference, actor=actor)`.
10. Sets `inspected_by`, `inspected_at`, `inspection_notes`, and the GR fields.
11. Calls `_recompute_order_delivery_state(order)`.
12. Writes `delivery.accepted` with accepted quantity, rejected quantity, GR number, and deferral flag.
13. Returns the delivery.

`reject_delivery(actor, *, delivery, reason, request=None)`:

1. Requires `inspect_delivery`.
2. Locks the order, then the delivery.
3. Allows `DRAFT`.
4. Requires a reason of at least 10 characters.
5. Sets `quantity_accepted=0`, `quantity_rejected=quantity_received`, `status=REJECTED`, `rejection_reason=reason`, inspection fields.
6. Does not move stock.
7. Calls `_recompute_order_delivery_state(order)`; the order normally stays `APPROVED`.
8. Writes `delivery.rejected` with the reason and quantity.
9. Returns the delivery.

`return_delivery(actor, *, delivery, quantity_returned, reason, request=None)`:

1. Requires `return_delivery`.
2. Locks the order, then the delivery.
3. Allows `ACCEPTED`, `PARTIALLY_ACCEPTED`, and `PARTIALLY_RETURNED`.
4. Requires `0 < quantity_returned <= quantity_accepted - quantity_returned`.
5. Requires a reason of at least 10 characters.
6. Rejects when `material.stock_on_hand < quantity_returned`, with `WorkflowError("Stock on hand is lower than the return quantity. Record a stock adjustment first.")`.
7. Moves stock: `_move_stock(..., delta=-quantity_returned, reason=StockMovement.Reason.RETURN_TO_SUPPLIER, ...)`.
8. Increments `quantity_returned`; sets `status=RETURNED` when the returned quantity equals the accepted quantity, otherwise `PARTIALLY_RETURNED`. Sets `returned_by`, `returned_at`, `return_reason`.
9. Calls `_recompute_order_delivery_state(order)`.
10. Writes `delivery.returned` with quantity and reason.
11. Returns the delivery.

`record_delivery_gr(actor, *, delivery, sap_gr_number, request=None)`:

1. Requires `record_gr`.
2. Allows `ACCEPTED`, `PARTIALLY_ACCEPTED`, `PARTIALLY_RETURNED`, and `RETURNED`.
3. Requires `gr_deferred=True` and a blank `sap_gr_number`.
4. Validates the GR format and uniqueness as in `accept_delivery`.
5. Sets `sap_gr_number`, `gr_deferred=False`, clears `gr_deferred_reason`, sets `gr_recorded_by` and `gr_recorded_at`.
6. Writes `delivery.gr_recorded` with the number and the previous deferral reason.
7. Returns the delivery.

`_recompute_order_delivery_state(order)` is a private helper called inside the transaction:

1. `net_accepted = sum(quantity_accepted - quantity_returned)` across deliveries in `ACCEPTED`, `PARTIALLY_ACCEPTED`, `PARTIALLY_RETURNED`, and `RETURNED`.
2. `net_accepted <= 0` → `APPROVED`, `delivered_at=None`.
3. `0 < net_accepted < quantity_ordered` → `PARTIALLY_DELIVERED`, `delivered_at=None`.
4. `net_accepted >= quantity_ordered` → `DELIVERED`, `delivered_at` set to the latest acceptance timestamp.
5. Writes `order.delivery_state_changed` only when the status actually changes.

Over-receipt is rejected, not tolerated. A future `OVER_RECEIPT_TOLERANCE` setting is out of scope for Phase 1 and would require a new approval service.

#### 7.3.4 Forms

| Form | Fields | Validation |
|---|---|---|
| `DeliveryForm` | `purchase_order`, `quantity_received`, `delivery_date`, `supplier_delivery_note`, `remarks` | Order queryset limited to `APPROVED` and `PARTIALLY_DELIVERED`; `quantity_received > 0`; `quantity_received <= remaining`; `delivery_date <= localdate()`; `supplier_delivery_note` max 60 characters. |
| `DeliveryAcceptForm` | `quantity_accepted`, `sap_gr_number`, `gr_deferred`, `gr_deferred_reason`, `inspection_notes` | `0 < quantity_accepted <= quantity_received`; GR format and uniqueness checked in `clean`; when `gr_deferred`, reason minimum 10 characters; when a GR number is present, `gr_deferred` must be false. |
| `DeliveryRejectForm` | `reason` | Minimum 10 characters. |
| `DeliveryReturnForm` | `quantity_returned`, `reason` | `0 < quantity_returned <= remaining accepted`; reason minimum 10 characters. |
| `RecordGRForm` | `sap_gr_number` | Format and uniqueness; delivery must be deferred. |

`DeliveryForm` no longer exposes `sap_gr_number` or `reference`. The template labels the submit button "Record receipt (draft)".

#### 7.3.5 Views, URLs, and templates

New routes:

| Name | Path | Method | Capability |
|---|---|---|---|
| `delivery_accept` | `deliveries/<int:pk>/accept/` | GET, POST | `inspect_delivery` |
| `delivery_reject` | `deliveries/<int:pk>/reject/` | POST | `inspect_delivery` |
| `delivery_return` | `deliveries/<int:pk>/return/` | GET, POST | `return_delivery` |
| `delivery_record_gr` | `deliveries/<int:pk>/gr/` | POST | `record_gr` |

All four are `form_page` handlers except `delivery_record_gr`, which is a POST-only action with `@require_POST`, `@require_capability`, and `@idempotent_action`.

`_detail_delivery` gains:

| Current status | Action | Capability | Presentation |
|---|---|---|---|
| `draft` | Accept delivery | `inspect_delivery` | Full form with quantity, GR, inspection notes |
| `draft` | Reject delivery | `inspect_delivery` | Reason sheet |
| `accepted`, `partially_accepted`, `partially_returned` | Return to supplier | `return_delivery` | Quantity and reason form |
| `accepted`, `partially_accepted`, `partially_returned`, `returned` with `gr_deferred` | Record SAP GR | `record_gr` | Inline form |
| `rejected` | None | none | "Rejected. Raise a replacement delivery against the order." |

The detail page shows a "Receipt inspection" panel with received, accepted, rejected, and returned quantities, the inspector, the inspection timestamp, and the inspection notes. The GR block shows either the number and who recorded it, or a warning badge "GR deferred — SAP not updated" with the reason. Deferred GRs appear in the "Deferred SAP actions" queue described in section 11.4.

The order detail page shows a "Deliveries" table with reference, date, received, accepted, rejected, returned, status, and GR state. The order header shows "Ordered / Accepted / Remaining" so the receiving clerk can see capacity before recording.

#### 7.3.6 Permissions

`accounts/roles.py` changes:

| Capability | Roles |
|---|---|
| `inspect_delivery` (new) | `stockroom-lead` |
| `return_delivery` (new) | `stockroom-lead` |
| `record_delivery` | `sic-stockroom-gr-creator` (unchanged) |
| `record_gr` | `sic-stockroom-gr-creator`, `stockroom-lead` |
| `manage_sap` | `system-administrator` only |

The receiving clerk records the draft; the stockroom lead accepts or rejects it. The clerk can still record a deferred GR, but cannot accept the delivery. The override in `accept_delivery` step 4 exists only for a `manage_sap` holder and is audited.

#### 7.3.7 Audit events

| Event | Old status | New status | Details |
|---|---|---|---|
| `delivery.recorded` | none | `draft` | `quantity_received`, `order_remaining`, `supplier_delivery_note` |
| `delivery.accepted` | `draft` | `accepted` or `partially_accepted` | `quantity_accepted`, `quantity_rejected`, `sap_gr_number`, `gr_deferred`, `override` |
| `delivery.rejected` | `draft` | `rejected` | `quantity_rejected`, `reason` |
| `delivery.returned` | `accepted`, `partially_accepted`, `partially_returned` | `partially_returned` or `returned` | `quantity_returned`, `reason` |
| `delivery.gr_recorded` | unchanged | unchanged | `sap_gr_number`, `previous_deferral_reason` |
| `order.delivery_state_changed` | previous order status | new order status | `net_accepted`, `quantity_ordered` |

#### 7.3.8 Tests

Add to `operations/test_workflow.py`:

1. `test_record_delivery_creates_draft_and_does_not_move_stock`.
2. `test_record_delivery_rejects_quantity_above_order_remaining`.
3. `test_record_delivery_rejects_future_date`.
4. `test_accept_delivery_posts_stock_once`.
5. `test_accept_delivery_partial_sets_partially_accepted_and_rejected_quantity`.
6. `test_accept_delivery_requires_gr_or_deferral_reason`.
7. `test_accept_delivery_rejects_duplicate_gr`.
8. `test_accept_delivery_blocks_recorder_without_manage_sap`.
9. `test_reject_delivery_does_not_move_stock`.
10. `test_return_delivery_reverses_stock_and_updates_status`.
11. `test_return_delivery_blocks_when_stock_on_hand_is_lower`.
12. `test_order_becomes_partially_delivered_then_delivered`.
13. `test_returned_delivery_reopens_order_remaining_quantity`.
14. `test_record_delivery_gr_clears_deferral`.
15. `test_legacy_delivery_migration_marks_accepted_without_double_posting` (migration test using `MigratorTestCase` or a direct backfill function test).

Add to `operations/test_operational_ui.py`:

16. `test_delivery_detail_shows_inspection_panel`.
17. `test_deferred_gr_badge_is_visible`.
18. `test_accept_action_is_hidden_for_receiving_clerk`.

---

### 7.4 Issue slips

#### 7.4.1 Defect being closed

`IssueSlipForm` makes `material_need` optional and excludes only `CLOSED` needs. `record_issue` posts stock immediately. `acknowledge_issue` then requires the linked need to be owned by the actor, so an issue slip with no linked need can never be acknowledged. It stays `ISSUED` forever and the stock is gone with no receipt confirmation.

When the recipient disputes an issue, `acknowledge_issue` sets the issue to `DISPUTED`. Nothing restores the stock, nothing changes the need, and there is no service that resolves the dispute. The only recovery is a manual stock adjustment, which is not linked to the issue or the recipient.

There is also no way to cancel an issue created against the wrong material or the wrong quantity.

#### 7.4.2 Model changes in `0009_issue_invoice_exceptions`

`IssueSlip` additions:

```python
class Status(models.TextChoices):
    ISSUED = "issued", "Issued"
    ACKNOWLEDGED = "acknowledged", "Acknowledged"
    DISPUTED = "disputed", "Disputed"
    PARTIALLY_RETURNED = "partially_returned", "Partially returned"
    RETURNED = "returned", "Returned"
    REPLACED = "replaced", "Replaced"
    CANCELLED = "cancelled", "Cancelled"

replaces = models.OneToOneField(
    "self",
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="replacement",
)
quantity_returned = models.DecimalField(
    max_digits=12, decimal_places=2, default=Decimal("0.00")
)
resolved_by = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="resolved_issues",
)
resolved_at = models.DateTimeField(null=True, blank=True)
resolution_notes = models.TextField(blank=True, default="")
returned_at = models.DateTimeField(null=True, blank=True)
cancelled_at = models.DateTimeField(null=True, blank=True)
cancelled_by = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="cancelled_issues",
)
cancel_reason = models.TextField(blank=True, default="")
```

Constraints:

```python
models.CheckConstraint(
    condition=Q(quantity_returned__gte=0)
    & Q(quantity_returned__lte=F("quantity_issued")),
    name="issue_returned_within_issued",
),
models.CheckConstraint(
    condition=Q(material_need__isnull=False) | ~Q(department__isnull=True),
    name="issue_requires_need_or_department",
),
```

`StockMovement.Reason` gains `ISSUE_RETURN = "issue_return", "Issue return"` and `ISSUE_REPLACEMENT = "issue_replacement", "Issue replacement"`.

Data migration:

1. Existing `ISSUED` and `ACKNOWLEDGED` rows keep their status.
2. Existing `DISPUTED` rows keep `DISPUTED`; they appear in the new "Open disputes" queue.
3. Rows with no `material_need` and no `department` are flagged in the Phase 2 data-quality report; the check constraint is added only after the report is reviewed. The migration does not guess a department.

#### 7.4.3 Services

`record_issue` is amended:

1. Requires `record_issue`.
2. Locks the material and, when present, the need.
3. When `material_need` is present: the need must be `OPEN`, `CONVERTED`, or `PARTIALLY_ISSUED`; `issue.material` must equal `need.material`; `issue.department` is forced to `need.department`; the cumulative issued quantity must not exceed `need.quantity`.
4. When `material_need` is absent: `department` is required; `quantity_issued` must not exceed `material.stock_on_hand`; the slip is marked "unlinked" in the UI.
5. Posts stock with `StockMovement.Reason.ISSUE` and writes `issue.created`.
6. Does not change the need status. Need status is driven by acknowledgement, so an unacknowledged issue never makes a need look fulfilled.

`acknowledge_issue` is amended:

1. Requires `acknowledge_issue`.
2. Allows `ISSUED`.
3. Authorisation:
   - Linked need: actor is `need.created_by`, or actor holds `resolve_issue_dispute`.
   - Unlinked slip: actor's `profile.department_id == issue.department_id`, or actor holds `resolve_issue_dispute`.
   - Otherwise raise `PermissionDenied`.
4. Sets `ACKNOWLEDGED`, `acknowledged_by`, `acknowledged_at`, `condition_notes`.
5. Calls `_recompute_need_issue_state(need)` when a need is linked.
6. Writes `issue.acknowledged`.

`dispute_issue(actor, *, issue, reason, request=None)` becomes a named service instead of an inline branch in `acknowledge_issue`:

1. Requires `acknowledge_issue`.
2. Allows `ISSUED`.
3. Same authorisation as acknowledgement.
4. Requires a reason of at least 10 characters.
5. Sets `DISPUTED`, `condition_notes=reason`, `resolved_by=None`, `resolved_at=None`.
6. Does not restore stock yet; the stock remains with the recipient until the dispute is resolved.
7. Writes `issue.disputed` with the reason.

`resolve_issue_dispute(actor, *, issue, decision, reason, quantity_returned=0, replacement_quantity=None, request=None)`:

1. Requires `resolve_issue_dispute`.
2. Locks the issue, then the material, then the need.
3. Allows `DISPUTED`.
4. Requires a reason of at least 10 characters.
5. `decision="accept"`: sets `ACKNOWLEDGED`, resolution fields, no stock change, `_recompute_need_issue_state`.
6. `decision="return"`: requires `0 < quantity_returned <= quantity_issued`; restores stock with `StockMovement.Reason.ISSUE_RETURN`; increments `quantity_returned`; sets `PARTIALLY_RETURNED` or `RETURNED`; `_recompute_need_issue_state`.
7. `decision="replace"`: requires `replacement_quantity > 0`; creates a new `IssueSlip` with `replaces=issue`, same material, same department, same linked need, `status=ISSUED`, `issued_by=actor`; posts stock with `StockMovement.Reason.ISSUE_REPLACEMENT`; sets the original to `REPLACED`. The replacement is acknowledged through the normal path. A replacement cannot itself be replaced; the service rejects a chain.
8. `decision="cancel"`: restores the full `quantity_issued` with `ISSUE_RETURN`, sets `CANCELLED`, `cancelled_at`, `cancelled_by`, `cancel_reason=reason`; `_recompute_need_issue_state`.
9. Sets `resolved_by`, `resolved_at`, `resolution_notes`.
10. Writes `issue.resolved` with `decision`, `quantity_returned`, `replacement_reference`, and `reason`.

`cancel_issue(actor, *, issue, reason, request=None)`:

1. Requires `cancel_issue`.
2. Allows `ISSUED` only. A disputed issue must go through `resolve_issue_dispute`; an acknowledged issue must go through a return.
3. Restores the full issued quantity with `ISSUE_RETURN`.
4. Sets `CANCELLED`, `cancelled_at`, `cancelled_by`, `cancel_reason`.
5. `_recompute_need_issue_state` when linked.
6. Writes `issue.cancelled`.

`_recompute_need_issue_state(need)`:

1. Skips `CLOSED` and `CANCELLED` needs.
2. `acknowledged_total = sum(quantity_issued - quantity_returned)` across slips in `ACKNOWLEDGED`, `PARTIALLY_RETURNED`, and `REPLACED` where `replaces` is null. A replacement's quantity is counted through the replacement slip, not the original.
3. `acknowledged_total <= 0` → `CONVERTED` when an active request exists, otherwise `OPEN`.
4. `0 < acknowledged_total < need.quantity` → `PARTIALLY_ISSUED`.
5. `acknowledged_total >= need.quantity` → `ISSUED`.
6. Writes `need.issue_state_changed` only when the status changes.

#### 7.4.4 Forms

| Form | Fields | Validation |
|---|---|---|
| `IssueSlipForm` (amended) | `material_need`, `material`, `department`, `quantity_issued`, `condition_notes` | Need queryset limited to `OPEN`, `CONVERTED`, `PARTIALLY_ISSUED`; need or department required; material must match the linked need; quantity within remaining need quantity and stock on hand. |
| `DisputeIssueForm` | `reason` | Minimum 10 characters. |
| `ResolveIssueDisputeForm` | `decision`, `reason`, `quantity_returned`, `replacement_quantity` | Decision in `accept`, `return`, `replace`, `cancel`; reason minimum 10 characters; quantities required only for `return` and `replace`; return quantity within issued quantity. |
| `CancelIssueForm` | `reason`, `confirm_word` | Minimum 10 characters; `confirm_word == "CANCEL"`. |

`IssueSlipForm.clean` derives `department` from the need when a need is selected and rejects a mismatched material with "The issue material must match the linked need."

#### 7.4.5 Views, URLs, and templates

New routes:

| Name | Path | Method | Capability |
|---|---|---|---|
| `issue_dispute` | `issues/<int:pk>/dispute/` | POST | `acknowledge_issue` |
| `issue_resolve` | `issues/<int:pk>/resolve/` | GET, POST | `resolve_issue_dispute` |
| `issue_cancel` | `issues/<int:pk>/cancel/` | POST | `cancel_issue` |

`_detail_issue` gains:

| Current status | Action | Capability | Presentation |
|---|---|---|---|
| `issued` | Acknowledge | `acknowledge_issue` | Condition notes form |
| `issued` | Dispute | `acknowledge_issue` | Reason sheet |
| `issued` | Cancel issue | `cancel_issue` | Typed `CANCEL` |
| `disputed` | Resolve dispute | `resolve_issue_dispute` | Four-way decision form |
| `acknowledged` | Return stock | `resolve_issue_dispute` | Quantity and reason form |
| `replaced` | View replacement | none | Link |
| `cancelled` | View need | none | Link |

The issue detail page shows a "Recipient confirmation" panel with issued quantity, acknowledged quantity, returned quantity, the recipient, and the condition notes. A disputed issue shows a red banner "Dispute open — stock has not been restored" so nobody assumes the stock is back. A replaced issue shows a link to the replacement and a badge "Replaced by ISS-…".

#### 7.4.6 Permissions

| Capability | Roles |
|---|---|
| `resolve_issue_dispute` (new) | `stockroom-lead`, `system-administrator` |
| `cancel_issue` (new) | `stockroom-lead` |
| `acknowledge_issue` | `enduser-maintenance-lead`, `dct`, `stockroom-lead` (unchanged plus department scope) |

`policies.py` adds `can_acknowledge_issue(user, issue)` implementing the linked-need and department rules. The view calls the policy, not an inline ownership check.

#### 7.4.7 Audit events

| Event | Old status | New status | Details |
|---|---|---|---|
| `issue.created` | none | `issued` | `quantity_issued`, `need`, `department`, `linked` |
| `issue.acknowledged` | `issued` | `acknowledged` | `condition_notes` |
| `issue.disputed` | `issued` | `disputed` | `reason` |
| `issue.resolved` | `disputed` | `acknowledged`, `partially_returned`, `returned`, `replaced`, or `cancelled` | `decision`, `quantity_returned`, `replacement_reference`, `reason` |
| `issue.cancelled` | `issued` | `cancelled` | `reason`, `quantity_returned` |
| `need.issue_state_changed` | previous need status | new need status | `acknowledged_total`, `need_quantity` |

#### 7.4.8 Tests

1. `test_issue_requires_need_or_department`.
2. `test_issue_material_must_match_need`.
3. `test_unlinked_issue_can_be_acknowledged_by_department_member`.
4. `test_unlinked_issue_cannot_be_acknowledged_by_other_department`.
5. `test_dispute_does_not_restore_stock`.
6. `test_resolve_dispute_accept_keeps_stock`.
7. `test_resolve_dispute_return_restores_stock`.
8. `test_resolve_dispute_partial_return_sets_partially_returned`.
9. `test_resolve_dispute_replace_creates_linked_replacement_and_posts_stock`.
10. `test_replacement_cannot_be_replaced`.
11. `test_resolve_dispute_cancel_restores_full_quantity`.
12. `test_cancel_issued_issue_restores_stock`.
13. `test_acknowledged_issue_cannot_be_cancelled`.
14. `test_need_status_becomes_partially_issued_then_issued`.
15. `test_returned_issue_reverts_need_to_partially_issued`.
16. `test_issue_detail_shows_open_dispute_banner`.

---

### 7.5 Invoices

#### 7.5.1 Defect being closed

`Invoice` has no supplier. The supplier is reachable only through `purchase_order.supplier`, so a supplier-scoped invoice number cannot be enforced, and an invoice cannot be matched against a supplier statement. `invoice_number` is not unique at all: the same invoice can be logged twice against two orders, and the duplicate is invisible until Accounting reviews it.

`review_invoice` moves an invoice to `MATCHED`, `DISPUTED`, `ON_HOLD`, or `RETURNED`. All four are terminal. There is no reopen, no cancel, and no payment state. An invoice returned for a typo can never be corrected; a duplicate can never be voided.

#### 7.5.2 Model changes in `0009_issue_invoice_exceptions`

`Invoice` additions:

```python
class Status(models.TextChoices):
    LOGGED = "logged", "Logged"
    HANDED_OFF = "handed_off", "Handed off"
    MATCHED = "matched", "Matched"
    DISPUTED = "disputed", "Disputed"
    ON_HOLD = "on_hold", "On hold"
    RETURNED = "returned", "Returned"
    CANCELLED = "cancelled", "Cancelled"

supplier = models.ForeignKey(
    Supplier,
    on_delete=models.PROTECT,
    related_name="invoices",
)
sap_invoice_number = models.CharField(max_length=40, blank=True, default="")
reopened_at = models.DateTimeField(null=True, blank=True)
reopened_by = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="reopened_invoices",
)
reopen_count = models.PositiveIntegerField(default=0)
reopen_reason = models.TextField(blank=True, default="")
cancelled_at = models.DateTimeField(null=True, blank=True)
cancelled_by = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="cancelled_invoices",
)
cancel_reason = models.TextField(blank=True, default="")
```

Constraint:

```python
models.UniqueConstraint(
    fields=["supplier", "invoice_number"],
    condition=~Q(invoice_number=""),
    name="unique_invoice_number_per_supplier",
),
```

Data migration:

1. `supplier` is backfilled from `purchase_order.supplier`. The field is added nullable, backfilled, then altered to non-null.
2. Duplicate `(supplier, invoice_number)` pairs are resolved deterministically: the oldest invoice keeps the number; each later duplicate is rewritten as `<number>-DUP-<pk>` and its `remarks` gains `Duplicate invoice number resolved during 0009 migration: <original>`. The Phase 2 data-quality command reports every row whose remarks contain `Duplicate invoice number`.
3. Existing statuses are preserved. Existing `MATCHED` invoices are not reopened.

#### 7.5.3 Services

`log_invoice` is amended:

1. Requires `log_invoice`.
2. Derives `supplier` from `purchase_order.supplier`. The form no longer accepts a supplier.
3. Normalises `invoice_number` by stripping surrounding whitespace and collapsing internal spaces. Case is preserved because supplier systems are case-sensitive.
4. Rejects a duplicate `(supplier, invoice_number)` with `WorkflowError("Invoice <number> is already logged for <supplier>.")`.
5. Requires `amount > 0`. The existing non-negative constraint remains as a database backstop.
6. When `delivery` is supplied, it must belong to the same `purchase_order`. The check is repeated in the service, not only in the form.
7. Sets `status=LOGGED`, `logged_by=actor`.
8. Writes `invoice.logged` with `supplier`, `invoice_number`, `amount`, and `delivery`.

`reopen_invoice(actor, *, invoice, reason, request=None)`:

1. Requires `reopen_invoice`.
2. Locks the invoice.
3. Allows `MATCHED`, `DISPUTED`, `ON_HOLD`, and `RETURNED`.
4. Requires a reason of at least 10 characters.
5. Sets `status=HANDED_OFF`, `reopened_at`, `reopened_by`, increments `reopen_count`, sets `reopen_reason`.
6. Clears `reviewed_by`, `reviewed_at`, and `review_remarks`. The cleared values are preserved in the audit `before` snapshot.
7. Writes `invoice.reopened` with the previous status, reason, and reopen count.
8. Returns the invoice.

`cancel_invoice(actor, *, invoice, reason, request=None)`:

1. Requires `cancel_invoice`.
2. Allows `LOGGED`, `HANDED_OFF`, `RETURNED`, `ON_HOLD`, and `DISPUTED`.
3. Rejects `MATCHED` with `WorkflowError("A matched invoice is a recognised liability. Record a credit note instead.")`.
4. Requires a reason of at least 10 characters and the typed word `CANCEL` at the view layer.
5. Sets `status=CANCELLED`, `cancelled_at`, `cancelled_by`, `cancel_reason`.
6. Writes `invoice.cancelled` with the reason.
7. Returns the invoice.

`review_invoice` is amended:

1. Requires `review_invoice`.
2. Rejects `invoice.logged_by_id == actor.id` (separation-of-duties rule R-08).
3. Keeps the existing decisions `match`, `dispute`, `hold`, and `return`.
4. On `return`, requires a reason and sets `RETURNED`; the invoice can now be reopened.
5. Writes `invoice.reviewed` with the decision and reason.

`handoff_invoice` is unchanged except that it writes `invoice.handed_off` through the new audit contract.

#### 7.5.4 Forms

| Form | Fields | Validation |
|---|---|---|
| `InvoiceForm` (amended) | `purchase_order`, `delivery`, `invoice_number`, `amount`, `remarks` | `invoice_number` matches `^[A-Za-z0-9/_-]{2,60}$`; unique per supplier; `amount > 0`; delivery belongs to the selected order. |
| `ReopenInvoiceForm` | `reason` | Minimum 10 characters. |
| `CancelInvoiceForm` | `reason`, `confirm_word` | Minimum 10 characters; `confirm_word == "CANCEL"`. |

`InvoiceForm` shows the supplier as read-only text derived from the selected order. The two-step order-then-delivery selection is a Phase 3 UI improvement; Phase 1 keeps a single form and validates the pair server-side.

#### 7.5.5 Views, URLs, and templates

New routes:

| Name | Path | Method | Capability |
|---|---|---|---|
| `invoice_reopen` | `invoices/<int:pk>/reopen/` | POST | `reopen_invoice` |
| `invoice_cancel` | `invoices/<int:pk>/cancel/` | POST | `cancel_invoice` |

`_detail_invoice` gains:

| Current status | Action | Capability | Presentation |
|---|---|---|---|
| `matched`, `disputed`, `on_hold`, `returned` | Reopen invoice | `reopen_invoice` | Reason sheet |
| `logged`, `handed_off`, `returned`, `on_hold`, `disputed` | Cancel invoice | `cancel_invoice` | Typed `CANCEL` |
| `matched` | Cancel disabled, reason "Matched invoices require a credit note" | none | Disabled action with reason |
| `cancelled` | None | none | "Cancelled" banner |

The invoice detail page shows a "Supplier and number" block with the supplier name, invoice number, SAP invoice number, and the duplicate-check result. It shows a "Review history" table with every reopen and review event, because the active review fields are cleared on reopen.

#### 7.5.6 Permissions

| Capability | Roles |
|---|---|
| `reopen_invoice` (new) | `accounting-finance`, `system-administrator` |
| `cancel_invoice` (new) | `accounting-finance`, `system-administrator` |
| `review_invoice` | `accounting-finance` (unchanged) |
| `log_invoice` | `procurement-specialist` (unchanged) |

#### 7.5.7 Audit events

| Event | Old status | New status | Details |
|---|---|---|---|
| `invoice.logged` | none | `logged` | `supplier`, `invoice_number`, `amount`, `delivery` |
| `invoice.handed_off` | `logged` | `handed_off` | `handed_off_by` |
| `invoice.reviewed` | `handed_off` | `matched`, `disputed`, `on_hold`, or `returned` | `decision`, `reason` |
| `invoice.reopened` | `matched`, `disputed`, `on_hold`, or `returned` | `handed_off` | `reason`, `reopen_count`, `previous_status` |
| `invoice.cancelled` | `logged`, `handed_off`, `returned`, `on_hold`, or `disputed` | `cancelled` | `reason` |

#### 7.5.8 Tests

1. `test_invoice_supplier_is_derived_from_order`.
2. `test_duplicate_invoice_number_same_supplier_is_rejected`.
3. `test_same_invoice_number_different_supplier_is_allowed`.
4. `test_invoice_delivery_must_belong_to_order`.
5. `test_invoice_amount_must_be_positive`.
6. `test_reopen_matched_invoice_returns_to_handed_off`.
7. `test_reopen_clears_review_fields_and_audits_previous_values`.
8. `test_cancel_logged_invoice_succeeds`.
9. `test_cancel_matched_invoice_is_rejected`.
10. `test_cancel_invoice_requires_typed_confirmation`.
11. `test_review_invoice_blocks_self_review`.
12. `test_invoice_detail_shows_review_history`.

---

## 8. Phase 2 — Financial and SAP integrity

### 8.0 Objective, scope, and migrations

Phase 2 makes money and stock traceable end to end. It does not add new approval stages; it makes the existing stages produce verifiable financial and inventory evidence.

Phase 2 exit criteria:

1. Every SAP-bound action has a `SapPosting` row with a unique idempotency key, an explicit status, an owner, and a visible queue entry.
2. `SAP_MODE=deferred` never renders a SAP document number as if SAP posted it; `SAP_MODE=live` retries safely and cannot double-post.
3. Accounting cannot mark an invoice `MATCHED` without a computed three-way match; payment is a separate state with separation of duties.
4. Supplier invoice numbers are unique per supplier; duplicate invoices are blocked before they reach payment.
5. Stock can be reserved, allocated to demand, issued by FEFO/FIFO batch, returned, and reconciled; adjustments above threshold require a second approver.
6. Every financial and stock exception appears in a queue with an owner and a next action.
7. The full suite passes, including migration, concurrency, idempotency, and permission tests.

Phase 2 migrations:

| Migration | Contents |
|---|---|
| `0010_sap_outbox` | `SapPosting`, `SapPostingAttempt`, indexes, settings-backed status defaults. |
| `0011_invoice_finance` | Invoice supplier/currency/date/match/payment fields, `InvoiceMatch`, `Payment`, `CreditNote`, supplier-scoped uniqueness, indexes. |
| `0012_stock_integrity` | `MaterialBatch`, `StockReservation`, `StockAllocation`, `StockAdjustment`, movement links, batch tracking flags, reconciliation indexes. |
| `0013_audit_query` | Audit indexes, audit export support, optional retention partition metadata. |

Data migrations are forward-only and deterministic. No migration deletes financial rows. Duplicate cleanup follows the rules already defined in Phase 1 and is reported by `operations_data_quality`.

### 8.1 SAP posting outbox

#### 8.1.1 Model

```python
class SapPosting(models.Model):
    class Kind(models.TextChoices):
        PR = "pr", "Purchase request"
        PO = "po", "Purchase order"
        GR = "gr", "Goods receipt"
        GI = "gi", "Goods issue"
        INVOICE = "invoice", "Invoice"
        PAYMENT = "payment", "Payment"
        REVERSAL = "reversal", "Reversal"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        DEFERRED = "deferred", "Deferred"
        SENT = "sent", "Sent"
        CONFIRMED = "confirmed", "Confirmed"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"
        RECONCILED = "reconciled", "Reconciled"

    kind = models.CharField(max_length=20, choices=Kind.choices, db_index=True)
    object_type = models.CharField(max_length=60)
    object_id = models.CharField(max_length=40)
    object_reference = models.CharField(max_length=40, db_index=True)
    idempotency_key = models.CharField(max_length=64, unique=True)
    payload = models.JSONField(default=dict)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    attempts = models.PositiveIntegerField(default=0)
    max_attempts = models.PositiveIntegerField(default=5)
    last_error = models.TextField(blank=True, default="")
    next_attempt_at = models.DateTimeField(null=True, blank=True, db_index=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    sap_document_number = models.CharField(max_length=60, blank=True, default="")
    reconciliation_status = models.CharField(
        max_length=20, blank=True, default=""
    )
    reconciled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reconciled_sap_postings",
    )
    reconciled_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    correlation_id = models.UUIDField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-requested_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["kind", "object_type", "object_id"],
                name="one_sap_posting_per_kind_object",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "next_attempt_at"]),
            models.Index(fields=["kind", "status"]),
        ]
```

`SapPostingAttempt` records every send attempt: posting, attempt number, started_at, finished_at, request_payload_hash, response_code, response_body_excerpt, error, retryable, actor.

#### 8.1.2 Adapter and processing

```python
@dataclass(frozen=True)
class SapResult:
    ok: bool
    document_number: str = ""
    error: str = ""
    retryable: bool = True
    response_code: int | None = None


class SapClient(Protocol):
    def post(
        self, *, kind: str, idempotency_key: str, payload: dict, timeout: int
    ) -> SapResult: ...
```

`NullSapClient` returns `SapResult(ok=False, error="SAP_MODE=deferred", retryable=False)`.
`HttpSapClient` sends `Idempotency-Key` and `X-Correlation-ID`, uses the configured timeout, and never raises a raw transport exception out of the adapter.

`process_sap_posting(posting_id, *, client=None)`:

1. Claims the row with `select_for_update(skip_locked=True)`.
2. Allows `PENDING`, `DEFERRED`, and `FAILED`.
3. Marks `SENT`, increments `attempts`, writes a `SapPostingAttempt`, and commits the claim.
4. Calls the adapter outside the claim transaction.
5. On success sets `CONFIRMED`, `sap_document_number`, `confirmed_at`, clears `last_error`, and writes `sap.confirmed`.
6. On failure sets `FAILED`, records the error, computes exponential backoff (`min(2 ** attempts, 60)` minutes), and writes `sap.failed`. `retryable=False` stops automatic retries and requires manual reconciliation.
7. A posting already `CONFIRMED` is never sent again. A repeated `enqueue_sap_posting` with the same idempotency key returns the existing row.

Services:

| Service | Capability | Behavior |
|---|---|---|
| `enqueue_sap_posting(actor, *, kind, obj, payload, request=None)` | system, called inside the business transaction | Creates or returns the posting; status `DEFERRED` when `SAP_MODE != "live"`, otherwise `PENDING`. No HTTP. Writes `sap.enqueued`. |
| `retry_sap_posting(actor, *, posting, request=None)` | `manage_sap` | Resets `FAILED` to `PENDING`, clears `next_attempt_at`, writes `sap.retry_requested`. |
| `cancel_sap_posting(actor, *, posting, reason, request=None)` | `manage_sap` | Cancels `PENDING`, `DEFERRED`, or `FAILED` with a reason. Refuses `CONFIRMED`; a confirmed posting needs a reversal. |
| `reconcile_sap_posting(actor, *, posting, sap_document_number, notes, request=None)` | `manage_sap` | Marks a deferred/failed posting `RECONCILED` with the manually verified document number and an audit event. |

Management commands:

- `process_sap_outbox --limit 50 --kind po` processes due rows and exits non-zero if any postings remain failed.
- `retry_sap_outbox --older-than 15m` requeues transient failures.
- `sap_reconcile --since 2026-01-01` lists deferred and failed postings for an operator.

#### 8.1.3 Enqueue points

| Business action | Posting kind | Payload source | When queued |
|---|---|---|---|
| Purchase request approved | `PR` | request, need, cost code, department | Same transaction as approval |
| Purchase order approved | `PO` | order, supplier, quantity, unit price, currency | Same transaction as approval |
| Delivery accepted | `GR` | delivery, accepted quantity, batch, GR reference | Same transaction as acceptance |
| Issue created | `GI` | issue, material, batch, quantity, cost centre | Same transaction as issue |
| Invoice matched | `INVOICE` | invoice, supplier, amount, PO reference | Same transaction as match |
| Payment recorded | `PAYMENT` | payment, invoice, amount, reference | Same transaction as payment |
| Cancellation/return | `REVERSAL` | original posting reference, reason, quantity/amount | Same transaction as reversal |

No service waits for SAP. The business transaction commits first; the queue carries the integration state.

#### 8.1.4 Tests

1. `test_enqueue_sap_posting_is_idempotent`.
2. `test_deferred_mode_does_not_call_adapter`.
3. `test_process_posting_confirms_and_stores_document_number`.
4. `test_process_posting_failure_backs_off_and_audits`.
5. `test_confirmed_posting_is_never_sent_twice`.
6. `test_cancel_confirmed_posting_is_rejected`.
7. `test_reconcile_deferred_posting_requires_manage_sap`.
8. `test_sap_posting_payload_contains_no_secrets`.
9. `test_sap_queue_filters_by_status_and_kind`.
10. `test_business_rollback_removes_posting`.
11. `test_send_purchase_order_is_audited_and_requires_approved_order`.
12. `test_blocked_supplier_blocks_new_order`.

#### 8.1.5 PO dispatch and supplier master until SAP live

While SAP is deferred, an approved order still needs a recorded dispatch path. Add:

- `PurchaseOrder.dispatch_status` (`not_sent`, `sent`, `acknowledged`, `failed`);
- `sent_at`, `sent_by`, `dispatch_method` (`email`, `portal`, `manual`), `dispatch_reference`, `supplier_acknowledged_at`;
- `send_purchase_order(actor, *, order, method, reference, request=None)` requiring `record_po_reference`, only for `APPROVED` orders, with a generated PDF attachment and an audit event `order.sent`;
- `record_supplier_acknowledgement(actor, *, order, reference, request=None)` setting `acknowledged`.

Add supplier eligibility fields to `Supplier`: `is_active`, `is_blocked`, `blocked_reason`, `blocked_at`. The `order.supplier_eligible` rule checks them. A blocked supplier cannot receive a new PO; existing orders remain visible.

`SapPosting(kind=PO)` is the integration record. `PurchaseOrder.dispatch_status` is the operational record. They are intentionally separate: a PO can be sent to the supplier while SAP posting is deferred, and the UI shows both states.

### 8.2 Invoice matching, payment, and credit notes

#### 8.2.1 Model additions

`Invoice` gains:

```python
supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="invoices")
invoice_date = models.DateField()
currency = models.CharField(max_length=3, default="USD")
quantity_invoiced = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
sap_invoice_number = models.CharField(max_length=40, blank=True, default="")
match_status = models.CharField(max_length=30, blank=True, default="")
payment_status = models.CharField(
    max_length=30,
    choices=[
        ("not_ready", "Not ready"),
        ("awaiting_approval", "Awaiting approval"),
        ("approved", "Approved for payment"),
        ("paid", "Paid"),
        ("cancelled", "Cancelled"),
    ],
    default="not_ready",
    db_index=True,
)
approved_for_payment_by = models.ForeignKey(
    settings.AUTH_USER_MODEL,
    null=True,
    blank=True,
    on_delete=models.PROTECT,
    related_name="approved_invoices",
)
approved_for_payment_at = models.DateTimeField(null=True, blank=True)
paid_at = models.DateTimeField(null=True, blank=True)
payment_reference = models.CharField(max_length=80, blank=True, default="")
```

`InvoiceMatch` stores a point-in-time computation: invoice, ordered quantity/value, accepted quantity/value, invoiced quantity/value, price variance, quantity variance, tolerance, result (`matched`, `price_variance`, `quantity_variance`, `no_receipt`, `over_tolerance`, `duplicate_suspected`), evidence JSON, computed_by, computed_at.

`Payment` records actual money movement: invoice, amount, currency, reference, method, paid_at, recorded_by, status (`recorded`, `reversed`), reversal_of, notes.

`CreditNote` records supplier credit: supplier, invoice, reference, amount, currency, reason, status (`open`, `applied`, `cancelled`), created_by, applied_at.

Constraints:

```python
models.UniqueConstraint(
    fields=["supplier", "invoice_number"],
    condition=~models.Q(invoice_number=""),
    name="unique_invoice_number_per_supplier",
)
models.CheckConstraint(
    condition=Q(amount__gt=0),
    name="invoice_amount_positive",
)
```

#### 8.2.2 Match computation

`run_invoice_match(actor, *, invoice, request=None)`:

1. Requires `review_invoice` or runs as a system check during review.
2. Locks the invoice, order, and accepted deliveries in the fixed order.
3. Requires the order to be `APPROVED`, `PARTIALLY_DELIVERED`, or `DELIVERED`.
4. Computes `accepted_quantity = sum(quantity_accepted - quantity_returned)` across accepted deliveries.
5. Computes `ordered_value = quantity_ordered * unit_price`; `accepted_value = accepted_quantity * unit_price`; `invoiced_value = invoice.amount`.
6. Computes `price_variance = invoiced_value - accepted_value`; `quantity_variance = invoice.quantity_invoiced - accepted_quantity`.
7. Applies `OPERATIONS["INVOICE_AMOUNT_TOLERANCE"]` and an optional percentage tolerance.
8. Result:
   - `no_receipt` when `accepted_quantity <= 0`.
   - `quantity_variance` when quantity variance exceeds tolerance.
   - `price_variance` when absolute price variance exceeds tolerance.
   - `matched` otherwise.
9. Stores an `InvoiceMatch` row and sets `invoice.match_status`. It does **not** set `Invoice.Status.MATCHED`.
10. Writes `invoice.match_computed` with the evidence.
11. Returns the match.

`review_invoice` with outcome `match` must call `run_invoice_match` and reject with `blocked_by_rule` when the result is not `matched`. A human override requires `acknowledge_compliance` and a reason; the override is stored on the `InvoiceMatch` and audited.

#### 8.2.3 Payment services

| Service | Capability | Guards | Result |
|---|---|---|---|
| `approve_invoice_for_payment(actor, *, invoice, notes, request=None)` | `approve_invoice_payment` | Invoice status `MATCHED`; match result `matched`; no open credit note; actor is not `reviewed_by`; payment status `awaiting_approval` | `payment_status=approved`; audit `invoice.payment_approved` |
| `record_payment(actor, *, invoice, amount, reference, method, paid_at, request=None)` | `mark_invoice_paid` | Invoice `MATCHED`; payment approved; actor is not `approved_for_payment_by`; amount does not exceed approved amount unless `manage_sap` override with reason | Creates `Payment`; updates `payment_status=paid` when fully paid; audit `invoice.paid` |
| `reverse_payment(actor, *, payment, reason, request=None)` | `mark_invoice_paid` | Payment `recorded`; reason required | Creates reversing `Payment`; sets original `reversed`; audit `invoice.payment_reversed` |
| `record_credit_note(actor, *, invoice, reference, amount, reason, request=None)` | `review_invoice` | Invoice matched or disputed; amount <= invoice amount; reason required | Creates `CreditNote`; audit `invoice.credit_note_recorded` |
| `apply_credit_note(actor, *, credit_note, request=None)` | `review_invoice` | Credit note `open`; reason required | Marks `applied`; adjusts payable; audit `invoice.credit_note_applied` |

Payment is never recorded by the same actor who approved it. The separation is enforced in the service, not only in the UI.

#### 8.2.4 Invoice exception queue

The queue shows `no_receipt`, `price_variance`, `quantity_variance`, `duplicate_suspected`, `on_hold`, `disputed`, `returned`, and `payment_reversed`. Each row shows the invoice, supplier, PO, accepted quantity, invoiced quantity, variance, age, owner, and next action. A duplicate is a warning, not a hard block, unless the supplier-scoped unique constraint already applies.

#### 8.2.5 Tests

1. `test_match_requires_accepted_delivery`.
2. `test_match_price_variance_outside_tolerance`.
3. `test_match_quantity_variance_outside_tolerance`.
4. `test_match_within_tolerance_returns_matched`.
5. `test_review_cannot_match_without_computed_match`.
6. `test_override_match_requires_acknowledge_compliance`.
7. `test_approve_payment_blocks_self_approval`.
8. `test_record_payment_blocks_approver`.
9. `test_partial_payment_keeps_awaiting_payment`.
10. `test_reverse_payment_restores_balance`.
11. `test_credit_note_cannot_exceed_invoice`.
12. `test_duplicate_invoice_number_same_supplier_rejected`.
13. `test_invoice_match_evidence_is_immutable`.
14. `test_payment_reference_is_required`.

### 8.3 Stock reservations, batches, allocations, and adjustments

#### 8.3.1 Models

`Material` gains `tracks_batch = models.BooleanField(default=False)` and `shelf_life_days = models.PositiveIntegerField(null=True, blank=True)`.

`MaterialBatch`:

```python
class MaterialBatch(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        DEPLETED = "depleted", "Depleted"
        EXPIRED = "expired", "Expired"
        QUARANTINED = "quarantined", "Quarantined"

    material = models.ForeignKey(Material, on_delete=models.PROTECT, related_name="batches")
    batch_number = models.CharField(max_length=60)
    expiry_date = models.DateField(null=True, blank=True, db_index=True)
    quantity_on_hand = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    delivery = models.ForeignKey(
        Delivery, null=True, blank=True, on_delete=models.PROTECT, related_name="batches"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
```

`StockReservation`:

```python
class StockReservation(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        FULFILLED = "fulfilled", "Fulfilled"
        RELEASED = "released", "Released"
        EXPIRED = "expired", "Expired"

    material = models.ForeignKey(Material, on_delete=models.PROTECT, related_name="reservations")
    material_need = models.ForeignKey(MaterialNeed, on_delete=models.PROTECT, related_name="reservations")
    quantity = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
```

`StockAllocation` links accepted delivery quantity to a need/reservation. `StockAdjustment` stores requested/approved/posted adjustments with a reason code and threshold snapshot. `StockMovement` gains `batch`, `reservation`, `adjustment`, and `reversal_of` foreign keys.

#### 8.3.2 Services

| Service | Capability | Behavior |
|---|---|---|
| `reserve_stock(actor, *, need, quantity)` | `manage_stock` | Creates an active reservation; `available = stock_on_hand - active reservations - expired/quarantined batches`; refuses over-reservation. Reserve at PR approval when stock is the selected route, otherwise at PO approval. A need may hold at most one active reservation. |
| `release_reservation(actor, *, reservation, reason)` | `manage_stock` | Active → released; audit. Called on cancellation/rejection. |
| `fulfill_reservation(actor, *, reservation, issue)` | `record_issue` | Active → fulfilled; links the issue; audit. |
| `expire_reservations()` | system command | Marks expired active reservations; releases quantity. |
| `allocate_delivery(actor, *, delivery, need, quantity)` | `manage_stock` | Creates allocation; cannot exceed accepted and unallocated quantity. |
| `receive_batch(actor, *, delivery, batch_number, expiry_date, quantity)` | `record_gr` | Creates/updates batch on acceptance; required when `material.tracks_batch`. |
| `pick_batches(material, quantity)` | internal | FEFO when expiry exists, otherwise FIFO by receipt; returns batch quantities. |
| `issue_stock(actor, *, material, quantity, need, department)` | `record_issue` | Checks reservation/ATP; picks batches; creates one movement per batch; updates batch balances; fulfils reservation. |
| `request_stock_adjustment(actor, *, material, delta, reason_code, note)` | `manage_stock` | Creates pending adjustment; threshold snapshot. |
| `decide_stock_adjustment(actor, *, adjustment, decision, notes)` | `approve_stock_adjustment` | Approve/reject; requester cannot approve own adjustment. |
| `post_stock_adjustment(actor, *, adjustment)` | `manage_stock` | Posts approved adjustment as a movement; audit. |
| `reconcile_stock(*, material)` | system command | Compares ledger sum, `stock_on_hand`, and batch sum; reports drift without silently fixing it. |

`record_issue` no longer accepts a raw material and quantity without allocation. If the need has a reservation, the issue consumes it. If the reservation is short, the issue is blocked with a "blocked because" message and the shortage is visible to procurement.

#### 8.3.3 Batch and FEFO rules

1. Batch tracking is enabled per material, not globally.
2. A batch-tracked material cannot be accepted without a batch number and, when `shelf_life_days` is set, an expiry date.
3. Expired or quarantined batches are excluded from ATP and cannot be issued.
4. FEFO ordering is `expiry_date ASC NULLS LAST, created_at ASC, id ASC`.
5. Partial batch picks create multiple `StockMovement` rows sharing the same issue. The issue detail shows the batch split.
6. Returns restore the original batch when known; otherwise they create a returned batch with the delivery reference.
7. A stock count variance creates a pending adjustment; it never edits `stock_on_hand` directly.
8. Every stock movement calls `quantity_precision_error(quantity, material.unit)` before writing; a piece/count unit rejects fractions, and the same validator is used by delivery, issue, return, and adjustment services.
9. A unit-precision failure is a field-level validation error, not a database `IntegrityError`; the service message names the unit and the allowed precision.

#### 8.3.4 Tests

1. `test_reservation_blocks_double_allocation`.
2. `test_issue_consumes_reservation_and_blocks_when_short`.
3. `test_cancel_request_releases_reservation`.
4. `test_batch_required_for_tracked_material`.
5. `test_fefo_picks_earliest_expiry_first`.
6. `test_expired_batch_is_not_issuable`.
7. `test_issue_splits_across_batches_and_creates_movements`.
8. `test_return_restores_original_batch`.
9. `test_adjustment_above_threshold_requires_second_approver`.
10. `test_requester_cannot_approve_own_adjustment`.
11. `test_reconcile_stock_reports_drift_without_fixing`.
12. `test_stock_ledger_matches_material_balance_after_issue`.
13. `test_fractional_quantity_is_rejected_for_piece_unit_on_delivery_issue_and_adjustment`.

### 8.4 Audit enrichment, access, and data quality

1. Phase 0 adds the audit fields; Phase 2 adds the audit viewer, filters, CSV export, and retention settings.
2. `record_transition` is the only helper that writes a status change and its audit row.
3. The audit viewer route is `/audit/`, requires `view_audit`, and supports `q`, `event`, `object_type`, `actor`, `date_from`, `date_to`, and `severity`.
4. Audit rows are append-only at the application, admin, and database-role levels.
5. `operations_data_quality` reports, at minimum:
   - accepted deliveries without a GR or deferral reason;
   - duplicate GR numbers;
   - duplicate supplier invoice numbers;
   - orders without commercial snapshots;
   - needs `CONVERTED` with no active request;
   - rejected orders with no superseding order;
   - issues with neither a need nor a department;
   - stock ledger drift and batch drift;
   - SAP postings failed for more than 24 hours.
6. The command is read-only by default and returns a non-zero exit code when critical findings exist.

### 8.5 Phase 2 acceptance criteria and release gate

| ID | Given | When | Then |
|---|---|---|---|
| P2-AC-01 | A PO approval in deferred mode | The transaction commits | A `SapPosting` row exists with `status=deferred`, no SAP number, and no external call. |
| P2-AC-02 | The same SAP posting is enqueued twice | The second call runs | The same row is returned; only one posting exists. |
| P2-AC-03 | A live adapter returns a document number | Processing completes | The posting is `confirmed`, the number is stored, and `sap.confirmed` is audited. |
| P2-AC-04 | A failed adapter call | Processing completes | The posting is `failed`, backoff is set, and the queue shows the error. |
| P2-AC-05 | An invoice with no accepted delivery | Accounting tries to match | The match result is `no_receipt`; `MATCHED` is rejected. |
| P2-AC-06 | An invoice within tolerance | Accounting matches | `InvoiceMatch` is `matched`; payment becomes `awaiting_approval`. |
| P2-AC-07 | The reviewer tries to approve payment | The service runs | `WorkflowError("Separation of duties: the reviewer cannot approve payment.")` |
| P2-AC-08 | A duplicate supplier invoice | DCT logs it | The service rejects it with a duplicate message and no row is created. |
| P2-AC-09 | A reserved need | Another issue tries to consume the same stock | The second issue is blocked; the reservation remains. |
| P2-AC-10 | A batch-tracked delivery | The clerk accepts without a batch | The service rejects the acceptance. |
| P2-AC-11 | An expired batch | The SIC issues | The batch is excluded and the issue is blocked if no valid batch remains. |
| P2-AC-12 | A stock adjustment above threshold | The requester tries to post | A second approver is required; the adjustment stays pending. |
| P2-AC-13 | A data-quality run on a clean database | The command runs | Exit code 0 and no critical findings. |

**Release gate:** Phase 2 is released only when every Phase 1 exception test still passes, the SAP queue is visible, invoice matching is computed (not asserted), and stock reconciliation is clean on the pilot data set.

---

## 9. Phase 3 — Control, scale, and operator experience

### 9.0 Objective, scope, and migrations

Phase 3 makes the system operable at volume and makes every blocked record self-explanatory. It does not change the business rules established in Phases 1 and 2.

Phase 3 exit criteria:

1. Every list is paginated at the database layer with filters, search, stable sorting, and CSV export.
2. Every irreversible action uses an accessible confirmation sheet or page with a server-validated token.
3. Deferred SAP actions, pending client confirmations, and blocked records each have a distinct visual language and a resolution queue.
4. Approval queues show owner, age, SLA, and the single next action.
5. Attachments and audit evidence are available on the records that need them.
6. Account health and access map screens are complete and role-guarded.
7. The UI passes the accessibility and performance checklist.

Phase 3 migrations:

| Migration | Contents |
|---|---|
| `0014_notifications_attachments` | `Notification`, `Attachment`, indexes, dedupe keys. |
| `0015_ui_indexes` | Query indexes for status/owner/date filters and audit searches. |
| `0016_client_decisions` | `ClientDecision` register, seeded decision keys, owner/due/version fields. |

### 9.1 Table registry, pagination, filters, and export

Create `operations/tables.py` with a `TableSpec` per module:

```python
@dataclass(frozen=True)
class TableSpec:
    key: str
    model: type[models.Model]
    columns: tuple[Column, ...]
    search_fields: tuple[str, ...]
    sort_fields: dict[str, str]
    filters: tuple[Filter, ...]
    select_related: tuple[str, ...] = ()
    prefetch_related: tuple[str, ...] = ()
    owner_field: str | None = None
    age_field: str = "created_at"
```

`records(request, module)`:

1. Builds the spec for the module.
2. Applies `scope_queryset`.
3. Applies `q`, `status`, `owner`, `date_from`, `date_to`, and `sort`.
4. Uses `Paginator(queryset, OPERATIONS["PAGE_SIZE"])`.
5. Renders `filter_bar.html`, `pagination.html`, and the table.
6. Adds a "blocked because" cell/column for records that have no legal next action.
7. Supports `export=csv` only with `export_records`, streaming rows and stopping at `EXPORT_ROW_LIMIT`.

Every foreign key rendered in a column is in `select_related` or `prefetch_related`. The list view executes at most one count query, one page query, and two filter-choice queries.

Add indexes for `(status, created_at)`, `(owner, status)`, `(supplier, status)`, `(material, status)`, and audit `(event, created_at)`.

### 9.2 Confirmation and idempotency UX

Every irreversible action uses a two-step flow:

1. A GET confirmation page or an accessible `<dialog>` summarising the consequence in concrete numbers.
2. A POST with a signed confirmation token and an idempotency key.

`operations/confirmation.py` provides `issue_confirmation_token(actor, action, object_id, context)` and `validate_confirmation_token(...)`. The token is bound to the actor, action, object, and a hash of the submitted payload, and expires after 15 minutes.

The confirmation sheet must show:

- the exact record reference;
- supplier, order, material, quantity, unit, and amount where relevant;
- the effect ("adds 40 pcs to stock", "posts a goods issue", "cancels the order", "records payment");
- what is not reversible and what the reversal path is;
- the reason field when required;
- the typed word `CANCEL` for cancellation actions.

Actions requiring confirmation: delivery accept/reject/return, issue dispute resolution/cancel, invoice cancel/reopen/payment, PO cancel/revise, PR cancel, stock adjustment approval, SAP cancel/reconcile, AI override, and any status transition that reverses stock or money.

`data-once` remains a convenience, never a control. The server rejects a missing, expired, or mismatched token.

### 9.3 Deferred, confirmation-required, and blocked visual language

Three orthogonal states are shown separately on every record:

| State family | Examples | Visual treatment | Resolution surface |
|---|---|---|---|
| Business state | `pending_odm`, `approved`, `disputed`, `matched` | Status badge from `operations/statuses.py` | Normal action bar |
| Integration state | `deferred`, `pending`, `failed`, `reconciled` | Deferred badge and banner; never a fake SAP number | SAP queue / record banner |
| Decision state | `pending_client_confirmation`, `policy_not_configured` | Amber "Decision required" callout with owner and due date | Client decision register |
| Blocked state | "no active order", "stock short", "GR missing" | `blocked_callout.html` with reason and next action | Exception queue |

Rules:

1. A deferred SAP action is never rendered with a green "posted" badge.
2. A client confirmation is not a system error and does not use the danger tone.
3. A blocked record shows the reason before the user opens the record, in the list row.
4. A record with no legal next action must still show why it is finished or blocked.

#### 9.3.1 Client decision register

The workflow contains many "confirm" points. They must be configuration records, not comments in a document.

```python
class ClientDecision(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CONFIRMED = "confirmed", "Confirmed"
        REJECTED = "rejected", "Rejected"
        DEFERRED = "deferred", "Deferred"

    key = models.CharField(max_length=80, unique=True)
    label = models.CharField(max_length=200)
    description = models.TextField()
    owner = models.CharField(max_length=120)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    decision = models.TextField(blank=True, default="")
    evidence = models.JSONField(default=dict)
    affected_paths = models.JSONField(default=list)
    due_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
```

Service `confirm_client_decision(actor, *, decision, outcome, notes, evidence, request=None)` requires `manage_client_decisions`, records the decision, increments `version`, and writes `client_decision.confirmed`. A rejected or deferred decision leaves dependent actions blocked with the reason and the decision key.

Seed the register with the unresolved items from the source flow: non-standard submission route, safety-document blocking rules, corrected-copy approval, approval matrix and sequence, minimum quotation count, delivery responsibility split, partial acceptance, acceptance authority, Plan Book and SAP GR for non-standard, payment scope, stock adjustment authority, and minimum-stock behavior. The register is the single place to resolve them; the UI callout links to it.

### 9.4 Queues, ageing, notifications, and the exception centre

Add `Notification` and `notify()`:

- in-app notifications with `recipient`, `role`, `title`, `body`, `url`, `severity`, `dedupe_key`, `read_at`;
- optional email through the existing email backend;
- digests for approval queues;
- notifications are created in the same transaction as the event when possible, or immediately after commit for non-critical notices.

Add SLA settings per stage and compute age buckets: `0–1`, `2–3`, `4–7`, `8+` days. Queues sort oldest first by default and show "waiting since" and "owner".

Add `/exceptions/` requiring `view_exceptions`:

- returned/rejected PRs without a revision;
- rejected POs without a replacement;
- deliveries in draft beyond SLA;
- disputed issues;
- invoices `no_receipt`, `price_variance`, `quantity_variance`, `on_hold`, `disputed`;
- SAP postings failed/deferred beyond SLA;
- stock reservations expiring within 48 hours;
- negative/zero stock alerts.

Each row shows module, reference, reason, age, owner, and next action. The page supports filters and CSV export.

### 9.5 Attachments and evidence

`Attachment` stores:

```python
class Attachment(models.Model):
    object_type = models.CharField(max_length=60)
    object_id = models.CharField(max_length=40)
    file = models.FileField(upload_to="attachments/%Y/%m/")
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    size_bytes = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    description = models.CharField(max_length=200, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    uploaded_at = models.DateTimeField(auto_now_add=True)
```

Rules:

1. Allow PDF, PNG, JPEG, and plain text only.
2. Enforce a 10 MB limit and validate content type and extension.
3. Compute SHA-256 and reject exact duplicates on the same record.
4. Download is permission-checked against the parent record.
5. Attachments are available on quotations, deliveries, invoices, stock adjustments, and AI reviews.
6. Deleting an attachment is soft-delete with an audit event; financial evidence is retained.

### 9.6 Account health, access map, and role guard

Add `/account/health/` showing:

- roles and effective capabilities;
- department and scope;
- last login, last password change, active sessions;
- module access map;
- pending actions assigned to the user;
- security notices (no role, multiple roles, expired password).

Fix the front-end freeze findings:

1. `dashboard` returns a role-aware page for a user with no recognised role, not a generic 200 workspace.
2. `access_map`, `overview`, `password_change`, and `access_denied` remain available for self-service but do not expose operational data.
3. Add an explicit "No operational role assigned" state with a contact path.
4. Keep `login_required` on account pages and add `require_role` only where operational data is rendered.

### 9.7 Accessibility, security, and performance

Accessibility:

- WCAG 2.2 AA colour contrast for badges and alerts;
- visible focus, keyboard-operable dialogs, focus trap and restore;
- `aria-live` for form errors and action results;
- table headers, captions, and scope attributes;
- no colour-only status; every badge has text and an accessible description;
- skip link and landmark structure;
- error summary linked to fields.

Security:

- CSRF on every POST; no state-changing GET;
- object-level scoping on every detail and action;
- file upload validation and permission-checked download;
- rate limiting for login and action endpoints;
- secure headers and session settings;
- no secrets in audit payloads or SAP payloads;
- confirmation token binding and idempotency replay protection.

Performance:

- database pagination and indexes;
- `select_related`/`prefetch_related` for rendered relations;
- query-count assertions for list and detail views;
- cached filter choices where safe;
- bounded CSV export.

### 9.8 Phase 3 acceptance criteria and release gate

| ID | Given | When | Then |
|---|---|---|---|
| P3-AC-01 | 1,000 needs | The list loads | Only one page is queried; the page renders in bounded time. |
| P3-AC-02 | A status filter and search term | The user applies them | The querystring is preserved across pages and export. |
| P3-AC-03 | A destructive action | The user opens it | A confirmation sheet shows the exact consequence and requires a server-validated token. |
| P3-AC-04 | A double submit | The second request arrives | The idempotency decorator returns the first result and does not repeat the side effect. |
| P3-AC-05 | A deferred GR | The delivery detail renders | The banner says "GR deferred — SAP not updated" and no SAP number is shown as posted. |
| P3-AC-06 | A client-confirmation step | The detail renders | The callout names the decision, owner, due date, and affected actions. |
| P3-AC-07 | A blocked record | The queue renders | The row shows "blocked because" and the next action. |
| P3-AC-08 | A keyboard-only user | The confirmation dialog opens | Focus is trapped, Escape closes, and focus returns to the trigger. |
| P3-AC-09 | An unauthorised user | They request an attachment | The download is denied with 403. |
| P3-AC-10 | The accessibility checklist | It is run | No critical or serious violations remain. |

**Release gate:** Phase 3 is released only when pagination, confirmation, deferred/blocked language, and the exception queue are live, and the accessibility checklist has no critical findings.

---

## 10. Phase 4 — AI advisory and deterministic rules

### 10.0 Objective, guardrails, and feature flags

Phase 4 adds judgement support without transferring authority. The deterministic rules engine may block; the AI layer may only advise.

Non-negotiable guardrails:

1. AI output is stored as data in `AIReview`; it can never call a transition service.
2. Every AI-assisted action still requires the existing human capability and actor.
3. The server rejects any attempt to submit, approve, pay, issue, or cancel from an AI endpoint.
4. AI input is scoped to records the requester can already see; cross-department data is never retrieved.
5. Prompt text is delimited and treated as data; record text cannot become instructions.
6. AI output is schema-validated; invalid output fails closed and is visible as `failed`.
7. Prompt, model, and input hash are versioned and stored.
8. A kill switch (`AI_REVIEW_ENABLED=0`) disables new requests without breaking existing records.

### 10.1 Deterministic rules engine

Models:

```python
class ComplianceRule(models.Model):
    key = models.CharField(max_length=80, unique=True)
    label = models.CharField(max_length=200)
    stage = models.CharField(max_length=40)
    severity = models.CharField(
        max_length=20,
        choices=[("blocking", "Blocking"), ("warning", "Warning"), ("info", "Info")],
    )
    version = models.PositiveIntegerField(default=1)
    config = models.JSONField(default=dict)
    is_active = models.BooleanField(default=True)
    message = models.CharField(max_length=300)

class ComplianceCheck(models.Model):
    object_type = models.CharField(max_length=60)
    object_id = models.CharField(max_length=40)
    stage = models.CharField(max_length=40)
    rule_key = models.CharField(max_length=80)
    rule_version = models.PositiveIntegerField()
    result = models.CharField(
        max_length=20,
        choices=[("pass", "Pass"), ("warn", "Warn"), ("fail", "Fail"), ("na", "Not applicable")],
    )
    message = models.CharField(max_length=300)
    evidence = models.JSONField(default=dict)
    checked_at = models.DateTimeField(auto_now_add=True)
    checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
```

Rules are code-defined evaluators with stable keys; the database row stores the enabled/disabled state, version, and config. This keeps rule logic testable and prevents arbitrary SQL from the UI.

Initial rule catalog:

| Rule | Stage | Severity | Logic |
|---|---|---|---|
| `request.required_fields` | request | blocking | Required fields per item type, department, purpose, needed_by, quantity, unit. |
| `request.duplicate` | request | warning | Same material/description and department within 30 days, excluding superseded/cancelled. |
| `request.safety_documents` | request | blocking | Required safety documents present for flagged material categories. |
| `request.budget_code` | request | blocking | Cost centre/budget code present and active. |
| `request.stock_available` | request | info | Shows ATP and suggests stock issue before procurement. |
| `quotation.minimum_count` | order | blocking | Configured minimum quotation count, with an approved sole-source exception. |
| `quotation.price_reasonableness` | order | warning | Selected quote is within configured variance of the lowest comparable quote. |
| `order.commercial_snapshot` | order | blocking | Quantity, unit price, currency, and total are consistent. |
| `order.supplier_eligible` | order | blocking | Supplier is active and not blocked. |
| `delivery.quantity_within_order` | delivery | blocking | Accepted + committed <= ordered. |
| `delivery.batch_required` | delivery | blocking | Batch/expiry present for batch-tracked material. |
| `delivery.gr_required` | delivery | warning | GR present or deferral reason recorded. |
| `issue.authorization` | issue | blocking | Requester, department, need, and reservation are valid. |
| `issue.fefo` | issue | warning | Selected batch is the earliest-expiring valid batch. |
| `invoice.three_way_match` | invoice | blocking | Computed match result is `matched` within tolerance. |
| `invoice.duplicate` | invoice | blocking | Supplier-scoped invoice number is unique. |
| `payment.segregation` | payment | blocking | Approver, payer, and reviewer are distinct. |
| `stock.adjustment_threshold` | stock | blocking | Above-threshold adjustment has a second approver. |

Services:

- `run_compliance_checks(actor, *, object_type, object_id, stage) -> list[ComplianceCheck]`.
- `assert_compliance(actor, *, object_type, object_id, stage)` raises `WorkflowError(code="blocked_by_rule")` on any active blocking failure.
- `acknowledge_compliance(actor, *, check, reason)` records a warning override with a reason; blocking rules cannot be overridden unless a rule-specific override capability is granted and audited.

Every rule result is stored at the moment of submission. The UI displays the result set from that moment, not a live recomputation, so the audit record shows what the decision-maker saw.

### 10.2 AI advisory layer

Model:

```python
class AIReview(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        STALE = "stale", "Stale"
        DECIDED = "decided", "Decided"

    object_type = models.CharField(max_length=60)
    object_id = models.CharField(max_length=40)
    stage = models.CharField(max_length=40)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    recommendation = models.CharField(max_length=40, blank=True, default="")
    confidence = models.DecimalField(max_digits=4, decimal_places=3, null=True, blank=True)
    summary = models.TextField(blank=True, default="")
    findings = models.JSONField(default=list)
    evidence = models.JSONField(default=dict)
    model_name = models.CharField(max_length=80, blank=True, default="")
    model_version = models.CharField(max_length=40, blank=True, default="")
    prompt_version = models.CharField(max_length=40, blank=True, default="")
    inputs_hash = models.CharField(max_length=64, blank=True, default="")
    input_snapshot = models.JSONField(default=dict)
    output_raw = models.JSONField(default=dict)
    error = models.TextField(blank=True, default="")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    requested_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    token_usage = models.JSONField(default=dict)
    human_decision = models.CharField(max_length=40, blank=True, default="")
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="decided_ai_reviews",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    override_reason = models.TextField(blank=True, default="")
```

Provider protocol:

```python
class AIProvider(Protocol):
    def review(self, *, stage: str, payload: dict, prompt_version: str) -> AIResult: ...
```

`NullAIProvider` returns a deterministic "advisory unavailable" result. `HttpAIProvider` sends a redacted payload, uses a timeout, and validates the response schema.

Processing uses a queue table and a management command (`process_ai_reviews`), not an HTTP call inside a transaction. A cron or worker calls the command. The request view enqueues and returns immediately.

Services:

| Service | Capability | Behavior |
|---|---|---|
| `request_ai_review(actor, *, obj, stage)` | `request_ai_review` | Creates a pending review with a redacted input snapshot and input hash; audit `ai.requested`. |
| `complete_ai_review(review, result)` | system worker | Validates schema, stores recommendation/findings/evidence, sets `completed`; audit `ai.completed`. |
| `fail_ai_review(review, error)` | system worker | Sets `failed` with an error; audit `ai.failed`. |
| `mark_stale_ai_reviews` | system command | Marks completed reviews stale when the input hash changes. |
| `decide_ai_review(actor, *, review, decision, reason)` | `decide_ai_review` | Records `agree`, `override`, or `dismiss`; override requires a reason; audit `ai.decided`. |

Human decision semantics:

- `agree`: the human decision matches the recommendation; the human still submits the business action normally.
- `override`: the human chooses a different outcome; a reason is mandatory.
- `dismiss`: the review is not used; a reason is optional unless the review was blocking-adjacent (safety/compliance).

The AI review never changes a record status. The business service remains the only writer.

### 10.3 Request-stage AI (AI0–AI2)

At the material need / purchase request draft:

1. The requester may select "Review draft." This creates an `AIReview` for stage `request`.
2. Deterministic rules run first and are shown alongside the AI panel.
3. AI flags missing or unclear fields, suggests an existing authorized catalog item, and surfaces similar requests in the same department.
4. If the requester accepts a catalog suggestion, the client calls a server endpoint that re-runs classification, stock check, and safety rules, then returns an updated draft. The route is re-evaluated before submission.
5. The AI cannot choose standard vs non-standard, cannot create the PR, and cannot submit.
6. The panel shows "Advisory — no decision recorded" until the human submits.

### 10.4 Procurement AI

At quotation comparison and PO review:

1. Normalize quote attributes (price, lead time, warranty, payment terms) and show a comparison table.
2. Flag price outliers, lead time beyond `needed_by`, missing quote fields, and supplier performance concerns.
3. Provide a recommendation with evidence, but the Procurement Specialist selects the winner.
4. At PO review, summarize commercial changes and rule results; Site Lead and Strategic Lead decide.

### 10.5 Finance AI

At invoice intake and review:

1. If an attachment is present, extract invoice number, date, amount, supplier, and PO reference; the extraction is advisory and must be confirmed by DCT.
2. Compare extracted values to the PO and accepted delivery; show mismatches.
3. Flag duplicate invoice patterns and unusual payment terms.
4. Accounting still records the review outcome and approves payment.

### 10.6 Inventory AI

At stock monitoring:

1. Forecast demand from historical issues and suggest a reorder point/quantity.
2. Flag slow-moving, expiring, or obsolete batches.
3. Suggest a draft PR, but the End-user/PR Creator must create and submit it.
4. Show the evidence and the last recomputation time.

### 10.7 Evaluation, monitoring, and governance

1. Maintain a labelled evaluation set per stage: at least 100 request examples, 50 quote comparisons, and 50 invoice matches.
2. Track precision, recall, false-positive rate, override rate, dismissal rate, latency, token cost, and failure rate.
3. Review monthly; disable a prompt/model version that regresses beyond the agreed threshold.
4. Store prompt versions in `AIReview.prompt_version`; store model versions in `model_version`.
5. Redact personal data not needed for the decision; keep department and material context.
6. Add a kill switch and a per-stage enable flag.
7. Log every request, failure, decision, and override; retain according to the audit retention policy.
8. Prohibit tool/function calling in the AI provider. The provider returns structured data only.

### 10.8 Phase 4 acceptance criteria and release gate

| ID | Given | When | Then |
|---|---|---|---|
| P4-AC-01 | A blocking rule fails | The user submits | The service raises `blocked_by_rule`; no status changes. |
| P4-AC-02 | A warning rule fails | The user submits with a reason | The override is stored and audited; the action proceeds. |
| P4-AC-03 | AI is disabled | A review is requested | The request is rejected with a clear message; no external call. |
| P4-AC-04 | An AI provider returns invalid JSON | Processing runs | The review is `failed`; no business state changes. |
| P4-AC-05 | A user tries to submit via the AI endpoint | The request arrives | The server returns 403; the business service is not called. |
| P4-AC-06 | An AI review is completed | The detail renders | The panel shows recommendation, confidence, evidence, and "Advisory — no decision recorded." |
| P4-AC-07 | The human overrides the AI | The decision is recorded | The override reason is mandatory and appears in the audit trail. |
| P4-AC-08 | A record changes after a review | The stale command runs | The review becomes `stale` and cannot be cited as current. |
| P4-AC-09 | An AI input contains cross-department data | The review is built | The data is not included; the input snapshot proves the scope. |
| P4-AC-10 | The evaluation suite runs | It completes | Precision/recall and failure metrics are recorded for the release. |

**Release gate:** Phase 4 is released only when the deterministic rules are versioned and tested, AI cannot mutate status, the evaluation set meets the agreed threshold, and the kill switch has been exercised.

---

## 11. UI/UX specification

### 11.1 Design principles

1. **Human authority is visible.** AI and rules are labelled as advisory or deterministic; the human action bar is visually separate.
2. **No dead ends.** Every screen states the current state, the owner, the next action, or why no action exists.
3. **Three states, not one.** Business state, integration state, and decision state are shown separately.
4. **Consequences before commitment.** Irreversible actions show exact quantities, amounts, and reversal paths.
5. **Evidence is one click away.** Linked records, audit events, attachments, rule results, and AI evidence are reachable from the record.
6. **Accessible by default.** Keyboard, screen reader, colour contrast, focus management, and error summaries are part of the definition of done.

### 11.2 State model

Every record header shows:

| Layer | Example | Component |
|---|---|---|
| Business status | `Pending ODM`, `Approved`, `Disputed` | `status_badge.html` |
| Integration status | `SAP posting deferred`, `GR pending` | `deferred_banner.html` |
| Decision status | `Client confirmation required: non-standard route` | `decision_callout.html` |
| Blocked reason | `Blocked: no accepted delivery` | `blocked_callout.html` |
| Human action | `Approve`, `Return`, `Resolve dispute` | `action_bar.html` |

The status registry in `operations/statuses.py` is the only mapping from stored status to label, tone, terminal flag, and description. Templates do not contain status `if` chains.

### 11.3 Page anatomy

Detail pages use this order:

1. Breadcrumb and reference.
2. Business status badge, owner, age, and SLA.
3. Integration/deferred banner.
4. Decision-required callout.
5. Blocked callout, if any.
6. Summary fields and linked records.
7. Commercial/stock evidence panel.
8. Action bar.
9. Audit trail, attachments, AI advisory, rules checklist.
10. Related-record history (revisions, deliveries, issues, payments).

The action bar shows one primary action, secondary actions, and disabled actions with a reason. It never shows an action the actor cannot perform.

### 11.4 Deferred SAP actions

**Record banner copy:** "SAP posting deferred — this record is saved in the app, but SAP has not confirmed it. Do not treat the SAP reference as posted."

Banner content:

- posting kind and target system;
- status (`Pending`, `Deferred`, `Sent`, `Failed`, `Reconciled`);
- queued time, attempts, last error, next retry;
- owner;
- actions: `Retry`, `Enter reference manually`, `Mark as not required` (with reason).

**Queue:** `/sap/` with filters by kind, status, age, owner. Columns: reference, kind, status, attempts, last error, age, next retry, owner. A sidebar count shows failed/deferred postings.

**Data freshness:** stock and GR panels show "SAP last synced ..." and a warning when stale. A stock check never presents app stock as SAP stock.

**Finance:** an invoice with no confirmed GR shows "Payment hold: GR not posted" and links to the SAP queue. A confirmed posting collapses the banner to "Posted to SAP — <number> — <timestamp>."

### 11.5 AI advisory panel

Placement: right column or above the human action bar, never inside it.

Card contents:

- badge "Advisory — no decision recorded";
- recommendation and confidence;
- a short "Why" list with evidence links;
- findings grouped by severity;
- model and prompt version, generated time;
- "What the AI did not do" line: "No route selected, no record submitted, no approval recorded."

Actions:

- `Use recommendation` prefills the human decision and notes, but still requires the human submit.
- `Override` requires a reason and records the difference.
- `Dismiss` hides the advisory and records a dismissal.
- `Refresh` requests a new review and marks the old one stale.

After submission, the panel shows both the AI recommendation and the human decision. If they differ, the override reason is shown. The panel never uses the same colour as the primary approve button.

### 11.6 Rules checklist

A deterministic checklist, not a chat box. Placement: above the action bar, collapsed to a summary ("4 passed, 1 blocking issue").

Row contract:

- rule label and severity;
- result (`Pass`, `Warn`, `Fail`, `Not applicable`);
- one-line explanation;
- evidence link;
- "Last checked" timestamp;
- `Re-run checks` after a field change.

Blocking failures disable the primary action and link to the field or record that fixes them. Warnings allow `Proceed with reason` and record the acknowledgement. The checklist is stored with the submission so the audit trail shows what was true at the decision time.

### 11.7 Confirmation-required steps

Use a confirmation sheet or page, not a browser `confirm()`.

Required content:

- record reference and exact action;
- supplier, order, material, quantity, unit, amount;
- effect in concrete numbers;
- reversibility and the reversal path;
- reason field when required;
- typed `CANCEL` for cancellations;
- primary button verb: `Post goods receipt`, `Issue material`, `Approve order`, `Record payment` — never "Submit."

Interaction:

- focus moves into the sheet, is trapped, and returns to the trigger;
- Escape closes without submitting;
- the primary button disables on click and shows progress;
- a server-validated token prevents replay;
- success shows a receipt with the new reference and an audit link.

### 11.8 Exception and queue UX

Every queue row shows:

- reference and module;
- current state and owner;
- age and SLA tone;
- "blocked because" / "deferred because" / "decision required";
- the single next action, or a link to the record where the action lives.

Filters: status, owner, age, stage, severity. Empty states explain the next step, not merely "No records." Export is available with `export_records`.

### 11.9 Forms and validation

1. Labels are persistent, not placeholders.
2. Help text explains the consequence and the unit.
3. Errors appear inline and in a summary with links.
4. Unit precision is enforced on every stock movement, not only need creation.
5. Searchable selects preserve the native `<select>` fallback.
6. The form retains submitted values after a server error.
7. Irreversible actions never share a form with reversible fields.
8. The submit button names the action.

### 11.10 Accessibility checklist

- WCAG 2.2 AA contrast for text, badges, and alerts.
- Keyboard access to every action, dialog, table, and filter.
- Focus visible and managed.
- `aria-live` for action results and errors.
- Table `<caption>`, `<th scope>`, and sortable-header semantics.
- No colour-only meaning; badges include text.
- Error summary links to fields.
- Reduced-motion respect.
- Mobile layout for receiving and issuing (barcode-friendly).

### 11.11 Component contracts

| Component | Contract |
|---|---|
| `status_badge.html` | `record`, `style`; visible label plus screen-reader description. |
| `action_bar.html` | `primary_actions`, `secondary_actions`, `danger_actions`; each has `label`, `url`, `method`, `confirm`, `disabled_reason`. |
| `blocked_callout.html` | `reason`, `next_action_label`, `next_action_url`. |
| `deferred_banner.html` | `posting` or `postings`; status, attempts, error, owner, actions. |
| `decision_callout.html` | `decision_id`, `owner`, `due_at`, `affected_actions`. |
| `advisory_panel.html` | `review`; recommendation, confidence, evidence, actions. |
| `rules_checklist.html` | `checks`, `stage`; pass/warn/fail rows and re-run. |
| `confirm_dialog.html` | Generic accessible dialog populated from `data-confirm-*`. |
| `pagination.html` | `page_obj`, `querystring`; preserves filters. |
| `filter_bar.html` | `filters`, `action_url`, `reset_url`, `export_url`. |
| `audit_timeline.html` | Chronological events with actor, role snapshot, old/new status, details. |
| `attachment_list.html` | `attachments`, `can_manage`; permission-checked download. |

---

## 12. Complete feature and finding coverage

### 12.1 Critical and high findings to phase

| Finding | Phase | Primary artifacts | Exit evidence |
|---|---|---|---|
| F-C01 returned/rejected PR strands need | 1 | `revise_purchase_request`, `cancel_purchase_request`, request revision fields | Revision test plus need state test |
| F-C02 rejected PO blocks request | 1 | `revise_purchase_order`, `cancel_purchase_order`, order revision fields | Rejected-order recovery test |
| F-C03 stock posts before acceptance | 1 | Delivery statuses, `accept_delivery`, `reject_delivery`, `return_delivery` | No stock movement on draft; stock on acceptance |
| F-C04 disputed issue dead end | 1 | `resolve_issue_dispute`, issue statuses, returns/replacements | Dispute resolution test and stock restoration |
| F-C05 invoice outcomes terminal | 1–2 | `reopen_invoice`, `cancel_invoice`, match/payment models | Reopen test; computed match test; payment test |
| F-C06 no SAP posting record | 2 | `SapPosting`, adapter, queue, retry/reconcile | Deferred/live posting tests |
| F-C07 no idempotency | 0, 3 | `IdempotencyKey`, `@idempotent_action`, confirmation tokens | Double-submit test |
| F-H01 no pagination | 3 | `tables.py`, paginator, filters | 1,000-row test |
| F-H02 no reservation | 2 | `StockReservation`, ATP, issue guard | Double-allocation test |
| F-H03 quotation selection unconstrained | 4 | Rules `quotation.minimum_count`, comparison panel | Rule test and UI test |
| F-H04 no quantity/currency snapshot | 1 | Order snapshot fields | Snapshot test |
| F-H05 audit context missing | 0, 2 | Enriched `AuditLog`, audit viewer | Correlation and viewer tests |
| F-H06 weak separation of duties | 1–2 | `inspect_delivery`, payment approval, SoD guards | Self-approval rejection tests |
| F-H07 no ageing/SLA | 3 | Notifications, age buckets, queues | SLA filter test |
| F-H08 stock adjustment gap | 2 | `StockAdjustment`, threshold approval | Threshold test |
| F-H09 need closure dead status | 1 | `close_material_need`, `cancel_material_need` | Closure test |
| F-H10 non-standard placeholder rows | 1, 3 | Structured item type, material cleanup report | Non-standard flow test |
| F-H11 invoice delivery linkage | 1–2 | Invoice supplier, delivery validation, uniqueness | Duplicate/linkage tests |
| F-H12 date/amount validation | 1–2 | Date guards, match tolerance, quantity checks | Validation tests |
| F-M01–F-M12 | 3 | Pagination, audit viewer, attachments, tests, observability | Phase 3 checklist |

### 12.2 Missing-function inventory completion

The 40-item inventory in section 4 is fully assigned:

- **Phase 0:** 26 (audit schema), 29 (idempotency).
- **Phase 1:** 1–17, 37 (role separation, first part).
- **Phase 2:** 18–25, 37 (payment separation), 40 (structured logging/metrics).
- **Phase 3:** 26 (audit screen), 27–33, 38–39.
- **Phase 4:** 34–36.

Every item has a model/service/view/test path. The implementation contract is the section that names the item; no item is left as "future" except the explicitly deferred multi-line order and live SAP adapter, which are tracked in Appendix F.

### 12.3 Enhancements to existing features

| Existing feature | Enhancement | Phase |
|---|---|---|
| Duplicate quotation forms | Delete `SelectQuotationForm`; keep `QuotationSelectionForm` as the single contract. | 1 |
| Order amount editable | Compute from quantity × unit price; require a reason and audit delta for any override. | 1 |
| Quotation re-selection | Record previous selection and reason in `quotation.selected` audit details. | 1 |
| Stale review attribution | Clear reviewer fields on resubmission and store previous values in audit `before`. | 1 |
| Overloaded `DRAFT` order | Keep `DRAFT` as "returned for correction"; add a distinct `draft` creation path only if needed. | 1 |
| Unstructured audit details | Use structured JSON `details` plus `event`, `object_type`, `object_id`. | 0–2 |
| Unreachable need `CLOSED` | Implement close/cancel/reopen services and UI. | 1 |
| Thin exception tests | Add permission, guard, happy-path, audit, and concurrency tests per service. | All |
| No account health | Add `/account/health/` and role-aware no-role state. | 3 |
| No attachment evidence | Add `Attachment` and permission-checked download. | 3 |
| No notification | Add in-app notifications and queue digests. | 3 |
| No confirmation UX | Add accessible confirmation sheets and server tokens. | 3 |
| No AI/rules | Add deterministic rules first, AI advisory second. | 4 |

### 12.4 Definition of done for every phase

A phase is complete only when:

1. The migration applies forward and backward on a staging copy.
2. Every new service has permission, guard, happy-path, audit, and idempotency tests.
3. Every new route is in `operations/urls.py`, `operations/modules.py`, and Appendix A.
4. Every new capability is in `accounts/roles.py` and Appendix B.
5. Every new audit event is in Appendix C.
6. Every new screen passes the accessibility checklist.
7. The data-quality command has no critical findings on pilot data.
8. The release gate for the phase is signed off by the product owner and backend/security owner.

---

## 13. Phase 5 — Release, rollout, and operations

### 13.1 Sequencing

1. Phase 0 on a branch; merge only after the full baseline suite and migration check pass.
2. Phase 1 behind `FEATURE_EXCEPTION_PATHS=1`; pilot with one department and one stockroom.
3. Phase 2 behind `FEATURE_SAP_OUTBOX=1` and `FEATURE_FINANCE_MATCH=1`; run in deferred mode for two weeks, then enable live SAP for one supplier.
4. Phase 3 behind `FEATURE_CONTROL_UI=1`; enable pagination and confirmation for all users after the pilot.
5. Phase 4 behind `FEATURE_RULES=1` and `FEATURE_AI=1`; rules first, AI advisory for one stage only.

### 13.2 Data migration and reconciliation

1. Take a full database backup and a media backup before each migration.
2. Run `operations_data_quality --baseline` before Phase 1 and store the output.
3. Apply Phase 1 migrations; run the report again; resolve new critical findings.
4. Apply Phase 2 migrations; run `reconcile_stock` and `sap_reconcile`; reconcile before enabling the live adapter.
5. Never delete duplicate financial rows silently; rename and flag them, then review.
6. Keep an immutable migration ledger in Appendix D.

### 13.3 Feature flags and rollback

| Flag | Default | Rollback |
|---|---|---|
| `FEATURE_EXCEPTION_PATHS` | off | Disable new actions; old records remain valid. |
| `FEATURE_SAP_OUTBOX` | deferred | Keep queue rows; stop processing. |
| `FEATURE_FINANCE_MATCH` | off | Revert to manual review; no data loss. |
| `FEATURE_CONTROL_UI` | off | Revert templates; routes remain. |
| `FEATURE_RULES` | off | Disable blocking rules; keep results. |
| `FEATURE_AI` | off | Disable new reviews; existing reviews remain readable. |

Every flag is read through `operations/conf.py`, not directly from `os.environ` in views.

### 13.4 Observability

1. JSON logs with correlation ID, actor, module, action, duration, status code.
2. Metrics: queue depth, oldest item age, SAP failure rate, invoice exception rate, stock drift count, AI failure rate.
3. Alerts: SAP failed > 1 hour, approval queue > SLA, stock drift > 0, invoice duplicate, 5xx rate.
4. Audit dashboard for the System Administrator.
5. Monthly data-quality and access review.

### 13.5 Security and privacy

1. Re-run the permission matrix after every phase.
2. Verify object-level scoping for every detail and action route.
3. Verify CSRF, idempotency, confirmation, and upload validation.
4. Review AI input redaction and cross-department scoping.
5. Review audit retention and access.
6. Keep secrets in environment variables; never in audit or AI payloads.

### 13.6 Pilot and training

1. Train End-users, PR Creators, ODM, Procurement, SIC/Stockroom, DCT, and Finance on the new exception actions.
2. Pilot one department, one stockroom, one supplier, and one finance reviewer.
3. Use a "shadow mode" week where new actions are recorded but not used for payment.
4. Collect override reasons and blocked-record feedback; fix the top three usability issues before general rollout.

### 13.7 Post-launch KPIs

- request-to-approval cycle time;
- approval queue age;
- quote cycle time;
- delivery acceptance time;
- stockout and overstock rate;
- stock ledger drift;
- invoice match rate and exception rate;
- duplicate invoice/payment attempts blocked;
- SAP posting failure and reconciliation time;
- AI acceptance, override, and dismissal rates;
- exception queue aging.

### 13.8 Final release gate

The system is "flow-complete" only when:

1. Every terminal state has a tested exit or an explicit "finished" explanation.
2. No stock or money movement exists without a linked document and an audit event.
3. Every deferred SAP action is visible and reconciled.
4. Every approval and payment has separation of duties.
5. Every list is paginated and every irreversible action is confirmed and idempotent.
6. Rules are deterministic and auditable; AI is advisory and cannot mutate state.
7. The pilot has run for two consecutive weeks with no critical data-quality findings.

---

## Appendix A — Route map

Existing routes remain. New routes are grouped by phase.

| Phase | Name | Path | Method | Capability |
|---|---|---|---|---|
| 1 | `need_close` | `needs/<int:pk>/close/` | POST | `close_need` |
| 1 | `need_cancel` | `needs/<int:pk>/cancel/` | POST | `cancel_need` |
| 1 | `need_reopen` | `needs/<int:pk>/reopen/` | POST | `reopen_need` |
| 1 | `request_revise` | `requests/<int:pk>/revise/` | GET, POST | `revise_request` |
| 1 | `request_cancel` | `requests/<int:pk>/cancel/` | POST | `cancel_request` |
| 1 | `order_revise` | `orders/<int:pk>/revise/` | GET, POST | `revise_order` |
| 1 | `order_cancel` | `orders/<int:pk>/cancel/` | POST | `cancel_order` |
| 1 | `delivery_accept` | `deliveries/<int:pk>/accept/` | GET, POST | `inspect_delivery` |
| 1 | `delivery_reject` | `deliveries/<int:pk>/reject/` | POST | `inspect_delivery` |
| 1 | `delivery_return` | `deliveries/<int:pk>/return/` | GET, POST | `return_delivery` |
| 1 | `delivery_record_gr` | `deliveries/<int:pk>/gr/` | POST | `record_gr` |
| 1 | `issue_dispute` | `issues/<int:pk>/dispute/` | POST | `acknowledge_issue` |
| 1 | `issue_resolve` | `issues/<int:pk>/resolve/` | GET, POST | `resolve_issue_dispute` |
| 1 | `issue_cancel` | `issues/<int:pk>/cancel/` | POST | `cancel_issue` |
| 1 | `invoice_reopen` | `invoices/<int:pk>/reopen/` | POST | `reopen_invoice` |
| 1 | `invoice_cancel` | `invoices/<int:pk>/cancel/` | POST | `cancel_invoice` |
| 2 | `invoice_match` | `invoices/<int:pk>/match/` | POST | `review_invoice` |
| 2 | `invoice_payment_approve` | `invoices/<int:pk>/payment/approve/` | POST | `approve_invoice_payment` |
| 2 | `invoice_payment_record` | `invoices/<int:pk>/payment/record/` | POST | `mark_invoice_paid` |
| 2 | `invoice_payment_reverse` | `invoices/<int:pk>/payment/reverse/` | POST | `mark_invoice_paid` |
| 2 | `invoice_credit_note` | `invoices/<int:pk>/credit-note/` | POST | `review_invoice` |
| 2 | `stock_adjustment_request` | `stock/adjustments/new/` | GET, POST | `manage_stock` |
| 2 | `stock_adjustment_decide` | `stock/adjustments/<int:pk>/decide/` | POST | `approve_stock_adjustment` |
| 2 | `stock_adjustment_post` | `stock/adjustments/<int:pk>/post/` | POST | `manage_stock` |
| 2 | `stock_reconcile` | `stock/reconcile/` | GET | `manage_stock` |
| 2 | `sap_queue` | `sap/` | GET | `view_sap_queue` |
| 2 | `sap_posting_detail` | `sap/<int:pk>/` | GET | `view_sap_queue` |
| 2 | `sap_posting_retry` | `sap/<int:pk>/retry/` | POST | `manage_sap` |
| 2 | `sap_posting_cancel` | `sap/<int:pk>/cancel/` | POST | `manage_sap` |
| 2 | `sap_posting_reconcile` | `sap/<int:pk>/reconcile/` | POST | `manage_sap` |
| 3 | `exceptions` | `exceptions/` | GET | `view_exceptions` |
| 3 | `audit_log` | `audit/` | GET | `view_audit` |
| 3 | `account_health` | `account/health/` | GET | authenticated |
| 3 | `notifications` | `notifications/` | GET | authenticated |
| 3 | `notification_read` | `notifications/<int:pk>/read/` | POST | authenticated |
| 3 | `client_decisions` | `client-decisions/` | GET | `manage_client_decisions` |
| 3 | `client_decision_confirm` | `client-decisions/<int:pk>/confirm/` | POST | `manage_client_decisions` |
| 4 | `ai_review_request` | `ai/<object_type>/<object_id>/request/` | POST | `request_ai_review` |
| 4 | `ai_review_decide` | `ai/<int:pk>/decide/` | POST | `decide_ai_review` |

## Appendix B — Capability matrix

The capability strings in this table are authoritative.

| Capability | Roles |
|---|---|
| `manage_users`, `view_audit` | `system-administrator` |
| `create_need`, `acknowledge_issue` | `enduser-maintenance-lead` |
| `prepare_pr`, `record_pr_reference` | `pr-creator` |
| `record_pr_decision` | `odm` |
| `manage_quotations`, `record_po_reference` | `procurement-specialist` |
| `review_po` | `procurement-site-lead` |
| `approve_po` | `procurement-strategic-lead` |
| `record_delivery`, `record_gr`, `manage_stock`, `record_issue` | `sic-stockroom-gr-creator` |
| `inspect_delivery`, `return_delivery`, `resolve_issue_dispute`, `cancel_issue`, `approve_stock_adjustment` | `stockroom-lead` |
| `log_invoice`, `record_handoff` | `dct` |
| `review_invoice`, `reopen_invoice`, `cancel_invoice` | `accounting-finance` |
| `approve_invoice_payment`, `mark_invoice_paid` | `accounting-finance` (separate actor from reviewer) |
| `manage_sap`, `view_sap_queue` | `system-administrator`, `sap-integration-operator` |
| `export_records`, `view_exceptions` | `system-administrator`, `procurement-specialist`, `odm`, `accounting-finance` |
| `manage_attachments` | `dct`, `accounting-finance`, `procurement-specialist` |
| `manage_client_decisions` | `system-administrator` |
| `request_ai_review` | `enduser-maintenance-lead`, `pr-creator`, `odm`, `procurement-specialist` |
| `decide_ai_review` | `odm`, `procurement-specialist`, `procurement-site-lead`, `procurement-strategic-lead`, `accounting-finance` |
| `acknowledge_compliance` | `odm`, `procurement-site-lead`, `procurement-strategic-lead`, `stockroom-lead` |

**Correction:** `inspect_delivery` supersedes the separate `accept_delivery` and `reject_delivery` names in section 5.3. The Phase 1 service contract uses one inspection capability for accept and reject.

## Appendix C — Audit event catalog

Request/need: `need.created`, `need.material_created`, `need.closed`, `need.cancelled`, `need.reopened`, `need.issue_state_changed`, `request.created`, `request.decided`, `request.revised`, `request.superseded`, `request.cancelled`.

Quotation/order: `quotation.created`, `quotation.selected`, `order.submitted`, `order.site_reviewed`, `order.resubmitted`, `order.strategic_decided`, `order.revised`, `order.superseded`, `order.cancelled`, `order.delivery_state_changed`.

Delivery/stock: `delivery.recorded`, `delivery.accepted`, `delivery.partially_accepted`, `delivery.rejected`, `delivery.returned`, `delivery.gr_recorded`, `stock.adjusted`, `stock.adjustment_requested`, `stock.adjustment_approved`, `stock.adjustment_rejected`, `stock.adjustment_posted`, `stock.reconciled`, `stock.reservation_created`, `stock.reservation_released`, `stock.reservation_fulfilled`, `stock.reservation_expired`.

Issue: `issue.created`, `issue.walk_in`, `issue.acknowledged`, `issue.disputed`, `issue.resolved`, `issue.cancelled`.

Invoice/payment: `invoice.logged`, `invoice.handed_off`, `invoice.reviewed`, `invoice.match_computed`, `invoice.matched`, `invoice.reopened`, `invoice.cancelled`, `invoice.payment_approved`, `invoice.paid`, `invoice.payment_reversed`, `invoice.credit_note_recorded`, `invoice.credit_note_applied`.

SAP: `sap.enqueued`, `sap.sent`, `sap.confirmed`, `sap.failed`, `sap.retry_requested`, `sap.cancelled`, `sap.reconciled`.

Compliance/AI: `compliance.blocked`, `compliance.warning_acknowledged`, `ai.requested`, `ai.completed`, `ai.failed`, `ai.stale`, `ai.decided`.

UI/ops: `attachment.added`, `attachment.removed`, `notification.sent`, `notification.read`, `client_decision.confirmed`.

## Appendix D — Migration ledger

| Migration | Phase | Purpose |
|---|---|---|
| `0006_foundations` | 0 | Audit enrichment, idempotency, correlation |
| `0007_need_request_exceptions` | 1 | Need/request closure, revision, cancellation |
| `0008_order_delivery_exceptions` | 1 | Order revision/snapshot, delivery inspection |
| `0009_issue_invoice_exceptions` | 1 | Issue dispute, invoice reopening, supplier |
| `0010_sap_outbox` | 2 | SAP posting queue |
| `0011_invoice_finance` | 2 | Match, payment, credit note |
| `0012_stock_integrity` | 2 | Batches, reservations, allocations, adjustments |
| `0013_audit_query` | 2 | Audit indexes and export support |
| `0014_notifications_attachments` | 3 | Notifications and evidence |
| `0015_ui_indexes` | 3 | List/queue indexes |
| `0016_client_decisions` | 3 | Client decision register and seeded policy keys |

## Appendix E — Test matrix

| Area | Required tests |
|---|---|
| Phase 0 | Audit backfill, idempotency replay, correlation ID, status registry fallback, permission denial, rollback on audit failure |
| Phase 1 | Need close/cancel/reopen, request revise/cancel, order revise/cancel/resubmit, delivery accept/reject/return, issue dispute resolution, invoice reopen/cancel, supplier invoice uniqueness |
| Phase 2 | SAP idempotency/deferred/live/retry, three-way match, payment SoD, reservation/ATP, batch/FEFO, adjustment threshold, stock reconciliation |
| Phase 3 | Pagination, filters, CSV export, confirmation token, double submit, deferred banner, decision callout, client decision register, exception queue, attachment permission, accessibility |
| Phase 4 | Rule pass/warn/block, warning acknowledgement, AI schema validation, AI cannot mutate status, stale review, override reason, data scoping, evaluation metrics |
| Cross-cutting | Permission matrix, object scoping, CSRF, concurrency, migration forward/backward, query count |

## Appendix F — Open decisions and assumptions

| Decision | Recommended default | Owner | Phase |
|---|---|---|---|
| `mercaid` comparison | Defer until a repository path is supplied; do not block Phases 0–4 | Product owner | Any |
| Multi-line orders | Keep single-line for the first release; add `PurchaseOrderLine`/`InvoiceLine` only when a real multi-item order is required | Product owner | Post-Phase 2 |
| Currency | USD default; store ISO code on quotation, order, invoice, payment | Finance owner | Phase 1–2 |
| Batch tracking | Per-material flag; enable for perishable/controlled items first | Stockroom owner | Phase 2 |
| SAP live adapter | Enable per supplier after two weeks of deferred reconciliation | Integration owner | Phase 2 |
| AI provider | Null provider until evaluation data and privacy review are complete | Product/security owner | Phase 4 |
| Stock adjustment threshold | 500.00 default; configurable by environment | Finance/stockroom owners | Phase 2 |
| Client confirmations | Model as versioned policy decisions, not runtime comments | Product owner | Phase 1–3 |
| AI evaluation threshold | Precision and recall targets agreed before Phase 4 release | Product owner | Phase 4 |
| Role `stockroom-lead` | Create the role; do not grant it to the existing SIC account by default | Security owner | Phase 1 |

---

## 14. Implementation status in this repository

The operational hardening is implemented in the working tree, not just specified.

| Area | Implementation |
|---|---|
| Phase 0 | `AuditLog` enrichment, correlation middleware, idempotency model/middleware, status registry, operational settings |
| Phase 1 | Need close/cancel/reopen; PR revise/cancel; PO revise/cancel/dispatch/acknowledge; delivery acceptance/rejection/return; issue dispute resolution; invoice reopen/cancel; unit precision guards |
| Phase 2 | `SapPosting` outbox with retry/reconcile/cancel, `InvoiceMatch`, `Payment`, `CreditNote`, stock reservations, material batches/FEFO, allocations, adjustment approval, reconciliation |
| Phase 3 | Pagination and search, action confirmation pages, idempotency, exception centre, SAP queue, client decision register, notifications, attachments, account health, audit viewer |
| Phase 4 | Deterministic compliance checks, advisory `AIReview` queue, null/HTTP providers, human decision/override, request/order/invoice/inventory UI hooks |
| Phase 5 | Management commands for SAP outbox, AI reviews, reservations, compliance seeding, client decisions, and data-quality reporting |

Verification currently passes with `python manage.py test --settings=config.test_settings` (136 tests). Migrations through `operations/0009_stock_adjustment_batch.py` apply cleanly on the test database, including legacy invoice supplier backfill and duplicate invoice-number disambiguation.

Deliberately external or deferred:

- A live SAP endpoint and credentials (`SAP_MODE=live` + adapter configuration).
- A production AI endpoint and evaluation data (`AI_PROVIDER=http`, `AI_ENDPOINT`, `AI_TOKEN`); the null provider remains the safe default.
- Multi-line purchase orders/invoices; the current domain is single-material per request.
- A formal WCAG audit and real-device warehouse testing.
- `mercaid` comparison until its repository path is supplied.

The plan is implementation-ready, and the critical exception paths no longer terminate in dead ends. No source code was committed by this document update.
