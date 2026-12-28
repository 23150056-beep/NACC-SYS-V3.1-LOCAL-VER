"""Sessions nobody marked, no-shows and the social worker's day-before email
(scheduling/unmarked.py, scheduling/views.py `_set_status`, scheduling/reminders.py,
clinical/care_gaps.py; owner's decisions, 20 Dec 2026).

The clock is pinned to Wednesday 21 Oct 2026, 15:00 in Manila. A session is
unmarked when its end plus 30 minutes has passed; the sweep flags it once,
tells the psychologist and the social worker only when it ended within 48
hours, and never marks it as a no-show.
"""
from datetime import datetime, timedelta, timezone as dt_timezone
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import email_notifications
from accounts.models import EmailOptOut
from accounts.sms_notifications import notify_no_show
from activity.models import ActivityLog
from clinical.care_gaps import alerts_for, compute_alerts, compute_staff_alerts
from children.models import Child
from scheduling.models import Appointment, SwReminder
from scheduling.reminders import send_session_reminders
from scheduling.tests.test_session_mail import SessionMailBase
from scheduling.unmarked import flag_unmarked_sessions, is_unmarked

# 15:00 in Manila.
NOW = datetime(2026, 10, 21, 7, 0, tzinfo=dt_timezone.utc)


class UnmarkedBase(SessionMailBase):
    def setUp(self):
        super().setUp()
        # SessionMailBase pinned the clock to a different day; move it.
        self.addCleanup(patch.stopall)
        patch.stopall()
        clock = patch("django.utils.timezone.now", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)

    def session(self, hours_ago=3, minutes=60, status=Appointment.SCHEDULED,
                child=None, psychologist=None, **fields):
        """A session that STARTED `hours_ago` hours ago, made directly."""
        return Appointment.objects.create(
            child=child or self.child, psychologist=psychologist or self.psy,
            start=NOW - timedelta(hours=hours_ago), duration_minutes=minutes,
            status=status, **fields)

    def sweep(self, **kwargs):
        with self.outbox() as sent:
            found = flag_unmarked_sessions(**kwargs)
        return found, sent

    def bell(self, user):
        return list(ActivityLog.objects.filter(
            recipient=user, action=ActivityLog.FLAGGED).values_list("entity_label", flat=True))


class RuleTest(UnmarkedBase):
    def test_a_session_is_unmarked_thirty_minutes_after_it_ends(self):
        at_end = self.session(hours_ago=1, minutes=60)               # ended just now
        self.assertFalse(is_unmarked(at_end))
        just_inside = self.session(hours_ago=1, minutes=31)          # ended 29 min ago
        self.assertFalse(is_unmarked(just_inside))
        exactly = self.session(hours_ago=1, minutes=30)              # ended 30 min ago
        self.assertTrue(is_unmarked(exactly))
        found, _ = self.sweep()
        self.assertEqual(1, found["flagged"])
        for row in (at_end, just_inside):
            row.refresh_from_db()
            self.assertIsNone(row.unmarked_flagged_at)
        exactly.refresh_from_db()
        self.assertIsNotNone(exactly.unmarked_flagged_at)

    def test_only_scheduled_past_sessions_are_touched(self):
        rows = {s: self.session(status=s) for s in
                (Appointment.CANCELLED, Appointment.COMPLETED, Appointment.NO_SHOW)}
        future = Appointment.objects.create(
            child=self.child, psychologist=self.psy, start=NOW + timedelta(hours=2))
        found, sent = self.sweep()
        self.assertEqual({"flagged": 0, "notified": 0}, found)
        self.assertEqual([], sent)
        for row in (*rows.values(), future):
            row.refresh_from_db()
            self.assertIsNone(row.unmarked_flagged_at)
        self.assertEqual("scheduled", future.status)


