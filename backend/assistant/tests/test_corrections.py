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
        call = fixed("How is it going?", G, {"by": "week"})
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
                "Tell me about the girl Ulep", "What about baby Ulep",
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
