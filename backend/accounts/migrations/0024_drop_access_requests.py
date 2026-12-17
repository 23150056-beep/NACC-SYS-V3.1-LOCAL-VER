"""Delete the access requests left from before Gmail sign-in (16 Dec 2026).

Owner's decision: the Access Requests screen and its approve/decline doors are
gone, so a request still waiting has no way to be answered. A PENDING account
holds no role and no records; deleting it frees its address, and the person
signs up with Gmail like everyone else. Declined (archived) addresses are left
alone and stay blocked.

Runs on every database. Each deletion goes through the ORM so every relation's
`on_delete` applies (the person's profile, codes and so on go with them). An
account that somehow owns something protected is skipped and printed, never
allowed to fail the deploy. Reverse is a no-op: nothing here can be restored.
"""
from django.db import migrations, transaction
from django.db.models.deletion import ProtectedError, RestrictedError


def _drop(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    pending = list(User.objects.filter(status="pending").order_by("id"))
    removed = 0
    for user in pending:
        label = f"#{user.pk}"
        try:
            with transaction.atomic():
                user.delete()
        except (ProtectedError, RestrictedError):
            print(f"access requests: account {label} owns protected rows, left in place")
            continue
        removed += 1
    if removed:
        apps.get_model("activity", "ActivityLog").objects.create(
            actor=None, actor_label="System", action="removed", category="security",
            entity_type="User",
            entity_label=(f"Removed {removed} access request"
                          f"{'' if removed == 1 else 's'} left from before Gmail sign-in"))
    print(f"access requests: removed {removed} of {len(pending)} pending accounts")


class Migration(migrations.Migration):
    # The latest migration of every app with a relation to User, as 0023 does,
    # so the historical models carry every relation the deletes must follow.
    dependencies = [
        ("accounts", "0023_demo_account_reset"),
        ("admin", "0003_logentry_add_action_flag_choices"),
        ("activity", "0010_transferred_action"),
        ("assistant", "0008_record_polish_job"),
        ("children", "0037_merge_case_study_drop_and_renames"),
        ("clinical", "0015_backfill_step_times"),
        ("scheduling", "0009_fold_one_offs_into_weekday"),
    ]
    operations = [migrations.RunPython(_drop, migrations.RunPython.noop)]
