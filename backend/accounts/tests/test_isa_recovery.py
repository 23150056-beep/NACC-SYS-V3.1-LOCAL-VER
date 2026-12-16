"""The server recovery key (accounts/isa_recovery.py).

The ISA signs in with a password only and only one Administrator can be
active, so a forgotten password had no way back. A value in
ISA_RECOVERY_PASSWORD, applied once at start-up or by `manage.py recover_isa`,
is the way.
"""
import io
import os
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from accounts import isa_recovery
from accounts.models import IsaRecoveryUse, Role, User
from activity.models import ActivityLog

KEY = "temporary-key-2026"
OLD = "old-password-123"


def run(password=KEY, email=None):
    """Run recover_from_env with the variables set; returns (changed, lines)."""
    env = {isa_recovery.PASSWORD_VAR: password}
    if email is not None:
        env[isa_recovery.EMAIL_VAR] = email
    lines = []
    with mock.patch.dict(os.environ, env):
        changed = isa_recovery.recover_from_env(lines.append)
    return changed, lines


class RecoveryCase(TestCase):
    def setUp(self):
        self.admin_role = Role.objects.create(role_name=Role.ADMINISTRATOR)
        self.staff_role = Role.objects.create(role_name=Role.STAFF)
        os.environ.pop(isa_recovery.PASSWORD_VAR, None)
        os.environ.pop(isa_recovery.EMAIL_VAR, None)
        self.isa = self.person("isa@gmail.com", self.admin_role)

    def person(self, email, role, **extra):
        return User.objects.create_user(
            email=email, username=email, password=OLD, first_name="Ada", last_name="Admin",
            role=role, **extra)

    def sign_in(self, email, password):
        return APIClient().post("/api/auth/login/", {"email": email, "password": password},
                                format="json")


class WhenItRunsTest(RecoveryCase):
    def test_unset_does_nothing_and_says_nothing(self):
        lines = []
        self.assertFalse(isa_recovery.recover_from_env(lines.append))
        self.assertEqual(lines, [])
        self.assertEqual(IsaRecoveryUse.objects.count(), 0)
        self.isa.refresh_from_db()
        self.assertTrue(self.isa.check_password(OLD))

    def test_empty_is_unset(self):
        self.assertEqual(run("")[1], [])

    def test_a_short_value_is_refused_and_changes_nothing(self):
        changed, lines = run("elevenchars")
        self.assertFalse(changed)
        self.assertIn("at least 12", lines[0])
        self.assertEqual(IsaRecoveryUse.objects.count(), 0)
        self.isa.refresh_from_db()
        self.assertTrue(self.isa.check_password(OLD))
        self.assertFalse(self.isa.must_change_password)

    def test_spaces_at_either_end_are_refused_and_burn_nothing(self):
        for value in (" " * 12, KEY + " ", " " + KEY, KEY + "\n"):
            changed, lines = run(value)
            self.assertFalse(changed)
            self.assertIn("no spaces at either end", lines[0])
            self.assertEqual(IsaRecoveryUse.objects.count(), 0)
            self.isa.refresh_from_db()
            self.assertTrue(self.isa.check_password(OLD))
            self.assertFalse(self.isa.must_change_password)

    def test_twelve_characters_is_enough(self):
        self.assertTrue(run("twelve-chars")[0])


