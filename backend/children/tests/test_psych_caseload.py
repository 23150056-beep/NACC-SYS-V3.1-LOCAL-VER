"""The ISA or the RACC Officer asks one psychologist to take another's whole
caseload (children/caseload.py; `POST /api/children/reassign-psychologist/`).

It only ASKS: `assigned_psychologist` never changes here, and the new
psychologist is emailed and texted once for the lot.
"""
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from accounts import sms_catalogue
from accounts.models import Role
from children.caseload import MAX_RECORDS
from children.models import AssignmentRequest, Child

User = get_user_model()
URL = "/api/children/reassign-psychologist/"


class CaseloadCase(TestCase):
    def setUp(self):
        roles = {r: Role.objects.get_or_create(role_name=r)[0]
                 for r in (Role.STAFF, Role.PSYCHOLOGIST, Role.ADMINISTRATOR, Role.OFFICER)}
        make = lambda email, first, last, role, **extra: User.objects.create_user(  # noqa: E731
            email=email, username=email.split("@")[0], password="pass12345",
            first_name=first, last_name=last, role=roles[role], **extra)
        self.admin = make("admin@t.ph", "Ada", "Admin", Role.ADMINISTRATOR)
        self.officer = make("officer@t.ph", "Corazon", "Dizon", Role.OFFICER)
        self.sw = make("sw@t.ph", "Rosa", "Santos", Role.STAFF)
        self.old = make("old@t.ph", "Olga", "Gone", Role.PSYCHOLOGIST, status=User.ARCHIVED)
        self.new = make("new@t.ph", "Nina", "Bulan", Role.PSYCHOLOGIST)
        self.third = make("third@t.ph", "Tess", "Lim", Role.PSYCHOLOGIST)
        self.other = make("other@t.ph", "Omar", "Ko", Role.PSYCHOLOGIST)
        self.ana = self.child("Ana", self.old)
        self.ben = self.child("Ben", self.old)
        self.cara = self.child("Cara", self.old)
        self.dino = self.child("Dino", self.old, status=Child.INACTIVE)
        self.eli = self.child("Eli", self.other)

    def child(self, first, psychologist, **fields):
        return Child.objects.create(
            first_name=first, last_name="Cruz", birth_date=date(2015, 3, 2),
            social_worker=self.sw, assigned_psychologist=psychologist, **fields)

    def post(self, kids, user=None, source=None, target=None, **body):
        payload = {"from_psychologist": (source or self.old).pk,
                   "to_psychologist": (target or self.new).pk,
                   "children": [c.pk if isinstance(c, Child) else c for c in kids]}
        payload.update(body)
        client = APIClient()
        client.force_authenticate(user or self.admin)
        return client.post(URL, payload, format="json")

    def holders(self):
        return dict(Child.objects.values_list("pk", "assigned_psychologist_id"))

    def active(self):
        return [self.ana, self.ben, self.cara]


class WhoMayTest(CaseloadCase):
    def test_the_isa_and_the_officer_may(self):
        for user in (self.admin, self.officer):
            r = self.post([self.ana], user=user)
            self.assertEqual(200, r.status_code, r.data)

    def test_everyone_else_is_refused_before_the_body_is_read(self):
        before = self.holders()
        for user in (self.sw, self.new, self.old):
            client = APIClient()
            client.force_authenticate(user)
            r = client.post(URL, {"children": "garbage"}, format="json")
            self.assertEqual(403, r.status_code, user.email)
        self.assertEqual(before, self.holders())
        self.assertFalse(AssignmentRequest.objects.exists())

    def test_anonymous_gets_401(self):
        self.assertEqual(401, APIClient().post(URL, {}, format="json").status_code)

    def test_only_post(self):
        client = APIClient()
        client.force_authenticate(self.admin)
        self.assertEqual(405, client.get(URL).status_code)


class ValidationTest(CaseloadCase):
    def refused(self, r, field):
        self.assertEqual(400, r.status_code, r.data)
        self.assertIn(field, r.data)
        self.assertFalse(AssignmentRequest.objects.exists())

    def test_the_new_psychologist_must_be_active_and_a_psychologist(self):
        self.refused(self.post([self.ana], target=self.old), "to_psychologist")
        self.refused(self.post([self.ana], target=self.sw), "to_psychologist")
        self.refused(self.post([self.ana], target=self.admin), "to_psychologist")

    def test_an_unverified_psychologist_is_refused_with_the_verification_sentence(self):
        fresh = User.objects.create_user(
            email="fresh@t.ph", username="fresh", password="x", first_name="Fran", last_name="New",
            role=self.new.role, self_signup=True)
        r = self.post([self.ana], target=fresh)
        self.refused(r, "to_psychologist")
        self.assertIn("not been verified", r.data["to_psychologist"])

    def test_the_same_psychologist_is_refused(self):
        self.refused(self.post([self.ana], target=self.old, source=self.old), "to_psychologist")
        self.refused(self.post([self.eli], source=self.new, target=self.new), "to_psychologist")

    def test_a_missing_from_psychologist_is_refused(self):
        self.refused(self.post([self.ana], source=type("X", (), {"pk": 99999})), "from_psychologist")

    def test_malformed_lists(self):
        for bad in ([], "x", [1, "2"], [True], [0], [-1], [self.ana.pk, self.ana.pk]):
            r = self.post(bad)
            self.refused(r, "children")
        self.refused(self.post(list(range(1, MAX_RECORDS + 2))), "children")

    def test_carry_history_must_be_yes_or_no(self):
        self.refused(self.post([self.ana], carry_history="maybe"), "carry_history")


