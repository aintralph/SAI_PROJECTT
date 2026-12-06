from django.conf import settings
from django.db import models

from common.models import BaseModel, TimeStampedModel


class MessageTemplate(BaseModel):
    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        LETTER = "letter", "Letter"
        IN_APP = "in_app", "In-app"
        PRINT = "print", "Print"

    tenant = models.ForeignKey(
        "identity.Tenant",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="message_templates",
    )
    key = models.SlugField(max_length=80)
    name = models.CharField(max_length=160)
    channel = models.CharField(
        max_length=20, choices=Channel.choices, default=Channel.EMAIL
    )
    subject_template = models.CharField(max_length=255)
    body_template = models.TextField()
    requires_approval = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta(BaseModel.Meta):
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "key"], name="unique_message_template_key"
            )
        ]

    def __str__(self):
        return self.name


class Correspondence(BaseModel):
    class Type(models.TextChoices):
        LETTER = "letter", "Letter"
        EMAIL = "email", "Email"
        MESSAGE = "message", "Message"
        NOTE = "note", "Note"

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        LETTER = "letter", "Letter"
        IN_APP = "in_app", "In-app"
        PRINT = "print", "Print"

    class Direction(models.TextChoices):
        OUTBOUND = "outbound", "Outbound"
        INBOUND = "inbound", "Inbound"
        INTERNAL = "internal", "Internal"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        AI_DRAFTED = "ai_drafted", "AI drafted"
        REVIEWED = "reviewed", "Reviewed"
        APPROVED = "approved", "Approved"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        ARCHIVED = "archived", "Archived"

    tenant = models.ForeignKey(
        "identity.Tenant",
        on_delete=models.CASCADE,
        related_name="correspondence",
    )
    type = models.CharField(
        max_length=20, choices=Type.choices, default=Type.EMAIL
    )
    channel = models.CharField(
        max_length=20, choices=Channel.choices, default=Channel.EMAIL
    )
    direction = models.CharField(
        max_length=20, choices=Direction.choices, default=Direction.OUTBOUND
    )
    subject = models.CharField(max_length=255, blank=True)
    body = models.TextField()
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    language = models.CharField(max_length=8, default="en")
    tone = models.CharField(max_length=40, default="professional")
    entity_type = models.CharField(max_length=80)
    entity_id = models.CharField(max_length=80)
    template = models.ForeignKey(
        MessageTemplate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="correspondence",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="correspondence_created",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="correspondence_approved",
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    external_message_id = models.CharField(max_length=120, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta(BaseModel.Meta):
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant", "entity_type", "entity_id"]),
            models.Index(fields=["tenant", "status", "created_at"]),
        ]

    def __str__(self):
        return self.subject or f"Correspondence {self.public_id}"

    def get_absolute_url(self):
        from django.urls import reverse

        return reverse("correspondence:detail", args=[self.public_id])

    @property
    def latest_version(self):
        return self.versions.order_by("-version_no").first()


class CorrespondenceVersion(TimeStampedModel):
    class Source(models.TextChoices):
        HUMAN = "human", "Human"
        AI = "ai", "AI"
        TEMPLATE = "template", "Template"
        IMPORT = "import", "Imported"

    correspondence = models.ForeignKey(
        Correspondence, on_delete=models.CASCADE, related_name="versions"
    )
    version_no = models.PositiveIntegerField()
    subject = models.CharField(max_length=255, blank=True)
    body = models.TextField()
    source = models.CharField(
        max_length=20, choices=Source.choices, default=Source.HUMAN
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-version_no"]
        constraints = [
            models.UniqueConstraint(
                fields=["correspondence", "version_no"],
                name="unique_correspondence_version",
            )
        ]

    def __str__(self):
        return f"{self.correspondence_id} v{self.version_no}"


class CorrespondenceRecipient(TimeStampedModel):
    class Type(models.TextChoices):
        USER = "user", "User"
        SUPPLIER = "supplier", "Supplier contact"
        EXTERNAL = "external", "External"

    correspondence = models.ForeignKey(
        Correspondence, on_delete=models.CASCADE, related_name="recipients"
    )
    recipient_type = models.CharField(
        max_length=20, choices=Type.choices, default=Type.EXTERNAL
    )
    name = models.CharField(max_length=160, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    role = models.CharField(max_length=80, blank=True)

    def __str__(self):
        return self.name or self.email or "Recipient"


class SupplierAlias(TimeStampedModel):
    """Internal mapping used to keep bidder identities out of AI prompts."""

    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="supplier_aliases"
    )
    campaign = models.SlugField(max_length=80, default="default")
    supplier = models.ForeignKey(
        "catalog.Supplier",
        on_delete=models.CASCADE,
        related_name="correspondence_aliases",
    )
    alias = models.CharField(max_length=40)

    class Meta:
        ordering = ["alias"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "campaign", "supplier"],
                name="unique_supplier_alias_per_campaign",
            ),
            models.UniqueConstraint(
                fields=["tenant", "campaign", "alias"],
                name="unique_alias_per_campaign",
            ),
        ]

    def __str__(self):
        return self.alias


