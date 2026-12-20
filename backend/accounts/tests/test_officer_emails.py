"""The RACC Officer's three emails (16 Dec 2026; design:
docs/superpowers/specs/2026-12-16-isa-recovery-and-officer-emails-design.md,
"Part 2"): a psychologist declines a record nobody holds, the weekly count of
records with no social worker, and a Transfer made by the ISA.

The clock is pinned in every test (`at`), never read.
"""

import json
from datetime import datetime, timezone as dt_timezone
from unittest.mock import patch

from django.core.management import call_command
from django.db import IntegrityError
from django.test import override_settings

from accounts import email_notifications
from accounts.email_notifications import KIND, SAFETY, kinds_for, send_weekly_unheld
from accounts.models import EmailOptOut, Role, User, WeeklyDigestSent
from accounts.tests.test_email_notifications import MailBase
from children.models import AssignmentRequest, Child
from children.tests.payloads import planted_text

# Manila is UTC+8: 00:00 UTC on a Monday is 8:00 AM there.
MON_8AM = datetime(2026, 12, 14, 0, 0, tzinfo=dt_timezone.utc)
MON_759 = datetime(2026, 12, 13, 23, 59, tzinfo=dt_timezone.utc)
TUE_NOON = datetime(2026, 12, 15, 4, 0, tzinfo=dt_timezone.utc)
# Wed 9:30 AM Manila: the clock every test here starts on, so none depends on
# the weekday it happens to run (the weekly digest is silent on Sundays and
# before Monday 8:00 AM).
WED_930 = datetime(2026, 12, 16, 1, 30, tzinfo=dt_timezone.utc)
SAT_NOON = datetime(2026, 12, 19, 4, 0, tzinfo=dt_timezone.utc)
SUN_NOON = datetime(2026, 12, 20, 4, 0, tzinfo=dt_timezone.utc)
NEXT_MON_9AM = datetime(2026, 12, 21, 1, 0, tzinfo=dt_timezone.utc)

REASON = "Quillon caseload is already full until March"


class OfficerMailBase(MailBase):
    def setUp(self):
        super().setUp()
        self.at(WED_930)
        # The feed sweep is throttled through the cache, which outlives a test.
        from django.core.cache import cache
        cache.clear()
        role = Role.objects.get_or_create(role_name=Role.OFFICER)[0]
        self.officer = User.objects.create_user(
            email="officer@t.ph", username="officer", password="pass12345",
            first_name="Corazon", last_name="Dizon", role=role)
        self.officer2 = User.objects.create_user(
            email="officer2@t.ph", username="officer2", password="pass12345",
            first_name="Dante", last_name="Reyes", role=role)

    def at(self, moment):
        patcher = patch("django.utils.timezone.now", return_value=moment)
        patcher.start()
        self.addCleanup(patcher.stop)

    def unheld(self, **fields):
        fields = {"first_name": "Ben", "last_name": "Lim", "fullname": "Ben Lim", **fields}
        return Child.objects.create(
            birth_date=self.born, case_type="Foster Care", case_category="Neglected", **fields)

    def decline(self, child, by=None):
        req = AssignmentRequest.objects.create(
            child=child, psychologist=self.psy, requested_by=self.admin)
        res = self._answer(req, "decline", user=by, reason=REASON)
        self.assertEqual(200, res.status_code, res.data)


class CatalogueTest(OfficerMailBase):
    def test_the_officer_has_the_three_in_order(self):
        self.assertEqual(["declined_unheld", "weekly_unheld", "isa_transfer"],
                         [k.key for k in kinds_for(self.officer)])
        for kind in kinds_for(self.officer):
            self.assertEqual(Role.OFFICER, kind.role)

    def test_the_profile_endpoint_lists_them_and_an_opt_out_is_stored(self):
        api = self._as(self.officer)
        res = api.get("/api/auth/me/email-notifications/")
        self.assertEqual(["declined_unheld", "weekly_unheld", "isa_transfer"],
                         [k["key"] for k in res.data["kinds"]])
        res = api.put("/api/auth/me/email-notifications/",
                      {"enabled": {"weekly_unheld": False}}, format="json")
        self.assertEqual(200, res.status_code)
        self.assertTrue(EmailOptOut.objects.filter(
            user=self.officer, kind="weekly_unheld").exists())
        # A kind of another role is still refused.
        res = api.put("/api/auth/me/email-notifications/",
                      {"enabled": {"case_request": False}}, format="json")
        self.assertEqual(400, res.status_code)


