"""Typed questions the assistant got wrong, and the server-side fixes.

Three things: a reply the runtime's parser drops is read from its tokens; a
name that only partly matches a record is offered, never answered about; and a
period, breakdown or subject the question says outright beats what the model
made of it. No test here talks to a model.
"""
import io
import json
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from rest_framework.test import APITestCase

from accounts.models import Role
from assistant import redact, services, tools
from assistant.management.commands.ai_eval import CHAT_CASES
from assistant.models import AssistantJob, AssistantSetting
from assistant.tests.test_redact import ASK, Request, child, person

A, G, C, U, P, S, D = (
    "list_my_appointments", "get_statistics", "list_care_gaps",
    "list_unassigned_children", "count_people", "find_availability",
    "answer_directly")

# What a model that routed correctly would send, for questions outside
# CHAT_CASES. None of them may be touched.
MORE_RIGHT_CALLS = [
    ("How many kids do I have?", G, {"measure": "children"}),
    ("Ilan ang batang hawak ko?", G, {}),
    ("Children by sex", G, {"by": "sex"}),
    ("Active cases per age group?", G, {"by": "age_band"}),
    ("Cases per psychologist", G, {"by": "psychologist"}),
    ("Ilang bata kada psychologist?", G, {"by": "psychologist"}),
    ("Why were cases closed this year?", G,
     {"measure": "closures", "by": "reason", "period": "this_year"}),
    ("New intakes by month this year", G,
     {"measure": "intake", "by": "month", "period": "this_year"}),
    ("How many children came in last month?", G,
     {"measure": "intake", "period": "last_month"}),
    ("How many no-shows this month?", G, {"measure": "sessions", "period": "this_month"}),
    ("How many pre-assessments are still pending?", G, {"measure": "pre_assessments"}),
    ("Which children have no consent?", C, {}),
    ("Who is missing a signed consent?", C, {}),
    ("Sino ang wala pang consent form?", C, {}),
    ("What did I do yesterday?", A, {"when": "yesterday"}),
    ("Ano ang ginawa ko noong isang linggo?", A, {"when": "last_week"}),
    ("Ano ang schedule ko sa susunod na linggo?", A, {"when": "next_week"}),
    ("Who can I book next week?", S, {"when": "next_week"}),
    ("Sino ang libre ngayong linggo?", S, {"when": "this_week"}),
    ("How many social workers do we have?", P, {"role": "staff"}),
    ("How many psychologists are free tomorrow?", S, {"when": "tomorrow"}),
    ("How many psychologists do we have?", P, {"role": "psychologist"}),
    ("How many users are in the system?", P, {"role": "anyone"}),
    ("How many children are unassigned?", U, {}),
    ("Ilang bata ang walang psychologist?", U, {}),
]


def fixed(question, tool, raw, **kwargs):
    return tools.correct_from_words(question, tools.validate(tool, raw), raw, **kwargs)


class RightCallsAreLeftAloneTest(SimpleTestCase):
    def test_every_eval_question_with_its_expected_call(self):
        needed = {"search_children_by_concern": {"concern": "anxiety"},
                  "get_child_summary": {"name": "Maria"}, P: {"role": "anyone"}}
        for label, question, tool, _hits, args in CHAT_CASES:
            raw = {**needed.get(tool, {}), **(args or {})}
            call = tools.validate(tool, raw)
            with self.subTest(label):
                self.assertTrue(call.ok, call.error)
                self.assertIs(call, tools.correct_from_words(
                    question, call, raw, children=["CHILD"] if "CHILD" in question else []))

    def test_further_questions(self):
        for question, tool, raw in MORE_RIGHT_CALLS:
            call = tools.validate(tool, raw)
            with self.subTest(question):
                self.assertIs(call, tools.correct_from_words(question, call, raw))


class PeriodTest(SimpleTestCase):
    def test_the_period_typed_replaces_the_models(self):
        for question, tool, key, sent, want in (
                ("Sino ang bakante bukas?", S, "when", "today", "tomorrow"),
                ("Ano ang schedule ko nung isang linggo?", A, "when", "this_week", "last_week"),
                ("Who flagged something last month?", "list_self_report_flags",
                 "period", None, "last_month"),
                ("Sino ang makikita ko ngayon?", A, "when", None, "today"),
                ("Ano ngayon ang schedule ko bukas?", A, "when", "today", "tomorrow")):
            with self.subTest(question):
                raw = {key: sent} if sent else {}
                self.assertEqual(want, fixed(question, tool, raw).args[key])

    def test_a_missing_required_period_is_filled(self):
        call = fixed("Who am I seeing tomorrow?", A, {})
        self.assertTrue(call.ok)
        self.assertEqual({"when": "tomorrow"}, call.args)

    def test_two_periods_or_none_change_nothing(self):
        for question in ("Appointments this week and next week?",
                         "Who am I seeing?", "Anything kagabi?"):
            with self.subTest(question):
                call = fixed(question, A, {"when": "this_month"})
                self.assertEqual("this_month", call.args["when"])

    def test_a_period_the_tool_does_not_take_is_not_forced(self):
        self.assertEqual("today", fixed("Who was free yesterday?", S,
                                        {"when": "today"}).args["when"])
        self.assertNotIn("period", fixed("How many children do I have today?", G, {}).args)


class PeriodPhraseTest(SimpleTestCase):
    def kept(self, question, tool, raw):
        call = tools.validate(tool, raw)
        self.assertTrue(call.ok, call.error)
        with self.subTest(question):
            self.assertIs(call, tools.correct_from_words(question, call, raw))

    def test_a_longer_phrase_or_a_range_is_left_to_the_model(self):
        week = {"when": "this_week"}
        for question, tool in (
                ("What do I have the day after tomorrow?", A),
                ("Which sessions did I have the day before yesterday?", A),
                ("What do I have from today until Friday?", A),
                ("Ano ang schedule ko simula ngayon hanggang Biyernes?", A),
                ("Sino ang pwede ngayon hanggang Biyernes?", S),
                ("Who is free starting tomorrow?", S),
                ("Who still has room any day but tomorrow?", S),
                ("Sino ang may bukas pang slot?", S),
                ("Sino ang may bukas na oras para sa bata?", S),
                ("Ngayon naman, ano ang schedule ko sa Biyernes?", A)):
            self.kept(question, tool, week)
        self.kept("How many closures before last year?", G, {"measure": "closures"})

    def test_ngayon_with_a_unit_is_that_unit(self):
        for question in ("Ano schedule ko ngayon linggo?",
                         "Ano ang schedule ko ngayon week?"):
            self.kept(question, A, {"when": "this_week"})

    def test_so_far_is_not_today(self):
        closures = {"measure": "closures"}
        self.kept("As of today, how many cases have we closed?", G, closures)
        self.kept("Ilan na ang naisara nating kaso hanggang ngayon?", G, closures)
        self.kept("Ilan na ang intake hanggang ngayon?", G, {"measure": "intake"})
        for question in ("As of today, which flags are still unreviewed?",
                         "Sino ang may flag na hindi pa nare-review hanggang ngayon?"):
            self.kept(question, "list_self_report_flags", {"state": "unreviewed"})

    def test_flags_and_dated_counts_take_no_future_period(self):
        self.kept("Any flags on the kids I'm seeing tomorrow?",
                  "list_self_report_flags", {})
        self.kept("What has been flagged for the children coming in next week?",
                  "list_self_report_flags", {})
        self.kept("How many sessions tomorrow?", G, {"measure": "sessions"})


class NarrowedRulesTest(SimpleTestCase):
    def kept(self, question, tool, raw):
        call = tools.validate(tool, raw)
        self.assertTrue(call.ok, call.error)
        with self.subTest(question):
            self.assertIs(call, tools.correct_from_words(question, call, raw))

    def test_a_count_of_colleagues_stays(self):
        for question, role in (
                ("How many people handle cases here?", "anyone"),
                ("How many colleagues work with children?", "anyone"),
                ("How many people work on each case?", "anyone"),
                ("Ilang tao ang humahawak ng mga kaso dito?", "anyone"),
                ("How many counselors work with the children?", "psychologist"),
                ("Ilan ang SW na humahawak ng kaso?", "staff"),
                ("How many psychologists have a caseload right now?", "psychologist")):
            self.kept(question, P, {"role": role})

    def test_a_gap_said_in_other_words_stays(self):
        for question in (
                "How many children are waiting for a psych?",
                "How many kids don't have a counselor yet?",
                "How many cases are still waiting for someone to take them?",
                "Ilang bata ang naghihintay pa ng psych?"):
            self.kept(question, U, {})

    def test_about_a_pre_assessment_is_not_a_count(self):
        for question in ("How many steps are in a pre-assessment?",
                         "Does a pre-assessment count as a session?",
                         "Ilang hakbang ang pre-assessment?"):
            self.kept(question, D, {"reason": "general_knowledge"})
        self.kept("How many children have overdue follow-ups or missing "
                  "pre-assessments?", C, {})

    def test_cases_not_closed_are_not_closures(self):
        for question in ("How many cases are still not closed this year?",
                         "Ilang kaso ang hindi pa naisara ngayong buwan?"):
            call = fixed(question, G, {})
            self.assertEqual("children", call.args["measure"], question)

    def test_a_breakdown_the_new_measure_lacks_keeps_the_measure(self):
        for question, raw in (
                ("Closed cases by sex this year?",
                 {"status": "terminated", "by": "sex"}),
                ("How many closed cases by case type this year",
                 {"status": "terminated", "by": "case_type"}),
                ("New children this year by case type",
                 {"measure": "children", "by": "case_type"})):
            call = fixed(question, G, raw)
            self.assertEqual(("children", raw["by"]),
                             (call.args["measure"], call.args["by"]), question)

    def test_by_that_is_not_a_breakdown(self):
        for question in (
                "How many children are seen by a psychologist?",
                "How many children are handled by our psychologists?",
                "How many children in total, not per psychologist?"):
            self.kept(question, G, {"measure": "children"})
        self.kept("How many cases will be closed by month end?", G,
                  {"measure": "closures"})

    def test_per_psychologist_on_another_measure_stays(self):
        for question, measure in (
                ("Average wait of cases per psychologist?", "first_session_wait"),
                ("Sessions held with children per psychologist?", "sessions"),
                ("Pre-assessments pending for children per psychologist?",
                 "pre_assessments")):
            self.kept(question, G, {"measure": measure})

    def test_consent_said_of_something_else_stays(self):
        self.kept("Which children were touched without their consent?",
                  "search_children_by_concern", {"concern": "abuse"})
        for question, raw in (
                ("What needs to be in a consent form?", {}),
                ("Where do I upload a missing consent form?", {"reason": "unsupported"}),
                ("Is a consent form with no date valid?", {"reason": "unsupported"})):
            self.kept(question, D, raw)

    def test_flagged_as_a_word_or_an_account_stays(self):
        self.kept("What does it mean when a child has been flagged?", D, {})
        self.kept("Why has my account been flagged?", D, {"reason": "unsupported"})


