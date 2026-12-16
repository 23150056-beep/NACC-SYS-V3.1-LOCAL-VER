"""Fill in what the Gmail sign-up columns need on rows that already exist.

`email_key` for every account, by the rule in accounts/gmail.py (a frozen copy
here, because a migration must not change meaning when the module does). Two
accounts that already read as one inbox cannot both own the key: the LATER row
keeps a NULL one and is logged, rather than the migration failing on the
people who already have accounts.

Every psychologist who exists now is marked licence-checked, so nothing changes
for them: only a psychologist who signs up on their own after this waits for the
ISA to tick the box.
"""
import logging
import re

from django.db import migrations
from django.utils import timezone

logger = logging.getLogger(__name__)

_LOCAL = re.compile(r"[a-z0-9]{6,30}")


def _key(email):
    text = (email or "").strip().lower()
    if not text:
        return None
    local, at, domain = text.partition("@")
    if at and "@" not in domain and domain in ("gmail.com", "googlemail.com"):
        local = local.split("+", 1)[0].replace(".", "")
        if _LOCAL.fullmatch(local):
            return f"{local}@gmail.com"
    return text


def fill_keys(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    taken = set()
    for pk, email in User.objects.order_by("id").values_list("id", "email"):
        key = _key(email)
        if key is None or key in taken:
            if key is not None:
                logger.warning("accounts.0020: user %s shares an inbox with an "
                               "earlier account; its email_key stays empty", pk)
            continue
        taken.add(key)
        User.objects.filter(pk=pk).update(email_key=key)


def check_existing_psychologists(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    UserProfile = apps.get_model("accounts", "UserProfile")
    now = timezone.now()
    for user in User.objects.filter(role__role_name="Psychologist"):
        profile, _ = UserProfile.objects.get_or_create(user=user)
        if profile.license_checked_at is None:
            profile.license_checked_at = now
            profile.save(update_fields=["license_checked_at"])


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0019_gmail_sign_in"),
    ]

    operations = [
        migrations.RunPython(fill_keys, migrations.RunPython.noop),
        migrations.RunPython(check_existing_psychologists, migrations.RunPython.noop),
    ]