class WhatItDoesTest(RecoveryCase):
    def test_it_resets_the_active_administrator(self):
        before = self.sign_in("isa@gmail.com", OLD).data
        changed, lines = run()
        self.assertTrue(changed)
        self.isa.refresh_from_db()
        self.assertTrue(self.isa.check_password(KEY))
        self.assertFalse(self.isa.check_password(OLD))
        self.assertTrue(self.isa.must_change_password)
        self.assertEqual(self.sign_in("isa@gmail.com", OLD).status_code, 401)
        self.assertEqual(self.sign_in("isa@gmail.com", KEY).status_code, 200)
        # An old session is refused: its pwd claim no longer matches.
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer " + before["access"])
        self.assertEqual(client.get("/api/users/").status_code, 401)
        refreshed = APIClient().post("/api/auth/refresh/", {"refresh": before["refresh"]},
                                     format="json")
        self.assertEqual(refreshed.status_code, 401)

    def test_the_gate_holds_until_a_new_password_is_chosen(self):
        run()
        tokens = self.sign_in("isa@gmail.com", KEY).data
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer " + tokens["access"])
        response = client.get("/api/users/")
        self.assertEqual(response.status_code, 401)
        self.assertIn("must change your password", str(response.data["detail"]))

    def test_it_records_the_use_without_the_value(self):
        run()
        use = IsaRecoveryUse.objects.get()
        self.assertEqual(use.user, self.isa)
        self.assertNotIn(KEY, use.digest)
        self.assertEqual(len(use.digest), 64)

    def test_the_log_line_has_its_kind_and_the_output_never_holds_the_password(self):
        _changed, lines = run()
        row = ActivityLog.objects.get(kind=ActivityLog.KIND_RECOVERY)
        self.assertEqual(row.category, ActivityLog.SECURITY)
        self.assertIsNone(row.actor)
        self.assertEqual(row.entity_label, "Administrator password reset with the server recovery key")
        self.assertEqual(lines, ["==> ISA recovery: password reset for i***@gmail.com"])
        self.assertNotIn(KEY, " ".join(lines))
        self.assertNotIn("isa@gmail.com", " ".join(lines))
        self.assertNotIn(KEY, row.entity_label)

    def test_the_same_value_twice_does_nothing_even_after_a_new_password(self):
        run()
        self.isa.refresh_from_db()
        self.isa.set_password("chosen-by-the-isa-1")
        self.isa.must_change_password = False
        self.isa.save()
        changed, lines = run()
        self.assertFalse(changed)
        self.assertIn("already used", lines[0])
        self.isa.refresh_from_db()
        self.assertTrue(self.isa.check_password("chosen-by-the-isa-1"))
        self.assertFalse(self.isa.must_change_password)
        self.assertEqual(IsaRecoveryUse.objects.count(), 1)
        self.assertEqual(ActivityLog.objects.filter(kind=ActivityLog.KIND_RECOVERY).count(), 1)

    def test_a_different_value_works_again(self):
        run()
        self.assertTrue(run("another-temporary-key")[0])
        self.assertEqual(IsaRecoveryUse.objects.count(), 2)
        self.isa.refresh_from_db()
        self.assertTrue(self.isa.check_password("another-temporary-key"))

    def test_dry_run_changes_nothing(self):
        lines = []
        with mock.patch.dict(os.environ, {isa_recovery.PASSWORD_VAR: KEY}):
            self.assertFalse(isa_recovery.recover_from_env(lines.append, dry_run=True))
        self.assertIn("would reset", lines[0])
        self.assertEqual(IsaRecoveryUse.objects.count(), 0)
        self.isa.refresh_from_db()
        self.assertTrue(self.isa.check_password(OLD))

    def test_the_command_reads_the_same_variables(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {isa_recovery.PASSWORD_VAR: KEY}):
            call_command("recover_isa", stdout=out)
        self.assertIn("password reset for i***@gmail.com", out.getvalue())
        self.assertNotIn(KEY, out.getvalue())
        self.isa.refresh_from_db()
        self.assertTrue(self.isa.check_password(KEY))

    def test_the_command_says_so_when_nothing_is_set(self):
        out = io.StringIO()
        call_command("recover_isa", stdout=out)
        self.assertIn("not set", out.getvalue())