class DeclinedUnheldTest(OfficerMailBase):
    def test_an_unheld_record_emails_every_officer_once_without_the_reason(self):
        child = self.unheld()
        with self.outbox() as sent:
            self.decline(child)
        for officer in (self.officer, self.officer2):
            ((kind, payload),) = self.to(sent, officer)
            self.assertEqual("declined_unheld", kind)
            ref = self._ref(child)
            self.assertEqual(f"Marivic Bulan declined case {ref}, which has no social worker",
                             payload["subject"])
            self.assertIn("Open the record to read why.", payload["textContent"])
            self.assertIn(SAFETY, payload["textContent"])
            self.assertIn(f"/report/child/{child.pk}", payload["htmlContent"])
            self.assertNotIn("Quillon", json.dumps(payload))
        self.assertEqual([], self.to(sent, self.admin))

    def test_a_record_held_by_an_active_social_worker_emails_no_officer(self):
        with self.outbox() as sent:
            self.decline(self._held(self.sw))
        self.assertEqual([], self.to(sent, self.officer))
        self.assertEqual(["case_declined"], self.kinds_to(sent, self.sw))

    def test_a_record_held_by_an_archived_social_worker_emails_the_officers(self):
        child = self._held(self.other_sw)
        self.other_sw.status = User.ARCHIVED
        self.other_sw.save()
        with self.outbox() as sent:
            self.decline(child)
        self.assertEqual(["declined_unheld"], self.kinds_to(sent, self.officer))
        self.assertEqual([], self.to(sent, self.other_sw))

    def test_an_opted_out_officer_gets_nothing_and_the_other_still_does(self):
        EmailOptOut.objects.create(user=self.officer, kind="declined_unheld")
        with self.outbox() as sent:
            self.decline(self.unheld())
        self.assertEqual([], self.to(sent, self.officer))
        self.assertEqual(["declined_unheld"], self.kinds_to(sent, self.officer2))

    def test_an_archived_officer_gets_nothing(self):
        self.officer.status = User.ARCHIVED
        self.officer.save()
        with self.outbox() as sent:
            self.decline(self.unheld())
        self.assertEqual([], self.to(sent, self.officer))
        self.assertEqual(["declined_unheld"], self.kinds_to(sent, self.officer2))