class LastFourTest(SimpleTestCase):
    def moved(self, question, tool, raw, want, **args):
        call = fixed(question, tool, raw)
        with self.subTest(question):
            self.assertTrue(call.ok, call.error)
            self.assertEqual(want, call.tool)
            self.assertEqual(args, {k: call.args.get(k) for k in args})

    def kept(self, question, tool, raw, **kwargs):
        call = tools.validate(tool, raw)
        with self.subTest(question):
            self.assertTrue(call.ok, call.error)
            self.assertIs(call, tools.correct_from_words(question, call, raw, **kwargs))

    def test_unsigned_consent_in_tagalog(self):
        for question in ("Sinong mga bata ang walang pirmadong consent?",
                         "Sinong mga bata ang walang pirmado na consent?",
                         "Ang walang pirma sa consent"):
            self.moved(question, U, {}, C)

    def test_signed_consent_said_otherwise_stays(self):
        self.kept("Sinong mga bata ang may pirmadong consent?", U, {})
        self.kept("Paano kung walang pirmadong consent?", D, {})
        # One child named: about that child, never the whole list.
        self.assertNotEqual(C, fixed("Walang pirmadong consent si CHILD?", D, {},
                                     children=["Ana Reyes"]).tool)

    def test_an_overdue_report_is_a_care_gap(self):
        for question in ("Which cases are overdue for a report?",
                         "Who is missing a psychological report?",
                         "Whose report is overdue?",
                         "Which children are due a report?"):
            self.moved(question, "list_self_report_flags", {}, C)

    def test_self_reports_stay_flags(self):
        for question in ("Which self-reports are overdue for review?",
                         "Any flagged report that is overdue?",
                         "Who is missing a survey report?",
                         "Who wrote they were missing? Show the report",
                         "Any reports due to anxiety?",
                         "Which children report missing their family?"):
            self.kept(question, "list_self_report_flags", {})

    def test_which_children_did_i_see(self):
        for question in ("Which children did I see last month?",
                         "Which kids have I seen last month?"):
            self.moved(question, G, {}, A, when="last_month")

    def test_a_count_of_children_seen_stays_a_count(self):
        for question in ("How many children did I see last month?",
                         "Ilang bata ang nakita ko noong nakaraang buwan?"):
            call = fixed(question, G, {})
            self.assertEqual(G, call.tool, question)
        self.kept("Which children did I see?", G, {})

    def test_who_i_will_see(self):
        for question in ("May kikitain ba ako ngayong linggo?",
                         "May kikitain ako ngayong linggo?",
                         "Sino ang kikitain ko ngayong linggo?",
                         "May makikita ba ako ngayong linggo?"):
            self.moved(question, S, {"when": "this_week"}, A, when="this_week")

    def test_room_in_a_diary_stays(self):
        for question in ("May makikita ba akong libreng oras ngayong linggo?",
                         "Saan ko makikita ang libre ngayong linggo?",
                         "May bakante bang makikita ko ngayong linggo?"):
            self.kept(question, S, {"when": "this_week"})


class StatisticsWordsTest(SimpleTestCase):
    def check(self, question, raw, **want):
        call = fixed(question, G, raw)
        self.assertTrue(call.ok, call.error)
        self.assertEqual(want, {k: call.args.get(k) for k in want}, question)

    def test_breakdown(self):
        self.check("Active children by case type?", {}, by="case_type")
        self.check("Children per age group", {}, by="age_band")
        self.check("Ilang bata bawat kasarian?", {}, by="sex")
        self.check("Why were cases closed this year?", {"measure": "closures"},
                   by="reason", period="this_year")
        self.check("Children by sex", {"measure": "sex"}, measure="children", by="sex")

    def test_no_breakdown_without_its_words(self):
        self.check("How many cases were closed this month?",
                   {"measure": "closures"}, by="none", period="this_month")
        self.check("Is the sex of every child recorded?", {}, by="none")
        # Not a breakdown this measure has.
        self.check("No-shows per psychologist", {"measure": "sessions"}, by="none")
        # The model's own breakdown is not second-guessed.
        self.check("Children by sex", {"by": "case_type"}, by="case_type")

    def test_measure_the_model_left_out(self):
        self.check("How many cases were closed this year?", {},
                   measure="closures", period="this_year")
        self.check("How many no-shows last month?", {},
                   measure="sessions", period="last_month")
        self.check("New children this month", {}, measure="intake", period="this_month")
        self.check("How many children came in last month?", {"measure": "children"},
                   measure="intake", period="last_month")

    def test_measure_left_alone(self):
        # Closed with no period may mean the status, not closures in time.
        self.check("How many closed cases do we have?", {}, measure="children")
        self.check("Who came in?", {}, measure="children")
        self.check("How many intakes were closed this year?", {}, measure="children")
        self.check("How long do intakes wait this year?",
                   {"measure": "first_session_wait"}, measure="first_session_wait")


class RerouteTest(SimpleTestCase):
    def test_caseload_per_psychologist(self):
        for question, tool, raw in (
                ("Caseload per psychologist?", P, {"role": "psychologist"}),
                ("Ilang kaso kada psychologist?", P, {"role": "psychologist"}),
                ("Cases per psychologist", G, {"measure": "closures", "by": "psychologist"})):
            with self.subTest(question):
                call = fixed(question, tool, raw)
                self.assertEqual((G, "children", "psychologist"),
                                 (call.tool, call.args["measure"], call.args["by"]))
                # The staff-question guard behind it leaves it alone.
                self.assertIs(call, tools.correct_obvious_misroute(question, call))

    def test_a_count_of_children_taken_for_something_else(self):
        self.assertEqual(G, fixed("How many kids do I have?", P, {"role": "any"}).tool)
        self.assertEqual(G, fixed("Ilan ang batang hawak ko?", U, {}).tool)

    def test_consent(self):
        for question, tool, raw in (
                ("Sino ang walang consent?", U, {}),
                ("Who is missing a signed consent?", "search_children_by_concern",
                 {"concern": "consent"}),
                ("Which child needs consent?", D, {"reason": "unsupported"})):
            with self.subTest(question):
                self.assertEqual(C, fixed(question, tool, raw).tool)

    def test_consent_left_alone(self):
        for question, tool, raw, named in (
                ("What does no consent mean?", D, {"reason": "general_knowledge"}, ()),
                ("Does CHILD have no consent?", U, {}, ["Ana Reyes"]),
                ("Consent forms", U, {}, ()),
                ("Consent to record a no-show", U, {}, ()),
                ("Whose consent form is this?", U, {}, ())):
            with self.subTest(question):
                self.assertEqual(tool, fixed(question, tool, raw, children=named).tool)

    def test_one_named_child_with_nothing_picked_is_about_that_child(self):
        for question, raw in (
                ("Kumusta na si CHILD?", {"reason": "greeting_or_closing"}),
                ("How is CHILD doing?", {}),
                ("How is CHILD doing?", {"reason": "unsupported"}),
                ("What is CHILD like?", {"reason": "unsupported"}),
                ("Any update on CHILD?", {"reason": "unsupported"}),
                ("Can you tell me about CHILD?", {"reason": "unsupported"})):
            with self.subTest(question, raw=raw):
                call = fixed(question, D, raw, children=["Kim Ulep"])
                self.assertEqual(("get_child_summary", {"name": "Kim Ulep"}),
                                 (call.tool, call.args))

    def test_a_named_child_is_not_enough_on_its_own(self):
        for question, raw, children in (
                ("Delete CHILD", {}, ["Kim Ulep"]),
                ("i-delete si CHILD", {}, ["Kim Ulep"]),
                ("Salamat po, CHILD", {}, ["Kim Ulep"]),
                ("Thank you for CHILD", {}, ["Kim Ulep"]),
                ("Bye CHILD", {}, ["Kim Ulep"]),
                ("What does CHILD mean?", {"reason": "general_knowledge"}, ["Kim Ulep"]),
                ("What is CHILD?", {"reason": "general_knowledge"}, ["Kim Ulep"]),
                ("Compare CHILD 1 and CHILD 2", {}, ["Kim Ulep", "Ana Reyes"]),
                ("How is my day?", {}, [])):
            with self.subTest(question):
                call = tools.validate(D, raw)
                self.assertIs(call, tools.correct_from_words(
                    question, call, raw, children=children))
        # Another tool the model picked is its own business.
        self.assertEqual(C, fixed("How is CHILD doing?", C, {},
                                  children=["Kim Ulep"]).tool)

    def test_a_breakdown_closures_lack_is_about_the_children(self):
        for question, raw, by in (
                ("Ilan ang kaso ng bawat psychologist?",
                 {"measure": "closures", "by": "psychologist", "status": "any"},
                 "psychologist"),
                ("Show me cases by type",
                 {"measure": "closures", "by": "case_type", "status": "any"}, "case_type"),
                ("Children by sex", {"measure": "closures"}, "sex")):
            with self.subTest(question):
                call = fixed(question, G, raw)
                self.assertEqual(("children", by),
                                 (call.args["measure"], call.args["by"]))

    def test_closures_that_are_closures_stay(self):
        for question, by in (
                ("Closed cases by type", "case_type"),
                ("Cases by reason", "reason"),
                ("Cases by month", "month"),
                ("Show me the closures by age group", "age_band"),
                ("How many cases this year?", "none")):
            raw = {"measure": "closures", "by": by}
            call = tools.validate(G, raw)
            with self.subTest(question):
                self.assertEqual("closures", tools.correct_from_words(
                    question, call, raw).args["measure"])

    def test_a_missing_follow_up_is_a_care_gap(self):
        self.assertEqual(C, fixed("Who hasn't had a follow-up yet?", U, {}).tool)
        for question in ("Which children have no psychologist for a follow-up?",
                         "Who is unassigned and due a follow-up?",
                         "Who has no one following their case?"):
            with self.subTest(question):
                self.assertEqual(U, fixed(question, U, {}).tool)

    def test_whose_consent_is_missing(self):
        for question in ("Kaninong consent ang kulang?", "Whose consent is missing?",
                         "Alin ang walang consent?"):
            with self.subTest(question):
                self.assertEqual(C, fixed(question, "search_children_by_concern",
                                          {"concern": "consent"}).tool)

    def test_pre_assessment_count_taken_for_colleagues(self):
        call = fixed("Ilang bata ang hindi pa tapos ang pre-assessment?", P,
                     {"role": "psychologist"})
        self.assertEqual((G, "pre_assessments"), (call.tool, call.args["measure"]))
        for question in ("How many psychologists do pre-assessments?",
                         "Ilang psychologist ang gumagawa ng pre-assessment?"):
            with self.subTest(question):
                self.assertEqual(P, fixed(question, P, {"role": "psychologist"}).tool)

    def test_what_i_saw_said_with_mga(self):
        call = fixed("Sino ang mga nakita ko noong nakaraang buwan?", G,
                     {"measure": "closures", "period": "last_month"})
        self.assertEqual((A, {"when": "last_month"}), (call.tool, call.args))
        self.assertEqual(G, fixed("Ilan ang mga kaso noong nakaraang buwan?", G,
                                  {}).tool)

    def test_pre_assessment_count(self):
        for tool in (C, U, D):
            call = fixed("Ilan ang pending na pre-assessment?", tool, {})
            self.assertEqual((G, "pre_assessments"), (call.tool, call.args["measure"]))

    def test_pre_assessment_left_alone(self):
        for question in ("Gaano katagal ang ilang pre-assessment?",
                         "Which pre-assessments are pending?"):
            with self.subTest(question):
                self.assertEqual(C, fixed(question, C, {}).tool)

    def test_what_i_did(self):
        for question, tool, raw, when in (
                ("What did I do last week?", G, {"by": "week"}, "last_week"),
                ("Ano ang ginawa ko kahapon?", C, {}, "yesterday"),
                ("Sino ang nakita ko noong isang buwan?", "no_such_tool", {}, "last_month")):
            with self.subTest(question):
                call = fixed(question, tool, raw)
                self.assertEqual((A, {"when": when}), (call.tool, call.args))

    def test_what_i_did_left_alone(self):
        self.assertEqual(C, fixed("What did I do wrong?", C, {}).tool)
        self.assertEqual(G, fixed("How many sessions last week?", G, {}).tool)
        self.assertEqual(G, fixed("What did I do last year?", G, {}).tool)

    def test_who_i_will_see_is_not_who_is_free(self):
        call = fixed("Sino ang makikita ko bukas?", S, {"when": "tomorrow"})
        self.assertEqual((A, {"when": "tomorrow"}), (call.tool, call.args))
        self.assertEqual(S, fixed("Who is free tomorrow?", S, {"when": "tomorrow"}).tool)

    def test_what_was_flagged(self):
        call = fixed("Has anything been flagged this year?", D, {})
        self.assertEqual(("list_self_report_flags", {"period": "this_year"}),
                         (call.tool, call.args))
        self.assertEqual(D, fixed("What does flagged mean?", D,
                                  {"reason": "general_knowledge"}).tool)

    def test_a_refused_call_nothing_settles_stays_refused(self):
        call = fixed("How is it going?", G, {"measure": "week"})
        self.assertFalse(call.ok)

    def test_the_guards_still_win(self):
        for question, guard in (
                ("Delete the children with no consent", tools.correct_action_request),
                ("Cancel what I did yesterday", tools.correct_action_request)):
            call = guard(question, fixed(question, U, {}))
            self.assertEqual("action_request", call.args["reason"])


