"""'Did you mean': from a fixed list, only where nothing was understood."""
from unittest.mock import patch

from django.test import SimpleTestCase

from accounts.models import Role
from assistant import howto, services, suggest, tools
from assistant.views import DID_YOU_MEAN

from .test_redact import ASK, ChatAskBase, fake_model, person

FOLLOWUP = "/api/assistant/followup/"
ROLES = (Role.ADMINISTRATOR, Role.OFFICER, Role.PSYCHOLOGIST, Role.STAFF)


def labels(question, role=Role.STAFF):
    return [o["label"] for o in suggest.suggestions(question, role)]


class ScoringTest(SimpleTestCase):
    def test_words_of_the_work_find_a_ready_question(self):
        self.assertEqual("What's on today?", labels("sessions ngayon")[0])
        self.assertEqual("What's on tomorrow?", labels("sched tmrw po")[0])
        self.assertEqual("Who needs follow-up?", labels("overdue follow ups?")[0])
        self.assertIn("Any children with anxiety?", labels("anxiety kids"))
        self.assertIn("Book a session", labels("booking for the new one"))

    def test_words_that_are_not_the_works_find_nothing(self):
        for q in ("Will it rain today?", "today", "how many this week", "who",
                  "what can you do?", "is there a bus tomorrow", "tell me a joke",
                  "asdf qwerty"):
            with self.subTest(q):
                self.assertEqual([], labels(q))

    def test_a_sentence_about_a_child_or_a_case_is_not_met_with_a_count(self):
        for q in ("the child said he was hit", "what's the case number",
                  "child was abused what do i do", "a child is missing",
                  "the child ran away from foster care", "birthday of my children",
                  "how old is the child", "I am angry with my boss", "what is trauma",
                  "what's my wifi password", "what is the password of the wifi",
                  "free lunch today", "lunch", "how many times was the child hit",
                  "how many times did he hurt the child"):
            for role in ROLES:
                with self.subTest(q, role=role):
                    self.assertEqual([], labels(q, role))

    def test_counting_asks_still_offer_the_count(self):
        self.assertIn("How many children do I have?", labels("ilan bata hawak ko"))
        self.assertIn("How many children do I have?", labels("total kids"))
        self.assertIn("Who is free this week?", labels("who is free"))
        self.assertIn("Any children with trauma?", labels("any trauma"))

    def test_how_and_where_put_the_how_to_first(self):
        for q in ("how do i see the booking for the session", "saan ang booking ng session"):
            with self.subTest(q):
                self.assertEqual("Book a session", labels(q)[0])
        self.assertEqual("How many children do I have?", labels("how many kids booking")[0])

    def test_never_more_than_three(self):
        self.assertEqual(3, len(labels("child session referral report password")))

    def test_the_label_is_never_the_typed_words(self):
        allowed = {e["label"] for e in suggest._ENTRIES}
        for role in ROLES:
            for label in labels("sessions of Zebedee Quux anxiety report", role):
                self.assertIn(label, allowed)
                self.assertNotIn("Zebedee", label)

    def test_every_entry_is_runnable_and_for_that_role(self):
        for e in suggest._ENTRIES:
            with self.subTest(e["label"]):
                if "howto" in e:
                    for role in howto.roles_of(e["roles"]):
                        self.assertIsNotNone(howto.topic_for(e["howto"], role))
                else:
                    self.assertIn(e["tool"], tools.FOLLOWUP_TOOLS)
                    self.assertTrue(tools.validate(e["tool"], e["args"],
                                                   allow_internal=True).ok)


class WiringTest(ChatAskBase):
    def ask_model(self, question, tool, args):
        with patch.object(services.OllamaClient, "choose_tool", fake_model(tool, args)):
            return self.client.post(ASK, {"question": question}, format="json").data

    def test_a_declined_question_offers_and_says_so(self):
        data = self.ask_model("sessions wala", "answer_directly", {"reason": "unsupported"})
        self.assertTrue(data["suggestions"])
        self.assertEqual(DID_YOU_MEAN, data["result"]["text"])

    def test_an_invalid_tool_call_offers_too(self):
        data = self.ask_model("sessions wala", "no_such_tool", {})
        self.assertFalse(data["ok"])
        self.assertTrue(data["suggestions"])
        self.assertEqual(DID_YOU_MEAN, data["message"])

    def test_nothing_close_keeps_the_long_message(self):
        data = self.ask_model("asdf qwerty", "no_such_tool", {})
        self.assertEqual([], data["suggestions"])
        self.assertIn("You can ask me about", data["message"])

    def test_answered_and_greeted_turns_carry_an_empty_list(self):
        for question, tool, args in (
                ("how many children", "get_statistics", {}),
                ("hello", "answer_directly", {"reason": "greeting_or_closing"})):
            with self.subTest(question):
                self.assertEqual([], self.ask_model(question, tool, args)["suggestions"])

    def test_a_childs_name_is_in_no_label(self):
        data = self.ask_model("Ana Reyes sessions wala", "answer_directly",
                              {"reason": "unsupported"})
        self.assertNotIn("Reyes", str(data["suggestions"]))
        self.assertNotIn("Reyes", self.everything_stored())

    def test_each_one_runs_as_its_role(self):
        users = {Role.STAFF: self.sw,
                 **{r: person(f"{r}@t.ph", r) for r in ROLES if r != Role.STAFF}}
        for role, user in users.items():
            self.client.force_authenticate(user)
            for e in suggest._ENTRIES:
                if role not in howto.roles_of(e["roles"]) or "howto" in e:
                    continue
                with self.subTest(e["label"], role=role):
                    res = self.client.post(
                        FOLLOWUP, {"tool": e["tool"], "args": e["args"],
                                   "label": e["label"]}, format="json")
                    self.assertTrue(res.data.get("ok"), res.data)
                    self.assertEqual([], res.data["suggestions"])
