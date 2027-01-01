"""The how-to answers: what they say, who gets them, and what still reaches
the model."""
import html
import re
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.db import connection
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext

from accounts.models import Role
from assistant import howto, services
from assistant.management.commands.ai_eval import CHAT_CASES
from assistant.models import AssistantJob

from .test_redact import ASK, ChatAskBase, fake_model, person

SRC = Path(settings.BASE_DIR).parent / "frontend" / "src"
ADMIN, OFFICER, PSYCH, STAFF = (Role.ADMINISTRATOR, Role.OFFICER,
                                Role.PSYCHOLOGIST, Role.STAFF)
ROLES = (ADMIN, OFFICER, PSYCH, STAFF)


def source(path):
    """A screen's source as it reads: comments out, entities and escapes in."""
    text = (SRC / path).read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)^\s*//.*$|(?<=\s)//\s.*$", "", text)
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), text)
    return html.unescape(text).replace("\\'", "'")


def every_topic():
    for role in ROLES:
        for group in howto.browse(role):
            for topic in group["topics"]:
                yield role, topic


class TheTableTest(SimpleTestCase):
    def test_how_many_topics_each_role_has(self):
        counts = {role: sum(1 for r, _ in every_topic() if r == role) for role in ROLES}
        self.assertEqual({ADMIN: 20, OFFICER: 13, PSYCH: 13, STAFF: 9}, counts)
        self.assertEqual(24, len(howto.TOPICS))

    def test_each_topic_has_two_to_four_short_steps_without_dashes(self):
        for role, topic in every_topic():
            with self.subTest(role=role, topic=topic["id"]):
                self.assertTrue(2 <= len(topic["steps"]) <= 4, topic["steps"])
                for line in [*topic["steps"], topic["note"], topic["title"]]:
                    self.assertLess(len(line), 120)
                    self.assertNotIn("\u2014", line)

    def test_every_quoted_label_is_drawn_by_the_file_it_names(self):
        quoted = {label for _, t in every_topic() for step in t["steps"]
                  for label in re.findall(r"\*\*(.+?)\*\*", step)}
        self.assertEqual(set(), quoted - set(howto.LABELS))
        self.assertEqual(set(), set(howto.LABELS) - quoted, "a label nothing quotes")
        for label, files in howto.LABELS.items():
            for path in (files,) if isinstance(files, str) else files:
                with self.subTest(label=label, file=path):
                    self.assertRegex(source(path), rf"(?<!\w){re.escape(label)}(?!\w)")

    def test_every_link_is_a_route_the_role_may_open(self):
        app = source("App.jsx")
        roles_js = source("config/roles.js")
        routes = {}
        for path, element in re.findall(r'<Route path="([^"]+)" element=\{(.*?)\} />', app):
            gate = re.search(r"roles=\{(.*?)\}>", element)
            routes[path] = gate[1] if gate else None

        def allowed(gate):
            if gate is None:
                return set(ROLES)
            if gate.startswith("["):
                return set(re.findall(r"'([^']+)'", gate))
            body = re.search(rf"export const {gate} = \[(.*?)\]", roles_js)[1]
            names = {"ADMINISTRATOR": ADMIN, "OFFICER": OFFICER,
                     "PSYCHOLOGIST": PSYCH, "STAFF": STAFF}
            return {names[n] for n in re.findall(r"\b([A-Z]+)\b", body)} or \
                set(re.findall(r"'([^']+)'", body))

        for role, topic in every_topic():
            link = topic["link"]
            for to in ([link["to"], link["child_to"]] if link else []):
                if not to:
                    continue
                path = to.split("?")[0].replace("{child}", ":id")
                with self.subTest(role=role, topic=topic["id"], to=to):
                    self.assertIn(path, routes)
                    self.assertIn(role, allowed(routes[path]))