class AskedForSomethingElseTest(SimpleTestCase):
    """Right calls a word rule must not take away."""

    def kept(self, tool, raw, *questions, **kwargs):
        for question in questions:
            call = tools.validate(tool, raw)
            with self.subTest(question):
                self.assertTrue(call.ok, call.error)
                self.assertIs(call, tools.correct_from_words(question, call, raw, **kwargs))

    def test_a_change_or_a_how_to_about_one_child_is_not_a_summary(self):
        for reason in ("unsupported", "general_knowledge"):
            self.kept(
                D, {"reason": reason},
                "Can you book CHILD for tomorrow?", "Please delete CHILD",
                "Could you cancel CHILD's session tomorrow?",
                "Can you change CHILD's psychologist?", "Paki-book si CHILD bukas",
                "Pakibura ang record ni CHILD", "Gusto kong i-transfer si CHILD",
                "How do I close CHILD's case?", "How do I edit CHILD's record?",
                "Can you write a letter for CHILD?", "Show me how to delete CHILD",
                "How do you treat anxiety for CHILD?",
                "What are the signs of anxiety in a child like CHILD?",
                children=["Kim Ulep"])

    def test_closures_in_other_words_stay_closures(self):
        for by in ("case_type", "age_band", "sex"):
            for question in (
                    "Cases ended by case type last year",
                    "Number of cases finished per case type this year",
                    "How many children were reunified by case type?",
                    "How many children left care by age group?",
                    "Case closing by sex this year",
                    "Ilang kaso ang nagsara kada case type?"):
                call = fixed(question, G, {"measure": "closures", "by": by})
                self.assertEqual(("closures", by),
                                 (call.args["measure"], call.args["by"]), question)

    def test_a_pre_assessment_count_with_another_condition(self):
        self.kept(C, {},
                  "How many children finished their pre-assessment but have no "
                  "upcoming appointment?",
                  "How many children have a completed pre-assessment but no consent?",
                  "Ilang bata ang walang pre-assessment at walang consent?",
                  "Ilang bata ang tapos na ang pre-assessment?")
        self.kept(U, {},
                  "How many children have no psychologist for their pre-assessment?",
                  "How many children have a pending pre-assessment and no psychologist?")

    def test_consent_in_a_calendar_or_procedure_question(self):
        self.kept(A, {"when": "today"},
                  "Which of my sessions today are missing consent?")
        self.kept(A, {"when": "tomorrow"},
                  "Do I have a session tomorrow with anyone who has no consent?",
                  "Sessions tomorrow with children who have no consent")
        self.kept(D, {"reason": "unsupported"},
                  "Can we start without consent?",
                  "Pwede bang mag-session nang walang consent?",
                  "Why does a child need consent?",
                  "Who can sign if the child has no consent?",
                  "Who signs the consent when there are no parents?")

    def test_today_said_of_the_reading_does_not_hide_older_flags(self):
        flags = "list_self_report_flags"
        for question in (
                "Any flags I should review today?",
                "Which flags do I still have to read today?",
                "Any unread self-reports to check today?",
                "May flags ba akong dapat basahin ngayong araw?"):
            self.assertNotIn("period", fixed(question, flags, {}).args, question)
        self.assertNotIn("period", fixed(
            "Has anything been flagged that I need to read today?", D, {}).args)
        self.assertEqual("today", fixed("Any flags today?", flags, {}).args["period"])

    def test_follow_up_as_the_askers_own_verb(self):
        self.kept(U, {},
                  "Which children have nobody handling them yet? I want to follow up.",
                  "Follow up: which kids are still waiting for someone to take them?",
                  "Which children still have no one? I need to follow up",
                  "Which cases need someone to follow up on assigning?")

    def test_the_missing_half_of_a_question_stays(self):
        self.kept(C, {},
                  "Which children did I see last week but have no notes?",
                  "Which children did I see last month with a report due?",
                  "What have I done and not done this week")
        self.kept("list_self_report_flags", {},
                  "Which children gave worrying answers and are overdue for a report?",
                  "Which children said something worrying? Their reports are missing")

    def test_who_is_free_and_how_many_psychologists(self):
        self.kept(S, {"when": "tomorrow"},
                  "Sinong psychologist ang makikita ko bukas para mag-book?",
                  "Sinong psychologist ang makikita ko na may oras bukas?")
        self.kept(P, {"role": "psychologist"},
                  "Number of psychologists with a caseload?",
                  "Total psychologists with caseload")


class MoreOfAnotherNameTest(APITestCase):
    """Words after the recorded name, or a middle name that is not the
    child's, make it somebody else: offered, never answered about."""

    def setUp(self):
        self.sw = person("sw@racco1.gov.ph", Role.STAFF)
        self.ana = child("Ana", "Reyes", sw=self.sw)
        self.ulep = child("Genoveva", "Ulep", sw=self.sw, middle="Marie")
        cfg = AssistantSetting.load()
        cfg.enabled = True
        cfg.save()
        self.client.force_authenticate(self.sw)

    def check(self, typed, want):
        # Both replies a model gives: it picks the tool, or nothing at all.
        for reply_ in (("get_child_summary", {"name": "CHILD"}),
                       (D, {"reason": "unsupported"})):
            with self.subTest(typed, reply=reply_[0]):
                with patch.object(services.OllamaClient, "choose_tool",
                                  lambda *a, **k: (reply_[0], dict(reply_[1]))):
                    data = self.client.post(
                        ASK, {"question": f"Tell me about {typed}"}, format="json").data
                result = data["result"]
                got = ("near" if result.get("near") else result["match"])
                self.assertEqual(want, got, data)

    def test_more_words_after_the_name(self):
        for typed in ("Ana Reyes Cruz", "Ana Reyes-Cruz", "ana reyes cruz",
                      "Genoveva Ulep Santos", "Genoveva Ulep-Santos",
                      "Genoveva Ulep Jr.", "genoveva ulep jr"):
            self.check(typed, "near")

    def test_a_middle_name_that_is_not_the_recorded_one(self):
        for typed in ("Genoveva Santos Ulep", "Genoveva S. Ulep",
                      "Genoveva Kim Ulep", "genoveva kim ulep"):
            self.check(typed, "near")

    def test_last_name_first_without_a_comma(self):
        for typed in ("Ulep Kim", "ulep kim", "ULEP KIM", "ulep, kim"):
            self.check(typed, "near")

    def test_the_childs_own_name_is_still_answered(self):
        for typed in ("Ana Reyes", "Genoveva Ulep", "Genoveva Marie Ulep",
                      "Genoveva M. Ulep", "Ulep, Genoveva", "Genoveva Ulep please",
                      "ana reyes po"):
            self.check(typed, "one")

    def test_ordinary_words_after_a_name_stay_outside_it(self):
        request = Request(self.sw)
        for text in ("how is ulep doing", "ana reyes consent",
                     "show ana reyes schedule", "What's Ulep's status?"):
            with self.subTest(text):
                _, mapping = redact.mask(text, request)
                self.assertIn(mapping["CHILD"], ("Ana Reyes", "Genoveva M. Ulep"))


def reply(body):
    return patch("urllib.request.urlopen",
                 return_value=io.BytesIO(json.dumps(body).encode()))


def tokens(text):
    return [{"token": text[i:i + 3]} for i in range(0, len(text), 3)]


class DroppedReplyTest(SimpleTestCase):
    def ask(self, body):
        with reply(body) as opened:
            out = services.OllamaClient("http://localhost:11434", "m").choose_tool("q", [])
        sent = json.loads(opened.call_args[0][0].data)
        self.assertTrue(sent["logprobs"])
        self.assertNotIn("options", sent)
        return out

    def test_a_call_the_runtime_could_not_parse_is_read_from_its_tokens(self):
        raw = '<tool_call>\n{"name": "get_statistics", "arguments": []}\n</tool_call>'
        for text in (raw, raw.replace("\n</tool_call>", "")):
            self.assertEqual(("get_statistics", {}), self.ask(
                {"message": {"content": ""}, "logprobs": tokens(text)}))

    def test_nothing_usable_stays_nothing(self):
        for text in ("I can help with that.", "<tool_call>", "<tool_call>\n{oops",
                     '<tool_call>{"arguments": {}}', '<tool_call>{"name": ["x"]}',
                     "<tool_call>" + "{\"a\":" * 5000):
            with self.subTest(text[:30]):
                self.assertEqual((None, {}), self.ask(
                    {"message": {"content": ""}, "logprobs": tokens(text)}))

    def test_an_older_runtime_without_logprobs(self):
        for body in ({"message": {}}, {"message": {}, "logprobs": "x"},
                     {"message": {}, "logprobs": [None, 3, {}]}):
            with self.subTest(body=body):
                self.assertEqual((None, {}), self.ask(body))

    def test_arguments_written_as_a_json_string_are_read(self):
        written = json.dumps({"when": "today"})
        raw = "<tool_call>" + json.dumps({"name": A, "arguments": written})
        self.assertEqual((A, {"when": "today"}), services.recover_tool_call(raw))
        call = {"function": {"name": A, "arguments": written}}
        self.assertEqual((A, {"when": "today"}),
                         self.ask({"message": {"tool_calls": [call]}}))

    def test_arguments_that_are_not_an_object_become_none_at_all(self):
        for args in ([1], "[]", []):
            call = {"function": {"name": "get_statistics", "arguments": args}}
            self.assertEqual(("get_statistics", {}),
                             self.ask({"message": {"tool_calls": [call]}}))
            client = services.OpenAICompatibleClient("https://x.invalid/v1", "m", "t")
            with reply({"choices": [{"message": {"tool_calls": [call]}}]}):
                self.assertEqual(("get_statistics", {}), client.choose_tool("q", [], "s"))