class WeeklyUnheldTest(OfficerMailBase):
    def sweep(self, moment):
        self.at(moment)
        with self.outbox() as sent:
            queued = send_weekly_unheld()
        return queued, sent

    def test_it_sends_on_monday_at_eight_with_the_count_and_no_name(self):
        self.unheld()
        self.unheld(first_name="Cy", last_name="Tan", fullname="Cy Tan")
        queued, sent = self.sweep(MON_8AM)
        self.assertEqual(2, queued)
        ((kind, payload),) = self.to(sent, self.officer)
        self.assertEqual("weekly_unheld", kind)
        self.assertEqual("2 active records have no social worker", payload["subject"])
        self.assertIn("Open the casework desk", payload["textContent"])
        self.assertIn(SAFETY, payload["textContent"])
        everything = json.dumps(payload)
        for name in ("Ben", "Lim", "Cy", "Tan"):
            self.assertNotIn(f'"{name}', everything)
            self.assertNotIn(f" {name} ", everything)
        self.assertEqual([], self.to(sent, self.sw))

    def test_one_record_reads_in_the_singular(self):
        self.unheld()
        _, sent = self.sweep(MON_8AM)
        ((_, payload),) = self.to(sent, self.officer)
        self.assertEqual("1 active record has no social worker", payload["subject"])

    def test_not_before_eight_on_monday(self):
        self.unheld()
        queued, sent = self.sweep(MON_759)
        self.assertEqual((0, []), (queued, sent))
        self.assertFalse(WeeklyDigestSent.objects.exists())

    def test_not_on_sunday(self):
        self.unheld()
        queued, sent = self.sweep(SUN_NOON)
        self.assertEqual((0, []), (queued, sent))

    def test_later_in_the_week_still_sends_if_monday_was_missed(self):
        self.unheld()
        queued, _ = self.sweep(SAT_NOON)
        self.assertEqual(2, queued)

    def test_not_twice_in_a_week_even_back_to_back(self):
        self.unheld()
        first, _ = self.sweep(MON_8AM)
        second, sent = self.sweep(MON_8AM)
        third, _ = self.sweep(TUE_NOON)
        self.assertEqual((2, 0, 0), (first, second, third))
        self.assertEqual([], sent)
        self.assertEqual(2, WeeklyDigestSent.objects.count())

    def test_again_the_next_week(self):
        self.unheld()
        self.sweep(MON_8AM)
        queued, _ = self.sweep(NEXT_MON_9AM)
        self.assertEqual(2, queued)
        self.assertEqual({"2026-W51", "2026-W52"},
                         set(WeeklyDigestSent.objects.values_list("week", flat=True)))

    def test_nothing_when_no_record_is_unheld(self):
        self._held(self.sw)
        queued, sent = self.sweep(MON_8AM)
        self.assertEqual((0, []), (queued, sent))
        self.assertFalse(WeeklyDigestSent.objects.exists())

    def test_a_closed_unheld_record_is_not_counted(self):
        self.unheld(status=Child.INACTIVE, case_status=Child.STAGE_TERMINATED)
        queued, _ = self.sweep(MON_8AM)
        self.assertEqual(0, queued)

    def test_an_opted_out_or_archived_officer_is_skipped_and_not_claimed(self):
        self.unheld()
        EmailOptOut.objects.create(user=self.officer, kind="weekly_unheld")
        self.officer2.status = User.ARCHIVED
        self.officer2.save()
        queued, sent = self.sweep(MON_8AM)
        self.assertEqual((0, []), (queued, sent))
        self.assertFalse(WeeklyDigestSent.objects.exists())

    def test_a_failed_queue_gives_the_claim_back_and_the_next_sweep_sends(self):
        self.unheld()
        self.at(MON_8AM)
        with override_settings(BREVO_API_KEY="test-key"), \
                patch("accounts.email_notifications._queue", side_effect=RuntimeError("down")):
            self.assertEqual(0, send_weekly_unheld())
        self.assertFalse(WeeklyDigestSent.objects.exists())
        with self.outbox() as sent:
            self.assertEqual(2, send_weekly_unheld())
        self.assertEqual(2, len(sent))

    @override_settings(BREVO_API_KEY="")
    def test_with_no_mail_service_the_claim_stands_so_the_log_is_not_repeated(self):
        self.unheld()
        self.at(MON_8AM)
        self.assertEqual(0, send_weekly_unheld())
        self.assertEqual(2, WeeklyDigestSent.objects.count())

    def test_the_claim_is_unique(self):
        WeeklyDigestSent.objects.create(user=self.officer, week="2026-W51", kind="weekly_unheld")
        with self.assertRaises(IntegrityError):
            WeeklyDigestSent.objects.create(
                user=self.officer, week="2026-W51", kind="weekly_unheld")

    def test_the_limit_cannot_hold_it(self):
        """No actor, so nothing is counted and nothing is held."""
        self.unheld()
        with override_settings(EMAIL_LIMIT_PER_RECIPIENT_HOUR=1, EMAIL_LIMIT_PER_HOUR=1,
                               EMAIL_LIMIT_PER_DAY=1):
            queued, _ = self.sweep(MON_8AM)
        self.assertEqual(2, queued)

    def test_the_feed_sweep_and_the_reminder_run_both_send_it(self):
        self.unheld()
        self.at(MON_8AM)
        with self.outbox() as sent:
            email_notifications.maybe_sweep()
        self.assertEqual(2, len(sent))
        WeeklyDigestSent.objects.all().delete()
        from django.core.cache import cache
        cache.clear()
        from scheduling.reminders import send_session_reminders
        with self.outbox() as sent:
            report = send_session_reminders()
        self.assertEqual(2, report["weekly_unheld_mailed"])
        self.assertEqual(2, len(sent))
        with self.outbox() as sent:
            report = send_session_reminders(dry_run=True)
        self.assertEqual([], sent)


