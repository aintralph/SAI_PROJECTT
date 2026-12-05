from django.core.management.base import BaseCommand

from operations import ai
from operations.models import AIReview


class Command(BaseCommand):
    help = "Process pending advisory AI reviews with the configured provider."

    def handle(self, *args, **options):
        reviews = AIReview.objects.filter(status=AIReview.Status.PENDING)
        processed = 0
        for review in reviews:
            ai.process_review(review)
            processed += 1
        self.stdout.write(self.style.SUCCESS(f"Processed {processed} AI review(s)."))