class NameAsTypedTest(TestCase):
    def setUp(self):
        self.sw = person("sw@racco1.gov.ph", Role.STAFF)
        self.ulep = child("Genoveva", "Ulep", sw=self.sw, middle="Marie")
        self.request = Request(self.sw)

    def mask(self, text):
        return redact.mask(text, self.request)

    def test_a_capitalised_first_name_belongs_to_the_typed_name(self):
        for text, typed in (("Tell me about Kim Ulep", "Kim Ulep"),
                            ("Sino si Kim Lou Ulep?", "Kim Lou Ulep"),
                            ("Is Kim-Ulep here?", "Kim-Ulep")):
            masked, mapping = self.mask(text)
            self.assertNotIn("Kim", masked)
            self.assertNotIn("Ulep", masked)
            self.assertEqual({"CHILD": typed}, mapping, text)

    def test_lower_case_or_first_word_keeps_what_was_typed(self):
        masker = redact.Masker(self.request)
        self.assertEqual("tell me about kim CHILD",
                         masker.mask_text("tell me about kim ulep"))
        for value in ("CHILD", "kim CHILD"):
            self.assertEqual("kim ulep", masker.restore(value))
        self.assertEqual({"CHILD": "Kim Ulep"}, self.mask("Kim Ulep")[1])

    def test_the_recorded_name_still_goes_back_otherwise(self):
        record = "Genoveva M. Ulep"
        for text in ("Ulep", "Kumusta si Ulep?", "Tell me about Ulep", "What's Ulep's status?",
                     "Summarize Ulep", "show me ulep", "Kumusta na si Mrs. Ulep",
                     "Tell me about Genoveva Ulep", "Genoveva M. Ulep", "Ulep, Genoveva",
                     "Open the record of Genoveva Marie Ulep"):
            with self.subTest(text):
                self.assertEqual({"CHILD": record}, self.mask(text)[1])

    def test_two_names_are_two_tokens(self):
        masked, mapping = self.mask("Compare Kim Ulep and Genoveva Ulep")
        self.assertEqual("Compare CHILD 1 and CHILD 2", masked)
        self.assertEqual({"CHILD 1": "Kim Ulep", "CHILD 2": "Genoveva M. Ulep"}, mapping)


class SomebodyElseTypedTest(TestCase):
    """A name that is not the recorded child's, however it is written, goes
    back as typed; the recorded child's own name still goes back as recorded."""

    def setUp(self):
        self.sw = person("sw@racco1.gov.ph", Role.STAFF)
        child("Genoveva", "Ulep", sw=self.sw, middle="Santos")
        self.request = Request(self.sw)

    def check(self, typed, text=None):
        masked, mapping = redact.mask(text or f"Tell me about {typed}", self.request)
        self.assertEqual([typed], list(mapping.values()), masked)

    def test_typed_names_that_are_somebody_else(self):
        for typed in ("Kim Santos Ulep", "kim santos ulep", "Kim Genoveva Ulep",
                      "Kim S. Ulep", "Kim D. Ulep", "Kim T. Ulep", "Kim A. Ulep",
                      "Ulep, Kim", "Kay Ulep", "KIM ULEP"):
            with self.subTest(typed):
                self.check(typed)

    def test_the_first_name_typed_last_does_not_reach_the_model(self):
        masked, _ = redact.mask("Tell me about Ulep, Kim", self.request)
        self.assertEqual("Tell me about CHILD", masked)

    def test_ordinary_words_before_the_name_are_left_alone(self):
        for text in (
                "WHEN WAS THE LAST SESSION ULEP HAD", "WHO IS SEEING ULEP NEXT",
                "Tell me about the girl Ulep", "What about the baby Ulep",
                "Is patient Ulep ok", "Case of minor Ulep", "Kid named Ulep",
                "I need Ulep", "Tell me abt Ulep", "Tell me about the little Ulep",
                "Check kay Ulep", "What's Ulep doing?", "Tell me about Ulep, please",
                "Genoveva Santos Ulep", "S. Ulep"):
            with self.subTest(text):
                self.check("Genoveva S. Ulep", text)

    def test_two_last_names_in_a_row_are_one_name(self):
        child("Rico", "Santos", sw=self.sw)
        for typed in ("Kim Santos Ulep", "kim santos ulep"):
            self.check(typed)
        self.check("Genoveva S. Ulep", "Tell me about Genoveva Santos Ulep")
        self.assertEqual(2, len(redact.mask(
            "Compare Santos and Ulep", self.request)[1]))


class NearNameTest(APITestCase):
    def setUp(self):
        self.sw = person("sw@racco1.gov.ph", Role.STAFF)
        self.ulep = child("Genoveva", "Ulep", sw=self.sw)
        self.maria = child("Maria", "Santos", sw=self.sw)
        cfg = AssistantSetting.load()
        cfg.enabled = True
        cfg.save()
        self.client.force_authenticate(self.sw)
        self.sent = []

    def ask(self, question, name="CHILD"):
        def choose(_client, masked, *args, **kwargs):
            self.sent.append(masked)
            return "get_child_summary", {"name": name}

        with patch.object(services.OllamaClient, "choose_tool", choose):
            return self.client.post(ASK, {"question": question}, format="json")

    def test_somebody_elses_name_is_offered_not_answered(self):
        for question, typed in (("Tell me about Kim Ulep", "Kim Ulep"),
                                ("tell me about kim ulep", "kim ulep")):
            res = self.ask(question)
            result = res.data["result"]
            self.assertEqual(("several", True, typed),
                             (result["match"], result["near"], result["name"]))
            self.assertEqual([self.ulep.pk], [i["id"] for i in result["items"]])
            self.assertNotIn("facts", result)
            self.assertNotIn("remarks", result)
            self.assertEqual([{"child_id": self.ulep.pk}],
                             [f["args"] for f in res.data["followups"]])
        self.assertEqual(["Tell me about CHILD", "tell me about kim CHILD"], self.sent)
        for job in AssistantJob.objects.all():
            self.assertNotIn("Ulep", job.input_ref + job.output_text)
            self.assertNotIn("ulep", job.output_text)

    def test_your_own_child_is_still_answered(self):
        for question, name in (("Tell me about Genoveva Ulep", "CHILD"),
                               ("Tell me about si Maria", "si Maria"),
                               ("Tell me about Maria Santos", "CHILD")):
            result = self.ask(question, name).data["result"]
            self.assertEqual("one", result["match"], question)

    def near(self, question, name="CHILD"):
        result = self.ask(question, name).data["result"]
        self.assertEqual(("several", True), (result["match"], result.get("near")),
                         question)
        self.assertNotIn("facts", result)
        return [i["name"] for i in result["items"]]

    def test_part_of_a_longer_name_is_not_that_name(self):
        child("Mariana", "Reyes", sw=self.sw)
        child("Juanito", "Cruz", sw=self.sw)
        child("Kimberly", "Bautista", sw=self.sw)
        for typed in ("Ana Reyes", "Maria Reyes", "Juan Cruz", "Kim Bautista"):
            self.near(f"Tell me about {typed}", typed)

    def test_a_name_typed_without_its_accent_is_still_found(self):
        pena = child("Josefina", "Pe\u00f1a", sw=self.sw)
        for question, name in (("Tell me about Jozefina Pena", "CHILD"),
                               ("kumusta si baby pena", "baby pena")):
            self.assertEqual([pena.fullname], self.near(question, name))
        result = self.ask("Tell me about Josefina Pena", "Josefina Pena").data["result"]
        self.assertEqual("one", result["match"])

    def test_kay_is_a_first_name_when_typed_as_one(self):
        self.assertEqual([self.ulep.fullname], self.near("Tell me about Kay Ulep"))

    def test_the_middle_name_is_another_childs_last_name(self):
        child("Rico", "Santos", sw=self.sw)
        self.near("Tell me about Kim Santos Ulep", "CHILD")
        self.assertEqual("Tell me about CHILD", self.sent[-1])

    def test_capital_children_is_not_a_named_child(self):
        def choose(_client, *args, **kwargs):
            return U, {}

        with patch.object(services.OllamaClient, "choose_tool", choose):
            res = self.client.post(
                ASK, {"question": "WHICH CHILDREN HAVE NO CONSENT?"}, format="json")
        self.assertEqual(C, res.data["tool"])

    def test_an_unmasked_stranger_is_a_guess_too(self):
        result = self.ask("Tell me about Maria Reyes", "Maria Reyes").data["result"]
        self.assertEqual(("several", True), (result["match"], result["near"]))

    def test_one_child_holding_every_word_is_the_answer(self):
        child("Maria", "Cruz", sw=self.sw)
        result = self.ask("Tell me about Santos, Maria", "Santos Maria").data["result"]
        self.assertEqual("one", result["match"])
        several = self.ask("Tell me about Maria", "Maria").data["result"]
        self.assertEqual("several", several["match"])
        self.assertNotIn("near", several)


class PlainWordingTest(SimpleTestCase):
    def _tool(self, question, tool, raw):
        call = tools.correct_from_words(question, tools.validate(tool, raw), raw)
        return call.tool

    def test_not_signed_consent_is_a_care_gap(self):
        for question in ("Who has not signed consent?", "Which children have not signed a consent?"):
            self.assertEqual("list_care_gaps",
                             self._tool(question, "list_unassigned_children", {}))

    def test_assigned_to_me_is_a_plain_count(self):
        self.assertEqual("get_statistics", self._tool(
            "How many kids are assigned to me?", "count_people", {"role": "anyone"}))
        # Not assigned is still the list of children with nobody.
        self.assertEqual("list_unassigned_children", self._tool(
            "How many children are not assigned?", "list_unassigned_children", {}))


