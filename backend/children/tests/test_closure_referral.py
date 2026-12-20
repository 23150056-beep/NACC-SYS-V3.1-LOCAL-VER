"""Closing a case takes several reasons and a where / who / when (20 Dec 2026)."""
from datetime import date, datetime, timezone as dt_timezone
from unittest.mock import patch

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from accounts.models import EmailOptOut, Role, User
from accounts.tests.test_email_notifications import MailBase
from children import termination as t
from children.models import Child, TerminationRecord
from children.tests.payloads import CLOSING
from children.tests.test_closure_reasons import ClosureBase

# Wednesday 21 Oct 2026, 10:00 in Manila.
NOW = datetime(2026, 10, 21, 2, 0, tzinfo=dt_timezone.utc)
GOOD = {**CLOSING, "referral_when": "2026-10-20"}


class _Clock:
    def setUp(self):
        super().setUp()
        p = patch("django.utils.timezone.now", return_value=NOW)
        p.start()
        self.addCleanup(p.stop)


class ManyReasonsTest(_Clock, ClosureBase):
    def _post(self, body, user=None):
        return self._as(user or self.psy).post(
            f"/api/children/{self.child.id}/terminate/", body, format="json")

    def test_several_reasons_are_stored_with_the_first_as_the_category(self):
        self._session()
        res = self._post({**GOOD, "reasons": [t.REFERRED, t.SESSIONS_COMPLETED, t.REFERRED],
                          "note": "Done."})
        self.assertEqual(200, res.status_code, res.data)
        rec = TerminationRecord.objects.get()
        self.assertEqual([t.REFERRED, t.SESSIONS_COMPLETED], rec.reasons)
        self.assertEqual(t.REFERRED, rec.reason_category)
        self.assertEqual(GOOD["referral_where"], rec.referral_where)
        self.assertEqual(date(2026, 10, 20), rec.referral_when)
        term = res.data["termination"]
        self.assertEqual([t.REFERRED, t.SESSIONS_COMPLETED], term["reasons"])
        self.assertEqual(GOOD["referral_who"], term["referral_who"])

    def test_one_unavailable_reason_refuses_the_whole_request(self):
        res = self._post({**GOOD, "reasons": [t.OTHER, t.SESSIONS_COMPLETED], "note": "x"})
        self.assertEqual(400, res.status_code)
        self.assertIn("No session is marked", res.data["reasons"])
        self.assertFalse(TerminationRecord.objects.exists())

    def test_legacy_single_reason_still_works(self):
        res = self._post({**GOOD, "reason_category": t.OTHER, "note": "x"})
        self.assertEqual(200, res.status_code, res.data)
        self.assertEqual([t.OTHER], TerminationRecord.objects.get().reasons)

    def test_the_isa_may_tick_several_outcomes(self):
        res = self._post({**GOOD, "reasons": ["Reunified with family", t.OTHER], "note": "x"},
                         user=self.admin)
        self.assertEqual(200, res.status_code, res.data)

    def test_every_missing_field_is_answered_under_its_own_key(self):
        res = self._post({"note": " "})
        self.assertEqual(400, res.status_code)
        self.assertEqual({"reasons", "note", "referral_where", "referral_who", "referral_when"},
                         set(res.data))
        self.assertEqual("Select at least one termination reason.", res.data["reasons"])
        self.assertEqual("Say where the child is going next.", res.data["referral_where"])
        self.assertEqual("Say who is receiving them.", res.data["referral_who"])
        self.assertEqual("Give the date of the referral or hand-over.", res.data["referral_when"])
        self.assertFalse(TerminationRecord.objects.exists())

    def test_text_is_trimmed_and_limited(self):
        res = self._post({**GOOD, "reasons": [t.OTHER], "note": "x", "referral_where": "  " + "a" * 201})
        self.assertEqual(400, res.status_code)
        self.assertIn("referral_where", res.data)
        res = self._post({**GOOD, "reasons": [t.OTHER], "note": "x", "referral_who": "  Dr. X  "})
        self.assertEqual(200, res.status_code, res.data)
        self.assertEqual("Dr. X", TerminationRecord.objects.get().referral_who)

    def test_the_date_must_be_a_date_within_a_year(self):
        for bad, key_sentence in (("soon", "Give the date"), ("2026-02-30", "Give the date"),
                                  ("2027-10-23", "more than a year"),
                                  ("2025-10-20", "more than a year")):
            res = self._post({**GOOD, "reasons": [t.OTHER], "note": "x", "referral_when": bad})
            self.assertEqual(400, res.status_code, bad)
            self.assertIn(key_sentence, res.data["referral_when"], bad)
        for ok in ("2027-10-21", "2025-10-21"):
            Child.objects.filter(pk=self.child.pk).update(status=Child.ACTIVE)
            res = self._post({**GOOD, "reasons": [t.OTHER], "note": "x", "referral_when": ok})
            self.assertEqual(200, res.status_code, (ok, res.data))

    def test_the_child_carries_the_new_fields(self):
        self._post({**GOOD, "reasons": [t.OTHER, t.REFERRED], "note": "x"})
        data = self._as(self.admin).get(f"/api/children/{self.child.id}/").data
        term = data["termination"]
        self.assertEqual([t.OTHER, t.REFERRED], term["reasons"])
        self.assertEqual(GOOD["referral_where"], term["referral_where"])
        self.assertEqual("2026-10-20", str(term["referral_when"]))
        self.assertEqual(term["reasons"], data["terminations"][0]["reasons"])

    def test_a_row_with_no_list_falls_back_to_its_category(self):
        TerminationRecord.objects.create(child=self.child, reason_category=t.OTHER, note="n")
        Child.objects.filter(pk=self.child.pk).update(status=Child.INACTIVE)
        term = self._as(self.admin).get(f"/api/children/{self.child.id}/").data["termination"]
        self.assertEqual([t.OTHER], term["reasons"])
        self.assertEqual("", term["referral_where"])
        self.assertIsNone(term["referral_when"])


