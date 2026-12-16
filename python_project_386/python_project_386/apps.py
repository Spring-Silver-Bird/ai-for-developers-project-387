import os
import sys

from django.apps import AppConfig
from django.db import DatabaseError
from django.db.models.signals import post_migrate


def _ensure_owner_after_migrate(sender, **kwargs):
    from .owner_auth import ensure_owner_user

    ensure_owner_user()


def _is_server_process():
    argv = sys.argv
    if any(arg in ("runserver", "runserver_plus") for arg in argv):
        return True
    return os.path.basename(argv[0]) in ("gunicorn", "uvicorn", "daphne")


class CallCalendarConfig(AppConfig):
    name = "python_project_386"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        # This app has no models.py, so Django skips it in emit_post_migrate_signal;
        # subscribe globally (ensure_owner_user is idempotent).
        post_migrate.connect(
            _ensure_owner_after_migrate,
            dispatch_uid="calendar-ensure-owner-account",
        )
        # Provision/update the owner account on server start as well. migrate is
        # covered by post_migrate; other commands (check, pytest) do not touch DB here.
        if not _is_server_process():
            return
        from .owner_auth import ensure_owner_user

        try:
            ensure_owner_user()
        except DatabaseError:
            pass
