"""What came after a completed pre-assessment: outcome, outcome_at, outcome_by.

Set by the server only - a follow-up booked against it, or the case closed.
"""
from django.contrib.auth import get_user_model

from clinical.models import PreAssessment
from scheduling.models import Appointment
from scheduling.tests.test_api import SchedulingBase, next_weekday
from children.tests.payloads import CLOSING, file_report

User = get_user_model()
URL = "/api/appointments/series/"


class OutcomeTests(SchedulingBase):
    def setUp(self):
        super().setUp()
        self.first = next_weekday(2, 9)
        file_report(self.child, self.psy)  # a psychologist's closure needs a report
        self._auth("s@racco1.gov.ph")

    def pa(self, status="completed", **kw):
        return PreAssessment.objects.create(
            child=self.child, psychologist=self.psy, status=status, **kw)

    def book(self, pa, purpose="follow_up"):
        return self.client.post("/api/appointments/", {
            "child": self.child.id, "psychologist": self.psy.id,
            "start": self.first.isoformat(), "duration_minutes": 60,
            "purpose": purpose, "pre_assessment": pa.id}, format="json")

    def test_a_follow_up_booking_sets_the_outcome(self):
        pa = self.pa()
        self.assertEqual(201, self.book(pa).status_code)
        pa.refresh_from_db()
        self.assertEqual("follow_up", pa.outcome)
        self.assertIsNotNone(pa.outcome_at)
        self.assertEqual(self.staff, pa.outcome_by)

    def test_serializer_exposes_the_outcome_read_only(self):
        pa = self.pa()
        self.book(pa)
        self._auth("p@racco1.gov.ph")
        r = self.client.get(f"/api/pre-assessments/{pa.id}/")
        self.assertEqual(200, r.status_code, r.data)
        self.assertEqual("follow_up", r.data["outcome"])
        self.assertEqual("Follow-up scheduled", r.data["outcome_label"])
        self.assertIsNotNone(r.data["outcome_at"])
        self.assertIn("outcome_by_name", r.data)

    def test_clients_cannot_write_the_outcome(self):
        pa = self.pa(status="in_progress")
        self._auth("p@racco1.gov.ph")
        self.client.patch(f"/api/pre-assessments/{pa.id}/",
                          {"outcome": "closed"}, format="json")
        pa.refresh_from_db()
        self.assertEqual("", pa.outcome)

    def test_a_session_purpose_does_not_set_it(self):
        pa = self.pa()
        self.assertEqual(201, self.book(pa, purpose="session").status_code)
        pa.refresh_from_db()
        self.assertEqual("", pa.outcome)

    def test_an_in_progress_pre_assessment_is_not_touched(self):
        pa = self.pa(status="in_progress")
        self.assertEqual(201, self.book(pa).status_code)
        pa.refresh_from_db()
        self.assertEqual("", pa.outcome)

    def test_closed_is_never_overwritten(self):
        pa = self.pa(outcome="closed")
        self.assertEqual(201, self.book(pa).status_code)
        pa.refresh_from_db()
        self.assertEqual("closed", pa.outcome)

    def test_a_series_sets_it_once(self):
        pa = self.pa()
        r = self.client.post(URL, {
            "child": self.child.id, "psychologist": self.psy.id,
            "start": self.first.isoformat(), "every_weeks": 1, "count": 2,
            "pre_assessment": pa.id}, format="json")
        self.assertEqual(201, r.status_code, r.data)
        pa.refresh_from_db()
        self.assertEqual("follow_up", pa.outcome)

    def test_a_dry_run_sets_nothing(self):
        pa = self.pa()
        self.client.post(URL, {
            "child": self.child.id, "psychologist": self.psy.id,
            "start": self.first.isoformat(), "every_weeks": 1, "count": 2,
            "pre_assessment": pa.id, "dry_run": True}, format="json")
        pa.refresh_from_db()
        self.assertEqual("", pa.outcome)
        self.assertEqual(0, Appointment.objects.count())

    def test_terminate_closes_the_newest_completed_one(self):
        old = self.pa(outcome="follow_up")
        new = self.pa()
        PreAssessment.objects.filter(pk=old.pk).update(completed_at="2026-01-01T00:00:00Z")
        PreAssessment.objects.filter(pk=new.pk).update(completed_at="2026-02-01T00:00:00Z")
        pending = self.pa(status="in_progress")
        self._auth("p@racco1.gov.ph")
        r = self.client.post(f"/api/children/{self.child.id}/terminate/", {
            **CLOSING, "reason_category": "Other", "note": "Done."}, format="json")
        self.assertEqual(200, r.status_code, r.data)
        for pa in (old, new, pending):
            pa.refresh_from_db()
        self.assertEqual("closed", new.outcome)
        self.assertEqual(self.psy, new.outcome_by)
        self.assertIsNotNone(new.outcome_at)
        self.assertEqual("follow_up", old.outcome)
        self.assertEqual("", pending.outcome)

    def test_terminate_overwrites_follow_up(self):
        pa = self.pa(outcome="follow_up")
        self._auth("p@racco1.gov.ph")
        self.client.post(f"/api/children/{self.child.id}/terminate/", {
            **CLOSING, "reason_category": "Other", "note": "Done."}, format="json")
        pa.refresh_from_db()
        self.assertEqual("closed", pa.outcome)

    def test_reopen_changes_nothing_on_old_pre_assessments(self):
        pa = self.pa()
        self._auth("p@racco1.gov.ph")
        self.client.post(f"/api/children/{self.child.id}/terminate/", {
            **CLOSING, "reason_category": "Other", "note": "Done."}, format="json")
        self._auth("a@racco1.gov.ph")
        r = self.client.post(f"/api/children/{self.child.id}/reopen/")
        self.assertEqual(200, r.status_code, getattr(r, "data", None))
        pa.refresh_from_db()
        self.assertEqual("closed", pa.outcome)

    def test_terminate_without_a_pre_assessment_still_works(self):
        self._auth("p@racco1.gov.ph")
        r = self.client.post(f"/api/children/{self.child.id}/terminate/", {
            **CLOSING, "reason_category": "Other", "note": "Done."}, format="json")
        self.assertEqual(200, r.status_code)
