from contextlib import nullcontext
from threading import Lock
from time import sleep

from django.db import IntegrityError, OperationalError, connection, transaction
from django.utils import timezone

from .models import ReferenceCounter

_SQLITE_REF_LOCK = Lock()


def _sqlite_guard():
    return _SQLITE_REF_LOCK if connection.vendor == "sqlite" else nullcontext()


def next_reference(prefix, *, max_attempts=8):
    prefix = (prefix or "").strip().upper()
    if not prefix.isalnum() or not (2 <= len(prefix) <= 10):
        raise ValueError("Reference prefix must be 2-10 alphanumeric characters.")

    year = timezone.now().year
    for attempt in range(max_attempts):
        with _sqlite_guard():
            try:
                with transaction.atomic():
                    counter, created = ReferenceCounter.objects.get_or_create(
                        prefix=prefix,
                        year=year,
                        defaults={"last_value": 1},
                    )
            except IntegrityError:
                sleep(0.01 * (attempt + 1))
                continue
            except OperationalError as error:
                if "locked" not in str(error).lower():
                    raise
                sleep(0.01 * (attempt + 1))
                continue

            if created:
                return f"{prefix}-{year}-{counter.last_value:06d}"

            try:
                with transaction.atomic():
                    counter = ReferenceCounter.objects.select_for_update().get(
                        pk=counter.pk
                    )
                    counter.last_value += 1
                    counter.save(update_fields=["last_value"])
                    return f"{prefix}-{year}-{counter.last_value:06d}"
            except OperationalError:
                sleep(0.01 * (attempt + 1))
                continue

    raise RuntimeError("Unable to allocate a unique reference after retries.")
