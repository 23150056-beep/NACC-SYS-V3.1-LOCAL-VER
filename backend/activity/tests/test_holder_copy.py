"""A social worker is told, in the bell, when the RACC Officer or the ISA works
on their record.

A booked session, a filed referral or a started survey is logged as a line
about an appointment, a referral or a survey, addressed to the child's
psychologist, so the social worker's bell never showed it. The line written
beside it for the record's social worker (`KIND_HOLDER_COPY`) is the fix, and
these tests pin who it is for and who it must stay out of.

The fixture is session-mail's: `sw` holds the child, `psy` is assigned, there
is an Officer, an ISA and another social worker.
"""
from datetime import timedelta
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from activity.models import ActivityLog
from clinical.models import AgencyFormTemplate, CaseReferral, OpinionnaireInvite
from scheduling.tests import test_session_mail as mail

FEED = "/api/activity/"
TRAIL = "/api/activity/trail/"


class HolderCopyTest(mail.SessionMailBase):
    def rows(self, user, url=FEED):
        client = self._as(user)
        res = client.get(url)
        self.assertEqual(200, res.status_code, res.data)
        return res.data["results"] if isinstance(res.data, dict) else res.data

    def of(self, user, entity_type, url=FEED):
        return [r for r in self.rows(user, url) if r["entity_type"] == entity_type]

    def copies(self):
        return ActivityLog.objects.filter(kind=ActivityLog.KIND_HOLDER_COPY)

    def file_referral(self, by, child=None):
        return self._as(by).post("/api/case-referrals/", {
            "child": (child or self.child).pk,
            "file": SimpleUploadedFile("r.pdf", b"%PDF-1.4 referral")}, format="multipart")

    def start_survey(self, by, child=None):
        tpl = AgencyFormTemplate.objects.create(
            title="Shared", form_type=AgencyFormTemplate.SELF_REPORT_GOV, active=True,
            fields=[{"label": "How are you?"}])
        return self._as(by).post("/api/opinionnaire-invites/", {
            "child": (child or self.child).pk, "template": tpl.pk})

    # -- sessions ---------------------------------------------------------

    def test_an_officer_booking_moving_and_cancelling_reaches_the_social_worker(self):
        res = self.book(self.officer)
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual(1, len(self.of(self.sw, "Appointment")))
        appt = mail.Appointment.objects.get(pk=res.data["id"])
        self.assertEqual(200, self.change(self.officer, appt, start=self.later()).status_code)
        self.assertEqual(2, len(self.of(self.sw, "Appointment")))
        self.assertEqual(200, self.cancel(self.officer, appt).status_code)
        self.assertEqual(3, len(self.of(self.sw, "Appointment")))
        line = self.of(self.sw, "Appointment")[0]
        self.assertEqual("Corazon Dizon", line["actor_label"])
        self.assertEqual(self.child.fullname, line["entity_label"])

    def test_a_series_booked_by_an_officer_reaches_the_social_worker(self):
        res = self._as(self.officer).post("/api/appointments/series/", {
            "child": self.child.pk, "psychologist": self.psy.pk,
            "start": self.start.isoformat(), "duration_minutes": 60,
            "purpose": "follow_up", "every_weeks": 1, "count": 2}, format="json")
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual(2, len(res.data["booked"]))
        self.assertEqual(2, self.copies().count())
        self.assertEqual(2, len(self.of(self.sw, "Appointment")))

    def test_the_isa_booking_reaches_the_social_worker_exactly_once(self):
        res = self.book(self.admin)
        self.assertEqual(201, res.status_code, res.data)
        mine = self.of(self.sw, "Appointment")
        self.assertEqual(1, len(mine))
        self.assertEqual(res.data["id"], mine[0]["entity_id"])

    def test_the_social_workers_own_booking_adds_no_copy(self):
        self.book(self.sw)
        self.assertEqual(0, self.copies().count())
        self.assertEqual([], self.of(self.sw, "Appointment"))

    def test_a_psychologists_booking_adds_no_copy(self):
        self._as(self.psy)
        res = self.book(self.psy, psychologist=self.psy)
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual(0, self.copies().count())

    def test_a_record_with_no_social_worker_adds_none(self):
        child = self._child(None, "Cara", "Diaz")
        res = self.book(self.officer, child=child)
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual(0, self.copies().count())

    def test_another_social_worker_is_not_told(self):
        self.book(self.officer)
        self.assertEqual([], self.of(self.other_sw, "Appointment"))

    def test_the_officer_and_the_isa_see_each_action_once_in_feed_and_trail(self):
        res = self.book(self.officer)
        for viewer in (self.officer, self.admin):
            for url in (FEED, TRAIL):
                lines = [r for r in self.of(viewer, "Appointment", url)
                         if r["entity_id"] == res.data["id"]]
                self.assertEqual(1, len(lines), (viewer.email, url))

    def test_the_psychologists_feed_is_unchanged(self):
        self.book(self.officer)
        lines = self.of(self.psy, "Appointment")
        self.assertEqual(1, len(lines))
        self.assertEqual(1, self.copies().count())
        self.assertEqual(self.sw, self.copies().get().recipient)

    # -- referrals and surveys --------------------------------------------

    def test_an_officer_filing_a_referral_reaches_the_social_worker_once(self):
        res = self.file_referral(self.officer)
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual(1, len(self.of(self.sw, "CaseReferral")))

    def test_the_isa_filing_a_referral_reaches_the_social_worker_once(self):
        self.assertEqual(201, self.file_referral(self.admin).status_code)
        self.assertEqual(1, len(self.of(self.sw, "CaseReferral")))

    def test_the_social_workers_own_referral_adds_no_copy(self):
        self.assertEqual(201, self.file_referral(self.sw).status_code)
        self.assertEqual(0, self.copies().count())

    def test_an_officer_starting_a_survey_reaches_the_social_worker_once(self):
        res = self.start_survey(self.officer)
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual(1, len(self.of(self.sw, "OpinionnaireInvite")))
        self.assertEqual(1, OpinionnaireInvite.objects.count())

    def test_the_isa_starting_a_survey_reaches_the_social_worker_once(self):
        self.assertEqual(201, self.start_survey(self.admin).status_code)
        self.assertEqual(1, len(self.of(self.sw, "OpinionnaireInvite")))

    def test_a_survey_or_referral_on_a_record_with_no_social_worker_adds_none(self):
        child = self._child(None, "Cara", "Diaz")
        self.assertEqual(201, self.file_referral(self.officer, child).status_code)
        self.assertEqual(201, self.start_survey(self.officer, child).status_code)
        self.assertEqual(0, self.copies().count())

    def test_officer_and_isa_feeds_show_a_referral_and_a_survey_once(self):
        self.file_referral(self.officer)
        self.start_survey(self.officer)
        for viewer in (self.officer, self.admin):
            for url in (FEED, TRAIL):
                self.assertEqual(1, len([r for r in self.rows(viewer, url)
                                         if r["entity_type"] == "OpinionnaireInvite"]))
                # The fixture's own referral was filed without a log line, so
                # only the one filed here shows.
                self.assertEqual(1, len([r for r in self.rows(viewer, url)
                                         if r["entity_type"] == "CaseReferral"]))
        self.assertEqual(2, CaseReferral.objects.filter(child=self.child).count())

    def test_the_users_drawer_does_not_list_the_copy_twice(self):
        self.book(self.officer)
        res = self._as(self.admin).get(f"/api/users/{self.officer.pk}/activity/")
        self.assertEqual(200, res.status_code, res.data)
        self.assertEqual(1, len([r for r in res.data if r["entity_type"] == "Appointment"]))

    # -- the status door and the trail -----------------------------------

    def test_the_social_workers_own_cancel_adds_no_copy(self):
        res = self.book(self.officer)
        appt = mail.Appointment.objects.get(pk=res.data["id"])
        self.assertEqual(200, self.cancel(self.sw, appt).status_code)
        self.assertEqual(1, self.copies().count())

    def test_a_cancel_is_logged_as_cancelled_and_an_outcome_as_updated(self):
        res = self.book(self.officer)
        appt = mail.Appointment.objects.get(pk=res.data["id"])
        self.assertEqual(200, self.cancel(self.officer, appt).status_code)
        lines = ActivityLog.objects.filter(entity_type="Appointment", entity_id=appt.pk)
        self.assertEqual(1, lines.filter(action=ActivityLog.CANCELLED).exclude(
            kind=ActivityLog.KIND_HOLDER_COPY).count())
        self.assertEqual(1, lines.filter(action=ActivityLog.CANCELLED,
                                         kind=ActivityLog.KIND_HOLDER_COPY).count())
        res = self.book(self.officer)
        other = mail.Appointment.objects.get(pk=res.data["id"])
        after = other.start + timedelta(hours=2)
        with patch("django.utils.timezone.now", return_value=after):
            out = self._as(self.psy).post(f"/api/appointments/{other.pk}/complete/")
        self.assertEqual(200, out.status_code, out.data)
        done = ActivityLog.objects.filter(entity_type="Appointment", entity_id=other.pk)
        self.assertFalse(done.filter(action=ActivityLog.CANCELLED).exists())
        self.assertTrue(done.filter(action=ActivityLog.UPDATED).exists())

    def test_a_psychologist_recording_an_outcome_adds_no_copy(self):
        res = self.book(self.officer)
        appt = mail.Appointment.objects.get(pk=res.data["id"])
        after = appt.start + timedelta(hours=2)
        with patch("django.utils.timezone.now", return_value=after):
            out = self._as(self.psy).post(f"/api/appointments/{appt.pk}/complete/")
        self.assertEqual(200, out.status_code, out.data)
        self.assertEqual(1, self.copies().count())

    def test_the_social_workers_trail_shows_the_copy_once_and_the_other_workers_not_at_all(self):
        self.book(self.officer)
        self.assertEqual(1, len(self.of(self.sw, "Appointment", TRAIL)))
        self.assertEqual([], self.of(self.other_sw, "Appointment", TRAIL))
