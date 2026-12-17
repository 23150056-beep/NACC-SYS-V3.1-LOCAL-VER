"""One door: /api/auth/code/request/ and /verify/ also sign a new Gmail
address up (docs/superpowers/specs/2026-12-17-one-door-sign-in-design.md)."""
from unittest import mock

from django.test import override_settings

from accounts import code_views
from accounts.models import EmailCode, Role, User
from accounts.tests.test_code_sign_in import ADDRESS, KEY, Base
from activity.models import ActivityLog


class OneDoorRequestTest(Base):
    def test_new_gmail_is_mailed_a_signup_code_and_answer_matches_an_existing_one(self):
        self.person("staff1234@gmail.com", Role.STAFF)
        existing = self.request_code("staff1234@gmail.com")
        fresh = self.request_code(ADDRESS)
        self.assertEqual((fresh.status_code, fresh.data), (existing.status_code, existing.data))
        self.assertEqual(fresh.data, {"detail": code_views.CODE_SENT})
        self.assertEqual([(m[0], m[2]) for m in self.mail.sent],
                         [("staff1234@gmail.com", "signin"), (ADDRESS, "signup")])

    def test_no_mail_for_archived_admin_pending_or_non_gmail(self):
        self.person("gone12345@gmail.com", Role.STAFF, status=User.ARCHIVED)
        self.person("admin1234@gmail.com", Role.ADMINISTRATOR)
        self.person("wait12345@gmail.com", status=User.PENDING)
        answers = set()
        for email in ("gone12345@gmail.com", "admin1234@gmail.com",
                      "wait12345@gmail.com", "nobody@yahoo.com"):
            res = self.request_code(email)
            answers.add(repr((res.status_code, res.data)))
        self.assertEqual(len(answers), 1)
        self.assertEqual(self.mail.sent, [])

    def test_non_gmail_no_account_logs_why(self):
        with self.assertLogs("accounts.code_views", "INFO") as logs:
            self.request_code("nobody@yahoo.com")
        self.assertTrue(any("not a Gmail address" in m for m in logs.output))

    def test_queue_full_mails_nothing_and_logs(self):
        with override_settings(SIGNUP_MAX_PENDING=0):
            with self.assertLogs("accounts.code_views", "INFO") as logs:
                res = self.request_code(ADDRESS)
        self.assertEqual((res.status_code, res.data), (202, {"detail": code_views.CODE_SENT}))
        self.assertEqual(self.mail.sent, [])
        self.assertTrue(any("queue is full" in m for m in logs.output))

    def test_existing_but_unusable_account_logs_why(self):
        self.person("gone12345@gmail.com", Role.STAFF, status=User.ARCHIVED)
        with self.assertLogs("accounts.code_views", "INFO") as logs:
            self.request_code("gone12345@gmail.com")
        self.assertTrue(any("cannot sign in by code" in m for m in logs.output))


class OneDoorVerifyTest(Base):
    def test_new_address_end_to_end(self):
        self.request_code()
        res = self.verify(self.mail.last_code)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["state"], "setup_required")
        self.assertEqual(res.data["email"], ADDRESS)
        self.assertNotIn("access", res.data)
        user = User.objects.get(email_key=KEY)
        self.assertEqual(user.status, User.SETUP)
        self.assertTrue(user.self_signup and user.email_verified)
        self.assertFalse(user.has_usable_password())
        self.assertTrue(ActivityLog.objects.filter(
            kind=ActivityLog.KIND_SELF_SIGNUP, entity_id=user.pk).exists())
        done = self.setup(res.data["setup_ticket"])
        self.assertEqual(done.status_code, 200)
        self.assertIn("access", done.data)
        user.refresh_from_db()
        self.assertEqual(user.status, User.ACTIVE)

    def test_wrong_code_for_new_address_is_refused_counts_and_locks(self):
        self.request_code()
        with mock.patch("accounts.code_views.register_sign_in_failure") as fail, \
                mock.patch("accounts.code_views.signup_limit.register_confirm_failure") as conf:
            res = self.verify("000000" if self.mail.last_code != "000000" else "111111")
        self.assertEqual(res.status_code, 400)
        fail.assert_called_once()
        conf.assert_called_once()
        self.assertFalse(User.objects.filter(email_key=KEY).exists())
        for _ in range(5):
            self.verify("123456")
        self.assertEqual(self.verify(self.mail.last_code).status_code, 429)

    def test_signup_code_cannot_pass_for_an_archived_or_admin_address(self):
        for email, role, st in (("gone12345@gmail.com", Role.STAFF, User.ARCHIVED),
                                ("admin1234@gmail.com", Role.ADMINISTRATOR, User.ACTIVE),
                                ("wait12345@gmail.com", None, User.PENDING)):
            self.person(email, role, status=st)
            # A signup code that exists for the key must not create or sign in.
            self.start(email)  # signup/start mails nothing for a taken address
            EmailCode.objects.create(email_key=email, purpose=EmailCode.SIGNUP,
                                     email=email)
            res = self.verify("123456", email)
            self.assertEqual(res.status_code, 400)
            self.assertEqual(User.objects.filter(email_key=email).count(), 1)
        self.assertEqual(self.mail.sent, [])

    def test_existing_account_flow_unchanged(self):
        user = self.person("staff1234@gmail.com", Role.STAFF)
        self.request_code("staff1234@gmail.com")
        res = self.verify(self.mail.last_code, "staff1234@gmail.com")
        self.assertEqual(res.status_code, 200)
        self.assertIn("access", res.data)
        self.assertEqual(res.data["user"]["id"], user.pk)

    def test_legacy_signup_start_and_confirm_still_work(self):
        self.assertEqual(self.start().status_code, 202)
        res = self.confirm(self.mail.last_code)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(User.objects.get(email_key=KEY).status, User.SETUP)
