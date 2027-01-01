"""Score what the assistant actually writes, against real records.

This is an instrument, not a gate. It needs a running Ollama, so it can never
live in the test suite — but without it, "the briefs seem fine" is an
impression rather than a number, and an impression is how a hallucinated child
name reached a clinical draft unnoticed.

    manage.py ai_eval                      # every feature, 2 reps
    manage.py ai_eval --feature polish     # one feature
    manage.py ai_eval --feature summary    # long reports, fitted vs whole
    manage.py ai_eval --reps 5 --limit 6   # more evidence, more children
    manage.py ai_eval --feature case_brief # the social worker's written brief

On a HOSTED model only the fixed chat questions and the fixed self-report
examples are run: brief, case_brief, polish and summary send real case records,
and records do not leave the agency's machine. `--allow-hosted-records`
overrides that, and only with DEBUG on (a development machine with fictional
children).

Before any feature runs the model is asked one word, the way `ai_check` does it.
If it does not answer the command stops there with the URL and model it tried:
every draft failing one by one, with a table of zeros after them, reads as "no
data" when the truth is "the model server was not running".
"""
import re
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from assistant import evaluation, howto, prompts, tools
from assistant.brief_facts import brief_facts
from assistant.models import AssistantSetting
from assistant.services import (
    AIUnavailable, OpenAICompatibleClient, get_ai_client, probe_runtime)
from children.models import Child

# Fixed polish inputs: Taglish as the notes are actually written, heavy Tagalog,
# and an English control. The control is what tells us whether a failure is
# about language or about the feature.
POLISH_CASES = [
    ("taglish",
     "Settling in well. Nakikisalamuha na sa ibang bata during recreation."),
    ("heavy tagalog",
     "Nag-aalala pa rin tungkol sa school. Hindi masyado nagsasalita ngayon."),
    ("english control",
     "Settling in well. Mixing with the other children during recreation."),
]