MATCHES = {
    "add_child": ["How do I add a child?", "paano mag-add ng bata",
                  "Hi, how can I register a new child?", "pano gumawa ng record ng bata po"],
    "add_referral": ["how to add a case referral", "Paano mag-upload ng referral?",
                     "how do I file a referral for a child"],
    "ask_psychologist": ["how do I assign a psychologist", "paano mag assign ng psychologist",
                         "How can I ask a psychologist to take a child?"],
    "answer_request": ["how do I accept a request", "paano tanggapin ang request"],
    "book_session": ["how do I book a session?", "paano mag-book ng session",
                     "how to set an appointment", "pano po mag book",
                     "How do I schedule a child?", "hello, paano ako mag book ng appointment"],
    "move_session": ["how do I reschedule", "how can I cancel a session",
                     "paano mag-cancel ng appointment", "paano ilipat ang session"],
    "mark_session": ["how do I mark a session as held", "how to mark a no-show",
                     "paano mag mark ng session"],
    "post_availability": ["how do I post my availability", "paano maglagay ng availability"],
    "record_leave": ["how do I record leave", "paano mag leave", "how to file a day off"],
    "pre_assessment": ["how do I start a pre-assessment", "paano mag pre assessment"],
    "upload_report": ["how do I upload a report", "Nakalimutan ko kung paano mag-upload ng report",
                      "I forgot, how do I upload a psychological report"],
    "write_remark": ["how do I add a remark", "paano maglagay ng remark"],
    "qr_survey": ["how do I start a QR survey", "paano gumawa ng survey"],
    "close_case": ["how do I close a case", "paano isara ang kaso"],
    "reopen_case": ["how do I reopen a case", "paano i-reopen ang case"],
    "transfer_records": ["how do I transfer records", "paano mag transfer ng records"],
    "move_caseload": ["how do I move a psychologist's children"],
    "remove_duplicate": ["how do I delete a duplicate record", "paano burahin ang duplicate"],
    "verify_psychologist": ["how do I verify a psychologist"],
    "invite_user": ["how do I invite someone", "how to add a new user",
                    "paano mag invite ng staff"],
    "temp_password": ["how do I issue a temporary password",
                      "how do I reset someone's password"],
    "deactivate_account": ["how do I deactivate an account", "paano i-deactivate ang account"],
    "password": ["how do I change my password", "paano magpalit ng password",
                 "I forgot, how do I reset my password?", "paano ko palitan ang password ko"],
    "print_record": ["how do I print a record", "paano i-print ang record"],
}

# Near misses: each must still reach the model.
MODEL = """How many kids do I have?
How many children came in last month?
How many no-shows this month?
How many pre-assessments are still pending?
How many social workers do we have?
How many psychologists are free tomorrow?
How many users are in the system?
How many children are unassigned?
Ilang bata ang walang psychologist?
As of today, how many cases have we closed?
How many sessions tomorrow?
Paano kung walang pirmadong consent?
Paano kung mag-book ako?
Paano na ang booking?
Paano ang schedule ko bukas?
Paano ang pag book?
Paano nagsara ang case ni Ana?
How do I close CHILD's case?
How do I edit CHILD's record?
How do I book CHILD?
How do I add a remark for CHILD
Show me how to delete CHILD
How do you treat anxiety for CHILD?
How do you treat anxiety?
How is CHILD doing?
How is my day?
How is it going?
anything i forgot about how to file a report
how long before the first attended session
How are the cases split between psychologists?
How do I find open slots next week?
How do I see my appointments?
How do I know if a session was held?
How do I check the reports?
How can I list my children?
How do I count closed cases?
how to find a referral
paano makita ang schedule ko
paano malaman kung sino ang walang consent
how do I book a session tomorrow
how do I book this week
paano mag book bukas
how do I cancel my leave
how do I cancel a request
how do I delete a child
how do I delete a report
how do I upload a photo
how do I add a consent form
how do I close the window
how do I print the agency summary
how do I print a report
how do I add a case
how do I schedule
how do I log in
how do I book a room
how do I book a session and print it
how do I change the psychologist's password please now
how can a child answer the survey
how to help a child with anxiety
how do I transfer a child
where do I find a referral
where do I see my appointments
saan makikita ang schedule ko
How do I answer a child
paano sagutin ang bata
how do I add a psychologist
how do I add a social worker
how do I make an appointment with the ISA
how do I close the session
how do I delete my account
how do I remove a psychologist from a child
how do I delete my availability
paano mag-adjust ang bata
paano kausapin ang batang umiiyak
book a session
can you add a child
What do I need to do?
Sino ang walang consent?""".splitlines()


