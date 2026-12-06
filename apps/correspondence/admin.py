from django.contrib import admin

from .models import (
    AIFeedback,
    AIGeneration,
    AIReview,
    AIUsageDaily,
    Correspondence,
    CorrespondenceEvent,
    CorrespondenceRecipient,
    CorrespondenceVersion,
    MessageTemplate,
    SupplierAlias,
)


class CorrespondenceVersionInline(admin.TabularInline):
    model = CorrespondenceVersion
    extra = 0
    readonly_fields = ("version_no", "subject", "body", "source", "created_by")


class RecipientInline(admin.TabularInline):
    model = CorrespondenceRecipient
    extra = 0


@admin.register(Correspondence)
class CorrespondenceAdmin(admin.ModelAdmin):
    list_display = ("subject", "entity_type", "entity_id", "status", "tenant")
    list_filter = ("status", "channel", "tenant")
    search_fields = ("subject", "body", "entity_id")
    inlines = [RecipientInline, CorrespondenceVersionInline]
    readonly_fields = ("public_id", "sent_at", "external_message_id")


@admin.register(MessageTemplate)
class MessageTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "key", "tenant", "channel", "requires_approval")
    list_filter = ("tenant", "channel", "requires_approval")
    search_fields = ("name", "key")


@admin.register(SupplierAlias)
class SupplierAliasAdmin(admin.ModelAdmin):
    list_display = ("alias", "supplier", "campaign", "tenant")
    list_filter = ("tenant", "campaign")
    search_fields = ("alias", "supplier__name")


@admin.register(AIGeneration)
class AIGenerationAdmin(admin.ModelAdmin):
    list_display = ("mode", "status", "provider", "model_name", "created_at")
    list_filter = ("mode", "status", "provider")
    readonly_fields = [field.name for field in AIGeneration._meta.fields]


@admin.register(AIReview)
class AIReviewAdmin(admin.ModelAdmin):
    list_display = ("verdict", "reviewer_type", "created_at")
    list_filter = ("verdict", "reviewer_type")
    readonly_fields = [field.name for field in AIReview._meta.fields]


@admin.register(AIFeedback)
class AIFeedbackAdmin(admin.ModelAdmin):
    list_display = ("generation", "user", "accepted", "rating", "created_at")
    list_filter = ("accepted", "rating")


@admin.register(AIUsageDaily)
class AIUsageDailyAdmin(admin.ModelAdmin):
    list_display = (
        "usage_date",
        "mode",
        "provider",
        "model_name",
        "requests",
        "tokens_in",
        "tokens_out",
        "cost",
        "tenant",
    )
    list_filter = ("mode", "provider", "tenant")
    date_hierarchy = "usage_date"


@admin.register(CorrespondenceEvent)
class CorrespondenceEventAdmin(admin.ModelAdmin):
    list_display = ("correspondence", "action", "actor", "created_at")
    list_filter = ("action",)
    readonly_fields = ("correspondence", "actor", "action", "note", "metadata")
