"""accounts 0024: access requests left from before Gmail sign-in are deleted."""
import importlib
from io import StringIO
from unittest.mock import patch

from django.apps import apps
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from accounts.models import EmailVerification, Role, User, UserProfile
from activity.models import ActivityLog

migration = importlib.import_module("accounts.migrations.0024_drop_access_requests")


def run():
    with patch("sys.stdout", new_callable=StringIO) as out:
        migration._drop(apps, None)
    return out.getvalue()


class DropAccessRequestsTests(TestCase):
    def setUp(self):
        staff = Role.objects.get_or_create(role_name=Role.STAFF)[0]
        make = User.objects.create_user
        self.pending = make(email="p1@t.ph", username="p1@t.ph", password="x12345678",
                            status=User.PENDING, requested_role=staff)
        self.other_pending = make(email="p2@t.ph", username="p2@t.ph", password="x12345678",
                                  status=User.PENDING, google_sub="sub-p2")
        self.active = make(email="a@t.ph", username="a@t.ph", password="x12345678", role=staff)
        self.setup = make(email="s@t.ph", username="s@t.ph", password="x12345678",
                          status=User.SETUP)
        self.archived = make(email="d@t.ph", username="d@t.ph", password="x12345678",
                             status=User.ARCHIVED)
        # Rows that belong to a pending account go with it.
        UserProfile.objects.get_or_create(user=self.pending)
        EmailVerification.objects.create(user=self.pending, code="123456")

    def test_pending_accounts_and_their_rows_are_deleted(self):
        run()
        self.assertEqual({"a@t.ph", "s@t.ph", "d@t.ph"},
                         set(User.objects.values_list("email", flat=True)))
        self.assertFalse(UserProfile.objects.filter(user_id=self.pending.pk).exists())
        self.assertFalse(EmailVerification.objects.filter(user_id=self.pending.pk).exists())

    def test_active_setup_and_archived_accounts_are_untouched(self):
        run()
        for user, status in ((self.active, User.ACTIVE), (self.setup, User.SETUP),
                             (self.archived, User.ARCHIVED)):
            user.refresh_from_db()
            self.assertEqual(status, user.status)
        self.assertIsNotNone(self.active.role_id)

    def test_one_line_is_written_with_the_count(self):
        before = ActivityLog.objects.count()
        out = run()
        self.assertEqual(before + 1, ActivityLog.objects.count())
        line = ActivityLog.objects.latest("id")
        self.assertEqual("Removed 2 access requests left from before Gmail sign-in",
                         line.entity_label)
        self.assertEqual((ActivityLog.SECURITY, None, ""), (line.category, line.actor_id, line.kind))
        self.assertIn("removed 2 of 2", out)

    def test_the_security_log_reads_the_line_as_written(self):
        from rest_framework.test import APIClient
        run()
        admin = User.objects.create_user(
            email="isa@t.ph", username="isa@t.ph", password="x12345678",
            role=Role.objects.get_or_create(role_name=Role.ADMINISTRATOR)[0])
        client = APIClient()
        client.force_authenticate(admin)
        log = client.get("/api/admin/overview/").json()["security_log"]
        texts = [e["text"] for e in log]
        self.assertIn("Removed 2 access requests left from before Gmail sign-in", texts)

    def test_nothing_pending_writes_nothing(self):
        User.objects.filter(status=User.PENDING).delete()
        before = ActivityLog.objects.count()
        run()
        self.assertEqual(before, ActivityLog.objects.count())

    def test_a_protected_account_is_skipped_and_never_fails_the_run(self):
        real = type(self.pending).delete

        def refuse_for_first(user, *a, **kw):
            if user.pk == self.pending.pk:
                raise ProtectedError("protected", [user])
            return real(user, *a, **kw)

        historical = apps.get_model("accounts", "User")
        with patch.object(historical, "delete", refuse_for_first):
            out = run()
        self.assertTrue(User.objects.filter(pk=self.pending.pk).exists())
        self.assertFalse(User.objects.filter(pk=self.other_pending.pk).exists())
        self.assertIn(f"#{self.pending.pk}", out)
        self.assertEqual("Removed 1 access request left from before Gmail sign-in",
                         ActivityLog.objects.latest("id").entity_label)

    def test_running_it_twice_is_harmless(self):
        run()
        run()
        self.assertEqual(3, User.objects.count())
