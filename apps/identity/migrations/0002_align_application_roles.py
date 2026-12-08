from django.db import migrations

ROLE_NAMES = [
    "system-administrator",
    "requestor",
    "pr-creator",
    "procurement-odm",
    "procurement-specialist",
    "procurement-site-lead",
    "procurement-strategic-lead",
    "stockroom",
    "stockroom-lead",
    "invoice-intake-coordinator",
    "finance",
]


def align_roles(apps, schema_editor):
    Group = apps.get_model("auth", "Group")

    legacy = Group.objects.filter(name="storekeeper").first()
    stockroom = Group.objects.filter(name="stockroom").first()
    if legacy is not None:
        if stockroom is None:
            legacy.name = "stockroom"
            legacy.save(update_fields=["name"])
        else:
            for user in legacy.user_set.all():
                user.groups.add(stockroom)
            legacy.delete()

    for name in ROLE_NAMES:
        Group.objects.get_or_create(name=name)


def unalign_roles(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("identity", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(align_roles, unalign_roles),
    ]
