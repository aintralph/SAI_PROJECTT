# Open items

| Open item | Status / owner |
|---|---|
| Decide whether an authenticated user with no recognized role should receive 200 on the dashboard before backend wiring. | Resolved in code: the dashboard returns the access-denied state when no module is available. Product owner may still change the copy. |
| Change the dashboard primary action from `Open Material needs` to `New request` when the create form saves. | Open — product owner. |
| Decide whether to use Django model permissions; groups currently have zero permissions and capability checks are code strings until the schema exists. | Open — backend/security owner. Capability checks remain the current authorization contract. |
| Decide whether to add the missing account health screen and route listed in the front-end freeze inventory. | Resolved: `/workspace/account/health/` now shows roles, capabilities, and department scope. |
| Confirm whether account information and self-service routes should remain available to every authenticated user without an SIA-role check. | Open — product/security owner. They remain available by design and do not render operational data. |
| Configure a live SAP endpoint and credentials. | Open — integration owner. `SAP_MODE=deferred` is the safe default; the outbox and reconciliation queue are implemented. |
| Configure a production AI endpoint and evaluation data. | Open — product/security owner. The null provider is the safe default; the advisory queue and HTTP adapter are implemented. |
| Run a formal accessibility audit and real-device warehouse testing. | Open — product/QA owner. |