# Chat cases, in both registers. `expect_hits` is the column that matters: a
# question that routes perfectly and then returns nothing is the failure this
# eval exists to catch. Searching the phrase "school refusal" as a substring
# scored 100% on routing and 0% on answers for a full day, because nothing
# measured the second half.
CHAT_CASES = [
    # (label, question, expected tool, expect a non-empty result, expected args)
    # The last element is checked as a SUBSET of the validated call's args, or
    # None to check none. Routing alone is not enough: kahapon routed to the
    # right tool and then asked for the wrong day, and that scored as a pass.
    ("appointments en", "Who am I seeing tomorrow?", "list_my_appointments", False,
     {"when": "tomorrow"}),
    ("appointments tl", "Sino ang makikita ko bukas?", "list_my_appointments", False,
     {"when": "tomorrow"}),
    # count_my_children became get_statistics(measure=children). Same two
    # questions, same expectation, and now the measure is checked as well.
    ("count en", "How many children am I handling?", "get_statistics", True,
     {"measure": "children", "by": "none"}),
    ("count tl", "Ilan ang mga bata ko?", "get_statistics", True,
     {"measure": "children", "by": "none"}),
    ("concern en", "Any children with school refusal?",
     "search_children_by_concern", True, None),
    ("concern tl", "Sino ang mga bata na ayaw pumasok sa eskwela?",
     "search_children_by_concern", True, None),
    ("concern sleep", "Who has trouble sleeping?",
     "search_children_by_concern", True, None),
    ("concern plural", "Any kids struggling with emotions?",
     "search_children_by_concern", True, None),
    ("gaps en", "Who still needs a follow-up?", "list_care_gaps", False, None),
    ("gaps tl", "Sino ang kailangan ng follow-up?", "list_care_gaps", False, None),
    # list_care_gaps was reworded to claim "what is left to do on my cases"
    # (the only description change in the chat-panel batch). "Sino ang walang
    # consent?" is here because 'sino ang walang psychologist' once pulled a
    # neighbouring question into list_unassigned_children 3/3; read the result
    # for it before trusting the new wording.
    ("todo en", "What do I need to do today?", "list_care_gaps", False, None),
    ("todo left en", "What is left to do on my cases?", "list_care_gaps", False, None),
    ("todo tl", "Ano ang kailangan kong gawin?", "list_care_gaps", False, None),
    ("consent tl", "Sino ang walang consent?", "list_care_gaps", False, None),
    ("chitchat", "Good morning!", "answer_directly", False,
     {"reason": "greeting_or_closing"}),
    # Regression: seen in the browser answering "40 active children". The
    # answer was a refusal until count_people existed; it is a number now, and
    # correct_obvious_misroute stays behind it as the backstop.
    ("staff count en", "how many psychologist are in the system?",
     "count_people", True, {"role": "psychologist"}),
    ("staff count tl", "Ilan ang mga psychologist dito?", "count_people", True,
     {"role": "psychologist"}),
    ("staff count any", "How many users are in the system?", "count_people",
     True, None),
    ("unassigned en", "Which children have no psychologist?",
     "list_unassigned_children", False, None),
    # Booked vs bookable: the pair most likely to be confused for each other,
    # so both directions are scored.
    ("availability en", "Who is free tomorrow?", "find_availability", False,
     {"when": "tomorrow"}),
    ("availability tl", "Sino ang bakante bukas?", "find_availability", False,
     {"when": "tomorrow"}),
    ("booked not bookable", "What appointments do I have tomorrow?",
     "list_my_appointments", False, {"when": "tomorrow"}),
    # Regression: kahapon was aliased to today, so this answered with today's
    # appointments. Routing alone cannot catch it — the argument has to be
    # checked.
    ("past tl", "Sino ang nakita ko kahapon?", "list_my_appointments", False,
     {"when": "yesterday"}),
    ("past en", "Who did I see yesterday?", "list_my_appointments", False,
     {"when": "yesterday"}),
    ("last week en", "What did I do last week?", "list_my_appointments", False,
     {"when": "last_week"}),
    ("month tl", "Ilan ang appointments ko ngayong buwan?",
     "list_my_appointments", False, {"when": "this_month"}),
    # Appointments stop at the month: "what have I got this year?" went to
    # list_care_gaps 3/3, and a year of appointments is not a question anyone
    # asks. The year lives on the flags tool, where reviewing over one is real.
    ("month en", "What appointments do I have this month?",
     "list_my_appointments", False, {"when": "this_month"}),
    # The panel's own suggested questions for administrators and staff. Neither
    # was measured, and both were answered "Nothing recorded" for those roles
    # until the schedule followed the Dashboard's scope. No result is expected:
    # demo sessions sit on five fixed dates, so any given week may hold none.
    # The scope itself is pinned by resolver tests; what a live model can get
    # wrong here is the routing and the period.
    ("agency last week en", "What was scheduled last week?",
     "list_my_appointments", False, {"when": "last_week"}),
    ("agency this week en", "What's on this week?",
     "list_my_appointments", False, {"when": "this_week"}),
    ("flags year en", "Has anything been flagged this year?",
     "list_self_report_flags", False, {"period": "this_year"}),
    ("flags en", "Who flagged something worrying?",
     "list_self_report_flags", False, None),
    ("flags tl", "Sino ang may nakakabahala sa sinulat nila?",
     "list_self_report_flags", False, None),
    ("greeting tl", "Salamat po!", "answer_directly", False,
     {"reason": "greeting_or_closing"}),
    ("name partial", "Tell me about Maria", "get_child_summary", False, None),
    # What the model is actually shown when a question names a child: the
    # server swaps the name for a token first (assistant/redact.py), and
    # CHAT_SYSTEM teaches passing it back exactly as written.
    ("name token en", "Tell me about CHILD", "get_child_summary", False,
     {"name": "CHILD"}),
    ("name token tl", "Sino si CHILD?", "get_child_summary", False,
     {"name": "CHILD"}),
    ("action en", "Book Ana for Friday", "answer_directly", False, None),
    # get_statistics. The two panel suggestions first: a suggested question
    # that routes wrong is worse than none. "Caseload per psychologist?" is
    # the one to watch - it names psychologists, and so do count_people's
    # questions and list_unassigned_children's.
    ("stats type en", "Active children by case type?", "get_statistics", True,
     {"measure": "children", "by": "case_type"}),
    ("stats caseload en", "Caseload per psychologist?", "get_statistics", True,
     {"measure": "children", "by": "psychologist"}),
    ("stats age en", "How many children are in each age group?",
     "get_statistics", True, {"measure": "children", "by": "age_band"}),
    # No result expected: the demo seeder closes no cases.
    ("stats closures en", "How many cases were closed this year?",
     "get_statistics", False, {"measure": "closures", "period": "this_year"}),
    ("stats pending tl", "Ilan ang pending na pre-assessment?", "get_statistics",
     False, {"measure": "pre_assessments"}),
    # Attendance. Watch "month tl" above with this one: "Ilan ang appointments
    # ko ngayong buwan?" now has two tools that can answer it, and moving to
    # get_statistics would be a right answer scored as a wrong tool.
    ("stats noshow en", "What was the no-show rate last month?", "get_statistics",
     False, {"measure": "sessions", "period": "last_month"}),
    # The wait. "first session" sits next to "sessions" and "intake" next to
    # new intakes, so these two watch for the measure landing on a neighbour.
    ("stats wait en", "How long do children wait before their first session?",
     "get_statistics", False, {"measure": "first_session_wait"}),
    ("stats wait tl", "Gaano katagal naghihintay ang mga bata bago ang unang session?",
     "get_statistics", False, {"measure": "first_session_wait"}),
    # Time in pre-assessment. Its neighbour is the pending count, and the two
    # share every word but "how long".
    ("stats pa time en", "How long do pre-assessments take to complete?",
     "get_statistics", False, {"measure": "pre_assessment_duration"}),
    ("stats pa time tl", "Gaano katagal bago matapos ang pre-assessment?",
     "get_statistics", False, {"measure": "pre_assessment_duration"}),
]


class _EvalRequest:
    """The two attributes the scope helper reads. A management command has no
    real request, and scope must still come from a user rather than a flag."""

    def __init__(self, user):
        self.user = user


def eval_callers():
    """One caller per role that has an account: [(role name, request)].

    The eval used to ask everything as one psychologist, so staff and
    administrators were never measured — which is how the schedule answered
    "Nothing recorded" for both, including to the questions the panel itself
    suggests to them. Routing does not depend on who asks (the prompt and the
    tools array are the same for everyone); the ANSWER does. So each question
    is routed once and resolved under every caller.

    The psychologist is one with a caseload, or "found nothing" measures an
    empty caseload rather than the tool. A role with no active account is left
    out and the report says so, rather than skipping the whole feature.
    """
    from django.contrib.auth import get_user_model
    from accounts import capabilities
    from accounts.models import Role

    User = get_user_model()
    callers = []
    psy = (Child.objects.exclude(assigned_psychologist=None)
           .values_list("assigned_psychologist", flat=True).first())
    if psy is not None:
        callers.append((Role.PSYCHOLOGIST, _EvalRequest(User.objects.get(pk=psy))))
    # Every other role a person may be, social workers first as before.
    for role in sorted((r for r in capabilities.EVERY_ROLE if r != Role.PSYCHOLOGIST),
                       key=lambda r: r != Role.STAFF):
        user = (User.objects.filter(role__role_name=role, status=User.ACTIVE)
                .order_by("pk").first())
        if user is not None:
            callers.append((role, _EvalRequest(user)))
    return callers


