from django import forms
from django.db.models import Value
from django.db.models.functions import Lower, Trim

from .models import Material


def materials_with_same_name(material):
    return Material.objects.alias(group_name=Lower(Trim("name"))).filter(
        tenant_id=material.tenant_id,
        group_name=Lower(Trim(Value(material.name))),
        consolidated_into__isnull=True,
    ).exclude(pk=material.pk)


class MaterialAdminForm(forms.ModelForm):
    archive_matching_materials = forms.BooleanField(
        label="Archive matching non-standard entries",
        help_text="Keep this standard catalog entry and archive other entries with the same name and unit.",
        required=False,
    )

    class Meta:
        model = Material
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.duplicates_to_archive = []
        if self.instance.pk and self.instance.is_non_standard and "is_non_standard" in self.fields:
            self.fields["is_non_standard"].help_text = (
                "Clear this checkbox and save to make this material standard and archive its duplicates."
            )

    def clean(self):
        cleaned = super().clean()
        material = self.instance
        if not material.pk or self.errors:
            return cleaned

        converting = material.is_non_standard and not cleaned["is_non_standard"]
        archiving = not material.is_non_standard and cleaned.get("archive_matching_materials")
        if cleaned["is_non_standard"] and material.archived_duplicates.exists():
            self.add_error("is_non_standard", "This standard material has archived duplicates linked to it.")
        if not (converting or archiving):
            return cleaned

        group = materials_with_same_name(material)
        if converting:
            existing = group.filter(is_non_standard=False, is_active=True).first()
            if existing:
                self.add_error(
                    "is_non_standard",
                    f"{existing.code} is already standard. Open that entry and choose "
                    "Archive matching non-standard entries.",
                )
                return cleaned

        duplicates = list(group.filter(is_non_standard=True).order_by("pk"))
        if not duplicates:
            return cleaned
        if cleaned["name"].strip().lower() != material.name.strip().lower():
            self.add_error("name", "Keep the current name when consolidating this group.")
        if cleaned["is_non_standard"] or not cleaned["is_active"]:
            self.add_error(None, "The catalog material for this group must be active and standard.")
        units = {member.unit.strip().lower() for member in [material, *duplicates]}
        if units != {cleaned["unit"].strip().lower()}:
            self.add_error("unit", "These entries use different units. Review the units before consolidating.")
        self.duplicates_to_archive = duplicates
        return cleaned
