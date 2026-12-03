from django.core.management.base import BaseCommand

from operations.services import expire_reservations


class Command(BaseCommand):
    help = "Expire active stock reservations past their expiry timestamp."

    def handle(self, *args, **options):
        count = expire_reservations()
        self.stdout.write(self.style.SUCCESS(f"Expired {count} reservation(s)."))
