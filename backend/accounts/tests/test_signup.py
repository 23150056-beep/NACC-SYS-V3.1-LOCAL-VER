"""The closed typed sign-up form, and the queue it left behind.

`auth/signup/` answers 410 so nobody can add a password-based request by hand.
Requests made before it closed are still approved, declined and signed in
through the same code, so those tests build their rows with `request_access`.
"""
from django.test import TestCase
from rest_framework.test import APITestCase

from django.core.cache import cache

from accounts.models import Role, User
from accounts.tests.legacy import request_access
from rest_framework.exceptions import ValidationError

URL = "/api/auth/signup/"
LOGIN = "/api/auth/login/"


def _payload(**over):
    body = {
        "first_name": "Maria",
        "last_name": "Santos",
        "email": "maria@gmail.com",
        "password": "a-long-enough-passphrase-9",
        "requested_role": Role.STAFF,
    }
    body.update(over)
    return body


class TheFormIsClosedTest(APITestCase):
    def setUp(self):
        Role.objects.create(role_name=Role.STAFF)
        cache.clear()

    def test_it_answers_410_and_creates_nothing(self):
        resp = self.client.post(URL, _payload(), format="json")
        self.assertEqual(resp.status_code, 410)
        self.assertIn("Gmail", resp.data["detail"])
        self.assertFalse(User.objects.filter(email="maria@gmail.com").exists())

    def test_it_answers_410_for_a_non_gmail_address_and_for_garbage(self):
        for body in (_payload(email="someone@example.org"), [], "text", {}):
            self.assertEqual(self.client.post(URL, body, format="json").status_code, 410)
        self.assertEqual(User.objects.count(), 0)

    def test_no_authentication_is_required_to_be_told_so(self):
        self.assertEqual(self.client.post(URL, _payload()).status_code, 410)

    def test_a_queued_request_cannot_ask_for_administrator(self):
        with self.assertRaises(ValidationError):
            request_access(requested_role=Role.ADMINISTRATOR)
        self.assertFalse(User.objects.filter(email="maria@gmail.com").exists())


class SignupReachesTheApprovalQueueTest(APITestCase):
    """The half that is easy to leave unbuilt.

    A form that writes a PENDING row and a queue that only ever expected
    Google sign-ups would both pass their own tests while the request sat
    somewhere no administrator looks. This walks the whole loop: request,
    queue, approval, sign-in.
    """

    def setUp(self):
        self.admin_role = Role.objects.create(role_name=Role.ADMINISTRATOR)
        self.staff_role = Role.objects.create(role_name=Role.STAFF)
        Role.objects.create(role_name=Role.PSYCHOLOGIST)
        self.admin = User.objects.create_user(
            email="admin@racco1.gov.ph", username="admin",
            password="admin1234", role=self.admin_role)
        cache.clear()

    def _as_admin(self):
        token = self.client.post(
            LOGIN, {"email": "admin@racco1.gov.ph", "password": "admin1234"},
            format="json").data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_the_request_shows_up_in_the_directory(self):
        request_access()
        self._as_admin()
        rows = self.client.get("/api/users/").data
        rows = rows.get("results", rows) if isinstance(rows, dict) else rows
        mine = [r for r in rows if r["email"] == "maria@gmail.com"]
        self.assertEqual(len(mine), 1, "the request is not in the directory")
        # The screen files it under "Awaiting approval" off this field alone.
        self.assertEqual(mine[0]["status"], User.PENDING)

    def _confirm_email(self, email):
        from accounts.models import EmailVerification

        row = EmailVerification.objects.filter(user__email=email).first()
        self.assertIsNotNone(row, "signing up should have issued a code")
        self.assertNotEqual("", row.code, "signing up should have issued a code")
        return self.client.post("/api/auth/signup/verify-email/",
                                {"email": email, "code": row.code},
                                format="json")

    def test_approval_turns_it_into_an_account_that_can_sign_in(self):
        request_access()
        user = User.objects.get(email="maria@gmail.com")

        # A typed address proves itself with the code mailed to it. Approval
        # emails a temporary password, so an unverified one is refused - see
        # test_email_verification. This walks the real flow rather than
        # reaching around it.
        self._confirm_email("maria@gmail.com")

        self._as_admin()
        resp = self.client.post(f"/api/users/{user.id}/approve/",
                                {"role": self.staff_role.id}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)

        user.refresh_from_db()
        self.assertEqual(user.status, User.ACTIVE)
        self.assertEqual(user.role.role_name, Role.STAFF)
        # They chose this password themselves, so unlike an admin-created
        # account there is no temporary one to replace.
        self.assertFalse(user.must_change_password)

        self.client.credentials()
        login = self.client.post(
            LOGIN, {"email": "maria@gmail.com",
                    "password": "a-long-enough-passphrase-9"}, format="json")
        self.assertEqual(login.status_code, 200, login.data)
        self.assertIn("access", login.data)

    def test_approval_still_refuses_to_hand_out_administrator(self):
        """The password door must not become the way around the rule that an
        administrator is only ever created by another administrator."""
        request_access()
        user = User.objects.get(email="maria@gmail.com")
        self._as_admin()
        resp = self.client.post(f"/api/users/{user.id}/approve/",
                                {"role": self.admin_role.id}, format="json")
        self.assertEqual(resp.status_code, 400, resp.data)
        user.refresh_from_db()
        self.assertEqual(user.status, User.PENDING)

    def test_declining_blocks_a_second_attempt(self):
        request_access()
        user = User.objects.get(email="maria@gmail.com")
        self._as_admin()
        self.assertEqual(
            self.client.post(f"/api/users/{user.id}/decline/").status_code, 200)

        user.refresh_from_db()
        self.assertEqual(user.status, User.ARCHIVED)