class RoundFiveTest(SimpleTestCase):
    """Families of wording. Each has what it fixes and what it leaves alone."""

    def fixes(self, rows, children=()):
        for question, tool, raw, want, args in rows:
            call = fixed(question, tool, raw, children=list(children))
            with self.subTest(question):
                self.assertEqual(want, call.tool)
                for key, value in args.items():
                    self.assertEqual(value, call.args.get(key), key)

    def keeps(self, rows, children=()):
        for question, tool, raw in rows:
            call = tools.validate(tool, raw)
            with self.subTest(question):
                self.assertTrue(call.ok, call.error)
                self.assertIs(call, tools.correct_from_words(
                    question, call, raw, children=list(children)))

    def test_shorthand_and_period_words(self):
        self.fixes([
            ("anything on my plate 2day?", A, {"when": "tomorrow"}, A,
             {"when": "today"}),
            ("my sched tmrw", A, {"when": "today"}, A, {"when": "tomorrow"}),
            ("bookings for the coming week", A, {"when": "this_week"}, A,
             {"when": "next_week"}),
            ("visits mamayang hapon", A, {"when": "tomorrow"}, A, {"when": "today"}),
            ("ano ginawa ko nitong buwan", A, {"when": "today"}, A,
             {"when": "this_month"}),
            ("sessions ko nung nakaraang linggo", A, {"when": "today"}, A,
             {"when": "last_week"}),
        ])
        self.keeps([
            ("what is on the day after tmrw", A, {"when": "tomorrow"}),
            ("sessions until tonight", A, {"when": "this_week"}),
            ("may bukas pang slot this wk?", S, {"when": "this_week"}),
            ("flags as of today", "list_self_report_flags", {}),
        ])

    def test_my_own_calendar(self):
        stat = {"measure": "sessions"}
        self.fixes([
            ("which kids did i sit down with last month", G, stat, A,
             {"when": "last_month"}),
            ("busy ba ko this wk?", S, {"when": "this_week"}, A, {"when": "this_week"}),
            ("do i hv visitors tmrw morning", S, {"when": "tomorrow"}, A,
             {"when": "tomorrow"}),
            ("mga natapos kong session nung nakaraang linggo", G, stat, A,
             {"when": "last_week"}),
            ("Who are my clients tomorrow?", S, {"when": "tomorrow"}, A,
             {"when": "tomorrow"}),
        ])
        self.keeps([
            ("how many of my sessions this month", G, {**stat, "period": "this_month"}),
            ("am i free tomorrow, any slot for my clients?", S, {"when": "tomorrow"}),
            ("attendance for my sessions this month", G, {**stat,
             "period": "this_month"}),
            ("did the psychologist see my clients last week", G, {**stat,
             "period": "last_week"}),
            ("busy ako next week, sino pwede", S, {"when": "next_week"}),
            ("which of my clients have no consent this week", C, {}),
        ])

    def test_breakdowns_totals_and_measures(self):
        kids = {"measure": "children"}
        self.fixes([
            ("How are the cases split between psychologists?", G, kids, G,
             {"by": "psychologist"}),
            ("hatiin ang mga bata by sex", G, kids, G, {"by": "sex"}),
            ("attendance this year broken down by status", G,
             {"measure": "sessions", "period": "this_year"}, G, {"by": "status"}),
            ("What's my total number of active cases?", G, {**kids, "by": "case_type"},
             G, {"by": "none"}),
            ("ilang beses hindi sumipot ang mga bata nitong taon", G,
             {"measure": "closures"},
             G, {"measure": "sessions", "period": "this_year"}),
            ("how many cases were closed last month", G, {"measure": "intake"},
             G, {"measure": "closures", "period": "last_month"}),
        ])
        self.keeps([
            ("total cases by case type", G, {**kids, "by": "case_type"}),
            ("total children per age group", G, {**kids, "by": "age_band"}),
            ("how long before the first attended session", G,
             {"measure": "first_session_wait"}),
            ("cases not closed this year", G, kids),
            ("closed cases with no-shows this year", G, {"measure": "closures",
             "period": "this_year"}),
            ("sessions for closed cases this year", G, {"measure": "sessions",
             "period": "this_year"}),
        ])

    def test_care_gaps_and_unassigned(self):
        self.fixes([
            ("sino ang napabayaan na ang follow up", U, {}, C, {}),
            ("kids w/o a preassessment who still need one", U, {}, C, {}),
            ("anything i forgot to file or finish?", D, {}, C, {}),
            ("may nakalimutan ko ba?", D, {}, C, {}),
            ("which children still need a report", U, {}, C, {}),
        ])
        self.keeps([
            ("kids not yet given to any psych", U, {}),
            ("may bata bang walang naka-assign na psych, kahit may report na", U, {}),
            ("children nobody is handling", U, {}),
            ("i forgot my password", D, {}),
            ("anything i forgot about how to file a report", D, {}),
        ])

    def test_one_childs_story(self):
        self.fixes([
            ("background ni CHILD pls, may session kami mamaya", A, {"when": "today"},
             "get_child_summary", {"name": "CHILD"}),
            ("quick rundown on CHILD", C, {}, "get_child_summary", {"name": "CHILD"}),
            ("history of CHILD", G, {}, "get_child_summary", {"name": "CHILD"}),
        ], children=["CHILD"])
        self.keeps([
            ("what is CHILD's next session", A, {"when": "this_week"}),
            ("summary of CHILD's appointments this month", A, {"when": "this_month"}),
            ("session history of CHILD", A, {"when": "last_month"}),
            ("is CHILD in any case of bullying", "search_children_by_concern",
             {"concern": "bullying"}),
        ], children=["CHILD"])

    def test_who_can_take_a_child(self):
        self.fixes([
            ("gusto ko mag schedule ng bata bukas, sino pwede", A, {"when": "today"},
             S, {"when": "tomorrow"}),
        ])
        self.keeps([
            ("who can i see on my schedule tomorrow", A, {"when": "tomorrow"}),
            ("may bakante ba sa schedule ko bukas", A, {"when": "tomorrow"}),
            ("sino pwede kong tawagan bukas", A, {"when": "tomorrow"}),
        ])

    def test_one_role_named(self):
        self.fixes([
            ("number of staff accounts?", P, {"role": "anyone"}, P, {"role": "staff"}),
            ("how many admins are there", P, {"role": "psychologist"},
             P, {"role": "administrator"}),
            ("ilan ang psych accounts", P, {"role": "anyone"}, P,
             {"role": "psychologist"}),
        ])
        self.keeps([
            ("how many users are in the system", P, {"role": "anyone"}),
            ("staff and psychologists, how many", P, {"role": "anyone"}),
            ("how many users excluding admins", P, {"role": "anyone"}),
            ("isa lang ba ang user natin", P, {"role": "anyone"}),
        ])

    def test_a_feeling_is_a_concern(self):
        search = "search_children_by_concern"
        self.fixes([
            ("may mga bata bang malungkot palagi", G, {"by": "sex"}, search,
             {"concern": "sadness"}),
            ("which kids are withdrawn", U, {}, search, {"concern": "withdrawal"}),
        ])
        self.keeps([
            ("how many children are anxious", G, {}),
            ("may mga anxious ba, per age group", G, {"by": "age_band"}),
            ("sino ang wala pang psych, galit na ang nanay", U, {}),
            ("which children are of school age", G, {}),
        ])

    def test_nothing_to_do_with_the_agency(self):
        self.fixes([
            ("uulan ba bukas sa la union", A, {"when": "tomorrow"}, D,
             {"reason": "unsupported"}),
            ("Is there a bus to Laoag tonight?", A, {"when": "today"}, D,
             {"reason": "unsupported"}),
        ])
        self.keeps([
            ("is there a session tonight, the bus is late", A, {"when": "today"}),
            ("which children take the bus", G, {}),
            ("tell me about Rain Cruz", "get_child_summary", {"name": "Rain Cruz"}),
            ("sino ang takot sa bagyo", "search_children_by_concern",
             {"concern": "fear"}),
        ])

    def test_orders_past_politeness(self):
        for question in ("paki-cancel yung appointment ni CHILD", "pakicancel po",
                         "please book CHILD tomorrow", "can u change my password",
                         "pwede mo ba i-cancel", "reschedule CHILD to Friday",
                         "terminate this case"):
            call = tools.validate(A, {"when": "today"})
            with self.subTest(question):
                self.assertEqual("action_request", tools.correct_action_request(
                    question, call).args.get("reason"))
        for question in ("Update on Ana?", "update me on CHILD", "pa update kay CHILD",
                         "add up the sessions", "book a slot, who is free tomorrow?",
                         "can you show my schedule", "change in caseload this year",
                         "pwede pa ba magpa-book ngayon?"):
            call = tools.validate(A, {"when": "today"})
            with self.subTest(question):
                self.assertIs(call, tools.correct_action_request(question, call))


class OverReachTest(SimpleTestCase):
    """Families of wording a rule above once took from the model."""

    A, G, K = "list_my_appointments", "get_statistics", "list_care_gaps"
    F, P, U = "find_availability", "count_people", "list_unassigned_children"
    C, D = "search_children_by_concern", "answer_directly"

    def keeps(self, rows):
        for question, tool, args in rows:
            call = tools.validate(tool, args)
            got = tools.correct_from_words(question, call, args)
            with self.subTest(question):
                self.assertEqual((call.tool, call.args), (got.tool, got.args))

    def fixes(self, rows):
        for question, tool, args, want, wanted in rows:
            call = tools.validate(tool, args)
            got = tools.correct_from_words(question, call, args)
            with self.subTest(question):
                self.assertEqual(want, got.tool)
                for key, value in wanted.items():
                    self.assertEqual(value, got.args.get(key), key)

    def test_my_something_is_not_always_the_diary(self):
        month = {"measure": "sessions", "period": "last_month"}
        self.keeps([
            ("Which of my clients need attention today?", self.K, {}),
            ("What do I need to do for my sessions today?", self.K, {}),
            ("Is there any gap in my schedule tomorrow?", self.F, {"when": "tomorrow"}),
            ("How did my sessions go last month?", self.G, month),
            ("What percent of my sessions were missed last month?", self.G, month),
            ("How long did my clients wait last month?", self.G,
             {"measure": "first_session_wait", "period": "last_month"}),
            ("Gaano karami ang nakita ko ngayong buwan?", self.G,
             {"measure": "sessions", "period": "this_month"}),
            ("Anong mga kaso ang natapos ko nitong buwan?", self.G,
             {"measure": "closures", "period": "this_month"}),
        ])

    def test_weather_or_a_bus_only_mentioned(self):
        self.keeps([
            ("Sino ang makikita ko bukas kahit may bagyo?", self.A,
             {"when": "tomorrow"}),
            ("Who is free tomorrow despite the typhoon?", self.F, {"when": "tomorrow"}),
            ("How many no-shows because of the bagyo last month?", self.G,
             {"measure": "sessions", "period": "last_month"}),
            ("Who needs follow-up after the typhoon?", self.K, {}),
            ("Has anyone written about the bagyo?", "list_self_report_flags", {}),
            ("Who is a flight risk?", "list_self_report_flags", {}),
        ])

    def test_two_things_named_or_another_measure(self):
        self.keeps([
            ("Any trauma cases closed this year?", self.G,
             {"measure": "closures", "period": "this_year"}),
            ("Is there a wait for trauma cases?", self.G,
             {"measure": "first_session_wait"}),
            ("Any anxious kids still without a therapist?", self.U, {}),
            ("Who has no counsellor for the pre-assessment?", self.U, {}),
            ("How many children attended school?", self.G, {"measure": "children"}),
            ("New cases opened vs closed this month", self.G,
             {"measure": "intake", "period": "this_month"}),
            ("How many admissions and closed cases this year?", self.G,
             {"measure": "intake", "period": "this_year"}),
            ("Closures noong buwan ng Marso", self.G,
             {"measure": "closures", "period": "this_year"}),
        ])

    def test_a_role_beside_a_group_or_an_exclusion(self):
        anyone = {"role": "anyone"}
        self.keeps([(q, self.P, anyone) for q in (
            "How many people work here aside from psychologists?",
            "Total users maliban sa psychologist",
            "How many non-psychologists work here?",
            "Admin here, how many users are in the system?",
            "How many workers and psychologists do we have?")])
        self.fixes([("number of staff accounts?", self.P, anyone, self.P,
                     {"role": "staff"})])

    def test_only_a_forgotten_thing_is_a_care_gap(self):
        no = {"reason": "unsupported"}
        self.keeps([(q, self.D, no) for q in (
            "Nakalimutan ko ang username ko",
            "Nakalimutan ko kung paano mag-upload ng report",
            "What do I need to file a leave?",
            "Sorry, nakalimutan ko na. Salamat")])

    def test_the_story_of_a_child_typed_by_name(self):
        args = {"when": "last_month"}
        call = tools.validate(self.A, args)
        got = tools.correct_from_words(
            "History of Ana Reyes", call, args, children=["Ana Reyes"],
            masked="History of CHILD")
        self.assertEqual(("get_child_summary", "Ana Reyes"),
                         (got.tool, got.args.get("name")))
        kept = tools.correct_from_words(
            "What flags are there in the case of Ana Reyes?",
            tools.validate("list_self_report_flags", {}), {},
            children=["Ana Reyes"],
            masked="What flags are there in the case of CHILD?")
        self.assertEqual("list_self_report_flags", kept.tool)

    def test_asking_is_not_ordering(self):
        call = tools.validate(self.A, {"when": "today"})
        for question in (
                "Pwede bang magbook bukas?", "Pwede magbook sa Friday this week?",
                "Can you book anyone tomorrow or is it full?",
                "Reschedule requests this week", "Transfer cases this month?",
                "Move-in dates this month?", "Update po kay Ana Reyes",
                "Update naman kay Ana Reyes", "Update for Ana Reyes?",
                "Update sa kaso ni Ana Reyes", "Please update us on Ana Reyes",
                "Pa-update naman po ako kay Ana Reyes"):
            with self.subTest(question):
                self.assertIs(call, tools.correct_action_request(question, call))
        for question in (
                "Hi, please cancel my session tomorrow",
                "Kindly cancel my session tomorrow",
                "Pwede nyo po bang i-cancel ang session bukas?",
                "Icancel mo ang session ko bukas", "Pakilipat ang session ko bukas",
                "Pacancel ng session ko bukas", "Resched my session tomorrow",
                "I need to reschedule tomorrow's session",
                "Update kay Ana Reyes yung address niya"):
            with self.subTest(question):
                self.assertEqual(
                    "action_request",
                    tools.correct_action_request(question, call).args.get("reason"))


