"""One-shot: clear every account but the ISA from the hosted DEMO (16 Dec 2026).

Owner's request, so the new Gmail sign-up can be tried there with fresh
addresses. The demo has no shell, and `entrypoint.sh` migrates on every boot,
so this runs once, inside the demo's next deploy.

It does nothing anywhere else. Render sets RENDER_SERVICE_NAME on each service;
only `nacc-v3-demo-api` passes. Elsewhere (the live API, a laptop, the test
suite) the migration is recorded as applied and changes nothing - one-shot by
design. It also does nothing when no Administrator exists, so a deployment is
never left with nobody who can sign in.

Everybody but the Administrator goes: staff, psychologists and the RACC
Officer alike, whatever their status (active, pending, setting up, archived).
Children and clinical records survive. Every relation to the user model is
found from the historical models, so a field added later by an earlier
migration is not missed. See the three sets below for what happens to each.
"""
import os

from django.db import migrations, transaction
from django.db.models import PROTECT

DEMO_SERVICE = "nacc-v3-demo-api"

# Rows that only make sense for the person they belong to: deleted with them.
DELETE_ROWS = {
    "admin.logentry.user",
    "accounts.userprofile.user",
    "accounts.phoneverification.user",
    "accounts.emailverification.user",
    "accounts.emailoptout.user",
    "accounts.emailsendrecord.actor",
    "accounts.emailsendrecord.recipient",
    "children.custodiancontactcheck.requested_by",
    "children.assignmentrequest.psychologist",
    "scheduling.availabilityblock.psychologist",
    "scheduling.unavailability.psychologist",
    "scheduling.sessionreminder.psychologist",
    "scheduling.calendarinvite.attendee",
}

# Records that must survive and cannot be left without a person: moved to the
# first Administrator. Everything in `clinical` follows the
# same rule (authorship stays on a real account), see REPOINT_APPS.
REPOINT_ROWS = {
    "scheduling.appointment.psychologist",
}
REPOINT_APPS = {"clinical"}


def _reset(apps, schema_editor):
    if os.environ.get("RENDER_SERVICE_NAME") != DEMO_SERVICE:
        return

    User = apps.get_model("accounts", "User")
    admins = User.objects.filter(
        role__role_name="Administrator", status="active").order_by("id")
    admin = admins.first()
    if admin is None:
        print("demo account reset: no Administrator found, nothing removed")
        return

    removed = list(
        User.objects.exclude(role__role_name="Administrator").values_list("id", flat=True))
    if not removed:
        print("demo account reset: no accounts to remove")
        return

    with transaction.atomic():
        relations = []
        for model in apps.get_models():
            for f in model._meta.get_fields():
                if (f.many_to_one or f.one_to_one) and not f.auto_created \
                        and f.related_model is User:
                    relations.append((model, f))

        counts = {"deleted": 0, "repointed": 0, "nulled": 0}
        # Deletes first, so nothing is repointed or nulled only to be dropped.
        for model, f in relations:
            if f"{model._meta.label_lower}.{f.name}" in DELETE_ROWS:
                n, _ = model.objects.filter(**{f"{f.name}__in": removed}).delete()
                counts["deleted"] += n
        for model, f in relations:
            key = f"{model._meta.label_lower}.{f.name}"
            if key in DELETE_ROWS:
                continue
            rows = model.objects.filter(**{f"{f.name}__in": removed})
            protected = f.remote_field.on_delete is PROTECT
            if key in REPOINT_ROWS or model._meta.app_label in REPOINT_APPS or (
                    not f.null and protected):
                counts["repointed"] += rows.update(**{f.name: admin})
            elif f.null:
                counts["nulled"] += rows.update(**{f.name: None})
            else:
                # A required link nobody listed: it would have been cascaded.
                n, _ = rows.delete()
                counts["deleted"] += n

        User.objects.filter(id__in=removed).delete()

        apps.get_model("activity", "ActivityLog").objects.create(
            actor=None, actor_label="System", action="removed", category="security",
            entity_type="User",
            entity_label=f"Demo reset: removed {len(removed)} accounts (all except the ISA)")

    print(f"demo account reset: removed {len(removed)} accounts, kept "
          f"{admins.count()} administrator(s); rows deleted {counts['deleted']}, "
          f"repointed {counts['repointed']}, cleared {counts['nulled']}")


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0022_gmail_backfills"),
        ("admin", "0003_logentry_add_action_flag_choices"),
        ("activity", "0010_transferred_action"),
        ("assistant", "0008_record_polish_job"),
        ("children", "0037_merge_case_study_drop_and_renames"),
        ("clinical", "0015_backfill_step_times"),
        ("scheduling", "0009_fold_one_offs_into_weekday"),
    ]
    operations = [migrations.RunPython(_reset, migrations.RunPython.noop)]
