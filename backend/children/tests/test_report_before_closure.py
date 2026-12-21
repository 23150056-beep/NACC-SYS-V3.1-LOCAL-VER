"""A psychologist files a psychological report before closing a case
(owner, 21 Dec 2026; children/termination.py, `report_on_file`).

Only the psychologist's closure waits on it: the ISA and the RACC Officer close
by outcome without one. What counts is a report the closing psychologist can
SEE, through the report endpoints' own carry-history rule.
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import Role
from children import termination as t
from children.models import Child, TerminationRecord
from children.tests.payloads import CLOSING, file_report

User = get_user_model()
SENTENCE = "Upload the psychological report before closing this case."


class _Base(TestCase):
    def setUp(self):
        roles = {r: Role.objects.get_or_create(role_name=r)[0]
                 for r in (Role.STAFF, Role.PSYCHOLOGIST, Role.ADMINISTRATOR, Role.OFFICER)}
        make = lambda e, r: User.objects.create_user(
            email=f"{e}@t.ph", username=e, password="x", role=roles[r])
        self.admin = make("a", Role.ADMINISTRATOR)
        self.officer = make("o", Role.OFFICER)
        self.psy = make("p", Role.PSYCHOLOGIST)
        self.psy2 = make("p2", Role.PSYCHOLOGIST)
        self.staff = make("s", Role.STAFF)
        self.child = Child.objects.create(fullname="Ana Cruz", assigned_psychologist=self.psy,
                                          social_worker=self.staff)

    def _as(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def _close(self, user, reason="Other"):
        return self._as(user).post(
            f"/api/children/{self.child.id}/terminate/",
            {**CLOSING, "reason_category": reason, "note": "Closing summary."}, format="json")

    def _offer(self, user):
        res = self._as(user).get(f"/api/children/{self.child.id}/closure-reasons/")
        self.assertEqual(200, res.status_code, res.data)
        return res.data


class PsychologistNeedsAReportTest(_Base):
    def test_refused_without_a_report_and_nothing_is_written(self):
        res = self._close(self.psy)
        self.assertEqual(400, res.status_code, res.data)
        self.assertEqual(SENTENCE, res.data["report"])
        self.assertEqual(0, TerminationRecord.objects.count())
        self.child.refresh_from_db()
        self.assertEqual(Child.ACTIVE, self.child.status)

    def test_every_failing_field_is_still_reported_at_once(self):
        res = self._as(self.psy).post(f"/api/children/{self.child.id}/terminate/", {},
                                      format="json")
        self.assertEqual(400, res.status_code)
        self.assertIn("report", res.data)
        self.assertIn("reasons", res.data)
        self.assertIn("note", res.data)

    def test_no_email_goes_out_on_a_refusal(self):
        from unittest.mock import patch
        with patch("accounts.email_notifications.case_closed") as mail:
            self._close(self.psy)
        mail.assert_not_called()

    def test_allowed_once_a_report_is_filed(self):
        file_report(self.child)
        res = self._close(self.psy)
        self.assertEqual(200, res.status_code, res.data)
        self.assertEqual(1, TerminationRecord.objects.count())

    def test_a_report_for_another_child_does_not_count(self):
        other = Child.objects.create(fullname="Ben Reyes", assigned_psychologist=self.psy,
                                     social_worker=self.staff)
        file_report(other)
        self.assertEqual(400, self._close(self.psy).status_code)


class CarryHistoryTest(_Base):
    def _hand_over(self, sees_history):
        file_report(self.child, self.psy)
        Child.objects.filter(pk=self.child.pk).update(
            assigned_psychologist=self.psy2, assignee_sees_history=sees_history)
        self.child.refresh_from_db()

    def test_a_previous_psychologists_report_does_not_count_when_hidden(self):
        self._hand_over(False)
        res = self._close(self.psy2)
        self.assertEqual(400, res.status_code, res.data)
        self.assertEqual(SENTENCE, res.data["report"])
        self.assertFalse(self._offer(self.psy2)["report_on_file"])
        file_report(self.child, self.psy2)
        self.assertTrue(self._offer(self.psy2)["report_on_file"])
        self.assertEqual(200, self._close(self.psy2).status_code)

    def test_it_counts_when_the_history_is_carried(self):
        self._hand_over(True)
        self.assertTrue(self._offer(self.psy2)["report_on_file"])
        self.assertEqual(200, self._close(self.psy2).status_code)


class OthersAreUnaffectedTest(_Base):
    def test_the_isa_closes_with_no_report(self):
        res = self._close(self.admin, "Reunified with family")
        self.assertEqual(200, res.status_code, res.data)

    def test_the_officer_closes_with_no_report(self):
        res = self._close(self.officer, "Reunified with family")
        self.assertEqual(200, res.status_code, res.data)

    def test_refusal_and_reasons_for_are_unchanged_for_them(self):
        listed, facts = t.reasons_for(Role.ADMINISTRATOR, self.child, user=self.admin)
        self.assertIsNone(facts)
        self.assertEqual([r["value"] for r in listed],
                         list(t.TerminationRecord.CASE_OUTCOMES))
        self.assertFalse(t.report_required(Role.OFFICER))
        self.assertFalse(t.report_required(Role.ADMINISTRATOR))


class TheOfferSaysSoTest(_Base):
    def test_psychologist_without_and_with_a_report(self):
        data = self._offer(self.psy)
        self.assertTrue(data["report_required"])
        self.assertFalse(data["report_on_file"])
        file_report(self.child)
        data = self._offer(self.psy)
        self.assertTrue(data["report_required"])
        self.assertTrue(data["report_on_file"])

    def test_isa_and_officer_are_not_asked(self):
        for user in (self.admin, self.officer):
            data = self._offer(user)
            self.assertFalse(data["report_required"])
            self.assertFalse(data["report_on_file"])