F = "list_self_report_flags"
Y = "search_children_by_concern"


class MoreWordFamiliesTest(SimpleTestCase):
    """Each family: what it fixes, and near neighbours that must stay."""

    def fixes(self, cases):
        for question, tool, raw, want, args in cases:
            with self.subTest(question):
                got = fixed(question, tool, raw)
                self.assertTrue(got.ok, got.error)
                self.assertEqual(want, got.tool)
                for key, value in args.items():
                    self.assertEqual(value, got.args.get(key), key)

    def keeps(self, cases):
        for question, tool, raw in cases:
            call = tools.validate(tool, raw)
            with self.subTest(question):
                self.assertIs(call, tools.correct_from_words(question, call, raw))

    def test_a_period_with_the_apostrophe_lost(self):
        self.fixes([
            ("last weeks visits", A, {"when": "today"}, A, {"when": "last_week"}),
            ("this months sessions", A, {"when": "today"},
             A, {"when": "this_month"}),
            ("next weeks schedule", A, {"when": "today"}, A, {"when": "next_week"}),
            ("need to recall last weeks visits for my report", G,
             {"by": "month", "period": "last_month"}, A, {"when": "last_week"}),
        ])
        self.keeps([
            ("Sessions the following week after next", A, {"when": "next_week"}),
            ("Sessions in the week after next", A, {"when": "next_week"}),
            ("The last few weeks of sessions", A, {"when": "this_month"}),
            ("How many visits last weeks?", G,
             {"measure": "sessions", "period": "last_week"}),
        ])

    def test_my_bookings_are_the_booked_sessions(self):
        month = {"when": "this_month"}
        self.fixes([
            ("lahat ng bookings ko this month", S, month, A, month),
            ("my bookings this month", G, {}, A, month),
            ("bookings ko bukas", S, {"when": "tomorrow"}, A, {"when": "tomorrow"}),
        ])
        week = {"when": "this_week"}
        self.keeps([
            ("How many of my bookings this week?", G,
             {"measure": "sessions", "period": "this_week"}),
            ("my bookings this week, any open slots?", S, week),
            ("my schedule this week has room?", S, week),
            ("bookings this week", S, week),
        ])

    def test_psych_is_the_psychologist(self):
        by = {"by": "psychologist"}
        head = {"role": "psychologist"}
        self.fixes([
            ("how many kids does each psych have", P, head, G, by),
            ("cases per psych", G, {}, G, by),
            ("bawat psych ilang bata", P, head, G, by),
            ("how are the cases split between psychs", P, head, G, by),
        ])
        self.keeps([
            ("how many psychs do we have", P, head),
            ("ilan ang psych natin", P, head),
            ("is each psych active", P, head),
            ("how many psychs are free tomorrow", S, {"when": "tomorrow"}),
        ])

    def test_newly_arrived_is_intake(self):
        want = {"measure": "intake", "period": "last_month"}
        wrong = {"measure": "pre_assessments", "period": "last_month"}
        self.fixes([
            ("ilan ang bagong pasok na bata last month", G, wrong, G, want),
            ("bagong dating last month, ilan?", G, {}, G, want),
            ("How many newly admitted last month?", G, wrong, G, want),
            ("new admissions last month", G, {"measure": "children"}, G, want),
        ])
        self.keeps([
            ("New intakes last month with a pre-assessment pending", G, wrong),
            ("Pre-assessments of new admissions last month", G, wrong),
            ("How many new intakes had a no-show last month", G,
             {"measure": "intake", "period": "last_month"}),
            ("new admissions still pending last month", G, wrong),
        ])

    def test_an_optional_value_not_on_its_list_is_dropped(self):
        month = {"measure": "sessions", "period": "last_month"}
        self.fixes([
            ("no show rate last month", G, {**month, "by": "sessions"}, G, month),
            ("no show rate last month", G, {**month, "status": "held"}, G, month),
            ("cases per psych", G, {"by": "doctor"}, G, {"by": "psychologist"}),
        ])
        for raw in ({"measure": "money"}, {"measure": "money", "by": "x"},
                    {**month, "period": "someday"}):
            with self.subTest(raw):
                got = fixed("how much was spent", G, raw)
                self.assertFalse(got.ok)

    def test_no_report_yet_is_a_care_gap(self):
        self.fixes([(q, F, {}, C, {}) for q in (
            "any kids with no report yet", "children without a report",
            "sino ang walang report", "wala pang report sino")])
        self.keeps([(q, F, {}) for q in (
            "any flags with no report yet", "no self report yet",
            "what did they report in the survey", "which reports worried them")])

    def test_free_room_said_outright(self):
        no = {"reason": "unsupported"}
        week = {"when": "next_week"}
        self.fixes([
            ("open slots next week?", D, no, S, week),
            ("saan pa may puwang ngayong linggo para magpa schedule", A,
             {"when": "this_week"}, S, {"when": "this_week"}),
            ("may bakante bukas?", D, {}, S, {"when": "tomorrow"}),
            ("any vacant time today", A, {"when": "today"}, S, {"when": "today"}),
        ])
        self.keeps([
            ("my free time next week", A, week),
            ("may free time ba ako next week", A, week),
            ("are there open cases this week", D, no),
            ("is the office open today", D, no),
            ("how do I find open slots next week", D, no),
            ("open slots next week", D, {"reason": "general_knowledge"}),
            ("ano ang schedule ko bukas", A, {"when": "tomorrow"}),
        ])

    def test_a_concern_asked_of_the_flags(self):
        self.fixes([("who among them is grieving", F, {}, Y, {"concern": "grief"})])
        self.keeps([(q, F, {}) for q in (
            "who was flagged for grieving", "who said they are grieving",
            "sino ang sumagot na malungkot", "who wrote about crying in the survey",
            "Any reports due to anxiety?")])

    def test_every_flag_includes_the_reviewed(self):
        new = {"state": "unreviewed"}
        self.fixes([(q, F, new, F, {"state": "all"}) for q in (
            "show every self report flag, pati yung reviewed na",
            "all flags", "lahat ng flags", "flags including reviewed ones")])
        self.keeps([(q, F, new) for q in (
            "all unreviewed flags", "all flags not yet reviewed",
            "lahat ng flags na hindi pa reviewed", "every flag I haven't reviewed",
            "any new flags")])


class NarrowedRulesTest(SimpleTestCase):
    """Questions a rule reached further than it should have."""

    def check(self, rows, masked=None):
        for question, tool, args in rows:
            call = tools.validate(tool, args)
            got = tools.correct_from_words(
                question, call, args,
                children=["Ana Reyes"] if "Ana Reyes" in question else [],
                masked=question.replace("Ana Reyes", "CHILD"))
            got = tools.correct_action_request(question, got)
            with self.subTest(question):
                self.assertEqual((call.tool, call.args), (got.tool, got.args))

    def test_asking_what_is_left_keeps_the_unreviewed(self):
        self.check([(q, F, {"state": "unreviewed"}) for q in (
            "Show me all the flags I should review",
            "Show all flags to review",
            "What are all the flags waiting for me?",
            "Show all flags without a review",
            "Have all the flags been read?", "Are all flags reviewed?",
            "Nareview na ba lahat ng flags?",
            "Which flags are left, excluding the ones already reviewed?",
            "Flags except already reviewed", "Flags maliban sa reviewed na",
            "Hide the ones already reviewed",
            "All flags, don't include reviewed ones")])
        self.check([("Did we go through every flag this week?", F,
                     {"state": "unreviewed", "period": "this_week"})])

    def test_asking_for_room_is_not_an_order(self):
        week, tomorrow = {"when": "this_week"}, {"when": "tomorrow"}
        self.check([
            ("I need to book a session this week, any openings?", "find_availability",
             week),
            ("I want to book a session this week, are there open slots?",
             "find_availability", week),
            ("Can you book me in tomorrow, any slots?", "find_availability", tomorrow),
            ("I need to move a session, who is free tomorrow?", "find_availability",
             tomorrow),
            ("I need to change psychologist, who is free this week?",
             "find_availability", week),
            ("I need to reschedule, which slots are free tomorrow?",
             "find_availability", tomorrow),
        ])
        call = tools.validate("find_availability", tomorrow)
        got = tools.correct_action_request("Book CHILD in any open slot", call)
        self.assertEqual("action_request", got.args.get("reason"))

    def test_the_diary_is_not_taken_for_free_room(self):
        week, today = {"when": "this_week"}, {"when": "today"}
        self.check([
            ("Are the free slots this week already booked?", A, week),
            ("Who booked the available slots tomorrow?", A, {"when": "tomorrow"}),
            ("Who took the open slot today?", A, today),
            ("Any sessions booked in the free slots this week?", A, week),
            ("Do we have sessions today or free time?", A, today),
            ("What's on the open schedule today?", A, today),
            ("What time are the sessions today and which slots are free time?", A,
             today),
        ])

    def test_several_weeks_are_not_one(self):
        self.check([
            ("Who did I see in the last weeks?", A, {"when": "last_month"}),
            ("What sessions are there in the next weeks?", A, {"when": "this_month"}),
            ("How many intakes in the last months?", "get_statistics",
             {"measure": "intake", "period": "this_year"}),
            ("No-shows over the last months", "get_statistics",
             {"measure": "sessions", "period": "this_year"}),
            ("Closures in the last years by reason", "get_statistics",
             {"measure": "closures", "by": "reason"}),
        ])

    def test_case_of_a_child_is_not_always_their_story(self):
        self.check([
            ("What's left to do on the case of Ana Reyes?", "list_care_gaps", {}),
            ("What is overdue in the case of Ana Reyes?", "list_care_gaps", {}),
            ("What time is the case of Ana Reyes today?", A, {"when": "today"}),
        ])

    def test_what_a_child_said_stays_with_the_flags(self):
        self.check([(q, F, {}) for q in (
            "Which kids reported being bullied?", "Who reported feeling sad?",
            "Any child who expressed sadness in the questionnaire?",
            "Which children ticked angry in the opinionnaire?",
            "Sino ang nagsabi na malungkot sila?",
            "May nagsabi ba na natatakot sila?",
            "May nagsulat ba na malungkot siya?")])
        self.check([
            ("Were there no reports of sadness this week?", F,
             {"period": "this_week"}),
            ("No reports of abuse this week?", F, {"period": "this_week"}),
        ])

    def test_care_gaps_and_counts_the_model_had_right(self):
        active = {"measure": "children", "status": "active"}
        self.check([
            ("Did I see all my children this month?", "list_care_gaps", {}),
            ("Do I have sessions left to mark this week?", "list_care_gaps", {}),
            ("How many new admissions are still active this month?", "get_statistics",
             active),
            ("Total active cases of newly admitted children", "get_statistics",
             active),
        ])