class SweepTest(UnmarkedBase):
    def test_the_psychologist_and_the_social_worker_are_told_once(self):
        a = self.session(hours_ago=3)
        found, sent = self.sweep()
        self.assertEqual({"flagged": 1, "notified": 1}, found)
        self.assertEqual(["session_unmarked"], self.kinds_to(sent, self.psy))
        self.assertEqual(["child_session_unmarked"], self.kinds_to(sent, self.sw))
        self.assertEqual([], self.to(sent, self.admin))
        a.refresh_from_db()
        self.assertEqual(NOW, a.unmarked_flagged_at)
        self.assertEqual("scheduled", a.status)          # never marked for anyone

        again, sent_again = self.sweep()
        self.assertEqual({"flagged": 0, "notified": 0}, again)
        self.assertEqual([], sent_again)
        self.assertEqual(1, len(self.bell(self.psy)))
        self.assertEqual(1, len(self.bell(self.sw)))

    def test_the_isa_reads_one_line_and_the_social_worker_their_own(self):
        self.session(hours_ago=3)
        self.sweep()
        client = APIClient()
        client.force_authenticate(self.admin)
        rows = [r["entity_label"] for r in
                client.get("/api/activity/trail/").data["results"]
                if r["action"] == ActivityLog.FLAGGED]
        self.assertEqual(
            [f"Session on Wed 21 Oct, 12:00 PM for case {self.ref} is not marked - was it held?"],
            rows)
        client.force_authenticate(self.sw)
        mine = [r["entity_label"] for r in client.get("/api/activity/").data
                if r["action"] == ActivityLog.FLAGGED]
        self.assertEqual(
            [f"Session on Wed 21 Oct, 12:00 PM for case {self.ref} is not marked yet"], mine)

    def test_with_no_psychologist_line_the_workers_is_not_a_copy(self):
        type(self.psy).objects.filter(pk=self.psy.pk).update(is_active=False)
        self.session(hours_ago=3)
        self.sweep()
        line = ActivityLog.objects.get(action=ActivityLog.FLAGGED)
        self.assertEqual(("", self.sw.pk), (line.kind, line.recipient_id))

    def test_the_bell_words_and_no_name_anywhere(self):
        self.session(hours_ago=3)
        _, sent = self.sweep()
        self.assertEqual(
            [f"Session on Wed 21 Oct, 12:00 PM for case {self.ref} is not marked - was it held?"],
            self.bell(self.psy))
        self.assertEqual(
            [f"Session on Wed 21 Oct, 12:00 PM for case {self.ref} is not marked yet"],
            self.bell(self.sw))
        everything = repr(sent) + repr(self.bell(self.psy)) + repr(self.bell(self.sw))
        for secret in ("Zyxwanita", "Qorvath", "Brunhilda"):
            self.assertNotIn(secret, everything)
        self.assertIn(self.ref, repr(sent))

    def test_a_three_day_old_session_is_flagged_silently(self):
        old = self.session(hours_ago=72)
        found, sent = self.sweep()
        self.assertEqual({"flagged": 1, "notified": 0}, found)
        self.assertEqual([], sent)
        self.assertEqual([], self.bell(self.psy) + self.bell(self.sw))
        old.refresh_from_db()
        self.assertIsNotNone(old.unmarked_flagged_at)
        self.assertEqual({"flagged": 0, "notified": 0}, self.sweep()[0])

    def test_the_forty_eight_hour_edge(self):
        inside = self.session(hours_ago=47, minutes=60)      # ended 46 h ago
        outside = self.session(hours_ago=50, minutes=60)     # ended 49 h ago
        found, _ = self.sweep()
        self.assertEqual({"flagged": 2, "notified": 1}, found)
        self.assertEqual(1, len(self.bell(self.psy)))
        self.assertTrue(inside.pk and outside.pk)

    def test_marking_it_afterwards_works_normally(self):
        a = self.session(hours_ago=3)
        self.sweep()
        res = self._as(self.psy).post(f"/api/appointments/{a.pk}/complete/")
        self.assertEqual(200, res.status_code, res.data)
        a.refresh_from_db()
        self.assertEqual("completed", a.status)
        self.assertEqual({"flagged": 0, "notified": 0}, self.sweep()[0])
        self.assertEqual(
            [], [g for g in compute_staff_alerts(Child.objects.all())
                 if g["type"] == "session_unmarked"])

    def test_a_marked_session_between_look_and_claim_is_not_told(self):
        a = self.session(hours_ago=3)
        Appointment.objects.filter(pk=a.pk).update(status=Appointment.COMPLETED)
        self.assertEqual({"flagged": 0, "notified": 0}, self.sweep()[0])

    def test_the_email_switches_are_respected(self):
        self.session(hours_ago=3)
        EmailOptOut.objects.create(user=self.sw, kind="child_session_unmarked")
        _, sent = self.sweep()
        self.assertEqual([], self.to(sent, self.sw))
        self.assertEqual(["session_unmarked"], self.kinds_to(sent, self.psy))
        self.assertEqual(1, len(self.bell(self.sw)))        # the bell is not switched

    def test_a_dry_run_changes_nothing(self):
        a = self.session(hours_ago=3)
        self.session(hours_ago=72)
        found, sent = self.sweep(dry_run=True)
        self.assertEqual({"flagged": 2, "notified": 1}, found)
        self.assertEqual([], sent)
        a.refresh_from_db()
        self.assertIsNone(a.unmarked_flagged_at)

    def test_a_long_backlog_is_one_statement(self):
        for n in range(30):
            self.session(hours_ago=100 + n)
        with self.assertNumQueries(2):        # one read, one update
            flag_unmarked_sessions()
        self.assertEqual(0, Appointment.objects.filter(
            unmarked_flagged_at__isnull=True).count())

    def test_the_feed_hook_and_the_command_run_it_and_the_hook_is_throttled(self):
        from django.core.cache import cache
        cache.clear()
        self.session(hours_ago=3)
        with self.outbox() as sent:
            email_notifications.maybe_sweep()
        self.assertEqual(["session_unmarked"], self.kinds_to(sent, self.psy))
        self.session(hours_ago=4)
        with self.outbox() as sent:
            email_notifications.maybe_sweep()                 # inside the minute
        self.assertEqual([], sent)
        out = StringIO()
        with self.outbox() as sent:
            call_command("flag_unmarked_sessions", stdout=out)
        self.assertIn("flagged 1 unmarked", out.getvalue())
        self.assertEqual(["session_unmarked"], self.kinds_to(sent, self.psy))

    def test_send_session_reminders_runs_it(self):
        self.session(hours_ago=3)
        with self.outbox() as sent:
            report = send_session_reminders()
        self.assertEqual(1, report["unmarked_flagged"])
        self.assertEqual(["session_unmarked"], self.kinds_to(sent, self.psy))


