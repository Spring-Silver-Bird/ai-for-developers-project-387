"""Single owner Django account provisioned from environment (ADR-0009)."""

from django.conf import settings
from django.contrib.auth import get_user_model


def ensure_owner_user():
    """Create or update the single owner account from OWNER_USERNAME/OWNER_PASSWORD."""
    user_model = get_user_model()
    username = settings.OWNER_USERNAME
    password = settings.OWNER_PASSWORD
    user, created = user_model.objects.get_or_create(username=username)
    changed = created
    if created:
        user.email = ""
        user.is_staff = False
        user.is_superuser = False
    if created or not user.check_password(password):
        user.set_password(password)
        changed = True
    if changed:
        user.save()
    return user
