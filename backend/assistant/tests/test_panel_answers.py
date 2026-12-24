"""What an answer carries for the panel: totals, links, and the filters it can
change in place."""
from datetime import datetime, time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role
from assistant import tools
from assistant.models import AssistantSetting
from assistant.tests.test_tool_resolvers import ResolverTestBase
from children.models import Child
from scheduling.models import Appointment, AvailabilityBlock

URL = "/api/assistant/followup/"


class PanelBase(ResolverTestBase):
    def setUp(self):
        # A Wednesday morning, Manila.
        clock = patch("django.utils.timezone.now", return_value=timezone.make_aware(
            datetime(2026, 10, 7, 10, 0)))
        clock.start()
        self.addCleanup(clock.stop)
        super().setUp()
        self.sw = self._social_worker()
        # The Officer's row is the migration's.
        self.officer = get_user_model().objects.create_user(
            email="o@racco1.gov.ph", username="o", password="pass1234",
            role=Role.objects.get_or_create(role_name=Role.OFFICER)[0])
        cfg = AssistantSetting.load()
        cfg.enabled = True
        cfg.save()

    def _followup(self, user, tool, args):
        client = APIClient()
        client.force_authenticate(user)
        return client.post(URL, {"tool": tool, "args": args, "label": "x"}, format="json")


class TotalsTest(PanelBase):
    def test_availability_total_counts_past_the_cut(self):
        for weekday in range(7):
            for hour in range(8, 13):
                AvailabilityBlock.objects.create(
                    psychologist=self.psy, weekday=weekday,
                    start_time=time(hour), end_time=time(hour + 1))
        out = self._resolve(self.admin, "find_availability", {"when": "next_week"})
        self.assertEqual(25, len(out["items"]))
        self.assertEqual(35, out["total"])

    def test_unassigned_total_counts_past_the_cut(self):
        for n in range(43):
            Child.objects.create(fullname=f"Child {n:02d}")
        out = self._resolve(self.admin, "list_unassigned_children", {})
        self.assertEqual(40, len(out["items"]))
        self.assertEqual(43, out["total"])


class AppointmentLinksTest(PanelBase):
    def setUp(self):
        super().setUp()
        self.mine.social_worker = self.sw
        self.mine.save()
        for child, hour in ((self.mine, 13), (self.theirs, 15)):
            Appointment.objects.create(
                child=child, psychologist=self.psy,
                start=timezone.make_aware(datetime(2026, 10, 7, hour, 0)))

    def test_each_row_says_which_session_and_when(self):
        first = self._resolve(self.admin, "list_my_appointments", {"when": "today"})["items"][0]
        self.assertEqual(self.mine.id, first["child_id"])
        self.assertEqual(Appointment.objects.get(child=self.mine).id, first["id"])
        self.assertEqual("2026-10-07T13:00:00+08:00", first["start"])
        self.assertEqual("Maria Santos", first["child"])

    def test_the_officer_links_every_child(self):
        items = self._resolve(self.officer, "list_my_appointments", {"when": "today"})["items"]
        self.assertEqual([self.mine.id, self.theirs.id], [i["child_id"] for i in items])

    def test_a_masked_child_has_no_id_to_link(self):
        # A social worker is answered about their own records only, so the mask
        # is forced to show the row cannot leak an id where a name is hidden.
        with patch("scheduling.visibility.shows_name", return_value=False):
            items = self._resolve(self.sw, "list_my_appointments", {"when": "today"})["items"]
        self.assertEqual([None], [i["child_id"] for i in items])
        self.assertNotIn("Maria", str(items))


class FlagsEchoTest(PanelBase):
    def test_it_says_the_state_and_the_period(self):
        echo = lambda args: tools.validate("list_self_report_flags", args).echo
        self.assertEqual("Looking up: unreviewed flagged self-reports, any time", echo({}))
        self.assertEqual("Looking up: all flagged self-reports, this month",
                         echo({"state": "all", "period": "this_month"}))


