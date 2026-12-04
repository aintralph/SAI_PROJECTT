from django.apps import AppConfig
from django.db.models.signals import post_migrate


class OperationsConfig(AppConfig):
    name = 'operations'

    def ready(self):
        from .db_security import harden_public_schema

        post_migrate.connect(harden_public_schema, sender=self)
