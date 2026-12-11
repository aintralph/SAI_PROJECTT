from django.db import migrations


def dissolve_pr_creator_and_rename_maintenance(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    UserProfile = apps.get_model("identity", "UserProfile")

    requestor, _ = Group.objects.get_or_create(name="requestor")
    pr_creator = Group.objects.filter(name="pr-creator").first()
    if pr_creator is not None:
        for user in pr_creator.user_set.all():
            user.groups.add(requestor)
        pr_creator.delete()

    UserProfile.objects.filter(department="Maintenance").update(
        department="Requestor"
    )


def reverse_noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("identity", "0002_align_application_roles"),
    ]

    operations = [
        migrations.RunPython(
            dissolve_pr_creator_and_rename_maintenance, reverse_noop
        ),
    ]
