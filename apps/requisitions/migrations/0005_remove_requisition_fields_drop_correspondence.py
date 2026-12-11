from django.db import migrations

DROP_CORRESPONDENCE_TABLES = [
    "DROP TABLE IF EXISTS correspondence_aiusagedaily",
    "DROP TABLE IF EXISTS correspondence_aifeedback",
    "DROP TABLE IF EXISTS correspondence_aireview",
    "DROP TABLE IF EXISTS correspondence_aigeneration",
    "DROP TABLE IF EXISTS correspondence_supplieralias",
    "DROP TABLE IF EXISTS correspondence_correspondencerecipient",
    "DROP TABLE IF EXISTS correspondence_correspondenceevent",
    "DROP TABLE IF EXISTS correspondence_correspondenceversion",
    "DROP TABLE IF EXISTS correspondence_correspondence",
    "DROP TABLE IF EXISTS correspondence_messagetemplate",
]


class Migration(migrations.Migration):
    dependencies = [
        ("requisitions", "0004_requisition_approval_bypassed_requisition_is_urgent_and_more"),
    ]

    operations = [
        migrations.RemoveField(model_name="requisition", name="site"),
        migrations.RemoveField(model_name="requisition", name="department"),
        migrations.RemoveField(model_name="requisition", name="priority"),
        migrations.RunSQL(
            sql=DROP_CORRESPONDENCE_TABLES,
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
