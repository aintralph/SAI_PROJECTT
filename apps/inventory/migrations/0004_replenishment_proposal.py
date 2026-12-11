from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0003_issuerequest_dispute_evidence_and_more"),
        ("requisitions", "0006_requisition_evidence_reference"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="replenishmentrequest",
            name="assigned_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="replenishmentrequest",
            name="assigned_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="replenishments_assigned",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="replenishmentrequest",
            name="assigned_requestor",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="assigned_replenishments",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="replenishmentrequest",
            name="assignment_context",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="replenishmentrequest",
            name="is_lead_proposal",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="replenishmentrequest",
            name="is_urgent",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="replenishmentrequest",
            name="needed_by",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="replenishmentrequest",
            name="site_verification",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="replenishmentrequest",
            name="stock_balance",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="replenishment_requests",
                to="inventory.stockbalance",
            ),
        ),
        migrations.AddField(
            model_name="replenishmentrequest",
            name="stock_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AlterField(
            model_name="replenishmentrequest",
            name="status",
            field=models.CharField(
                choices=[
                    ("pending", "Pending Stockroom Lead"),
                    ("approved", "Approved"),
                    ("held", "Held"),
                    ("rejected", "Rejected"),
                    ("draft_ready", "Awaiting Requestor verification"),
                    ("converted", "Converted to requisition"),
                ],
                db_index=True,
                default="pending",
                max_length=20,
            ),
        ),
        migrations.AddConstraint(
            model_name="replenishmentrequest",
            constraint=models.UniqueConstraint(
                condition=models.Q(("status__in", ["pending", "approved", "held", "draft_ready"])),
                fields=("stock_balance",),
                name="unique_open_replenishment_balance",
            ),
        ),
        migrations.AddConstraint(
            model_name="replenishmentrequest",
            constraint=models.UniqueConstraint(
                condition=models.Q(("requisition__isnull", False), ("stock_balance__isnull", False)),
                fields=("requisition",),
                name="unique_replenishment_pr_handoff",
            ),
        ),
    ]