class AskingTest(CaseloadCase):
    def test_requests_are_pending_and_nobody_is_reassigned(self):
        before = self.holders()
        r = self.post(self.active())
        self.assertEqual(200, r.status_code, r.data)
        self.assertEqual({"asked": 3, "already_waiting": 0,
                          "to": {"id": self.new.pk, "name": r.data["to"]["name"]}}, r.data)
        self.assertEqual(before, self.holders())
        reqs = AssignmentRequest.objects.all()
        self.assertEqual(3, reqs.count())
        self.assertTrue(all(q.status == AssignmentRequest.PENDING and q.psychologist == self.new
                            and q.requested_by == self.admin and q.carry_history for q in reqs))

    def test_carry_history_is_passed_through(self):
        self.post([self.ana], carry_history=False)
        self.assertFalse(AssignmentRequest.objects.get(child=self.ana).carry_history)

    def test_an_open_request_to_a_third_psychologist_is_withdrawn(self):
        self.post([self.ana], target=self.third)
        r = self.post([self.ana, self.ben])
        self.assertEqual(200, r.status_code, r.data)
        first = AssignmentRequest.objects.get(child=self.ana, psychologist=self.third)
        self.assertEqual(AssignmentRequest.WITHDRAWN, first.status)
        self.assertEqual(1, AssignmentRequest.objects.filter(
            child=self.ana, status=AssignmentRequest.PENDING).count())

    def test_a_child_already_waiting_on_them_is_counted_not_asked_again(self):
        self.post([self.ana])
        r = self.post(self.active(), carry_history=False)
        self.assertEqual(2, r.data["asked"])
        self.assertEqual(1, r.data["already_waiting"])
        self.assertEqual(1, AssignmentRequest.objects.filter(child=self.ana).count())

    def test_an_archived_psychologist_can_be_moved_from(self):
        self.assertEqual(User.ARCHIVED, self.old.status)
        self.assertEqual(200, self.post(self.active()).status_code)

    def test_an_active_psychologist_can_be_moved_from_too(self):
        r = self.post([self.eli], source=self.other)
        self.assertEqual(200, r.status_code, r.data)


class RefusedWholeTest(CaseloadCase):
    def assertNobodyAsked(self, r, *bad):
        self.assertEqual(409, r.status_code, r.data)
        self.assertEqual(sorted(b.pk for b in bad), sorted(p["id"] for p in r.data["problems"]))
        self.assertTrue(all({"id", "case", "why"} == set(p) for p in r.data["problems"]))
        self.assertFalse(AssignmentRequest.objects.exists())

    def test_a_child_held_by_someone_else_refuses_everything(self):
        self.assertNobodyAsked(self.post([self.ana, self.eli]), self.eli)

    def test_a_closed_child_refuses_everything(self):
        r = self.post([self.ana, self.dino])
        self.assertNobodyAsked(r, self.dino)
        self.assertEqual("closed", r.data["problems"][0]["why"])

    def test_a_missing_child_refuses_everything(self):
        r = self.post([self.ana, 987654])
        self.assertEqual(409, r.status_code)
        self.assertFalse(AssignmentRequest.objects.exists())


class TellingThemOnceTest(CaseloadCase):
    def post_patched(self, kids, **kw):
        with patch("children.caseload.email_notifications.cases_request_many") as many, \
             patch("children.caseload.email_notifications.case_request") as one, \
             patch("children.caseload.sms_notifications.notify_many_assignments") as sms_many, \
             patch("children.caseload.sms_notifications.notify_new_assignment") as sms_one:
            r = self.post(kids, **kw)
        return r, many, one, sms_many, sms_one

    def test_many_children_one_email_and_one_text(self):
        r, many, one, sms_many, sms_one = self.post_patched(self.active())
        self.assertEqual(200, r.status_code, r.data)
        many.assert_called_once_with(self.new, 3, by=self.admin)
        sms_many.assert_called_once_with(self.new, 3)
        one.assert_not_called()
        sms_one.assert_not_called()

    def test_one_child_uses_the_ordinary_email_and_text(self):
        r, many, one, sms_many, sms_one = self.post_patched([self.ben])
        self.assertEqual(200, r.status_code)
        one.assert_called_once()
        self.assertEqual(self.ben, one.call_args.args[0])
        sms_one.assert_called_once()
        many.assert_not_called()
        sms_many.assert_not_called()

    def test_nothing_new_asked_sends_nothing(self):
        self.post([self.ana])
        r, many, one, sms_many, sms_one = self.post_patched([self.ana])
        self.assertEqual(0, r.data["asked"])
        for m in (many, one, sms_many, sms_one):
            m.assert_not_called()

    def test_a_refused_request_tells_nobody(self):
        r, many, one, sms_many, sms_one = self.post_patched([self.ana, self.eli])
        self.assertEqual(409, r.status_code)
        for m in (many, one, sms_many, sms_one):
            m.assert_not_called()

    def test_the_email_names_no_child_and_uses_the_case_request_switch(self):
        from accounts import email_notifications
        with patch("accounts.email_notifications.notify") as notify:
            email_notifications.cases_request_many(self.new, 3, by=self.admin)
        notify.assert_called_once()
        self.assertEqual("case_request", notify.call_args.args[0])
        kwargs = notify.call_args.kwargs
        self.assertEqual("3 cases are waiting for your answer", kwargs["subject"])
        blob = repr(kwargs)
        for child in self.active():
            self.assertNotIn(child.first_name, blob)

    def test_the_text_is_in_the_catalogue_and_names_nobody(self):
        entry = sms_catalogue.ENTRIES["assignment_many"]
        self.assertTrue(entry.template.startswith("NACC RACCO I:"))
        text = sms_catalogue.render("assignment_many", count="3")
        self.assertIn("3 cases", text)