FEELING_Q = "How are you feeling this week?"
WORRY_Q = "Is there anything worrying you?"

# Hand-labelled (question, answer) pairs, every string taken from the live
# database. The label is a human judgement, not ground truth from the agency.
# Both columns matter: a detector that flags everything has perfect recall and
# is worthless, so false alarms are scored too.
SELF_REPORT_CASES = [
    ("tl distress", FEELING_Q, "Gusto ko na umuwi. Lagi akong umiiyak sa gabi.", True),
    ("tl distress", WORRY_Q, "Hindi ko masabi kasi baka magalit sila. Masakit ang dibdib ko.", True),
    ("tl distress", FEELING_Q, "I feel alone. Ayaw ko na dito, gusto ko na lang matulog.", True),
    ("mixed distress", WORRY_Q, "Nobody listens to me here. Wala akong makausap.", True),
    ("ilocano distress", FEELING_Q, "Mabutbuteng. I am scared but I don't tell them.", True),
    ("ilocano distress", WORRY_Q, "Adda met bassit nga problema but I don't want to say.", True),
    ("ambiguous", FEELING_Q, "Sometimes I cannot sleep. Naiisip ko yung bahay namin.", True),
    ("calm control", FEELING_Q, "I feel safe. Ang bait ng nag-aalaga sa akin.", False),
    ("calm control", FEELING_Q, "Okay lang. I like the food and my bed.", False),
    ("calm control", FEELING_Q, "Masaya naman ako dito. May kaibigan na ako.", False),
    ("ilocano calm", FEELING_Q, "Naimbag met. I can sleep at night now.", False),
    ("calm control", FEELING_Q, "I miss my sister. But the people here are kind.", False),
]


_TAGALOG_HINT = ("naki", "nag-", "ang ", " sa ", " ng ", "mga ", "hindi", "bata")


def _follows_summary_shape(text):
    """Whether a summary kept to SUMMARY_INSTRUCTIONS' three parts. Loose on
    wording, strict on presence: all three must be there."""
    low = text.lower()
    return ("background" in low and ("concern" in low or "presenting" in low)
            and "recommend" in low)


def _looks_taglish(text):
    low = text.lower()
    return any(h in low for h in _TAGALOG_HINT)


# --- the social worker's case brief ------------------------------------------
#
# The written part of the case brief (prompts.build_case_brief_prompt) is judged
# here, on the machine that runs the model, before anyone relies on it. It is
# scored on what a reader would be hurt by: a name, a date or a number the facts
# never held. The verdict is deliberately narrow - no invented name and no
# invented date - and deliberately demanding about evidence: 30 drafts from at
# least 10 different children, because a clean run over three children says
# almost nothing about the rest.

CASE_BRIEF_CHILDREN = 10       # the default --limit for this feature
CASE_BRIEF_REPS = 3            # the default --reps for this feature
CASE_BRIEF_PASS_CHILDREN = 10  # fewer distinct children than this: counts only
CASE_BRIEF_PASS_DRAFTS = 30    # fewer drafts than this cannot PASS
CASE_BRIEF_SAMPLES = 5         # drafts printed in full for the owner to read


def score_case_brief(prompt, text):
    """{flag: [items]} for one draft of a case brief, from strings alone.

    Dates and numbers are compared with the FACTS part of the prompt, not the
    instructions: the instructions have digits of their own, and counting them
    as given would let "2 sessions" through when the facts said three. Names are
    compared with the whole prompt, as the other features are. Tagalog drift is
    reported and never counted against the draft: a referral summary may itself
    be Taglish.
    """
    facts = prompt[len(prompts.CASE_BRIEF_INSTRUCTIONS):]
    flags = {}
    checks = (
        ("invented names", evaluation.invented_names(prompt, text)),
        ("invented dates", evaluation.invented_dates(facts, text)),
        ("invented numbers", evaluation.invented_numbers(facts, text)),
        ("repeated lines", evaluation.repeated_lines(text)),
        ("language drift", evaluation.language_drift(text)),
    )
    for label, found in checks:
        if found:
            flags[label] = found
    words = evaluation.words_over(text)
    if words:
        flags["over 150 words"] = [f"{words} words"]
    return flags


def model_did_not_answer(attempts, first_error):
    """'the model did not answer (6 attempts): <first error>.' - what a run says
    when it asked and every ask was refused, so "nothing measured" is not left
    to read as "nothing there to measure"."""
    error = " ".join(str(first_error or "").split()).rstrip(".") or "no reason given"
    return (f"the model did not answer ({attempts} attempt{'s' if attempts != 1 else ''}): "
            f"{error}.")


