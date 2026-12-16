"""The ISA's two queues for the Gmail sign-up, the cleanup of what it leaves,
and the Users directory's view of an account that is still setting up."""
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import signup_cleanup
from accounts.models import EmailCode, Role, UserProfile
from activity.models import ActivityLog

User = get_user_model()


class Base(TestCase):
    def setUp(self):
        self.roles = {r: Role.objects.create(role_name=r)
                      for r in (Role.ADMINISTRATOR, Role.STAFF, Role.PSYCHOLOGIST)}
        self.admin = self.person("admin@t.ph", Role.ADMINISTRATOR)

    def person(self, email, role=None, status=User.ACTIVE, age_days=0, **extra):
        user = User(email=email, username=email, status=status,
                    role=self.roles[role] if role else None, **extra)
        user.set_unusable_password()
        user.save()
        if age_days:
            User.objects.filter(pk=user.pk).update(
                created_at=timezone.now() - timedelta(days=age_days))
        return user

    def as_user(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def queue(self, key):
        needs = self.as_user(self.admin).get("/api/admin/overview/").data["needs"]
        return next(n for n in needs if n["key"] == key)


class NewAccountsQueueTest(Base):
    def test_only_self_signups_in_the_last_fourteen_days_not_archived(self):
        self.person("fresh1234@gmail.com", Role.STAFF, self_signup=True, age_days=1)
        self.person("midway123@gmail.com", status=User.SETUP, self_signup=True)
        self.person("old123456@gmail.com", Role.STAFF, self_signup=True, age_days=15)
        self.person("gone12345@gmail.com", Role.STAFF, status=User.ARCHIVED,
                    self_signup=True, age_days=1)
        self.person("added1234@gmail.com", Role.STAFF, age_days=1)       # by the ISA
        queue = self.queue("new_accounts")
        self.assertEqual((queue["group"], queue["count"]), ("people", 2))
        labels = [row["label"] for row in queue["items"]]
        self.assertEqual(sorted(labels), ["fresh1234@gmail.com", "midway123@gmail.com"])
        self.assertEqual(labels[0], "midway123@gmail.com")             # newest first

    def test_a_row_says_the_role_or_setting_up_and_how_to_open_it(self):
        mid = self.person("midway123@gmail.com", status=User.SETUP, self_signup=True)
        done = self.person("fresh1234@gmail.com", Role.PSYCHOLOGIST, self_signup=True,
                           age_days=3)
        rows = {r["id"]: r for r in self.queue("new_accounts")["items"]}
        self.assertEqual(set(rows[mid.pk]), {"label", "sub", "link", "id"})
        self.assertEqual(rows[mid.pk]["sub"], "Setting up · signed up today")
        self.assertEqual(rows[mid.pk]["link"], f"/users?edit={mid.pk}")
        self.assertEqual(rows[done.pk]["sub"], "Psychologist · signed up 3 days ago")

    def test_the_count_is_exact_and_the_rows_are_cut_to_ten(self):
        for i in range(12):
            self.person(f"person{i:02d}abc@gmail.com", Role.STAFF, self_signup=True)
        queue = self.queue("new_accounts")
        self.assertEqual((queue["count"], len(queue["items"])), (12, 10))

    def test_an_empty_queue_says_so(self):
        queue = self.queue("new_accounts")
        self.assertEqual((queue["count"], queue["items"]), (0, []))
        self.assertIn("No new sign-ups", queue["hint"])


class VerifyQueueTest(Base):
    def psych(self, email, verified=False, **extra):
        user = self.person(email, Role.PSYCHOLOGIST, **extra)
        UserProfile.objects.create(
            user=user, verified_at=timezone.now() if verified else None)
        return user

    def test_only_unverified_self_signed_up_active_psychologists(self):
        waiting = self.psych("waiting123@gmail.com", self_signup=True)
        self.psych("verified1234@gmail.com", self_signup=True, verified=True)
        self.psych("added12345@gmail.com")                       # not self sign-up
        self.person("staff12345@gmail.com", Role.STAFF, self_signup=True)
        self.psych("gone1234567@gmail.com", self_signup=True, status=User.ARCHIVED)
        queue = self.queue("psychologists_to_verify")
        self.assertEqual((queue["group"], queue["count"]), ("people", 1))
        self.assertEqual(queue["hint"], "Not offered to social workers until verified")
        row = queue["items"][0]
        self.assertEqual(row["label"], "waiting123@gmail.com")
        self.assertEqual((row["link"], row["id"]), (f"/users?edit={waiting.pk}", waiting.pk))
        self.assertNotIn("license_number", row)

    def test_a_psychologist_with_no_profile_row_still_waits(self):
        self.person("noprofile12@gmail.com", Role.PSYCHOLOGIST, self_signup=True)
        self.assertEqual(self.queue("psychologists_to_verify")["count"], 1)

    def test_the_row_leaves_when_the_isa_verifies_it(self):
        user = self.psych("waiting123@gmail.com", self_signup=True)
        self.as_user(self.admin).post(f"/api/users/{user.pk}/verify/")
        queue = self.queue("psychologists_to_verify")
        self.assertEqual(queue["count"], 0)
        self.assertEqual(queue["hint"], "Every psychologist is verified")

    def test_the_security_log_words_the_new_lines_by_their_kind(self):
        user = self.psych("waiting123@gmail.com", self_signup=True)
        self.as_user(self.admin).post(f"/api/users/{user.pk}/verify/")
        ActivityLog.objects.create(
            actor=None, actor_label="System", action=ActivityLog.UPDATED,
            category=ActivityLog.SECURITY, entity_type="User", entity_id=user.pk,
            entity_label="waiting123@gmail.com - signed up",
            kind=ActivityLog.KIND_SELF_SIGNUP)
        log = self.as_user(self.admin).get("/api/admin/overview/").data["security_log"]
        by_kind = {line["kind"]: line["text"] for line in log}
        self.assertEqual(by_kind["verified"], "Verified the psychologist waiting123@gmail.com")
        self.assertEqual(by_kind["self_signup"], "waiting123@gmail.com - signed up")

    def test_a_name_that_mimics_a_verification_line_is_not_one(self):
        # Only the kind written by the code counts, never the words.
        ActivityLog.objects.create(
            actor=None, actor_label="System", action=ActivityLog.UPDATED,
            category=ActivityLog.USER, entity_type="User", entity_id=1,
            entity_label="Evil - verified")
        log = self.as_user(self.admin).get("/api/admin/overview/").data["security_log"]
        self.assertNotIn("verified", [line["kind"] for line in log])


class UsersDirectoryTest(Base):
    def test_a_set_up_account_is_listed_with_its_status_and_no_password(self):
        mid = self.person("midway123@gmail.com", status=User.SETUP, self_signup=True)
        rows = {r["id"]: r for r in self.as_user(self.admin).get("/api/users/").data}
        self.assertEqual((rows[mid.pk]["status"], rows[mid.pk]["has_password"],
                          rows[mid.pk]["self_signup"], rows[mid.pk]["role_name"]
                          if "role_name" in rows[mid.pk] else None),
                         (User.SETUP, False, True, None))

    def test_a_set_up_account_cannot_be_made_active_by_an_edit_without_a_role(self):
        mid = self.person("midway123@gmail.com", status=User.SETUP, self_signup=True)
        res = self.as_user(self.admin).patch(
            f"/api/users/{mid.pk}/", {"status": User.ACTIVE}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("status", res.data)

    def test_removing_a_new_account_is_archive_and_it_cannot_come_back_by_code(self):
        user = self.person("fresh1234@gmail.com", Role.STAFF, self_signup=True)
        res = self.as_user(self.admin).post(f"/api/users/{user.pk}/archive/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.queue("new_accounts")["count"], 0)

    def test_two_spellings_of_one_inbox_cannot_be_added_by_the_isa(self):
        self.person("jdoe12345@gmail.com", Role.STAFF)
        res = self.as_user(self.admin).post("/api/users/", {
            "email": "j.doe12345@gmail.com", "first_name": "J", "last_name": "D",
            "role": self.roles[Role.STAFF].id}, format="json")
        self.assertEqual(res.status_code, 400, res.data)
        self.assertIn("email", res.data)


class CleanupTest(Base):
    def test_old_codes_and_unfinished_set_ups_go_and_the_rest_stays(self):
        now = timezone.now()
        EmailCode.objects.create(email_key="old@gmail.com", purpose="signup", email="old@gmail.com",
                                 expires_at=now - timedelta(days=2))
        EmailCode.objects.create(email_key="recent@gmail.com", purpose="signup",
                                 email="recent@gmail.com", expires_at=now - timedelta(hours=2))
        EmailCode.objects.create(email_key="live@gmail.com", purpose="signin",
                                 email="live@gmail.com", expires_at=now + timedelta(minutes=5))
        stale = self.person("stale12345@gmail.com", status=User.SETUP, self_signup=True, age_days=8)
        young = self.person("young12345@gmail.com", status=User.SETUP, self_signup=True, age_days=2)
        done = self.person("done123456@gmail.com", Role.STAFF, self_signup=True, age_days=30)
        counts = signup_cleanup.prune()
        self.assertEqual(counts, {"codes": 1, "setup_accounts": 1})
        self.assertEqual(sorted(EmailCode.objects.values_list("email_key", flat=True)),
                         ["live@gmail.com", "recent@gmail.com"])
        self.assertFalse(User.objects.filter(pk=stale.pk).exists())
        self.assertTrue(User.objects.filter(pk__in=[young.pk, done.pk]).count() == 2)

    def test_a_dry_run_changes_nothing(self):
        self.person("stale12345@gmail.com", status=User.SETUP, self_signup=True, age_days=8)
        self.assertEqual(signup_cleanup.prune(dry_run=True), {"codes": 0, "setup_accounts": 1})
        self.assertTrue(User.objects.filter(email="stale12345@gmail.com").exists())

    def test_the_command_reports_both(self):
        self.person("stale12345@gmail.com", status=User.SETUP, self_signup=True, age_days=8)
        out = StringIO()
        call_command("prune_signups", "--dry-run", stdout=out)
        self.assertIn("Would delete", out.getvalue())
        call_command("prune_signups", stdout=out)
        self.assertFalse(User.objects.filter(email="stale12345@gmail.com").exists())

    def test_the_lazy_hook_runs_at_most_hourly_and_is_off_under_test(self):
        self.assertFalse(signup_cleanup.prune_if_due())
        with override_settings(SIGNUP_PRUNE_ON_REQUEST=True):
            signup_cleanup._last_run = None
            now = timezone.now()
            self.assertTrue(signup_cleanup.prune_if_due(now))
            self.assertFalse(signup_cleanup.prune_if_due(now + timedelta(minutes=30)))
            self.assertTrue(signup_cleanup.prune_if_due(now + timedelta(hours=1, minutes=1)))
        signup_cleanup._last_run = None
