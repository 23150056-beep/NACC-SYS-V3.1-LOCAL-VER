"""The social-workers list and the casework desk's one request (WP4 of the
Officer plan): GET /api/social-workers/ and GET /api/casework/overview/.

* Who may ask: the first for `SEES_EVERY_RECORD`, the second for
  `OVERSEES_CASEWORK`; a social worker, a psychologist and nobody signed in are
  refused (403, 403, 401).
* What it carries: exactly the four queues about records, picked by key, and the
  workload, with every holder of an active record in it.
* What it never carries: anything of IT's. A sentinel is planted in every IT
  field (people, sign-ins, health, the version, the security log, a temporary
  password, a lockout, an access request, an address of an account with no
  name) and the whole response is searched for each.
* The ISA's console is unchanged: it still falls back to an address on purpose.
"""
import json
import os
from unittest.mock import patch

from django.test import override_settings

from accounts import admin_overview, display
from accounts.models import Role, SmsSend, User
from accounts.tests.test_admin_overview import URL as CONSOLE_URL, ConsoleCase, at, restamp
from activity.models import ActivityLog
from assistant.models import AssistantJob
from children.models import AssignmentRequest, Child

DESK = "/api/casework/overview/"
WORKERS = "/api/social-workers/"


class DeskCase(ConsoleCase):
    def setUp(self):
        super().setUp()
        self.roles[Role.OFFICER] = Role.objects.get_or_create(role_name=Role.OFFICER)[0]
        self.officer = self.person("officer@t.ph", "Corazon", "Dizon", Role.OFFICER)

    def desk(self, user=None):
        response = self.as_user(user or self.officer).get(DESK)
        self.assertEqual(response.status_code, 200, getattr(response, "data", None))
        return response.data

    def queue(self, key, data=None):
        return next(n for n in (data or self.desk())["needs"] if n["key"] == key)

    def workers(self, user=None):
        response = self.as_user(user or self.officer).get(WORKERS)
        self.assertEqual(response.status_code, 200, getattr(response, "data", None))
        return response.data


class WhoMayAskTest(DeskCase):
    def test_the_officer_and_the_isa_are_answered_by_both(self):
        for user in (self.officer, self.admin):
            self.assertEqual(self.as_user(user).get(DESK).status_code, 200, user.email)
            self.assertEqual(self.as_user(user).get(WORKERS).status_code, 200, user.email)

    def test_a_social_worker_and_a_psychologist_are_refused_both(self):
        for user in (self.editha, self.bulan):
            self.assertEqual(self.as_user(user).get(DESK).status_code, 403, user.email)
            self.assertEqual(self.as_user(user).get(WORKERS).status_code, 403, user.email)

    def test_nobody_signed_in_is_asked_to_sign_in(self):
        self.assertEqual(self.as_user(None).get(DESK).status_code, 401)
        self.assertEqual(self.as_user(None).get(WORKERS).status_code, 401)

    def test_both_only_read(self):
        self.assertEqual(self.client.post(DESK, {}, format="json").status_code, 405)
        self.assertEqual(self.client.post(WORKERS, {}, format="json").status_code, 405)

    def test_the_console_is_still_the_administrators_alone(self):
        self.assertEqual(self.as_user(self.officer).get(CONSOLE_URL).status_code, 403)
        self.assertEqual(self.client.get(CONSOLE_URL).status_code, 200)


