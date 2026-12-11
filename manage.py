#!/usr/bin/env python
"""Django management entry point for the SAI platform."""

import os
import sys


def main():
    # ``manage.py test`` defaults to the disposable in-memory SQLite profile so
    # a test run never creates/drops databases on the hosted PostgreSQL pooler
    # configured in ``.env``. Pass ``--settings=config.settings.dev`` explicitly
    # when you really want to run the suite against PostgreSQL.
    if sys.argv[1:2] == ["test"]:
        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Django is not installed. Activate the project virtualenv first."
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
