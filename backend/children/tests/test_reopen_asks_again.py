"""Reopening a closed case asks the psychologist who had it (owner, 20 Dec 2026)."""
from datetime import datetime, timedelta, timezone as dt_timezone

from activity.models import ActivityLog
from accounts.tests.test_email_notifications import MailBase, NOW
from children.models import AssignmentRequest, Child, TerminationRecord


class ReopenAsksAgainTest(MailBase):
    def setUp(self):
        super().setUp()
        self.child.status = Child.INACTIVE
        self.child.case_status = Child.STAGE_TERMINATED
        self.child.assigned_psychologist = self.psy
        self.child.save()
        TerminationRecord.objects.create(child=self.child, terminated_by=self.psy,
                                         reason_category="Services completed", note="Done.")

    def _reopen(self, user, child=None, **body):
        child = child or self.child
        return self._as(user).post(f"/api/children/{child.id}/reopen/", body, format="json")

    def test_reopen_asks_the_previous_psychologist(self):
        with self.outbox() as sent:
            r = self._reopen(self.sw)
        self.assertEqual(200, r.status_code, r.data)
        self.assertEqual({"id": self.psy.id, "name": "Marivic Bulan"}, r.data["psychologist_asked"])
        self.assertEqual("", r.data["not_asked_reason"])
        self.child.refresh_from_db()
        self.assertEqual(Child.ACTIVE, self.child.status)
        self.assertIsNone(self.child.assigned_psychologist)
        req = AssignmentRequest.objects.get(child=self.child, status=AssignmentRequest.PENDING)
        self.assertEqual(self.psy.id, req.psychologist_id)
        self.assertIn("case_request", self.kinds_to(sent, self.psy))

    def test_ask_false_asks_nobody(self):
        r = self._reopen(self.sw, ask_psychologist=False)
        self.assertEqual(200, r.status_code)
        self.assertIsNone(r.data["psychologist_asked"])
        self.assertEqual("declined_by_user", r.data["not_asked_reason"])
        self.assertFalse(AssignmentRequest.objects.filter(child=self.child).exists())

    def test_inactive_previous_is_not_asked(self):
        type(self.psy).objects.filter(pk=self.psy.pk).update(is_active=False)
        self.child.refresh_from_db()
        r = self._reopen(self.sw)
        self.assertEqual(200, r.status_code)
        self.assertEqual("inactive", r.data["not_asked_reason"])
        self.assertFalse(AssignmentRequest.objects.filter(child=self.child).exists())

    def test_no_previous_psychologist(self):
        self.child.assigned_psychologist = None
        self.child.save()
        r = self._reopen(self.sw)
        self.assertEqual("none", r.data["not_asked_reason"])
        self.assertIsNone(r.data["psychologist_asked"])

    def test_preferred_start_is_stored_on_the_request(self):
        start = NOW + timedelta(days=5)
        r = self._reopen(self.sw, preferred_start=start.isoformat(), preferred_duration=45)
        self.assertEqual(200, r.status_code, r.data)
        req = AssignmentRequest.objects.get(child=self.child)
        self.assertEqual(start, req.preferred_start)
        self.assertEqual(45, req.preferred_duration)

    def test_preferred_ignored_when_nobody_is_asked(self):
        start = NOW + timedelta(days=5)
        r = self._reopen(self.sw, ask_psychologist=False, preferred_start=start.isoformat())
        self.assertEqual(200, r.status_code)
        self.assertFalse(AssignmentRequest.objects.filter(child=self.child).exists())

    def test_a_past_start_is_400_and_changes_nothing(self):
        past = NOW - timedelta(days=1)
        r = self._reopen(self.sw, preferred_start=past.isoformat())
        self.assertEqual(400, r.status_code)
        self.assertEqual("The preferred first session has to be in the future.",
                         r.data["preferred_start"])
        r = self._reopen(self.sw, preferred_start=(NOW + timedelta(days=1)).isoformat(),
                         preferred_duration=5)
        self.assertEqual(400, r.status_code)
        self.assertIn("preferred_duration", r.data)
        self.child.refresh_from_db()
        self.assertEqual(Child.INACTIVE, self.child.status)
        self.assertEqual(self.psy, self.child.assigned_psychologist)

    def test_isa_reopen_tells_the_social_worker(self):
        with self.outbox() as sent:
            r = self._reopen(self.admin)
        self.assertEqual(200, r.status_code, r.data)
        line = ActivityLog.objects.filter(entity_id=self.child.id,
                                          action=ActivityLog.UPDATED).latest("id")
        self.assertEqual(self.sw, line.recipient)
        self.assertEqual(["case_reopened"], [k for k in self.kinds_to(sent, self.sw)
                                             if k == "case_reopened"])
        for _, payload in sent:
            self.assertNotIn("Ana", str(payload))
            self.assertNotIn("Cruz", str(payload))
        sub = [p for k, p in self.to(sent, self.sw) if k == "case_reopened"][0]["subject"]
        self.assertIn("reopened by Ada Admin", sub)

    def test_sw_reopening_own_case_sends_no_email_to_self(self):
        with self.outbox() as sent:
            self._reopen(self.sw)
        self.assertNotIn("case_reopened", self.kinds_to(sent, self.sw))
        line = ActivityLog.objects.filter(entity_id=self.child.id,
                                          action=ActivityLog.UPDATED).latest("id")
        self.assertIsNone(line.recipient)

    def test_takeover_still_works_and_asks_the_previous_psychologist(self):
        with self.outbox() as sent:
            r = self._reopen(self.other_sw, first_name="Ana", last_name="Cruz",
                             birth_date=self.born.isoformat())
        self.assertEqual(200, r.status_code, r.data)
        self.child.refresh_from_db()
        self.assertEqual(self.other_sw, self.child.social_worker)
        self.assertEqual(self.psy.id, r.data["psychologist_asked"]["id"])
        self.assertIn("case_taken_over", self.kinds_to(sent, self.sw))
        self.assertNotIn("case_reopened", self.kinds_to(sent, self.sw))

    def test_a_psychologist_gets_403(self):
        r = self._reopen(self.psy)
        self.assertEqual(403, r.status_code)

    def test_previous_psychologist_shown_to_staff_not_psychologists(self):
        got = self._as(self.sw).get(f"/api/children/{self.child.id}/").data
        self.assertEqual({"id": self.psy.id, "name": "Marivic Bulan"}, got["previous_psychologist"])
        got = self._as(self.psy).get(f"/api/children/{self.child.id}/").data
        self.assertIsNone(got["previous_psychologist"])