class IsaTransferTest(OfficerMailBase):
    def move(self, actor, source, target, children):
        res = self._as(actor).post("/api/children/transfer/", {
            "from_social_worker": source.pk, "to_social_worker": target.pk,
            "children": [c.pk for c in children]}, format="json")
        self.assertEqual(200, res.status_code, getattr(res, "data", None))

    def test_an_isa_move_emails_each_officer_once_for_the_whole_move(self):
        kids = [self._held(self.other_sw, first=f"K{i}") for i in range(3)]
        with self.outbox() as sent:
            self.move(self.admin, self.other_sw, self.sw, kids)
        for officer in (self.officer, self.officer2):
            ((kind, payload),) = self.to(sent, officer)
            self.assertEqual("isa_transfer", kind)
            self.assertEqual("The ISA moved 3 records", payload["subject"])
            self.assertIn("Ada Admin moved 3 records from Rosa Santos to Editha Pascua.",
                          payload["textContent"])
            self.assertIn("Open the casework desk", payload["textContent"])
            self.assertIn(SAFETY, payload["textContent"])
        self.assertEqual(["records_transferred"], self.kinds_to(sent, self.sw))

    def test_an_officer_move_emails_no_officer(self):
        kid = self._held(self.other_sw)
        with self.outbox() as sent:
            self.move(self.officer, self.other_sw, self.sw, [kid])
        self.assertEqual([], self.to(sent, self.officer))
        self.assertEqual([], self.to(sent, self.officer2))
        self.assertEqual(["records_transferred"], self.kinds_to(sent, self.sw))

    def test_an_opted_out_officer_is_not_emailed(self):
        EmailOptOut.objects.create(user=self.officer, kind="isa_transfer")
        kid = self._held(self.other_sw)
        with self.outbox() as sent:
            self.move(self.admin, self.other_sw, self.sw, [kid])
        self.assertEqual([], self.to(sent, self.officer))
        self.assertEqual(["isa_transfer"], self.kinds_to(sent, self.officer2))


class OfficerPrivacyTest(OfficerMailBase):
    """The planted-text search of the main privacy test, over the three new
    emails, with the decline reason planted as well."""

    def _sentinel(self, **fields):
        return Child.objects.create(
            first_name="Zyxwanita", last_name="Qorvath", fullname="Zyxwanita Qorvath",
            birth_date=self.born, case_type="Foster Care", case_category="Neglected",
            custodian_name="Brunhilda Vexley", referral_reason=REASON,
            **planted_text(), **fields)

    def test_no_officer_email_carries_the_child_or_the_reason(self):
        self.at(MON_8AM)
        with self.outbox() as sent:
            self.decline(self._sentinel())
            moved = self._sentinel(social_worker=self.other_sw)
            self.assertEqual(200, self._as(self.admin).post("/api/children/transfer/", {
                "from_social_worker": self.other_sw.pk, "to_social_worker": self.sw.pk,
                "children": [moved.pk]}, format="json").status_code)
            send_weekly_unheld()
        officer_mail = [(k, p) for k, p in sent
                        if p["to"][0]["email"] in (self.officer.email, self.officer2.email)]
        self.assertEqual({"declined_unheld", "weekly_unheld", "isa_transfer"},
                         {k for k, _ in officer_mail})
        sentinels = ("Zyxwanita", "Qorvath", "Brunhilda", "Vexley", "Quillon", "March",
                     "Foster Care", "Neglected", self.born.isoformat(),
                     *planted_text().values())
        for kind, payload in officer_mail:
            everything = json.dumps(payload, ensure_ascii=False).lower()
            for sentinel in sentinels:
                self.assertNotIn(sentinel.lower(), everything, f"{kind} carries {sentinel!r}")
