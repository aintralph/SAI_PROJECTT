"""Deterministic checks applied to every AI or human draft."""

POLICY_TERMS = (
    "guarantee",
    "guaranteed",
    "discount",
    "waive",
    "waived",
    "legal action",
    "lawsuit",
)


def validate_correspondence(*, subject, body, facts, forbidden_terms=None):
    issues = []
    subject = (subject or "").strip()
    body = (body or "").strip()
    if not subject:
        issues.append(
            {
                "severity": "error",
                "code": "missing_subject",
                "message": "The subject is empty.",
            }
        )
    if not body:
        issues.append(
            {
                "severity": "error",
                "code": "missing_body",
                "message": "The message body is empty.",
            }
        )
    for key in ("reference", "quantity", "needed_by"):
        value = facts.get(key)
        if value and str(value) not in body:
            issues.append(
                {
                    "severity": "warning",
                    "code": f"missing_fact_{key}",
                    "message": f"The draft does not mention {key.replace('_', ' ')} from the record.",
                }
            )
    haystack = f"{subject}\n{body}".lower()
    for term in forbidden_terms or []:
        if term and str(term).lower() in haystack:
            issues.append(
                {
                    "severity": "error",
                    "code": "supplier_identity_leak",
                    "message": "The draft contains a supplier identity that must remain confidential.",
                }
            )
    for term in POLICY_TERMS:
        if term in haystack:
            issues.append(
                {
                    "severity": "warning",
                    "code": "policy_term",
                    "message": f"The draft contains the policy-sensitive term '{term}'.",
                }
            )
    if any(issue["severity"] == "error" for issue in issues):
        verdict = "fail"
    elif issues:
        verdict = "warn"
    else:
        verdict = "pass"
    return verdict, issues