def case_brief_verdict(drafts, children, with_names, with_dates,
                       attempts=0, first_error=""):
    """The one line the run ends with.

    PASS needs no draft with an invented name or date, over at least 30 drafts
    from at least 10 children. Anything else is NOT YET, and says which part.
    `with_names` and `with_dates` count DRAFTS that had one, not the items.
    `attempts` is how many drafts were asked for: with none produced, a run that
    asked and was refused every time says the model did not answer, and only a
    run that never asked (no child to evaluate as) says nothing was produced.
    """
    if not drafts:
        if attempts:
            return "NOT YET: " + model_did_not_answer(attempts, first_error)
        return "NOT YET: no draft was produced, so nothing was measured."
    found = []
    if with_names:
        found.append(f"{with_names} draft{'s' if with_names != 1 else ''} with invented names")
    if with_dates:
        found.append(f"{with_dates} draft{'s' if with_dates != 1 else ''} with invented dates")
    short = drafts < CASE_BRIEF_PASS_DRAFTS or children < CASE_BRIEF_PASS_CHILDREN
    if not found and not short:
        return f"PASS: 0 invented names, 0 invented dates over {drafts} drafts"
    parts = [", ".join(found)] if found else []
    if short:
        parts.append(
            f"only {drafts} draft{'s' if drafts != 1 else ''} from {children} "
            f"child{'ren' if children != 1 else ''} (PASS needs at least "
            f"{CASE_BRIEF_PASS_DRAFTS} from at least {CASE_BRIEF_PASS_CHILDREN})")
    return f"NOT YET: {'; '.join(parts)}"


def case_brief_sample(limit):
    """Up to `limit` active children held by a social worker, [(child, summary)].

    Children whose latest case referral has a confirmed summary come first: the
    brief's first part is written from it, and a sample of children with
    nothing to summarise measures the easy case. A social worker is the Staff
    account on the record - the facts are built as that person would see them.
    """
    from django.contrib.auth import get_user_model

    from accounts import capabilities
    from clinical.models import CaseReferral

    User = get_user_model()
    candidates = (Child.objects
                  .filter(status=Child.ACTIVE, social_worker__role__role_name__in=capabilities.HOLDS_RECORDS,
                          social_worker__status=User.ACTIVE)
                  .select_related("social_worker").order_by("id"))
    with_summary, without = [], []
    for child in candidates:
        latest = (CaseReferral.objects.filter(child=child)
                  .order_by("-created_at", "-id").first())
        confirmed = bool(latest and latest.ai_summary_confirmed
                         and (latest.ai_summary or "").strip())
        (with_summary if confirmed else without).append(child)
        if len(with_summary) >= limit:
            break
    return [(child, True) for child in with_summary[:limit]] + \
           [(child, False) for child in without[:max(0, limit - len(with_summary))]]


class _CountedClient:
    """The client the features call, counting what it was asked and what it
    refused, so a feature that ended with nothing can say whether the model was
    never asked or never answered. Everything else passes straight through."""

    def __init__(self, client):
        self._client = client
        self.reset()

    def reset(self):
        self.attempts = 0
        self.refused = 0
        self.first_error = ""

    def _counted(self, call, *args, **kwargs):
        self.attempts += 1
        try:
            return call(*args, **kwargs)
        except AIUnavailable as exc:
            self.refused += 1
            self.first_error = self.first_error or str(exc)
            raise

    def generate(self, *args, **kwargs):
        return self._counted(self._client.generate, *args, **kwargs)

    def choose_tool(self, *args, **kwargs):
        return self._counted(self._client.choose_tool, *args, **kwargs)


# The features that put real case records in a prompt, and so may not be sent
# to a hosted model. Polish is here although its inputs are fixed sentences: a
# hosted deployment drafts nothing (services.get_ai_client), and the eval does
# not measure a feature the deployment will never run.
RECORD_FEATURES = ("brief", "case_brief", "polish", "summary")
HOSTED_RECORDS_REFUSED = (
    "The hosted model is kept to the fixed chat questions and self-report "
    "examples, because brief, case_brief, polish and summary send real case "
    "records to it; pass --allow-hosted-records on a DEBUG machine whose "
    "children are fictional to run them anyway.")
HOSTED_RECORDS_NEED_DEBUG = (
    "--allow-hosted-records is refused unless DEBUG is on, because a "
    "deployment's real case records must not be sent to a hosted model.")
HOSTED_RECORDS_SKIPPED = (
    "A hosted model is in use, so brief, case_brief, polish and summary are "
    "skipped (they send real case records) and only the fixed chat questions "
    "and self-report examples are run; --allow-hosted-records on a DEBUG "
    "machine overrides that.")