class TheSocialWorkerListTest(DeskCase):
    def test_active_social_workers_with_their_active_records_and_whether_they_may_hold(self):
        self.child("Ana", "Cruz", social_worker=self.editha)
        self.child("Ben", "Lim", social_worker=self.editha)
        self.child("Cara", "Diaz", social_worker=self.editha, status=Child.INACTIVE)
        self.assertEqual(
            self.workers(),
            [{"id": self.editha.pk, "name": "Editha Pascua", "active": True, "records": 2,
              "may_hold": True},
             {"id": self.rosa.pk, "name": "Rosa Santos", "active": True, "records": 0,
              "may_hold": True}])

    def test_a_holder_that_cannot_hold_any_more_is_listed_so_its_records_can_move(self):
        gone = self.person("gone@t.ph", "Old", "Worker", Role.STAFF, status=User.ARCHIVED)
        promoted = self.person("prom@t.ph", "Pia", "Promoted", Role.PSYCHOLOGIST)
        quiet = self.person("quiet@t.ph", "Quin", "Quiet", Role.STAFF, status=User.ARCHIVED)
        self.child("Ana", "Cruz", social_worker=gone)
        self.child("Ben", "Lim", social_worker=promoted)
        self.child("Cara", "Diaz", social_worker=quiet, status=Child.INACTIVE)
        rows = {r["name"]: r for r in self.workers()}
        self.assertEqual(rows["Old Worker"],
                         {"id": gone.pk, "name": "Old Worker", "active": False, "records": 1,
                          "may_hold": False})
        self.assertEqual(rows["Pia Promoted"],
                         {"id": promoted.pk, "name": "Pia Promoted", "active": True, "records": 1,
                          "may_hold": False})
        # Nothing active held, and no longer an account: not listed.
        self.assertNotIn("Quin Quiet", rows)
        # Nobody else: not the ISA, an Officer, a psychologist with no records.
        self.assertEqual({"Editha Pascua", "Rosa Santos", "Old Worker", "Pia Promoted"},
                         set(rows))

    def test_the_isa_and_the_officer_are_shown_the_same_list(self):
        self.child("Ana", "Cruz", social_worker=self.editha)
        self.assertEqual(self.workers(self.admin), self.workers(self.officer))

    def test_no_address_and_nothing_but_the_five_fields(self):
        nameless = User.objects.create_user(
            email="nobody@secret.example", username="nobody@secret.example",
            password="pass12345", role=self.roles[Role.STAFF])
        body = self.as_user(self.officer).get(WORKERS).content.decode()
        self.assertNotIn("@", body)
        self.assertNotIn("secret.example", body)
        row = next(r for r in self.workers() if r["id"] == nameless.pk)
        self.assertEqual(row["name"], f"{display.UNNAMED} #{nameless.pk}")
        for r in self.workers():
            self.assertEqual({"id", "name", "active", "records", "may_hold"}, set(r))

    def test_two_nameless_holders_can_be_told_apart_without_an_address(self):
        ids = []
        for n in (1, 2):
            u = User.objects.create_user(
                email=f"nobody{n}@secret.example", username=f"nobody{n}@secret.example",
                password="pass12345", role=self.roles[Role.STAFF])
            ids.append(u.pk)
        rows = [r for r in self.workers() if r["id"] in ids]
        self.assertEqual(2, len({r["name"] for r in rows}))
        self.assertNotIn("@", json.dumps(rows))

    def test_it_is_one_query_however_many_workers_there_are(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        client = self.as_user(self.officer)
        client.get(WORKERS)
        with CaptureQueriesContext(connection) as few:
            client.get(WORKERS)
        for i in range(6):
            worker = self.person(f"w{i}@t.ph", "Wen", f"Worker{i}", Role.STAFF)
            self.child(f"Kid{i}", "Held", social_worker=worker)
        with CaptureQueriesContext(connection) as many:
            client.get(WORKERS)
        self.assertEqual(len(few), len(many))


class TheShapeTest(DeskCase):
    def test_the_top_level_keys_and_the_four_queues_in_order(self):
        data = self.desk()
        self.assertEqual({"generated_at", "needs", "workload"}, set(data))
        self.assertEqual(["stuck_requests", "no_social_worker", "archived_holder", "duplicates"],
                         [n["key"] for n in data["needs"]])
        self.assertEqual({"records"}, {n["group"] for n in data["needs"]})
        self.assertEqual("2026-10-14T15:37:12+08:00", data["generated_at"])

    def test_never_the_queues_about_accounts(self):
        keys = {n["key"] for n in self.desk()["needs"]}
        for it in ("access_requests", "lockouts", "temp_passwords", "names_to_fix"):
            self.assertNotIn(it, keys)

    def test_the_no_social_worker_hint_names_both_in_both_answers(self):
        self.child("Ana", "Cruz")
        said = "Only the ISA and the RACC Officer can open them until a social worker is assigned"
        self.assertEqual(said, self.queue("no_social_worker")["hint"])
        self.assertEqual(said, self.need("no_social_worker")["hint"])

    def test_the_isa_gets_the_same_queues_as_the_officer(self):
        gone = self.person("gone@t.ph", "Old", "Worker", Role.STAFF, status=User.ARCHIVED)
        self.child("Ana", "Cruz")
        held = self.child("Ben", "Lim", social_worker=gone, assigned_psychologist=self.bulan)
        AssignmentRequest.objects.create(
            child=self.child("Cara", "Diaz", social_worker=self.editha),
            psychologist=self.reyes, requested_by=self.editha)
        restamp(AssignmentRequest, AssignmentRequest.objects.get().pk, created_at=at(days=9))
        self.child("Ben", "Lim", birth_date=held.birth_date)
        for key in ("stuck_requests", "no_social_worker", "archived_holder", "duplicates"):
            self.assertEqual(self.need(key), self.queue(key), key)

    def test_a_link_is_one_the_officer_can_open(self):
        gone = self.person("gone@t.ph", "Old", "Worker", Role.STAFF, status=User.ARCHIVED)
        self.child("Ana", "Cruz")
        self.child("Ben", "Lim", social_worker=gone)
        data = self.desk()
        links = [n["link"] for n in data["needs"]] + [
            i["link"] for n in data["needs"] for i in n["items"]]
        self.assertTrue(links)
        for link in links:
            self.assertTrue(link.startswith("/children"), link)
        self.assertNotIn("/users", json.dumps(data))


class WorkloadTest(DeskCase):
    def test_every_holder_of_an_active_record_is_listed_marked_when_it_cannot_hold(self):
        gone = self.person("gone@t.ph", "Old", "Worker", Role.STAFF, status=User.ARCHIVED)
        promoted = self.person("prom@t.ph", "Pia", "Promoted", Role.PSYCHOLOGIST)
        self.child("Ana", "Cruz", social_worker=self.editha)
        self.child("Ben", "Lim", social_worker=gone)
        self.child("Cara", "Diaz", social_worker=promoted)
        self.child("Dino", "Reyes", social_worker=promoted)
        rows = {r["name"]: r for r in self.desk()["workload"]["social_workers"]}
        self.assertEqual(
            rows,
            {"Pia Promoted": {"id": promoted.pk, "name": "Pia Promoted", "active": 2,
                              "inactive_account": False, "may_hold": False},
             "Editha Pascua": {"id": self.editha.pk, "name": "Editha Pascua", "active": 1,
                               "inactive_account": False, "may_hold": True},
             "Old Worker": {"id": gone.pk, "name": "Old Worker", "active": 1,
                            "inactive_account": True, "may_hold": False},
             "Rosa Santos": {"id": self.rosa.pk, "name": "Rosa Santos", "active": 0,
                             "inactive_account": False, "may_hold": True}})

    def test_the_psychologists_and_the_unassigned_are_there(self):
        self.child("Ana", "Cruz", assigned_psychologist=self.bulan)
        self.child("Ben", "Lim")
        workload = self.desk()["workload"]
        self.assertEqual(
            {"psychologists", "social_workers", "unassigned", "no_availability", "on_leave"},
            set(workload))
        self.assertEqual(1, workload["unassigned"])
        self.assertEqual(1, next(p for p in workload["psychologists"]
                                 if p["name"] == "Marivic Bulan")["active"])

    def test_the_consoles_workload_is_unchanged_for_the_isa(self):
        promoted = self.person("prom@t.ph", "Pia", "Promoted", Role.PSYCHOLOGIST)
        self.child("Ana", "Cruz", social_worker=self.editha)
        self.child("Cara", "Diaz", social_worker=promoted)
        rows = self.overview()["workload"]["social_workers"]
        self.assertEqual({"Editha Pascua", "Rosa Santos"}, {r["name"] for r in rows})
        for row in rows:
            self.assertEqual({"id", "name", "active", "inactive_account"}, set(row))


class NamesNeverFallBackToAnAddressTest(DeskCase):
    def test_a_nameless_account_is_not_an_address_on_the_desk_but_is_on_the_console(self):
        nameless_sw = User.objects.create_user(
            email="nameless-sw@secret.example", username="nameless-sw@secret.example",
            password="pass12345", role=self.roles[Role.STAFF], status=User.ARCHIVED)
        nameless_psy = User.objects.create_user(
            email="nameless-psy@secret.example", username="nameless-psy@secret.example",
            password="pass12345", role=self.roles[Role.PSYCHOLOGIST])
        self.child("Ana", "Cruz", social_worker=nameless_sw)
        stuck = self.child("Ben", "Lim", social_worker=self.editha)
        AssignmentRequest.objects.create(child=stuck, psychologist=nameless_psy,
                                         requested_by=self.editha)
        restamp(AssignmentRequest, AssignmentRequest.objects.get().pk, created_at=at(days=9))

        body = self.as_user(self.officer).get(DESK).content.decode()
        self.assertNotIn("secret.example", body)
        self.assertNotIn("@", body)
        self.assertIn(display.UNNAMED, body)
        # The ISA's answer keeps its address, on purpose.
        isa = json.dumps(self.overview())
        self.assertIn("nameless-sw@secret.example", isa)
        self.assertIn("nameless-psy@secret.example", isa)

    def test_a_short_name_is_the_same_on_both(self):
        stuck = self.child("Ben", "Lim", social_worker=self.editha)
        AssignmentRequest.objects.create(child=stuck, psychologist=self.bulan,
                                         requested_by=self.editha)
        restamp(AssignmentRequest, AssignmentRequest.objects.get().pk, created_at=at(days=9))
        sub = self.queue("stuck_requests")["items"][0]["sub"]
        self.assertEqual("Asked M. Bulan 9 days ago", sub)
        self.assertEqual(sub, self.need("stuck_requests")["items"][0]["sub"])


class ItCarriesNothingOfIts(DeskCase):
    @override_settings(SMS_PROVIDER="semaphore", SMS_API_KEY="k")
    def test_no_sentinel_planted_in_an_it_field_comes_back(self):
        sentinel = {name: f"ZZIT-{name}-ZZ" for name in (
            "pending_name", "pending_email", "temp_name", "temp_email", "lockout_email",
            "log_label", "signin_name", "version", "job_text", "dormant")}
        # A new self sign-up, with its name and its address.
        self.person(f"{sentinel['pending_email']}@t.ph", sentinel["pending_name"], "Applicant",
                    Role.ADMINISTRATOR, self_signup=True)
        # An account on a temporary password, and one dormant.
        # (administrators: the people on the desk are social workers and
        # psychologists, and those names are the desk's own to show)
        self.person(f"{sentinel['temp_email']}@t.ph", sentinel["temp_name"], "Temp",
                    Role.ADMINISTRATOR, must_change_password=True)
        old = self.person(f"{sentinel['dormant']}@t.ph", sentinel["dormant"], "Quiet",
                          Role.ADMINISTRATOR)
        restamp(User, old.pk, created_at=at(days=90))
        # A lockout, and a sign-in, and a security line.
        self.lockout_row(f"{sentinel['lockout_email']}@t.ph")
        ActivityLog.objects.create(actor=self.rosa, action=ActivityLog.LOGIN,
                                   category=ActivityLog.SECURITY, entity_type="User",
                                   entity_label=sentinel["signin_name"])
        ActivityLog.objects.create(actor=self.admin, action=ActivityLog.UPDATED,
                                   category=ActivityLog.USER, entity_type="User",
                                   entity_id=self.rosa.pk, kind=ActivityLog.KIND_RESET,
                                   entity_label=f"{sentinel['log_label']} — password reset")
        # An account with no name, on a record, and its address.
        nameless = User.objects.create_user(
            email="ZZIT-nameless@t.ph", username="ZZIT-nameless@t.ph", password="pass12345",
            role=self.roles[Role.STAFF], status=User.ARCHIVED)
        self.child("Ana", "Cruz", social_worker=nameless)
        self.child("Ben", "Lim")
        # The assistant's reads, the spend record, the version, the health lines.
        AssistantJob.objects.create(job_type="brief", input_ref="child:1",
                                    output_text=sentinel["job_text"], created_by=self.bulan)
        SmsSend.objects.create(kind="custodian_booked", route="normal", credits=1,
                               outcome="sent", message_id="ZZIT-MSG", subject="ZZIT-SUBJ",
                               number_hash="h" * 64, number_tail="ZZIT", requested_by=self.editha)

        with patch.dict(os.environ, {"RENDER_GIT_COMMIT": sentinel["version"]}):
            response = self.as_user(self.officer).get(DESK)
        self.assertEqual(200, response.status_code)
        body = response.content.decode()
        # The records themselves ARE there, so a clean result means something.
        self.assertGreater(self.queue("no_social_worker", response.data)["count"], 0)
        self.assertIn(display.UNNAMED, body)
        for name, text in sentinel.items():
            self.assertNotIn(text, body, f"{name} reached the casework desk")
        for text in ("ZZIT-", "number_tail", "number_hash", "@", "md5$", "pbkdf2"):
            self.assertNotIn(text, body)
        # And the shape says so: no section of the console is there at all.
        for section in ("health", "version", "people", "security_log", "security_log_more"):
            self.assertNotIn(section, response.data)

    def test_a_search_of_the_whole_console_does_find_them_so_the_test_above_means_something(self):
        self.person("ZZIT-visible@t.ph", "ZZIT-Visible", "Applicant", Role.ADMINISTRATOR,
                    self_signup=True)
        self.assertIn("ZZIT-Visible", self.client.get(CONSOLE_URL).content.decode())


class EveryOtherIsaDoorStaysShutTest(DeskCase):
    """The Officer is never IT: every door only an administrator passes."""

    def test_the_officer_is_refused_each(self):
        target = self.rosa.pk
        child = self.child("Ana", "Cruz").pk
        doors = [
            ("get", "/api/admin/overview/"), ("get", "/api/users/"),
            ("get", f"/api/users/{target}/"),
            ("get", f"/api/users/{target}/activity/"), ("post", "/api/users/"),
            ("patch", f"/api/users/{target}/"), ("put", f"/api/users/{target}/"),
            ("post", f"/api/users/{target}/archive/"),
            ("post", f"/api/users/{target}/reactivate/"),
            ("post", f"/api/users/{target}/reset-password/"),
            ("get", "/api/roles/"), ("get", "/api/sms-test/"), ("post", "/api/sms-test/"),
            ("post", "/api/email-test/"), ("get", "/api/assistant/settings/"),
            ("put", "/api/assistant/settings/"), ("get", "/api/assistant/metrics/"),
            ("get", "/api/assistant/model-health/"), ("post", "/api/assistant/check/"),
            ("get", "/api/assistant/unanswered/"),
            ("get", f"/api/assistant/access-log/child/{child}/"),
            ("put", "/api/agency-profile/"), ("patch", "/api/agency-profile/"),
        ]
        client = self.as_user(self.officer)
        for method, path in doors:
            response = (client.get(path) if method == "get"
                        else getattr(client, method)(path, {}, format="json"))
            self.assertEqual(403, response.status_code, f"{method.upper()} {path}")

    def test_the_route_table_leaves_no_administrator_only_door_open_to_the_officer(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                            "config", "tests", "route_table.json")
        table = json.load(open(path))
        opened = []
        for route, cells in table.items():
            others = [cells[c] for c in ("psy", "sw_own", "sw_other")]
            if cells["isa"] != "refused" and all(c == "refused" for c in others):
                if cells["officer"] != "refused":
                    opened.append(route)
        # What the Officer was given in WP4 and nothing else: the casework desk,
        # the list of social workers, Transfer and Remove duplicate - and, since
        # 16 Dec 2026, moving a psychologist's children (asking, not assigning).
        self.assertEqual(["GET api/casework/overview/", "GET api/social-workers/",
                          "POST api/children/<pk>/remove-duplicate/",
                          "POST api/children/reassign-psychologist/",
                          "POST api/children/transfer/"], sorted(opened))