class DataStepTest(TransactionTestCase):
    def test_old_rows_get_their_reason_in_the_list(self):
        executor = MigrationExecutor(connection)
        executor.migrate([("children", "0034_merge_counseling_retirement_and_answer_mailed_at")])
        old = executor.loader.project_state(
            [("children", "0034_merge_counseling_retirement_and_answer_mailed_at")]).apps
        c = old.get_model("children", "Child").objects.create(fullname="Old Row")
        rec = old.get_model("children", "TerminationRecord").objects.create(
            child=c, reason_category="Other", note="n")
        executor = MigrationExecutor(connection)
        executor.migrate([("children", "0035_closure_reasons_and_referral")])
        new = executor.loader.project_state([("children", "0035_closure_reasons_and_referral")]).apps
        row = new.get_model("children", "TerminationRecord").objects.get(pk=rec.pk)
        self.assertEqual(["Other"], row.reasons)
        self.assertEqual("", row.referral_where)
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())


class CaseClosedEmailTest(MailBase):
    NOTE = "Zebrafish closing note"
    WHERE = "Quuxville Annex"
    WHO = "Mx. Frobnitz Officer"

    def _close(self, user, psychologist=True):
        if psychologist:
            self.child.assigned_psychologist = self.psy
            self.child.save(update_fields=["assigned_psychologist"])
        return self._as(user).post(
            f"/api/children/{self.child.id}/terminate/",
            {"reasons": ["Other"], "note": self.NOTE, "referral_where": self.WHERE,
             "referral_who": self.WHO, "referral_when": "2026-10-20"}, format="json")

    def test_told_when_a_psychologist_or_the_isa_closes(self):
        for closer, name in ((self.psy, "Marivic Bulan"), (self.admin, "Ada Admin")):
            Child.objects.filter(pk=self.child.pk).update(status=Child.ACTIVE)
            with self.outbox() as sent:
                res = self._close(closer)
            self.assertEqual(200, res.status_code, res.data)
            mail = self.to(sent, self.sw)
            self.assertEqual(["case_closed"], [k for k, _ in mail])
            payload = mail[0][1]
            ref = self._ref(self.child)
            self.assertEqual(f"Case {ref} was closed by {name}", payload["subject"])
            body = payload["textContent"] + payload["htmlContent"]
            self.assertIn(ref, body)
            self.assertIn("October 21, 2026", body)
            everything = payload["subject"] + body
            for secret in ("Ana", "Cruz", self.NOTE, self.WHERE, self.WHO):
                self.assertNotIn(secret, everything)
            self.assertIn(f"for={self.sw.pk}", payload["textContent"])

    def test_not_told_when_inactive_absent_or_opted_out(self):
        self.sw.status = User.ARCHIVED
        self.sw.save()
        with self.outbox() as sent:
            self._close(self.admin)
        self.assertEqual([], [k for k, _ in sent if k == "case_closed"])
        self.sw.status = User.ACTIVE
        self.sw.save()
        Child.objects.filter(pk=self.child.pk).update(status=Child.ACTIVE, social_worker=None)
        with self.outbox() as sent:
            self.assertEqual(200, self._close(self.admin).status_code)
        self.assertEqual([], [k for k, _ in sent if k == "case_closed"])
        Child.objects.filter(pk=self.child.pk).update(status=Child.ACTIVE, social_worker=self.sw)
        EmailOptOut.objects.create(user=self.sw, kind="case_closed")
        with self.outbox() as sent:
            self.assertEqual(200, self._close(self.admin).status_code)
        self.assertEqual([], self.to(sent, self.sw))

    def test_the_social_worker_sees_the_archived_line_in_the_feed(self):
        self._close(self.admin)
        feed = self._as(self.sw).get("/api/activity/").data
        self.assertTrue(any(r["action"] == "archived" for r in feed), feed)