class MatchingTest(SimpleTestCase):
    def test_each_topic_is_reached_by_its_phrasings(self):
        self.assertGreaterEqual(sum(map(len, MATCHES.values())), 40)
        self.assertEqual(set(howto.BY_ID), set(MATCHES))
        for topic_id, questions in MATCHES.items():
            roles = howto.roles_of(howto.BY_ID[topic_id]["roles"])
            for q in questions:
                with self.subTest(q):
                    got = howto.recognise(q, sorted(roles)[0])
                    self.assertIsNotNone(got)
                    self.assertEqual(topic_id, got["topic"]["id"])

    def test_the_near_misses_still_reach_the_model(self):
        self.assertGreaterEqual(len(MODEL), 60)
        for q in MODEL:
            for role in ROLES:
                with self.subTest(q, role=role):
                    # Names as the view and ai_eval pass them.
                    names = re.findall(r"\bCHILD\b", q)
                    self.assertIsNone(howto.recognise(q, role, names))

    def test_a_typed_name_sends_it_to_the_model(self):
        self.assertIsNone(howto.recognise("how do I book Ana Reyes", STAFF, ["Ana Reyes"]))

    def test_no_eval_case_is_taken_from_the_model(self):
        for _, question, *_ in CHAT_CASES:
            self.assertIsNone(howto.recognise(question, STAFF), question)

    def test_somebody_elses_job_says_whose_it_is(self):
        got = howto.recognise("how do I invite someone", STAFF)
        self.assertEqual((None, "The ISA does this."), (got["topic"], got["who"]))
        self.assertEqual("A psychologist does this.",
                         howto.recognise("how do I upload a report", ADMIN)["who"])

    def test_an_order_gets_the_how_to_for_its_action_only(self):
        for text, topic in (("book a session for CHILD tomorrow", "book_session"),
                            ("paki-book si CHILD", "book_session"),
                            ("can you cancel the session of CHILD", "move_session"),
                            ("please add a remark for CHILD", "write_remark"),
                            ("close CHILD's case", "close_case")):
            with self.subTest(text):
                got = howto.for_action(text, PSYCH, re.findall("CHILD", text))
                self.assertEqual((topic, howto.ACTION_LEAD),
                                 (got["topic"]["id"], got["lead"]))
        self.assertIsNone(howto.for_action("delete CHILD", PSYCH, ["CHILD"]))
        self.assertIsNone(howto.for_action("update the address of CHILD", PSYCH))


class OrderTest(SimpleTestCase):
    """What follows the action decides whether it is that action at all."""

    def got(self, text, role=STAFF):
        answer = howto.for_action(text, role, re.findall("CHILD", text))
        return answer and answer["id"]

    def test_another_thing_or_another_doer_gets_no_steps(self):
        for text, role in (("Book my leave for Friday", STAFF),
                           ("Add CHILD to my calendar", PSYCH),
                           ("Add staff notes to CHILD", PSYCH),
                           ("Add record of CHILD's home visit", STAFF),
                           ("Change session type to home visit", STAFF),
                           ("Cancel the survey of CHILD", STAFF),
                           ("Invite CHILD to a session", ADMIN),
                           ("Remove account of CHILD", ADMIN)):
            with self.subTest(text):
                self.assertIsNone(self.got(text, role))

    def test_the_right_steps(self):
        for text, role, topic in (
                ("Add CHILD's remarks", PSYCH, "write_remark"),
                ("Reset the password of Maria Santos", ADMIN, "temp_password"),
                ("Change the password of my staff", ADMIN, "temp_password"),
                ("reset password niya", ADMIN, "temp_password"),
                ("change my password", STAFF, "password"),
                ("palitan ang password ko", STAFF, "password"),
                ("change the password for my account", STAFF, "password"),
                ("Book CHILD for Friday", STAFF, "book_session"),
                ("Pa-book naman po ng session", STAFF, "book_session"),
                ("book a session please", STAFF, "book_session"),
                ("I-cancel ang session ni CHILD", STAFF, "move_session"),
                ("Book CHILD's follow up", STAFF, "book_session"),
                ("Pakibook si CHILD sa lunes", STAFF, "book_session"),
                ("add a child", STAFF, "add_child")):
            with self.subTest(text):
                self.assertEqual(topic, self.got(text, role))


class OpeningTest(SimpleTestCase):
    def test_we_where_saan_and_capitals(self):
        for text, topic in (("how do we book a session", "book_session"),
                            ("how do we register a new child", "add_child"),
                            ("where do I add a child", "add_child"),
                            ("where do we upload a referral", "add_referral"),
                            ("saan ako mag add ng bata", "add_child"),
                            ("saan po mag upload ng referral", "add_referral"),
                            ("HOW DO I ADD A CHILD", "add_child")):
            with self.subTest(text):
                self.assertEqual(topic, howto.recognise(text, STAFF)["id"])

    def test_a_childs_page_has_its_own_button_words(self):
        for _, topic in every_topic():
            link = topic["link"]
            if link:
                with self.subTest(topic["id"]):
                    self.assertEqual(bool(link["child_to"]), bool(link["child_label"]))
        self.assertEqual("Edit this record",
                         howto.topic_for("ask_psychologist", STAFF)["link"]["child_label"])
        self.assertEqual("Open this child's page",
                         howto.topic_for("write_remark", PSYCH)["link"]["child_label"])

    def test_the_password_box_is_already_open(self):
        for role in ROLES:
            self.assertEqual("Follow the steps in the box that opens.",
                             howto.topic_for("password", role)["steps"][1])