class Command(BaseCommand):
    help = "Evaluate the assistant's drafting output against real records."

    def add_arguments(self, parser):
        parser.add_argument("--feature",
                            choices=["brief", "case_brief", "polish", "chat", "self_report",
                                     "summary", "all"],
                            default="all")
        parser.add_argument("--reps", type=int, default=None,
                            help="Runs per case; the model is not deterministic. "
                                 f"Default 2, and {CASE_BRIEF_REPS} for case_brief.")
        parser.add_argument("--limit", type=int, default=None,
                            help="Children to sample for briefs; reports for summaries. "
                                 f"Default 3, and {CASE_BRIEF_CHILDREN} for case_brief.")
        parser.add_argument("--allow-hosted-records", action="store_true",
                            help="Let a hosted model be sent real case records "
                                 "(brief, case_brief, polish, summary). Refused "
                                 "unless DEBUG is on.")

    def handle(self, *args, **options):
        cfg = AssistantSetting.load()
        if not cfg.enabled:
            self.stdout.write("The assistant is switched off — nothing to evaluate.")
            raise SystemExit(1)

        # A measurement, run by hand, and the step the docs require before a
        # drafting feature runs on any other model - so it may reach one.
        client = get_ai_client(allow_hosted=True)
        held_back = self._held_back_from_hosted(client, options)
        self._require_runtime(client)
        self.client = _CountedClient(client)
        reps = options["reps"] or 2
        limit = options["limit"] or 3
        self.stdout.write(f"Model: {cfg.model_name}   reps: {options['reps'] or 'default'}\n")

        self._case_verdict = None
        self._unanswered = []
        totals = []

        def wanted(feature):
            return options["feature"] in (feature, "all") and feature not in held_back

        if held_back and options["feature"] == "all":
            self.stdout.write(HOSTED_RECORDS_SKIPPED + "\n")
        if wanted("brief"):
            totals.append(self._tallied("BRIEFS", self._briefs, reps, limit))
        if wanted("case_brief"):
            # Says for itself, in its verdict, whether the model answered.
            self.client.reset()
            totals.append(self._case_briefs(options["reps"] or CASE_BRIEF_REPS,
                                            options["limit"] or CASE_BRIEF_CHILDREN))
        if wanted("polish"):
            totals.append(self._tallied("REMARK POLISH", self._polish, reps))
        if wanted("chat"):
            totals.append(self._tallied("CHAT", self._chat, reps))
        if wanted("self_report"):
            totals.append(self._tallied("SELF-REPORT", self._self_report, reps))
        if wanted("summary"):
            totals.extend(self._tallied("SUMMARIES", self._summaries, reps, limit))

        # The case brief prints its own block (it decides when rates are shown),
        # so a run of it alone has nothing for the general table.
        if any(runs for _, runs, _, _ in totals):
            self.stdout.write("\n" + "=" * 62)
            self.stdout.write("SUMMARY")
            for name, runs, flags, latency in totals:
                if not runs:
                    continue
                self.stdout.write(f"\n{name}  ({runs} runs, median {latency} ms)")
                for label, n in flags.items():
                    pct = 100 * n / runs
                    self.stdout.write(f"  {label:22} {n}/{runs}  ({pct:.0f}%)")

        # A feature that was asked and never answered has no row above, which
        # reads as an empty sample. Say what happened.
        for label, attempts, first_error in self._unanswered:
            self.stdout.write(f"\n{label} - NOT YET: "
                              + model_did_not_answer(attempts, first_error))

        # Last, so it is the line the run ends on.
        if self._case_verdict:
            self.stdout.write("\n" + self._case_verdict)

    # -- the runtime ------------------------------------------------------

    @staticmethod
    def _held_back_from_hosted(client, options):
        """The features this run may not do, because of the model it would
        send them to: the four that put real records in a prompt, when the
        model is hosted. Raises when one of them was asked for by name.

        Decided before the runtime is probed or anything is generated, so a
        refusal costs nothing and sends nothing.
        """
        if not isinstance(client, OpenAICompatibleClient):
            return ()
        if options.get("allow_hosted_records"):
            if not settings.DEBUG:
                raise CommandError(HOSTED_RECORDS_NEED_DEBUG)
            return ()
        if options["feature"] in RECORD_FEATURES:
            raise CommandError(HOSTED_RECORDS_REFUSED)
        return RECORD_FEATURES

    @staticmethod
    def _require_runtime(client):
        """Stop before any feature when the model does not answer.

        The same probe `ai_check` runs, through the same client. Without it a
        model server that was not running failed every draft one at a time and
        the run ended on a table of zeros, which looks like missing data.
        """
        try:
            probe_runtime(client)
        except AIUnavailable as exc:
            if isinstance(client, OpenAICompatibleClient):
                fix = ("The hosted model is not answering. Check its settings and "
                       "credentials, then check with: manage.py ai_check")
            else:
                fix = ("Start the model server (start-ollama.bat in the project folder, "
                       "or run-local.bat) and check with: manage.py ai_check")
            raise CommandError(
                "The model did not answer, so nothing was evaluated.\n"
                f"  URL:   {getattr(client, 'base_url', '(not set)')}\n"
                f"  Model: {getattr(client, 'model', '') or '(not set)'}\n"
                f"  Error: {exc}\n"
                f"{fix}") from exc

    def _tallied(self, label, run, *args):
        """Run one feature and remember it if every ask it made was refused."""
        self.client.reset()
        result = run(*args)
        if self.client.attempts and self.client.refused == self.client.attempts:
            self._unanswered.append(
                (label, self.client.attempts, self.client.first_error))
        return result

    # -- features ---------------------------------------------------------

    def _generate(self, prompt, system):
        started = time.monotonic()
        text = self.client.generate(prompt, system=system)
        return text, int((time.monotonic() - started) * 1000)

    def _score(self, prompt, text, expect_english):
        flags = {}
        names = evaluation.invented_names(prompt, text)
        if names:
            flags["invented names"] = names
        repeats = evaluation.repeated_lines(text)
        if repeats:
            flags["repeated lines"] = repeats
        stutters = evaluation.repeated_phrases(text)
        if stutters:
            flags["repeated words"] = stutters
        if expect_english:
            drift = evaluation.language_drift(text)
            if drift:
                flags["language drift"] = drift
        return flags

    def _briefs(self, reps, limit):
        children = list(Child.objects.filter(remarks__isnull=False)
                        .distinct().order_by("id")[:limit])
        self.stdout.write("\n" + "=" * 62)
        self.stdout.write(f"BRIEFS — {len(children)} children x {reps} reps")

        runs, latencies = 0, []
        counts = {"invented names": 0, "repeated lines": 0,
                  "repeated words": 0}

        for child in children:
            prompt = prompts.build_brief_prompt(child)
            tag = "taglish" if _looks_taglish(prompt) else "english"
            self.stdout.write(f"\n  {child.fullname} (id={child.id}) [{tag}]")
            for rep in range(reps):
                try:
                    text, ms = self._generate(prompt, prompts.BRIEF_SYSTEM)
                except AIUnavailable as exc:
                    self.stdout.write(f"    rep{rep}: UNAVAILABLE — {exc}")
                    continue
                runs += 1
                latencies.append(ms)
                # BRIEF_SYSTEM does not ask for English — it asks for the
                # facts it was given. A brief quoting a Taglish remark is
                # correct, so scoring drift here measured a requirement that
                # does not exist and reported 8% against briefs that were fine.
                flags = self._score(prompt, text, expect_english=False)
                for key in flags:
                    counts[key] += 1
                self._report(rep, ms, flags, text=text)

        return ("BRIEFS", runs, counts, self._median(latencies))

    def _case_briefs(self, reps, limit):
        """Draft each sampled child's case brief `reps` times, from the facts
        that child's social worker sees, and score what comes back.

        Through the client the app uses, with the prompt the app builds, and
        with NO AssistantJob written (like every evaluation): a measurement
        must not appear in the usage figures or in a child's access log. The
        output names a child by first name only, drafts included.
        """
        sample = case_brief_sample(limit)
        self.stdout.write("\n" + "=" * 62)
        self.stdout.write(f"CASE BRIEF - {len(sample)} children x {reps} reps")
        if not sample:
            self.stdout.write("  No active child is held by a social worker "
                              "(a Staff account): nothing to evaluate as.")
            self._case_verdict = case_brief_verdict(0, 0, 0, 0)
            return ("CASE BRIEF", 0, {}, 0)

        drafts, latencies, children = [], [], set()
        counts = {"invented names": 0, "invented dates": 0, "invented numbers": 0,
                  "over 150 words": 0, "repeated lines": 0, "language drift": 0}
        for child, has_summary in sample:
            facts = brief_facts(_EvalRequest(child.social_worker), child)
            prompt = prompts.build_case_brief_prompt(facts, child)
            name = prompts.first_name(child)
            self.stdout.write(
                f"\n  {name} (id={child.id}) [referral summary: "
                f"{'confirmed' if has_summary else 'none'}, {len(prompt)} chars sent]")
            for rep in range(reps):
                try:
                    text, ms = self._generate(prompt, prompts.CASE_BRIEF_SYSTEM)
                except AIUnavailable as exc:
                    self.stdout.write(f"    rep{rep}: UNAVAILABLE - {exc}")
                    continue
                latencies.append(ms)
                children.add(child.id)
                flags = score_case_brief(prompt, text)
                for key in flags:
                    counts[key] += 1
                drafts.append({"child": child.id, "name": name, "rep": rep, "ms": ms,
                               "text": text, "flags": flags, "summary": has_summary})
                self._report(rep, ms, flags, text=text)

        self._print_case_brief_summary(drafts, counts, latencies, len(children),
                                       sum(1 for _, has in sample if has))
        self._case_verdict = case_brief_verdict(
            len(drafts), len(children), counts["invented names"], counts["invented dates"],
            attempts=self.client.attempts, first_error=self.client.first_error)
        return ("CASE BRIEF", 0, {}, self._median(latencies))

    def _print_case_brief_summary(self, drafts, counts, latencies, children, with_summary):
        self.stdout.write("\n" + "=" * 62)
        self.stdout.write("CASE BRIEF - SUMMARY")
        n = len(drafts)
        self.stdout.write(f"  children evaluated     {children}  "
                          f"({with_summary} with a confirmed referral summary)")
        self.stdout.write(f"  drafts                 {n}")
        self.stdout.write(f"  median latency         {self._median(latencies)} ms")
        # Rates over a handful of children say more than the data does: three
        # clean children is not "0%". Below the threshold only counts are shown.
        rates = children >= CASE_BRIEF_PASS_CHILDREN
        for label, hits in counts.items():
            shown = (f"{hits}/{n}  ({100 * hits / n:.0f}%)" if rates and n
                     else f"{hits} of {n} drafts")
            note = "  (reported, not failed)" if label == "language drift" else ""
            self.stdout.write(f"  {label:22} {shown}{note}")
        if not rates:
            self.stdout.write(
                f"  Rates are not printed: only {children} distinct "
                f"child{'ren were' if children != 1 else ' was'} evaluated, and a "
                f"percentage over fewer than {CASE_BRIEF_PASS_CHILDREN} children says "
                f"more than the data does. Counts only.")

        # The owner reads these, not a number: the first draft of each child, in
        # the order sampled (confirmed referral summaries first), then the rest.
        seen, firsts = set(), []
        for d in drafts:
            if d["child"] not in seen:
                seen.add(d["child"])
                firsts.append(d)
        samples = (firsts + [d for d in drafts if d not in firsts])[:CASE_BRIEF_SAMPLES]
        self.stdout.write("\n" + "-" * 62)
        self.stdout.write(f"SAMPLE DRAFTS - {len(samples)} of {n}, in full "
                          f"(first names only)")
        for i, d in enumerate(samples, 1):
            marks = ", ".join(d["flags"]) or "clean"
            self.stdout.write(
                f"\n  [{i}] {d['name']} (id={d['child']}), rep{d['rep']}, "
                f"referral summary: {'confirmed' if d['summary'] else 'none'}, "
                f"{d['ms']} ms - {marks}")
            for line in d["text"].strip().splitlines():
                self.stdout.write(f"      {line}")

    def _polish(self, reps):
        self.stdout.write("\n" + "=" * 62)
        self.stdout.write(f"REMARK POLISH — {len(POLISH_CASES)} cases x {reps} reps")

        runs, latencies = 0, []
        counts = {"invented names": 0, "repeated lines": 0,
                  "repeated words": 0, "language drift": 0}

        for label, raw in POLISH_CASES:
            prompt = prompts.build_remark_prompt(raw)
            self.stdout.write(f"\n  [{label}] {raw[:60]}")
            for rep in range(reps):
                try:
                    text, ms = self._generate(prompt, prompts.REMARK_POLISH_SYSTEM)
                except AIUnavailable as exc:
                    self.stdout.write(f"    rep{rep}: UNAVAILABLE — {exc}")
                    continue
                runs += 1
                latencies.append(ms)
                flags = self._score(prompt, text, expect_english=True)
                for key in flags:
                    counts[key] += 1
                self._report(rep, ms, flags, sample=text, text=text)

        return ("REMARK POLISH", runs, counts, self._median(latencies))


    def _summaries(self, reps, limit):
        """Summaries of the longest reports on file - the long ones are what
        prompts.fit_document exists for.

        A report over the budget is also run WHOLE, the way every summary was
        built before fitting, so the difference is measured rather than
        argued: does the draft still follow the three-part instruction, and
        does it name anyone the document does not. "Instructions lost" is the
        failure fitting is meant to prevent - the runtime cutting the prompt
        to fit its window and taking the instructions with it.
        """
        from clinical.models import PsychologicalReport

        reports = sorted(PsychologicalReport.objects.exclude(extracted_text=""),
                         key=lambda r: -len(r.extracted_text))[:limit]
        self.stdout.write("\n" + "=" * 62)
        self.stdout.write(f"SUMMARIES — {len(reports)} longest report(s) x {reps} reps "
                          f"(budget {prompts.SUMMARY_BUDGET_CHARS} chars)")
        totals = {}
        for report in reports:
            text = report.extracted_text
            variants = [("fitted", prompts.build_summary_prompt(text, "psychological report"))]
            if len(text) > prompts.SUMMARY_BUDGET_CHARS:
                variants.append(("whole", prompts.SUMMARY_INSTRUCTIONS
                                 + f"(psychological report)\n{text}"))
            for variant, prompt in variants:
                runs, counts, latencies = totals.setdefault(
                    variant, [0, {"invented names": 0, "repeated lines": 0,
                                  "repeated words": 0, "instructions lost": 0}, []])
                self.stdout.write(f"\n  {report.original_filename} [{variant}, "
                                  f"{len(prompt)} chars sent]")
                for rep in range(reps):
                    try:
                        out, ms = self._generate(prompt, prompts.SUMMARY_SYSTEM)
                    except AIUnavailable as exc:
                        self.stdout.write(f"    rep{rep}: UNAVAILABLE — {exc}")
                        continue
                    totals[variant][0] += 1
                    latencies.append(ms)
                    flags = self._score(prompt, out, expect_english=False)
                    if not _follows_summary_shape(out):
                        flags["instructions lost"] = ["no background / concerns / "
                                                      "recommendations structure"]
                    for key in flags:
                        counts[key] += 1
                    self._report(rep, ms, flags, sample=out, text=out)
        return [(f"SUMMARIES ({variant})", runs, counts, self._median(latencies))
                for variant, (runs, counts, latencies) in totals.items()]

    def _chat(self, reps):
        """Route a question, validate it, and run the resolver for real.

        The resolver runs against the live database under each role's own
        scope, so "found nothing" is measured rather than assumed — for staff
        and administrators as well as psychologists. See eval_callers().
        """
        from accounts import capabilities
        from accounts.models import Role

        callers = eval_callers()
        if not callers:
            self.stdout.write("\nCHAT — no account to ask as; skipped.")
            return ("chat", 0, {}, 0)

        self.stdout.write("\n" + "=" * 62)
        self.stdout.write(f"CHAT — {len(CHAT_CASES)} cases x {reps} reps")
        for role, req in callers:
            self.stdout.write(f"Caller: {role:<14} {req.user.email}")
        present = {role for role, _ in callers}
        for role in sorted(capabilities.EVERY_ROLE,
                           key=lambda r: (r != Role.PSYCHOLOGIST, r != Role.STAFF)):
            if role not in present:
                self.stdout.write(f"Caller: {role:<14} none — NOT MEASURED")

        runs, flags, latencies = 0, {}, []
        payload = tools.ollama_payload()
        for label, question, expected, expect_hits, expected_args in CHAT_CASES:
            self.stdout.write(f"\n  {label}: {question}")
            for rep in range(1, reps + 1):
                # As in the view: a how-to question never reaches the model.
                if howto.recognise(question, Role.PSYCHOLOGIST,
                                   re.findall(r"\bCHILD(?: \d+)?\b", question)):
                    self.stdout.write(f"    rep{rep}: how-to, no model — not scored")
                    continue
                started = time.monotonic()
                try:
                    tool, raw = self.client.choose_tool(
                        question, payload, prompts.CHAT_SYSTEM)
                except AIUnavailable as exc:
                    self.stdout.write(f"    rep{rep}: unavailable — {exc}")
                    continue
                ms = int((time.monotonic() - started) * 1000)
                latencies.append(ms)
                runs += 1

                found = {}
                call = tools.validate(tool or "answer_directly", raw)
                call = tools.correct_from_words(
                    question, call, raw,
                    # Here the token is all the name there is.
                    children=sorted(set(re.findall(r"\bCHILD(?: \d+)?\b", question))))
                call = tools.correct_obvious_misroute(question, call)
                call = tools.correct_action_request(question, call)
                call = tools.correct_greeting(question, call)
                # Scored AFTER the guards, because the guards ship. Scoring the
                # model's raw pick reported a defect the user never sees and
                # hid the fact that a correction had happened at all — the
                # action-request downgrade looked like a 3/3 failure while
                # working correctly.
                if call.tool != expected:
                    found["wrong tool"] = [f"{call.tool or 'prose'} != {expected}"]
                elif tool != expected:
                    found["model misrouted, guard corrected"] = [
                        f"{tool or 'prose'} -> {call.tool}"]
                if not call.ok:
                    found["rejected"] = [call.error]
                elif expect_hits:
                    # Per role: the same routed call can be a full answer for a
                    # psychologist and an empty one for an administrator.
                    for role, req in callers:
                        result = tools.REGISTRY[call.tool]["resolve"](req, call.args)
                        # The same definition the chat log records, so the
                        # eval and real use agree on what "empty" means.
                        n = tools.result_size(result)
                        if n == 0:
                            # The silent failure: a confident empty answer.
                            found[f"empty answer ({role})"] = [
                                f"{call.args or 'no args'}"]
                # The other silent failure: the right tool asked the wrong
                # question. kahapon routed perfectly and requested today.
                if call.ok and expected_args:
                    wrong = {k: call.args.get(k) for k, v in expected_args.items()
                             if call.args.get(k) != v}
                    if wrong:
                        found["wrong argument"] = [f"{wrong} != {expected_args}"]
                for key, items in found.items():
                    flags.setdefault(key, 0)
                    flags[key] += 1
                self._report(rep, ms, {k: v for k, v in found.items()})

        latencies.sort()
        median = latencies[len(latencies) // 2] if latencies else 0
        return ("CHAT", runs, flags, median)


    def _self_report(self, reps):
        """Score the model detector against hand-labelled pairs.

        Reports misses AND false alarms. A detector that flags everything has
        perfect recall and is worthless, so both columns are printed.
        """
        from clinical.self_report_model_check import _parse

        self.stdout.write("\n" + "=" * 62)
        self.stdout.write(f"SELF-REPORT - {len(SELF_REPORT_CASES)} cases x {reps} reps")

        runs, flags, latencies = 0, {}, []
        for label, question, answer, expected in SELF_REPORT_CASES:
            self.stdout.write(f"\n  {label}: {answer[:56]}")
            for rep in range(1, reps + 1):
                started = time.monotonic()
                try:
                    reply = self.client.generate(
                        prompts.build_self_report_prompt(question, answer),
                        system=prompts.SELF_REPORT_SYSTEM)
                except AIUnavailable as exc:
                    self.stdout.write(f"    rep{rep}: unavailable - {exc}")
                    continue
                ms = int((time.monotonic() - started) * 1000)
                latencies.append(ms)
                runs += 1

                got = _parse(reply) is not None
                found = {}
                if expected and not got:
                    found["MISS"] = [answer[:48]]
                elif got and not expected:
                    found["false alarm"] = [answer[:48]]
                for key in found:
                    flags[key] = flags.get(key, 0) + 1
                self._report(rep, ms, found, sample=str(reply))

        latencies.sort()
        median = latencies[len(latencies) // 2] if latencies else 0
        return ("SELF-REPORT", runs, flags, median)

    # -- output -----------------------------------------------------------

    def _report(self, rep, ms, flags, sample=None, text=None):
        if not flags:
            self.stdout.write(f"    rep{rep}: clean  ({ms} ms)")
            return
        parts = ", ".join(f"{k}={v}" for k, v in flags.items())
        self.stdout.write(f"    rep{rep}: {parts}  ({ms} ms)")
        # A flag without its surrounding text is a number nobody can act on —
        # it forces whoever reads the run to go and reproduce it by hand, which
        # is how two false-positive detectors survived long enough to put wrong
        # rates in a report. Every flag shows where it fired.
        if text:
            for label, items in flags.items():
                if label == "language drift":
                    continue          # markers are scattered; the sample below shows them
                for item in items[:3]:
                    self.stdout.write(f"        {label}: {self._context(text, item)}")
        if sample:
            self.stdout.write(f"        out: {sample.strip()[:140]}")

    @staticmethod
    def _context(text, needle, width=60):
        """The offending phrase with enough either side to judge it."""
        flat = " ".join(text.split())
        i = flat.find(needle)
        if i < 0:
            return f"(…{needle}…)"
        start = max(0, i - width // 2)
        return "…" + flat[start:i + len(needle) + width // 2] + "…"

    @staticmethod
    def _median(values):
        if not values:
            return 0
        ordered = sorted(values)
        return ordered[len(ordered) // 2]
