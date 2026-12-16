"""The old typed sign-up form and the access-request queue are gone (16 Dec 2026).

Sign-up is Gmail and a mailed code (accounts/code_views.py). The routes that
once served the typed form and the approve/decline queue answer 404 for
everybody, so a script cannot put a request in a queue nobody answers.
"""
from django.core.cache import cache
from rest_framework.test import APITestCase

from accounts.models import Role, User

LOGIN = "/api/auth/login/"


class RemovedRoutesTest(APITestCase):
    def setUp(self):
        cache.clear()
        admin_role = Role.objects.create(role_name=Role.ADMINISTRATOR)
        Role.objects.create(role_name=Role.STAFF)
        self.admin = User.objects.create_user(
            email="admin@racco1.gov.ph", username="admin@racco1.gov.ph",
            password="admin1234", role=admin_role)
        self.pending = User.objects.create_user(
            email="old@gmail.com", username="old@gmail.com", status=User.PENDING)

    def test_the_typed_sign_up_routes_are_gone(self):
        for path in ("/api/auth/signup/", "/api/auth/signup/verify-email/",
                     "/api/auth/signup/verify-email/resend/"):
            for body in ({"email": "maria@gmail.com"}, {}):
                self.assertEqual(404, self.client.post(path, body, format="json").status_code, path)
        self.assertFalse(User.objects.filter(email="maria@gmail.com").exists())

    def test_the_queue_routes_are_gone_for_the_administrator_too(self):
        self.client.force_authenticate(self.admin)
        base = f"/api/users/{self.pending.id}"
        self.assertEqual(404, self.client.post(f"{base}/approve/", {}, format="json").status_code)
        self.assertEqual(404, self.client.post(f"{base}/decline/", {}, format="json").status_code)
        # `pending-count` is read as a user id by the detail route: not a count.
        self.assertEqual(404, self.client.get("/api/users/pending-count/").status_code)
        self.pending.refresh_from_db()
        self.assertEqual(User.PENDING, self.pending.status)

    def test_the_gmail_sign_up_still_answers(self):
        resp = self.client.post("/api/auth/signup/start/", {"email": "maria.s@gmail.com"},
                                format="json")
        self.assertEqual(202, resp.status_code)