class PlainCountsTest(SimpleTestCase):
    def _call(self, question, tool, args):
        return tools.correct_from_words(question, tools.validate(tool, args), args)

    def test_children_we_handle_is_a_count_of_children(self):
        for q in ("How many kids are we currently handling?",
                  "how many cases do we handle"):
            call = self._call(q, "count_people", {"role": "anyone"})
            self.assertEqual((call.tool, call.args["measure"]),
                             ("get_statistics", "children"), q)

    def test_a_count_of_pre_assessments_not_done(self):
        call = self._call("Ilan pa ang hindi tapos na pre-assessment?",
                          "list_care_gaps", {})
        self.assertEqual((call.tool, call.args["measure"]),
                         ("get_statistics", "pre_assessments"))

    def test_near_neighbours_keep_the_models_call(self):
        for q, tool, args in (
                ("How many psychologists are handling cases?", "count_people",
                 {"role": "psychologist"}),
                ("How many kids is nobody handling?", "list_unassigned_children", {}),
                ("Sino pa ang hindi tapos ang pre-assessment?", "list_care_gaps", {})):
            self.assertEqual(self._call(q, tool, args).tool, tool, q)


class RoundSixTest(SimpleTestCase):
    """Booked with me, cases falling behind, catch me up."""

    fixes = RoundFiveTest.fixes
    keeps = RoundFiveTest.keeps

    def test_booked_with_me(self):
        week = {"when": "next_week"}
        self.fixes([(q, S, week, A, week) for q in (
            "May naka-book ba sa akin next week?",
            "may nakabook ba sakin next week",
            "may naka book na ba sa kin next week",
            "may booked ba sa akin next week",
            "is anyone booked with me next week",
            "who is booked in with me next week",
            "anything booked for me next week?")])
        self.keeps([(q, S, week) for q in (
            "may bakante pa ba sa akin next week",
            "may slot pa ba bukod sa naka-book sa akin next week",
            "bukod sa naka-book sa akin, kasya pa ba next week",
            "can i fit one more besides those booked with me next week",
            "who is not booked with me next week",
            "who is not yet booked with me next week",
            "sino ang hindi naka-book sa akin next week",
            "sino ang hindi pa naka book sa akin next week",
            "pwede ba mag book sa akin next week",
            "book someone with me next week",
            "may psychologist bang naka-book sa akin next week",
            "is there room if two are booked with me next week",
            "anong araw walang naka-book sa akin next week",
            "When is nobody booked with me next week?",
            "Kailan walang naka-book sa akin next week?",
            "Anong oras walang naka-book sa akin next week?",
            "Oras na walang naka-book sa akin next week",
            "What times have no one booked with me next week?",
            "What time next week is nobody booked with me?",
            "What hours aren't booked with me next week?",
            "Can another child be booked with me next week?",
            "Can a child be booked with me next week?",
            "Could someone still be booked with me next week?",
            "What times can be booked with me next week?",
            "Which hours can still be booked with me next week?",
            "What can be booked for me next week?",
            "Which times are left to be booked with me next week?",
            "Kaya ko pa ba magdagdag next week, may naka-book sa akin na dalawa",
            "Pwede pa ba akong tumanggap kung may naka-book sa akin next week?",
            "What gaps are left between those booked with me next week?",
            "Can I take another kid next week with who is booked with me?",
            "Pwede ba akong mag-book next week?",
            "Sino ang pwede kong i-book next week?",
            "Paano mag-book sa akin next week?",
            "Am I fully booked next week?")])
        self.keeps([("How long did kids booked with me last month wait?", G,
                     {"measure": "wait", "period": "last_month"})])

    def test_booked_with_me_other_wording(self):
        week = {"when": "next_week"}
        self.fixes([(q, S, week, A, week) for q in (
            "May naka-book po sa akin next week?",
            "May nakabook po ba sa akin next week?",
            "May naka-book na po ba sa akin next week?",
            "May naka-book pa ba sa akin next week?",
            "May naka-book bang bata sa akin next week?",
            "May naka-book ba para sa akin next week?",
            "Meron bang naka-book na session sa akin next week?",
            "Naka-book ba ako next week?",
            "May naka-book ba ako next week?",
            "May naka-book ba akong bata next week?",
            "Sino ang naka-book ko next week?",
            "Ano ang mga naka-book ko next week?",
            "May booking ba ako next week?",
            "May booking ba sa akin next week?",
            "May bookings ba ako next week?",
            "May naka-schedule ba sa akin next week?",
            "May nakaschedule ba sa akin next week?",
            "May naka-sched ba sakin next week?",
            "May nagpa-book ba sa akin next week?",
            "May nag-book ba sa akin next week?",
            "May na-book ba sa akin next week?",
            "Who is scheduled with me next week?",
            "Is anyone scheduled with me next week?",
            "Who is booked to see me next week?",
            "Anyone booked to see me next week?",
            "Who is booked on my calendar next week?",
            "Am I booked next week?",
            "Do I have anything booked next week?",
            "What do I have booked next week?",
            "Has anyone booked me next week?",
            "Who booked me for next week?",
            "Anong araw may naka-book sa akin next week?",
            "What day is someone booked with me next week?",
            "Which day next week do I have someone booked with me?")])

    def test_cases_falling_behind(self):
        gaps = "list_care_gaps"
        stat = {"measure": "children"}
        self.fixes([(q, G, stat, gaps, {}) for q in (
            "Which of my cases are falling behind?",
            "are any of my kids falling through the cracks",
            "which children are lagging behind",
            "show me cases slipping behind",
            "any case running behind?")])
        self.fixes([("which of my cases fell behind", U, {}, gaps, {}),
                    ("which cases are falling behind on follow ups", D,
                     {"reason": "unsupported"}, gaps, {})])
        self.keeps([(q, G, stat) for q in (
            "which of my kids are falling behind in school",
            "which kids are falling behind in math",
            "which children are falling behind their peers",
            "which children are falling behind developmentally",
            "which of my kids are falling behind on their vaccines",
            "how many cases are falling behind",
            "which of my cases are not falling behind",
            "which psychologist has cases falling behind",
            "which of my kids sessions are running behind",
            "is my 3pm case running behind",
            "which of my kids are falling behind socially",
            "which of my children said they are falling behind",
            "which of my cases were closed after falling behind")])
        self.keeps([(q, D, {"reason": "unsupported"}) for q in (
            "Which kids are falling behind on their medication?",
            "Which kids are falling behind on schoolwork?",
            "Any kid falling behind on speech?",
            "Which children are falling behind with math?",
            "Which of my kids are falling behind with their language skills?",
            "Which children are falling behind physically?",
            "Which children are falling behind on tuition?",
            "Which kids are falling behind other kids?",
            "Which kids are falling behind others?",
            "Sino sa mga bata ang falling behind sa klase?",
            "Sino sa mga bata ang falling behind sa pag-aaral?",
            "May mga bata bang falling behind sa pagbabasa?",
            "Is there a policy for cases falling behind?",
            "What is the protocol for my cases falling behind?",
            "What happens to a case that is falling behind? Any penalty?",
            "What does falling behind mean for my cases?",
            "Which case managers are falling behind?",
            "Which office is falling behind on cases?",
            "Which region has cases falling behind?",
            "what should my child do when falling behind",
            "which of my kids are neglected")])
        self.keeps([(q, G, stat) for q in (
            "How many of my cases are falling behind?",
            "Total of my cases falling behind")])
        self.fixes([("Cases falling behind by case type, any?", G, stat, G,
                     {"by": "case_type"})])

    def test_cases_falling_behind_other_wording(self):
        gaps = "list_care_gaps"
        stat = {"measure": "children"}
        self.fixes([(q, G, stat, gaps, {}) for q in (
            "Which of my cases are slipping through the cracks?",
            "Are any kids slipping through the cracks?",
            "Which cases slipped through the cracks?",
            "Do I have cases falling behind?",
            "What cases are falling behind?",
            "Cases falling behind",
            "Give me the cases that are falling behind",
            "Which of my clients are falling behind?",
            "Which clients of mine are falling behind?",
            "Which of my cases are falling behind schedule?",
            "Which of my cases are behind schedule?",
            "Which cases are behind?",
            "Which cases am I behind on?",
            "Which of my cases are getting behind?",
            "Which of my cases are left behind?",
            "Which of my cases are lagging?",
            "Can you help me see which cases are falling behind?",
            "Show me if any of my cases are falling behind",
            "Let me know if any case is falling behind",
            "Which of my cases are falling behind and why?",
            "Which of my cases are falling behind, and when was the last visit?",
            "Aling mga kaso ko ang napapabayaan?",
            "May mga kaso ba akong napapabayaan?",
            "Alin sa mga cases ko ang nahuhuli na?",
            "Which of my cases are being neglected?")])
        closures = {"measure": "closures", "period": "this_month",
                    "status": "terminated"}
        self.fixes([("Which of my cases are falling behind?", G, closures,
                     gaps, {})])
        self.keeps([(q, D, {"reason": "unsupported"}) for q in (
            "how do i help my kid who is falling behind",
            "what do i do in case i am running behind",
            "why do my cases keep falling behind")])
        self.keeps([("which of my cases are falling behind", D,
                     {"reason": "general_knowledge"})])

    def test_catch_me_up(self):
        week = {"when": "this_week"}
        one = ["CHILD"]
        summary = "get_child_summary"
        self.fixes([(q, A, week, summary, {"name": "CHILD"}) for q in (
            "I'm meeting CHILD in a bit, catch me up",
            "catch me up on CHILD",
            "fill me in about CHILD please",
            "get me up to speed with CHILD",
            "refresh my memory on CHILD",
            "what should i know before i see CHILD",
            "ano ang dapat kong malaman tungkol sa CHILD")], children=one)
        self.fixes([("bring me up to speed, i have CHILD later", D,
                     {"reason": "unsupported"}, summary, {})], children=one)
        self.keeps([("catch me up on my schedule, am I seeing CHILD today?", A,
                     {"when": "today"})], children=one)
        self.keeps([(q, A, week) for q in (
            "catch me up on CHILD's consent",
            "fill me in on CHILD's sessions",
            "catch me up with my week before CHILD",
            "refresh my memory, when do i see CHILD",
            "what do i need to know to book CHILD",
            "catch me up, what is on my calendar with CHILD",
            "catch me up on CHILD and my sessions this week",
            "fill me in the referral form for CHILD",
            "what should i know, is CHILD free this week",
            "catch me up on my week")], children=one)
        self.keeps([(q, A, week) for q in (
            "Refresh my memory, did I see CHILD this week?",
            "refresh my memory: did CHILD show up this week",
            "Refresh my memory, is CHILD coming in this week",
            "Refresh my memory: am I seeing CHILD this week?",
            "Dumating ba si CHILD this week? refresh my memory",
            "Did CHILD come this week? refresh me")], children=one)
        self.keeps([(q, "list_self_report_flags", {}) for q in (
            "Any concerning answers from CHILD, catch me up",
            "CHILD's self-report answers, fill me in",
            "What did CHILD say? catch me up")], children=one)
        self.keeps([(q, C, {}) for q in (
            "what is CHILD missing? fill me in",
            "Anong kulang pa kay CHILD, fill me in",
            "Any follow ups due for CHILD, fill me in",
            "what do i know so far, is CHILD overdue",
            "catch me up: overdue reports for CHILD",
            "CHILD: what do I need to know for the follow-up, what is lacking")],
            children=one)
        self.keeps([(q, S, week) for q in (
            "Fill me in, any openings this week for CHILD",
            "what do I need to know before booking CHILD")], children=one)
        self.fixes([(q, A, week, summary, {"name": "CHILD"}) for q in (
            "catch me up about CHILD before my session",
            "What should I know about CHILD before our session tomorrow",
            "Seeing CHILD later. Fill me in.",
            "Kikitain ko si CHILD mamaya, ano dapat kong malaman?",
            "catch me up po kay CHILD bago session namin",
            "catch me up on CHILD's case",
            "get me up to speed on CHILD's case",
            "fill me in on CHILD's situation",
            "Catch me up with CHILD's progress",
            "I'm meeting CHILD in a bit, brief me",
            "prep me for CHILD",
            "bring me up to date on CHILD",
            "Get me caught up on CHILD",
            "I need to catch up on CHILD",
            "I need a refresher on CHILD",
            "What else should I know about CHILD",
            "anything I should know about CHILD?",
            "anything I need to know about CHILD before the session",
            "what do I have to know about CHILD",
            "What should we know about CHILD",
            "Ano po ang dapat kong malaman tungkol kay CHILD")], children=one)
        self.keeps([("catch me up on my week", A, week)])
        self.keeps([("catch me up on CHILD and CHILD 2", A, week)],
                   children=["CHILD", "CHILD 2"])

    def test_catch_me_up_needs_the_words_on_the_child(self):
        one = ["CHILD"]
        week = {"when": "this_week"}
        self.keeps([(q, A, week) for q in (
            "Is CHILD booked this week, brief me",
            "Catch me up, is CHILD booked this week",
            "Is CHILD scheduled this week? fill me in",
            "Do I see CHILD this week? What should I know",
            "Brief me: am I seeing CHILD this week",
            "Anything I should know, does CHILD have a visit this week",
            "What sessions does CHILD have this week, fill me in",
            "May naka-book ba si CHILD this week, brief me",
            "Ano dapat kong malaman, makikita ko ba si CHILD this week")],
            children=one)
        self.keeps([(q, C, {}) for q in (
            "What do I need to know, what's pending for CHILD",
            "What else do I need to know, what tasks remain for CHILD",
            "What should I know, what do I still need to do for CHILD",
            "What should I know, what does CHILD still need",
            "Fill me in, what is not done yet for CHILD")], children=one)
        self.keeps([(q, "list_self_report_flags", {}) for q in (
            "What should I know from CHILD's survey",
            "What should I know from the self-report of CHILD")], children=one)
        self.fixes([(q, A, week, "get_child_summary", {"name": "CHILD"})
                    for q in (
            "Brief me before I meet CHILD this week",
            "Prep me for tomorrow's appointment with CHILD",
            "I have a session with CHILD later, fill me in",
            "may session kami ni CHILD bukas, catch me up",
            "Meeting CHILD at 3pm. Brief me")], children=one)

    def test_who_is_booked_said_or_asked(self):
        week = {"when": "next_week"}
        self.keeps([(q, S, week) for q in (
            "Naka-book na ako next week, sino pa ang pwede",
            "Naka-book ako next week kaya sino ang pwedeng pumalit",
            "May naka-book sa akin next week, sino ang pwedeng sumalo",
            "Naka-book na ako next week, may iba bang pwede",
            "Booked na ako next week, may iba bang pwede",
            "May puwang pa ba next week kahit naka-book ako",
            "nagpa-book ako next week, may iba pang oras ba",
            "someone booked me next week, who else can cover",
            "Am I booked next week or can I add a child",
            "Do I have anything booked next week? I want to add a kid",
            "Naka-book na ako next week")])
        sessions = {"measure": "sessions", "period": "last_week"}
        self.keeps([(q, G, sessions) for q in (
            "Did everyone booked with me last week show up",
            "Did all those booked with me last week attend",
            "Did the kids booked with me last week come",
            "Were the kids booked with me last week all present",
            "Did anyone booked with me last week not show",
            "Dumating ba lahat ng naka-book sa akin last week",
            "Did those booked with me last week attend")])

    def test_behind_in_other_things(self):
        stat = {"measure": "children"}
        self.keeps([(q, D, {"reason": "unsupported"}) for q in (
            "Was any child left behind",
            "Which children were left behind and orphaned",
            "Which kids got left behind and need foster care",
            "Any kid left behind or lost",
            "Which kids are left behind this Christmas",
            "Which kids are falling behind this year in math",
            "Which kids fell behind this quarter in English",
            "Is any kid getting behind this grading period",
            "Any child falling behind and needing a tutor",
            "Which children are falling behind and can't read yet",
            "Show which kids are getting behind on any subject",
            "Any child slipping behind now in milestones",
            "My case page is lagging",
            "My case notes are lagging")])
        self.keeps([(q, G, stat) for q in (
            "Any trend in cases falling behind",
            "Show the share of my cases that are falling behind",
            "Which of my cases are falling behind, how long")])
        self.fixes([("Which of my cases are falling behind in attendance", G,
                     stat, G, {"measure": "sessions"})])
        self.keeps([(q, G, {**stat, "by": "case_type"}) for q in (
            "Which case type is falling behind",
            "Show me the kind of case that is falling behind")])

    def test_whatever_figure_the_model_guessed(self):
        question = "Which of my cases are falling behind?"
        sent = [(G, {"measure": measure, "status": "terminated"})
                for measure in tools.STAT_MEASURES]
        sent += [(G, {}), (P, {"role": "anyone"})]
        for tool, raw in sent:
            with self.subTest(raw):
                self.assertEqual(C, fixed(question, tool, raw).tool)