class AskingTest(ChatAskBase):
    def unreachable(self):
        return patch("assistant.views.get_ai_client", side_effect=AssertionError("model"))

    def test_it_answers_without_a_model_and_is_logged_as_such(self):
        with self.unreachable():
            res = self.client.post(ASK, {"question": "How do I book a session?"},
                                   format="json")
        self.assertEqual(200, res.status_code, res.data)
        self.assertEqual(("howto", "book_session", []),
                         (res.data["tool"], res.data["result"]["topic"]["id"],
                          res.data["suggestions"]))
        job = AssistantJob.objects.get()
        self.assertEqual((howto.HOWTO_MODEL, AssistantJob.DATA, 1, True),
                         (job.model_used, job.answer, job.result_count, job.ok))
        self.assertEqual(res.data["job"], job.id)

    def test_each_topic_as_each_role_through_the_view(self):
        users = {STAFF: self.sw, **{r: person(f"{r}@t.ph", r)
                                    for r in (ADMIN, OFFICER, PSYCH)}}
        with self.unreachable():
            for topic_id, questions in MATCHES.items():
                for role, user in users.items():
                    with self.subTest(topic_id, role=role):
                        self.client.force_authenticate(user)
                        res = self.client.post(ASK, {"question": questions[0]},
                                               format="json")
                        result = res.data["result"]
                        mine = role in howto.roles_of(howto.BY_ID[topic_id]["roles"])
                        self.assertEqual(mine, result["topic"] is not None)
                        self.assertEqual(mine, result["who"] == "")

    def test_the_name_in_an_order_is_not_logged(self):
        with patch.object(services.OllamaClient, "choose_tool",
                          fake_model("list_my_appointments", {"when": "today"})):
            res = self.client.post(ASK, {"question": "Book a session for Ana Reyes"},
                                   format="json")
        self.assertEqual("howto", res.data["tool"])
        self.assertEqual((howto.ACTION_LEAD, "book_session"),
                         (res.data["result"]["lead"], res.data["result"]["topic"]["id"]))
        self.assertNotIn("Reyes", self.everything_stored())
        self.assertNotIn("Reyes", str(res.data))
        self.assertEqual(AssistantJob.ACTION, AssistantJob.objects.get().answer)

    def test_a_who_answer_logs_which_topic(self):
        res = self.client.post(ASK, {"question": "how do I invite someone"}, format="json")
        self.assertNotIn("id", res.data["result"])
        self.assertEqual("howto(invite_user)", AssistantJob.objects.get().output_text)

    def test_an_order_with_no_sure_match_is_refused_as_before(self):
        for text in ("Book my leave for Friday", "Add record of Ana Reyes's home visit",
                     "Change session type to home visit"):
            with self.subTest(text), patch.object(
                    services.OllamaClient, "choose_tool",
                    fake_model("list_my_appointments", {"when": "today"})):
                res = self.client.post(ASK, {"question": text}, format="json")
                self.assertEqual("answer_directly", res.data["tool"])
                self.assertEqual("action_request", res.data["result"]["reason"])

    def test_a_how_to_costs_a_handful_of_queries(self):
        self.client.post(ASK, {"question": "How do I book a session?"}, format="json")
        with CaptureQueriesContext(connection) as queries:
            self.client.post(ASK, {"question": "How do I book a session?"}, format="json")
        self.assertLessEqual(len(queries), 5, [q["sql"][:100] for q in queries])

    def test_its_time_stays_out_of_the_average(self):
        AssistantJob.objects.create(job_type="chat", latency_ms=1000, model_used="m")
        AssistantJob.objects.create(job_type="chat", latency_ms=1,
                                    model_used=howto.HOWTO_MODEL)
        self.client.force_authenticate(person("isa@t.ph", ADMIN))
        rows = self.client.get("/api/assistant/metrics/").data["features"]
        chat = next(r for r in rows if r["job_type"] == "chat")
        self.assertEqual((2, 1000), (chat["runs"], chat["avg_latency_ms"]))

    def test_did_not_help_reaches_the_isa_list(self):
        job = self.client.post(ASK, {"question": "How do I book a session?"},
                               format="json").data["job"]
        AssistantJob.objects.filter(pk=job).update(outcome=AssistantJob.DISCARDED)
        self.client.force_authenticate(person("isa@t.ph", ADMIN))
        res = self.client.get("/api/assistant/unanswered/")
        self.assertIn("book a session", str(res.data))

    def test_capabilities_send_the_topics_this_role_can_do(self):
        res = self.client.get("/api/assistant/capabilities/")
        topics = [t["id"] for g in res.data["howto"] for t in g["topics"]]
        self.assertEqual(9, len(topics))
        self.assertNotIn("invite_user", topics)