class FiltersTest(PanelBase):
    CALLS = (
        ("list_my_appointments", {"when": "today"}),
        ("find_availability", {"when": "this_week"}),
        ("list_self_report_flags", {}),
        ("list_self_report_flags", {"state": "unreviewed", "period": "tomorrow"}),
        ("get_statistics", {}),
        ("get_statistics", {"measure": "intake"}),
        ("get_statistics", {"measure": "closures", "by": "month"}),
        ("get_statistics", {"measure": "sessions", "period": "next_week"}),
        ("get_statistics", {"measure": "first_session_wait"}),
        ("get_statistics", {"measure": "pre_assessments", "by": "sex"}),
    )

    def test_every_option_offered_validates_and_resolves(self):
        for user in (self.psy, self.sw, self.officer, self.admin):
            for tool, args in self.CALLS:
                first = self._followup(user, tool, args).data
                self.assertTrue(first["ok"], first)
                for f in first["filters"]:
                    self.assertIn(f["value"], [o["value"] for o in f["options"]], f)
                    for option in f["options"]:
                        changed = {**first["args"], f["param"]: option["value"]}
                        if option["value"] is None:
                            del changed[f["param"]]
                        with self.subTest(user=user.email, tool=tool,
                                          param=f["param"], value=option["value"]):
                            res = self._followup(user, tool, changed)
                            self.assertEqual(200, res.status_code, res.data)
                            self.assertTrue(res.data["ok"], res.data)
                            # Accepted as asked, not fallen back to a total.
                            now = {x["param"]: x["value"] for x in res.data["filters"]}
                            self.assertEqual(option["value"], now[f["param"]])

    def _filters(self, user, tool, args):
        return {f["param"]: [o["value"] for o in f["options"]]
                for f in self._followup(user, tool, args).data["filters"]}

    def test_only_what_the_resolver_accepts_is_offered(self):
        self.assertIn("psychologist", self._filters(self.admin, "get_statistics", {})["by"])
        self.assertNotIn("psychologist", self._filters(self.psy, "get_statistics", {})["by"])
        self.assertNotIn("period", self._filters(self.admin, "get_statistics", {}))
        self.assertEqual({}, self._filters(self.admin, "get_statistics",
                                           {"measure": "pre_assessments"}))
        for tool in ("list_care_gaps", "list_unassigned_children"):
            self.assertEqual({}, self._filters(self.admin, tool, {}))
        self.assertEqual({}, self._filters(self.admin, "search_children_by_concern",
                                           {"concern": "anxiety"}))

    def test_args_are_the_ones_the_answer_used(self):
        res = self._followup(self.admin, "get_statistics",
                             {"by": "month", "period": "this_year"}).data
        self.assertEqual("none", res["args"]["by"])
        self.assertNotIn("period", res["args"])

    def test_the_typed_door_carries_them_too(self):
        from assistant import services
        client = APIClient()
        client.force_authenticate(self.admin)
        with patch.object(services.OllamaClient, "choose_tool",
                          return_value=("find_availability", {"when": "bukas"})):
            res = client.post("/api/assistant/ask/", {"question": "who is free?"},
                              format="json")
        self.assertEqual({"when": "tomorrow"}, res.data["args"])
        self.assertEqual("tomorrow", res.data["filters"][0]["value"])


class TransferredSessionTest(PanelBase):
    """A session kept from before a transfer: the psychologist still sees it, but
    the child's record is not theirs to open any more."""

    def setUp(self):
        super().setUp()
        for child, hour in ((self.mine, 13), (self.theirs, 14)):
            Appointment.objects.create(
                child=child, psychologist=self.psy,
                start=timezone.make_aware(datetime(2026, 10, 7, hour, 0)))

    def _strip(self):
        client = APIClient()
        client.force_authenticate(self.psy)
        rows = client.get("/api/reports/dashboard/").data["today_schedule"]
        return {r["child_id"]: r["can_open"] for r in rows}

    def _links(self):
        out = self._resolve(self.psy, "list_my_appointments", {"when": "today"})
        return [i["child_id"] for i in out["items"]]

    def test_the_transferred_child_cannot_be_opened(self):
        self.assertEqual({self.mine.id: True, self.theirs.id: False}, self._strip())
        self.assertEqual([self.mine.id, None], self._links())

    def test_a_closed_case_of_their_own_still_opens(self):
        Child.objects.filter(pk__in=[self.mine.pk, self.theirs.pk]).update(status=Child.INACTIVE)
        self.assertEqual({self.mine.id: True, self.theirs.id: False}, self._strip())
        self.assertEqual([self.mine.id, None], self._links())