class WhoItIsForTest(RecoveryCase):
    def test_no_active_administrator_and_no_email_is_refused(self):
        User.objects.filter(pk=self.isa.pk).update(status=User.ARCHIVED, is_active=False)
        changed, lines = run()
        self.assertFalse(changed)
        self.assertIn("ISA_RECOVERY_EMAIL", lines[0])
        self.assertEqual(IsaRecoveryUse.objects.count(), 0)

    def test_an_email_brings_back_that_administrator(self):
        User.objects.filter(pk=self.isa.pk).update(status=User.ARCHIVED, is_active=False)
        changed, _lines = run(email="ISA@gmail.com")
        self.assertTrue(changed)
        self.isa.refresh_from_db()
        self.assertEqual(self.isa.status, User.ACTIVE)
        self.assertTrue(self.isa.is_active)
        self.assertTrue(self.isa.check_password(KEY))
        self.assertEqual(self.sign_in("isa@gmail.com", KEY).status_code, 200)

    def test_two_active_administrators_without_an_email_are_refused(self):
        second = self.person("second@gmail.com", self.admin_role)
        changed, lines = run()
        self.assertFalse(changed)
        self.assertIn("more than one", lines[0])
        for user in (self.isa, second):
            user.refresh_from_db()
            self.assertTrue(user.check_password(OLD))

    def test_an_email_chooses_between_two(self):
        # Two active administrators is not a state the product makes, but the
        # rule must still be exact when it meets one.
        second = self.person("second@gmail.com", self.admin_role)
        self.assertTrue(run(email="second@gmail.com")[0])
        second.refresh_from_db()
        self.isa.refresh_from_db()
        self.assertTrue(second.check_password(KEY))
        self.assertTrue(self.isa.check_password(OLD))

    def test_an_email_that_names_a_non_administrator_is_refused(self):
        staff = self.person("staff@gmail.com", self.staff_role)
        changed, lines = run(email="staff@gmail.com")
        self.assertFalse(changed)
        self.assertIn("does not name an Administrator", lines[0])
        staff.refresh_from_db()
        self.assertTrue(staff.check_password(OLD))
        self.isa.refresh_from_db()
        self.assertTrue(self.isa.check_password(OLD))

    def test_an_email_naming_an_archived_admin_while_another_is_active_is_refused(self):
        old = self.person("old@gmail.com", self.admin_role)
        User.objects.filter(pk=old.pk).update(status=User.ARCHIVED, is_active=False)
        changed, _lines = run(email="old@gmail.com")
        self.assertFalse(changed)
        old.refresh_from_db()
        self.assertEqual(old.status, User.ARCHIVED)


class NeverFailsBootTest(RecoveryCase):
    def test_an_exception_does_not_escape_recover_from_env(self):
        with mock.patch("accounts.isa_recovery._target", side_effect=RuntimeError("boom")):
            changed, lines = run()
        self.assertFalse(changed)
        self.assertIn("could not run", lines[0])
        self.assertNotIn(KEY, lines[0])

    def test_an_exception_does_not_escape_boot_tasks(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {isa_recovery.PASSWORD_VAR: KEY}), \
                mock.patch("accounts.management.commands.boot_tasks.call_command"), \
                mock.patch("accounts.isa_recovery._recover", side_effect=RuntimeError("boom")), \
                mock.patch("builtins.print") as printed:
            call_command("boot_tasks", stdout=out)
        said = " ".join(str(c.args[0]) for c in printed.call_args_list)
        self.assertIn("==> ISA recovery", said)
        self.assertIn("could not run", said)

    def test_boot_tasks_runs_it_last(self):
        with mock.patch.dict(os.environ, {isa_recovery.PASSWORD_VAR: KEY}), \
                mock.patch("accounts.management.commands.boot_tasks.call_command"), \
                mock.patch("builtins.print") as printed:
            call_command("boot_tasks")
        said = [str(c.args[0]) for c in printed.call_args_list]
        self.assertTrue(said[-1].startswith("==> ISA recovery: password reset for"))
        self.assertEqual(said[-2], "==> ISA recovery")
        self.isa.refresh_from_db()
        self.assertTrue(self.isa.check_password(KEY))


class ConsoleFlagTest(RecoveryCase):
    def overview(self):
        client = APIClient()
        client.force_authenticate(self.isa)
        response = client.get("/api/admin/overview/")
        self.assertEqual(response.status_code, 200)
        return response.data

    def test_the_flag_follows_the_variable_and_never_carries_the_value(self):
        self.assertIs(self.overview()["recovery_key_set"], False)
        with mock.patch.dict(os.environ, {isa_recovery.PASSWORD_VAR: KEY}):
            data = self.overview()
        self.assertIs(data["recovery_key_set"], True)
        self.assertNotIn(KEY, str(data))

    def test_the_security_log_words_the_line_by_its_kind(self):
        run()
        entry = next(e for e in self.overview()["security_log"] if e["kind"] == "recovery")
        self.assertEqual(entry["text"], isa_recovery.LABEL)

    def test_a_look_alike_line_without_the_kind_is_not_read_as_one(self):
        ActivityLog.objects.create(
            actor_label="System", action=ActivityLog.UPDATED, category=ActivityLog.SECURITY,
            entity_type="User", entity_label=isa_recovery.LABEL)
        kinds = [e["kind"] for e in self.overview()["security_log"]]
        self.assertNotIn("recovery", kinds)
