# SAI interface RBAC audit

The audit uses [Page 4 of the SAI flow diagram](SAI_FlowDiagram-Page-4.drawio.html). It covers navigation, dashboard queues, work items, operational lists and forms, record actions, supporting references, AI drafting routes, and Django Administration. Tests use synthetic accounts in the disposable Django test database.

## Current workspace screens

Every assigned role has **Dashboard**, **Profile**, and **Sign out**. Operational roles use **My tasks** for their assigned work. Accounts without exactly one recognized role in an active tenant see the workspace access message and account menu.

| Role | First screen | Where to work |
| --- | --- | --- |
| Requestor | **My requests** shows drafts, returns, recent requests and stock issues to acknowledge. | **My requisitions** creates and tracks requests. **Stock availability** shows warehouse balances. **My stock issues** tracks issues and opens acknowledgements or disputes. |
| ODM | **Requisition review** opens the pending review queue. | **My tasks** opens a requisition for review. **Requisitions** shows history with Reference, Requester, Created and Status. |
| Procurement Specialist | **Procurement workspace** shows requisitions ready to source, active RFQs and orders ready to dispatch. | **Procurement** starts a requisition-linked RFQ, records and compares quotations, and follows through to dispatch. |
| Procurement Site Lead | **Purchase order endorsements** shows packages ready for Site Lead review. | **PO endorsements** opens the PO with the supplier recommendation, quotation comparison and endorsement decision. PO history is available on the same page. |
| Strategic Lead | **Purchase order approvals** shows decision-ready orders and a separate entry for orders awaiting confirmed authority. | **PO approvals** opens endorsed packages for a decision within confirmed authority and includes PO history. |
| Stockroom | **Stockroom operations** shows incoming orders, inspections and stock requests to fulfill. | **Receiving** records deliveries and inspections. **Stock issues** handles fulfillment. **Inventory** shows balances and stock movements. |
| Stockroom Lead | **Stock balance overview** shows on-hand, reserved and available quantities. | **Stock balances** searches by material and warehouse. Confirmed tenant configuration adds the stockroom oversight links. |
| Invoice Intake Coordinator | **Invoice intake** shows invoices awaiting handoff. | **Invoice intake** logs supplier invoices, prepares handoffs and provides intake history. This maps Page 4?s Document Control Team handoff to the existing role. |
| Finance | **Finance review** shows invoices ready for review. | **Invoice review** opens matching, holds, disputes and invoice history. Verified payment authority adds payment approval and recording views. |
| System Administrator | **Workspace administration** shows recent audit activity. | **Audit trail** opens event history. **Administration** manages tenant accounts and master data and requires Django staff status. |

## Findings and corrections

| Finding | Correction |
| --- | --- |
| Django Administration inherited granular model permissions. A tenant administrator’s model menus and actions could vary with direct grants, and several master-data and identity lists lacked tenant scoping. | Model menus, records and actions follow the primary System Administrator role and staff gate. Lists, foreign-key choices and related filters are tenant-scoped. Workflow records are read-only. The tenant account editor omits Django permissions, staff and superuser settings, privileged accounts, and other tenants. The global group editor and unscoped admin activity panel are unavailable. |
| The sidebar already enforced a single primary role, but workflow task visibility could trust an incorrect stored role for a task type. | My tasks and the Dashboard count check tenant, assigned role, supported task type and owner together. PO tasks also check the current approval stage and authority. Detail links resolve against the task’s entity and tenant. |
| Stockroom Lead had live permissions beyond the diagram’s preview scope. Replenishment conversion could route straight to sourcing with an urgency flag. | Stockroom performs physical inspection. Stockroom Lead defaults to an inventory preview. Confirmed legacy replenishment conversion creates a PR for ODM review and retains the priority flag. |
| Finance role membership alone granted payment actions, and intake could see Finance history and cancel invoices after handoff. | Payment actions and queues require an authorized Finance account. Intake sees document handoff and status, with Finance match and payment history restricted. The stored remarks field combines notes from both stages, so intake’s post-handoff view hides that field. |
| A Strategic Lead could make a final PO decision on every pending PO. | A confirmed limit for the PO’s tenant and currency now governs action rendering, approval queues and the server-side decision. Site Lead submits an endorsement at the preceding step. |
| PO and delivery reference access showed records outside the reference role’s purpose, including an end-user acceptance panel. | Reference readers open approved POs and accepted receipts. The invoice receipt picker and invoice logging service require an accepted receipt when one is linked. Requestors acknowledge stock issues in their standard workspace. |

## Confirmed authority and configuration

The defaults in [config/settings/base.py](config/settings/base.py) leave these extensions disabled. Deployment-specific settings can express confirmed authority without granting Django model permissions.

| Setting | Approved scope |
| --- | --- |
| `SAI_STRATEGIC_PO_LIMITS` | Maps a tenant code to currency codes and inclusive maximum PO amounts. Final approval stays pending when a limit is missing or exceeded. |
| `SAI_PAYMENT_OFFICERS` | Maps a tenant code to the database IDs of verified Finance accounts. The primary Finance role is required on every request. |
| `SAI_STOCKROOM_APPROVAL_TENANTS` | Enables the existing replenishment and adjustment approval and issue-dispute workflow in explicitly approved tenants. Enable only where the tenant has confirmed that full scope and segregation of duties. |
| `SAI_DELIVERY_ACK_TENANTS` | Enables the legacy My deliveries tab and owner-only delivery acceptance or dispute when a tenant has confirmed that extra role scope. |

## Remaining policy and workflow decisions

- Confirm ODM scope below the tenant level if approval is restricted by site or department. The current ODM queue and history use the active tenant.
- Confirm delegated PO authority and a return or escalation path. The current two-step workflow supports Site Lead endorsement and rejection and Strategic Lead decisions within the configured limits. Above-limit POs require a designated approver workflow before they can advance.
- Confirm the Stockroom Lead threshold source and authorized PR initiator. The preview shows stock balances. A threshold flag and a separate proposal handoff require the confirmed design. Verify the stock-issue authorization source as well. The existing issue form allows an optional linked PR, and Stockroom validates available quantity at issue time.
- Confirm the designated GR Creator, SAP posting authority, and issue-dispute resolver. Those are process actors in the diagram with no standalone workspace role. Suppliers remain in the external sourcing channel.
- Confirm how document corrections and approvals should preserve evidence over time. Returned PRs currently use the existing editable record, and invoice correction notes share a historical remarks field. Separate intake and Finance note records and linked PR revisions would let each role see the appropriate evidence and preserve history.

## Verification

The [login matrix](tests/test_ui_roles.py) posts credentials through the normal login view for all ten roles. It asserts exact primary tab labels, allowed and denied workspace URLs, Requestor controls, invalid memberships, the effect of role changes on an active session, and permissions added directly to an account. It also checks tenant-scoped Administration and task assignment. Sourcing, receiving, requisition, inventory and invoice tests exercise state-dependent controls and server-side workflow decisions.

```powershell
.\venv\Scripts\python.exe manage.py test --settings=config.settings.test
```