class AIGeneration(TimeStampedModel):
    class Mode(models.TextChoices):
        COMPOSE = "compose", "Compose"
        REVIEW = "review", "Review"
        REFINE = "refine", "Refine"
        TRANSLATE = "translate", "Translate"
        SUMMARIZE = "summarize", "Summarize"

    class Status(models.TextChoices):
        SUCCEEDED = "succeeded", "Succeeded"
        FALLBACK = "fallback", "Fallback"
        FAILED = "failed", "Failed"
        BLOCKED = "blocked", "Blocked"

    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="ai_generations"
    )
    correspondence = models.ForeignKey(
        Correspondence,
        on_delete=models.CASCADE,
        related_name="ai_generations",
        null=True,
        blank=True,
    )
    mode = models.CharField(max_length=20, choices=Mode.choices)
    provider = models.CharField(max_length=40, default="null")
    model_name = models.CharField(max_length=120, blank=True)
    prompt_hash = models.CharField(max_length=64, blank=True)
    context_hash = models.CharField(max_length=64, blank=True)
    context = models.JSONField(default=dict, blank=True)
    output_text = models.TextField(blank=True)
    output_json = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.SUCCEEDED
    )
    error = models.TextField(blank=True)
    tokens_in = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    cost = models.DecimalField(max_digits=12, decimal_places=6, default=0)

    class Meta(BaseModel.Meta):
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.mode} {self.status}"


class AIReview(TimeStampedModel):
    class Verdict(models.TextChoices):
        PASS = "pass", "Pass"
        WARN = "warn", "Warn"
        FAIL = "fail", "Fail"

    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="ai_reviews"
    )
    correspondence_version = models.ForeignKey(
        CorrespondenceVersion,
        on_delete=models.CASCADE,
        related_name="ai_reviews",
    )
    generation = models.ForeignKey(
        AIGeneration,
        on_delete=models.CASCADE,
        related_name="reviews",
        null=True,
        blank=True,
    )
    verdict = models.CharField(
        max_length=10, choices=Verdict.choices, default=Verdict.PASS
    )
    issues = models.JSONField(default=list, blank=True)
    suggested_edits = models.JSONField(default=list, blank=True)
    policy_flags = models.JSONField(default=list, blank=True)
    reviewer_type = models.CharField(max_length=20, default="ai")
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.verdict} for version {self.correspondence_version_id}"


class AIFeedback(TimeStampedModel):
    generation = models.ForeignKey(
        AIGeneration, on_delete=models.CASCADE, related_name="feedback"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE
    )
    accepted = models.BooleanField(default=False)
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    edited_text = models.TextField(blank=True)
    reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]


class AIUsageDaily(models.Model):
    tenant = models.ForeignKey(
        "identity.Tenant", on_delete=models.CASCADE, related_name="ai_usage"
    )
    usage_date = models.DateField()
    mode = models.CharField(max_length=20, choices=AIGeneration.Mode.choices)
    provider = models.CharField(max_length=40)
    model_name = models.CharField(max_length=120)
    requests = models.PositiveIntegerField(default=0)
    tokens_in = models.PositiveBigIntegerField(default=0)
    tokens_out = models.PositiveBigIntegerField(default=0)
    cost = models.DecimalField(max_digits=14, decimal_places=6, default=0)

    class Meta:
        ordering = ["-usage_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "usage_date", "mode", "provider", "model_name"],
                name="unique_ai_usage_day",
            )
        ]

    def __str__(self):
        return f"{self.usage_date} {self.mode} {self.provider}/{self.model_name}"


class CorrespondenceEvent(TimeStampedModel):
    correspondence = models.ForeignKey(
        Correspondence, on_delete=models.CASCADE, related_name="events"
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    action = models.CharField(max_length=60)
    note = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.correspondence_id}: {self.action}"