class WhatItCanDoTest(SimpleTestCase):
    ASKS = (
        "What can you do?", "what can you do for me", "What do you do?",
        "What can I ask?", "What can I ask you about?", "What should I ask?",
        "What else can you do?", "How can you help me?",
        "What can you help me with?", "What are you able to do?",
        "What questions can I ask here?", "What are you for?", "Help", "help me!",
        "Hi, what can you do?", "Good morning po, what can I ask you?",
        "OK please help", "Ano ang kaya mong gawin?", "Anong kaya mong gawin?",
        "Ano po ba ang mga kaya mo?", "Ano ang pwede kong itanong sa'yo?",
        "Ano ang mga pwedeng itanong?", "Ano ang puwede kong itanong sa iyo?",
        "Ano ang nagagawa mo?", "Ano magagawa mo po?",
        "Paano ka makakatulong sa akin?", "Ano ang maitutulong mo sa akin?",
        "Magandang umaga po, ano ang kaya mong gawin?",
        "Kumusta, what can you do?",
    )
    CALLS = ((D, {"reason": "greeting_or_closing"}),
             (D, {"reason": "action_request"}),
             (A, {"when": "today"}))
    ALONE = (
        ("What can you do about Kim's absences", D, {"reason": "action_request"}),
        ("What can I do today", A, {"when": "today"}),
        ("What do you do when a child is absent", D, {"reason": "general_knowledge"}),
        ("Help me find children with no consent", C, {}),
        ("What can you tell me about CHILD", "get_child_summary", {"name": "CHILD"}),
        ("Ano ang pwede kong gawin bukas", A, {"when": "tomorrow"}),
        ("Good morning!", D, {"reason": "greeting_or_closing"}),
        ("Salamat po", D, {"reason": "greeting_or_closing"}),
        ("Kumusta po", D, {"reason": "greeting_or_closing"}),
        ("Can you help me book a session", D, {"reason": "action_request"}),
    )

    def run_rules(self, question, tool, raw, **kwargs):
        return tools.correct_greeting(question, fixed(question, tool, raw, **kwargs))

    def test_the_answer_is_what_can_be_asked(self):
        for question in self.ASKS:
            for tool, raw in self.CALLS:
                with self.subTest(question=question, tool=tool, raw=raw):
                    call = self.run_rules(question, tool, raw)
                    self.assertEqual((D, "unsupported"),
                                     (call.tool, call.args.get("reason")))

    def test_anything_longer_is_left_alone(self):
        for question, tool, raw in self.ALONE:
            call = tools.validate(tool, raw)
            children = ["CHILD"] if "CHILD" in question else []
            with self.subTest(question):
                got = tools.correct_from_words(question, call, raw, children=children)
                self.assertIs(call, got)
                self.assertEqual(call, tools.correct_greeting(question, got))


class WhatItCanDoAskTest(APITestCase):
    def test_a_greeting_from_the_model_still_names_what_can_be_asked(self):
        AssistantSetting.objects.update_or_create(pk=1, defaults={"enabled": True})
        self.client.force_authenticate(person("sw@racco1.gov.ph", Role.STAFF))
        with patch.object(services.OllamaClient, "choose_tool",
                          lambda *a, **k: (D, {"reason": "greeting_or_closing"})):
            data = self.client.post(
                ASK, {"question": "Hi, what can you do?"}, format="json").data
        self.assertEqual(tools.capability_text(Role.STAFF), data["result"]["text"])
