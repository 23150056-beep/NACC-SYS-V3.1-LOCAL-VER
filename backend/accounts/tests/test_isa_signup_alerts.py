"""The ISA is emailed when a self sign-up finishes setting up
(accounts/email_notifications.py new_signup, called from SetupView; design
note 2026-12-16-isa-alerts-and-mail-fallback-design.md)."""
from unittest import mock

from django.test import override_settings
from rest_framework.test import APIClient

from accounts.models import EmailOptOut, Role, User
from accounts.tests.test_code_sign_in import ADDRESS, Base

ORIGIN = "https://nacc.example.test"


class IsaAlertTest(Base):
    def setUp(self):
        super().setUp()
        self.isa = self.person("isa@racco1.gov.ph", Role.ADMINISTRATOR)
        self.sent = []
        for patcher in (
            override_settings(BREVO_API_KEY="k", CORS_ALLOWED_ORIGINS=[ORIGIN]),
            mock.patch("accounts.email_notifications._queue",
                       side_effect=lambda payload, description: self.sent.append(
                           (description.removesuffix(" email"), payload))),
            # An invitation goes by its own sender; never reach the network.
            mock.patch("children.notifications._post", return_value=True),
        ):
            patcher.enable() if hasattr(patcher, "enable") else patcher.start()
            self.addCleanup(patcher.disable if hasattr(patcher, "disable") else patcher.stop)

    def finish(self, **fields):
        self.sign_up()
        with self.captureOnCommitCallbacks(execute=True):
            return self.setup(self.ticket_for(), **fields)

    def to_isa(self):
        return [(k, p) for k, p in self.sent if p["to"][0]["email"] == self.isa.email]

    def test_a_psychologist_finishing_set_up_emails_the_isa_once(self):
        res = self.finish(role=Role.PSYCHOLOGIST)
        self.assertEqual(res.status_code, 200, res.data)
        (kind, mail), = self.to_isa()
        self.assertEqual(kind, "psychologist_to_verify")
        self.assertEqual(mail["subject"], "A psychologist is waiting to be verified")
        text = mail["textContent"]
        self.assertIn("Ana Cruz", text)
        self.assertIn(ADDRESS, text)
        self.assertIn("Psychologist", text)
        self.assertIn("Mark as verified", text)
        self.assertIn(f"{ORIGIN}/users?tile=verify&for={self.isa.pk}", text)

    def test_a_social_worker_emails_new_account(self):
        res = self.finish(role=Role.STAFF)
        self.assertEqual(res.status_code, 200, res.data)
        (kind, mail), = self.to_isa()
        self.assertEqual(kind, "new_account")
        self.assertEqual(mail["subject"], "Someone new signed up: Ana Cruz")
        self.assertIn("SW (Staff)", mail["textContent"])
        self.assertIn(f"{ORIGIN}/users?tile=new&for={self.isa.pk}", mail["textContent"])

    def test_no_sign_in_link_in_either_email(self):
        for role in (Role.STAFF, Role.PSYCHOLOGIST):
            self.sent.clear()
            User.objects.filter(email=ADDRESS).delete()
            self.finish(role=role)
            (_, mail), = self.to_isa()
            for body in (mail["htmlContent"], mail["textContent"]):
                self.assertNotIn("/login", body)
                self.assertNotIn("token", body.lower())
                self.assertNotIn("code=", body)

    def test_an_isa_who_opted_out_gets_nothing(self):
        EmailOptOut.objects.create(user=self.isa, kind="new_account")
        self.finish(role=Role.STAFF)
        self.assertEqual(self.to_isa(), [])

    def test_opting_out_of_one_kind_keeps_the_other(self):
        EmailOptOut.objects.create(user=self.isa, kind="new_account")
        self.finish(role=Role.PSYCHOLOGIST)
        self.assertEqual([k for k, _ in self.to_isa()], ["psychologist_to_verify"])

    def test_an_archived_isa_gets_nothing(self):
        self.isa.status = User.ARCHIVED
        self.isa.save()
        self.finish(role=Role.STAFF)
        self.assertEqual(self.sent, [])

    def test_an_invited_account_emails_no_isa_alert(self):
        api = APIClient()
        api.force_authenticate(self.isa)
        with self.captureOnCommitCallbacks(execute=True):
            res = api.post("/api/users/", {"email": "invited.person@gmail.com",
                                           "first_name": "In", "last_name": "Vited",
                                           "role": self.roles[Role.PSYCHOLOGIST].pk}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(self.to_isa(), [])
        self.assertNotIn("psychologist_to_verify", [k for k, _ in self.sent])

    def test_set_up_still_answers_200_when_the_send_raises(self):
        with mock.patch("accounts.email_notifications.notify", side_effect=RuntimeError("boom")):
            res = self.finish(role=Role.STAFF)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(User.objects.get(email=ADDRESS).status, User.ACTIVE)

    def test_the_profile_endpoint_lists_the_two_kinds_for_the_isa(self):
        api = APIClient()
        api.force_authenticate(self.isa)
        res = api.get("/api/auth/me/email-notifications/")
        self.assertEqual([k["key"] for k in res.data["kinds"]],
                         ["psychologist_to_verify", "new_account"])
        res = api.put("/api/auth/me/email-notifications/",
                      {"enabled": {"new_account": False}}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(EmailOptOut.objects.filter(user=self.isa, kind="new_account").exists())