class CareGapTest(UnmarkedBase):
    def gaps(self, fn, kind, **kw):
        return [g for g in fn(Child.objects.all(), **kw) if g["type"] == kind]

    def test_one_gap_per_child_with_the_count_and_the_oldest_day(self):
        self.session(hours_ago=3)
        self.session(hours_ago=30)
        self.session(hours_ago=2, status=Appointment.COMPLETED)
        (gap,) = self.gaps(compute_staff_alerts, "session_unmarked")
        self.assertEqual(self.child.id, gap["child_id"])
        self.assertIn("2 sessions", gap["message"])
        self.assertIn("Oct 20", gap["message"])
        (mine,) = self.gaps(compute_alerts, "session_unmarked", sessions=True)
        self.assertEqual(gap["message"], mine["message"])

    def test_it_goes_when_marked(self):
        a = self.session(hours_ago=3)
        self.assertEqual(1, len(self.gaps(compute_staff_alerts, "session_unmarked")))
        Appointment.objects.filter(pk=a.pk).update(status=Appointment.COMPLETED)
        self.assertEqual([], self.gaps(compute_staff_alerts, "session_unmarked"))

    def test_the_isa_does_not_get_either_gap(self):
        from types import SimpleNamespace
        self.session(hours_ago=3)
        self.session(hours_ago=50, status=Appointment.NO_SHOW)
        self.session(hours_ago=75, status=Appointment.NO_SHOW)
        for user, want in ((self.admin, False), (self.psy, True), (self.sw, True)):
            request = SimpleNamespace(user=user)
            types = {g["type"] for g in alerts_for(request, Child.objects.all())}
            self.assertEqual(want, "session_unmarked" in types, user.email)
        self.assertNotIn("repeated_no_show",
                         {g["type"] for g in compute_alerts(Child.objects.all())})

    def test_repeated_no_show_needs_the_last_two_past_sessions_both_missed(self):
        self.session(hours_ago=100, status=Appointment.COMPLETED)
        self.session(hours_ago=60, status=Appointment.NO_SHOW)
        self.session(hours_ago=50, status=Appointment.CANCELLED)     # ignored
        Appointment.objects.create(                                  # future: ignored
            child=self.child, psychologist=self.psy, start=NOW + timedelta(days=1))
        self.assertEqual([], self.gaps(compute_staff_alerts, "repeated_no_show"))
        self.session(hours_ago=40, status=Appointment.NO_SHOW)
        (gap,) = self.gaps(compute_staff_alerts, "repeated_no_show")
        self.assertEqual("danger", gap["severity"])
        self.session(hours_ago=20, status=Appointment.COMPLETED)
        self.assertEqual([], self.gaps(compute_staff_alerts, "repeated_no_show"))


class NoShowTest(UnmarkedBase):
    def mark(self, user, a, expect=200):
        with self.outbox() as sent, patch("accounts.sms_notifications.queue_sms") as sms:
            res = self._as(user).post(f"/api/appointments/{a.pk}/no_show/")
        self.assertEqual(expect, res.status_code, res.data)
        return sent, sms

    def test_the_psychologist_marks_it_and_the_sw_hears_by_every_door(self):
        self.sw.phone, self.sw.phone_verified = "+639171234567", True
        self.sw.save()
        a = self.session(hours_ago=3)
        sent, sms = self.mark(self.psy, a)
        self.assertEqual(["child_no_show"], self.kinds_to(sent, self.sw))
        self.assertEqual([], self.to(sent, self.psy))          # their own action
        self.assertEqual(
            [f"Session on Wed 21 Oct, 12:00 PM for case {self.ref} was marked as a no-show"],
            self.bell(self.sw))
        (call,) = sms.call_args_list
        self.assertEqual(
            f"NACC RACCO I: Case {self.ref} missed the session on Wed 21 Oct, 12:00 PM. "
            "Please follow up with the family.", call.args[1])
        self.assertEqual("no_show_sw", call.args[2])

    def test_the_isa_marks_it_and_the_psychologist_is_told_as_well(self):
        a = self.session(hours_ago=3)
        sent, _ = self.mark(self.admin, a)
        self.assertEqual(["child_no_show"], self.kinds_to(sent, self.sw))
        self.assertEqual(["session_no_show"], self.kinds_to(sent, self.psy))

    def test_no_text_without_a_verified_number_and_marking_twice_tells_nobody(self):
        a = self.session(hours_ago=3)
        sent, sms = self.mark(self.psy, a)
        sms.assert_not_called()
        # The appointment lifecycle refuses a repeat outright (400), so nothing is sent.
        again, _ = self.mark(self.psy, a, expect=400)
        self.assertEqual([], again)
        self.assertEqual(1, len(self.bell(self.sw)))

    def test_completing_or_cancelling_sends_none_of_it(self):
        a = self.session(hours_ago=3)
        with self.outbox() as sent:
            self._as(self.psy).post(f"/api/appointments/{a.pk}/complete/")
        self.assertEqual([], sent)
        self.assertEqual([], self.bell(self.sw))

    def test_the_text_is_one_gsm7_segment_at_its_worst(self):
        from accounts import sms_catalogue
        from accounts.sms import fits_one_segment
        entry = sms_catalogue.get("no_show_sw")
        self.assertTrue(fits_one_segment(sms_catalogue.render("no_show_sw", **entry.samples)))

    def test_a_social_worker_cannot_be_texted_about_their_own_marking(self):
        a = self.session(hours_ago=3)
        self.sw.phone, self.sw.phone_verified = "+639171234567", True
        self.sw.save()
        with patch("accounts.sms_notifications.queue_sms") as sms:
            self.assertFalse(notify_no_show(a, self.sw))
        sms.assert_not_called()


class SwReminderTest(UnmarkedBase):
    def setUp(self):
        super().setUp()
        self.tomorrow = NOW + timedelta(days=1)

    def tomorrow_session(self, hour, child=None, psychologist=None, purpose="session"):
        return Appointment.objects.create(
            child=child or self.child, psychologist=psychologist or self.psy,
            start=NOW.replace(hour=hour) + timedelta(days=1), purpose=purpose)

    def test_one_email_sorted_by_time_and_a_second_run_sends_nothing(self):
        self.tomorrow_session(5, purpose="follow_up")          # 1 PM
        mine_early = self.tomorrow_session(1, psychologist=self.psy2)   # 9 AM
        theirs = self._child(self.other_sw, first="Aa", last="Bb")
        self.tomorrow_session(2, child=theirs)
        with self.outbox() as sent:
            report = send_session_reminders()
        self.assertEqual(2, report["sw_emailed"])
        payload = self.one(sent, self.sw)
        text = payload["textContent"]
        self.assertIn("2 sessions tomorrow", payload["subject"])
        self.assertLess(text.index("9:00 AM"), text.index("1:00 PM"))
        self.assertIn("Follow-up", text)
        self.assertIn("Jose Rizal", text)
        self.assertIn(self.ref, text)
        self.assertNotIn(f"C-{theirs.pk:04d}", text)
        self.assertNotIn("Zyxwanita", repr(payload))
        self.assertTrue(mine_early.pk)
        self.assertEqual(2, SwReminder.objects.count())

        with self.outbox() as sent:
            report = send_session_reminders()
        self.assertEqual(0, report["sw_emailed"])
        self.assertEqual([], [k for k, _ in sent if k == "sessions_tomorrow"])

    def test_nothing_for_a_worker_with_no_sessions_or_a_cancelled_one(self):
        Appointment.objects.create(
            child=self.child, psychologist=self.psy, status=Appointment.CANCELLED,
            start=NOW + timedelta(days=1))
        with self.outbox() as sent:
            send_session_reminders()
        self.assertEqual([], sent)
        self.assertEqual(0, SwReminder.objects.count())

    def test_a_dry_run_claims_nothing_and_an_archived_worker_is_skipped(self):
        self.tomorrow_session(2)
        with self.outbox() as sent:
            report = send_session_reminders(dry_run=True)
        self.assertEqual([], sent)
        self.assertEqual(0, SwReminder.objects.count())
        self.assertTrue(any("would email 1 social worker" in l for l in report["lines"]))
        self.sw.status = "INACTIVE"
        self.sw.save()
        self.sw.refresh_from_db()
        self.assertFalse(self.sw.is_active)
        with self.outbox() as sent:
            send_session_reminders()
        self.assertEqual([], self.to(sent, self.sw))
