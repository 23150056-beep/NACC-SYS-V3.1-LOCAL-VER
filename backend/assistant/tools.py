"""The chatbot's tool registry and its validator.

The model's entire job is to pick one of these and fill in its arguments. It
never sees what comes back — results go from the database to a UI component,
so a turn costs about five seconds and case data is never in a position to be
invented.

Everything the validator does exists because the spike observed the failure:

* the model emitted a key with a colon in it, `{"when: ": "today"}`
* it returned `{"when": "bukas"}` where the enum allowed only English values
* it dropped every optional free-text argument on every call

So arguments are treated as untrusted input, and scope is never read from them:
no tool declares a "which children" parameter, because the answer always comes
from `request.user`.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
import re

from accounts import capabilities
from accounts.display import display_name
from accounts.scoping import visible_children
from config.clock import clock

# Enum values the model reached for that were not in the enum. Deterministic,
# instant, free — and the single change that took measured accuracy from 91%
# to 100% on the spike's case set.
ALIASES = {
    "when": {
        "ngayon": "today", "ngayong araw": "today", "today": "today",
        # Regression: this was mapped to "today". Kahapon is yesterday, and
        # aliasing around a missing period produced a confidently wrong answer.
        "kahapon": "yesterday", "yesterday": "yesterday",
        "bukas": "tomorrow", "tomorrow": "tomorrow",
        "ngayong linggo": "this_week", "this week": "this_week",
        "nakaraang linggo": "last_week", "noong isang linggo": "last_week",
        "last week": "last_week",
        "susunod na linggo": "next_week", "next week": "next_week",
        "ngayong buwan": "this_month", "this month": "this_month",
        "nakaraang buwan": "last_month", "noong isang buwan": "last_month",
        "last month": "last_month",
        "ngayong taon": "this_year", "this year": "this_year",
        "nakaraang taon": "last_year", "noong isang taon": "last_year",
        "last year": "last_year",
    },
    "status": {
        "aktibo": "active", "buhay": "active", "tapos": "terminated",
        "closed": "terminated", "inactive": "terminated", "archived": "terminated",
        "lahat": "any", "all": "any",
    },
    # get_statistics. The model reaches for the word the user used, so the
    # user's words are what these map from. An empty value means the default,
    # never a rejection: the routing was right.
    "measure": {
        "": "children", "child": "children", "kids": "children", "kid": "children",
        "bata": "children", "mga bata": "children", "caseload": "children",
        "cases": "children", "case": "children",
        "intakes": "intake", "admission": "intake", "admissions": "intake",
        "new": "intake", "new children": "intake", "bagong bata": "intake",
        "closure": "closures", "closed": "closures", "termination": "closures",
        "terminations": "closures", "terminated": "closures",
        "pre-assessment": "pre_assessments", "pre-assessments": "pre_assessments",
        "pre_assessment": "pre_assessments", "preassessments": "pre_assessments",
        "pending": "pre_assessments",
        "session": "sessions", "appointments": "sessions", "appointment": "sessions",
        "visits": "sessions", "attendance": "sessions", "no-show": "sessions",
        "no-shows": "sessions", "no show": "sessions", "no shows": "sessions",
        "noshow": "sessions", "noshows": "sessions", "no-show rate": "sessions",
        "wait": "first_session_wait", "waiting": "first_session_wait",
        "wait time": "first_session_wait", "wait_time": "first_session_wait",
        "waiting time": "first_session_wait", "waiting_time": "first_session_wait",
        "first session": "first_session_wait", "first_session": "first_session_wait",
        "time to first session": "first_session_wait",
        "time_to_first_session": "first_session_wait",
        "days to first session": "first_session_wait",
        "days_to_first_session": "first_session_wait",
        "intake to first session": "first_session_wait",
        "wait for first session": "first_session_wait",
        "wait_for_first_session": "first_session_wait",
        "unang session": "first_session_wait", "paghihintay": "first_session_wait",
        "pre-assessment time": "pre_assessment_duration",
        "pre_assessment_time": "pre_assessment_duration",
        "time in pre-assessment": "pre_assessment_duration",
        "time_in_pre_assessment": "pre_assessment_duration",
        "pre-assessment duration": "pre_assessment_duration",
        "pre_assessment_length": "pre_assessment_duration",
        "pre-assessment length": "pre_assessment_duration",
        "assessment time": "pre_assessment_duration", "duration": "pre_assessment_duration",
        "turnaround": "pre_assessment_duration",
        "tagal ng pre-assessment": "pre_assessment_duration",
    },
    "by": {
        "": "none", "total": "none", "all": "none", "nothing": "none",
        "type": "case_type", "case type": "case_type", "casetype": "case_type",
        # The Counseling stage is gone, so a breakdown by stage is one row; a
        # model that still asks for it gets the plain total.
        "stage": "none", "case stage": "none", "case_status": "none",
        "case_stage": "none",
        "age": "age_band", "age group": "age_band", "age groups": "age_band",
        "age_group": "age_band", "edad": "age_band",
        "gender": "sex", "kasarian": "sex",
        "psychologists": "psychologist", "assigned psychologist": "psychologist",
        "per psychologist": "psychologist", "caseload": "psychologist",
        "reasons": "reason", "why": "reason", "dahilan": "reason",
        "months": "month", "monthly": "month", "per month": "month", "buwan": "month",
        "outcome": "status", "outcomes": "status", "attendance": "status",
    },
    # Measured: asked "how many users are in the system?", the model answered
    # role="any" against an enum offering "anyone". The near-miss is what this
    # table is for — rejecting a correctly-routed call over one synonym turns a
    # right answer into an apology.
    "role": {
        "any": "anyone", "all": "anyone", "everyone": "anyone",
        "everybody": "anyone", "user": "anyone", "users": "anyone",
        "lahat": "anyone",
        "psychologists": "psychologist", "psikologo": "psychologist",
        "administrators": "administrator", "admin": "administrator",
        "admins": "administrator", "staffs": "staff", "kawani": "staff",
    },
}

# The table is keyed by PARAMETER NAME, and two tools name their time argument
# differently — appointments call it `when`, flags call it `period`. Without
# this, "ngayong taon" would resolve on one and be rejected on the other for no
# reason a user could see.
ALIASES["period"] = ALIASES["when"]

_PUNCT = re.compile(r"[^\w]+")


@dataclass
class ToolCall:
    """The result of validating what the model produced."""
    tool: str
    args: dict = field(default_factory=dict)
    ok: bool = True
    error: str = ""
    echo: str = ""


def _clean_key(key):
    """`"when: "` and `"  status  "` both become the parameter's real name."""
    return _PUNCT.sub("", str(key)).strip().lower()


# Words that mean "no restriction". For an optional enum argument that does not
# list the word itself, saying one is the same as leaving the argument out.
_NO_RESTRICTION = frozenset({
    "any", "all", "lahat", "anytime", "all time", "all_time", "none", "",
})


def _means_no_restriction(value, meta):
    if "enum" not in meta or meta.get("required"):
        return False
    if not isinstance(value, str):
        value = "" if value is None else str(value)
    low = value.strip().lower()
    return low in _NO_RESTRICTION and low not in meta["enum"]


def _coerce(param, value, meta):
    """Return (value, error). Enums are matched case-insensitively, then via
    the alias table, and only then rejected."""
    if meta.get("type") == "int":
        # Booleans are ints to Python and a record number to nobody.
        if isinstance(value, bool):
            return "", f"'{param}' must be a number."
        try:
            number = int(str(value).strip())
        except ValueError:
            return "", f"'{param}' must be a number."
        return (number, "") if number > 0 else ("", f"'{param}' must be a number.")

    if not isinstance(value, str):
        value = "" if value is None else str(value)
    value = value.strip()

    if "enum" not in meta:
        return (value, "") if value else (
            "", f"'{param}' cannot be empty.")

    low = value.lower()
    if low in meta["enum"]:
        return low, ""
    aliased = ALIASES.get(param, {}).get(low)
    if aliased in meta["enum"]:
        return aliased, ""
    return "", (f"'{param}' must be one of {', '.join(meta['enum'])} "
                f"— got '{value}'.")


def validate(tool, raw_args, *, allow_internal=False):
    """Turn the model's output into a ToolCall, or explain why it cannot be.

    A schema entry marked `internal` is the server's own: it is not in the
    tools array the model reads (ollama_payload), and what the model sends for
    it is discarded like any other invented argument. Only a call the panel
    built from an answer the server offered - a chip, through
    /assistant/followup/ - passes `allow_internal=True`. That is how a chip can
    name a child by id, which a typed question never can.

    `unless` on an entry names an internal argument that stands in for it: a
    chip carrying `child_id` needs no `name`.
    """
    spec = REGISTRY.get(tool)
    if spec is None:
        return ToolCall(tool=tool, ok=False,
                        error=f"'{tool}' is not something I can do.")

    schema = spec["schema"]
    supplied = {_clean_key(k): v for k, v in (raw_args or {}).items()}
    args, errors = {}, []

    def usable(param):
        return allow_internal or not schema[param].get("internal")

    for param, meta in schema.items():
        if not usable(param):
            continue
        if param not in supplied:
            standin = meta.get("unless")
            if (meta.get("required") and not (
                    standin and standin in supplied and usable(standin))):
                errors.append(f"'{param}' is required.")
            elif "default" in meta:
                # Filled here rather than in the resolver so the echo, the log
                # and the eval all see the arguments the answer actually used.
                args[param] = meta["default"]
            continue
        value, err = _coerce(param, supplied[param], meta)
        if err and _means_no_restriction(supplied[param], meta):
            if "default" in meta:
                args[param] = meta["default"]
        elif err:
            errors.append(err)
        else:
            args[param] = value

    # Anything the schema does not declare is discarded, never passed through.
    # An invented "assigned_to_me" must not reach a queryset.
    if errors:
        return ToolCall(tool=tool, ok=False, error=" ".join(errors))
    return ToolCall(tool=tool, args=args, echo=spec["echo"](args))



# --- misroute guard --------------------------------------------------------
# Observed in the browser: "how many psychologist are in the system?" answered
# "40 active children". The cause was count_my_children's own description,
# which said "Use for questions starting 'how many'". Rewording it fixed two
# phrasings out of four — not good enough for a tool that answers with a
# confident number, and a confidently wrong answer is the worst failure this
# chatbot has. So the wording change is backed by a deterministic check.

_PEOPLE_WHO_WORK_HERE = (
    "psychologist", "psychologists", "psych", "psychs", "psikologo",
    "psychologo", "staff", "employee", "employees", "worker", "workers", "kawani",
    "tauhan", "empleyado", "user", "users", "account", "accounts",
    "administrator", "administrators", "admin", "admins", "doctor", "doctors",
    "social worker", "social workers",
)

_ABOUT_CHILDREN = (
    "child", "children", "kid", "kids", "bata", "batang", "case", "cases",
    "caseload", "ward", "wards", "client", "clients", "kaso",
)


# Shorthand, spelled out for the rules only: the model is sent what was typed.
_SHORTHAND = {
    "2day": "today", "tmrw": "tomorrow", "tmr": "tomorrow", "tmrow": "tomorrow",
    "2moro": "tomorrow", "ystrday": "yesterday", "yday": "yesterday",
    "nxt": "next", "lst": "last", "wk": "week", "wks": "weeks", "yr": "year",
    "hv": "have", "hw": "how", "u": "you", "sched": "schedule",
    "skedyul": "schedule", "ngyon": "ngayon",
}


def _plain(question):
    """The question's words, lower case with shorthand spelled out, padded
    with a space at each end."""
    low = re.sub(r"\bw/o\b", "without", str(question or "").lower())
    words = " ".join(_SHORTHAND.get(w, w) for w in _PUNCT.sub(" ", low).split())
    words = re.sub(r"\bpre ?asses+ments?\b",
                   lambda m: "pre assessments" if m[0].endswith("s")
                   else "pre assessment", words)
    words = re.sub(r"\br you\b", "are you", words)
    return f" {words} "


def correct_obvious_misroute(question, call):
    """Stop a child count being served as the answer to a staff question.

    Now a backstop rather than the answer. count_people exists, so the model
    should route these itself; this catches the times it does not. It is
    deliberately NOT changed to re-route to count_people, because choosing
    that tool means also choosing a role, and a guard that picks a role from
    keywords is doing the model's job with worse equipment — it would turn a
    safe refusal into a confident number.

    Only downgrades to `answer_directly`, never upgrades or re-routes: the
    guard can make the assistant decline, and cannot make it assert anything.
    A question naming both — "how many children were referred by staff?" — is
    left alone, because children are the subject and the tool can answer it.
    """
    # get_statistics counts children when `measure` is children, which is what
    # count_my_children did before it was folded in — and the misroute this
    # guards against came from exactly that count.
    if (not call.ok or call.tool != "get_statistics"
            or call.args.get("measure") != "children"):
        return call
    words = _plain(question)
    names_people = any(f" {w} " in words for w in _PEOPLE_WHO_WORK_HERE)
    names_children = any(f" {w} " in words for w in _ABOUT_CHILDREN)
    if names_people and not names_children:
        return ToolCall(tool="answer_directly", args={"reason": "unsupported"},
                        echo="", )
    return call


# --- words that settle an argument ---------------------------------------
#
# The model picks the tool; where the question SAYS the period, the breakdown
# or the subject outright, those words are read here instead of trusted to the
# model. Literal words only: a rule that needs guessing does not belong here.

# Period words, as typed. A bare "ngayon" counts only when nothing else does.
_PERIOD_WORDS = {_PUNCT.sub(" ", word): value
                 for word, value in ALIASES["when"].items()}
_PERIOD_WORDS.update({f"nung isang {tl}": f"last_{en}" for tl, en in (
    ("linggo", "week"), ("buwan", "month"), ("taon", "year"))})
_PERIOD_WORDS.update({f"{now} {word}": f"this_{en}"
                      for now in ("ngayon", "ngayong")
                      for word, en in (("linggo", "week"), ("buwan", "month"),
                                       ("taon", "year"), ("week", "week"),
                                       ("month", "month"), ("year", "year"))})
_PERIOD_WORDS.update(dict.fromkeys(
    ("mamaya", "mamayang gabi", "mamayang hapon", "tonight", "this morning",
     "this afternoon", "this evening"), "today"))
_PERIOD_WORDS.update({f"{word} week": "next_week"
                      for word in ("coming", "following", "upcoming")})
for _tl, _en in (("linggo", "week"), ("buwan", "month"), ("taon", "year")):
    _PERIOD_WORDS.update({f"{lead} {_tl}": f"last_{_en}" for lead in (
        "noong", "nung", "nakaraang", "noong nakaraan", "noong nakaraang",
        "nung nakaraan", "nung nakaraang", "noong isang", "nung isang")})
    _PERIOD_WORDS[f"nitong {_tl}"] = f"this_{_en}"
# "So far", not the day: these name no period.
_SO_FAR = ("as of today", "as of now", "up to today", "until now",
           "hanggang ngayon", "sa ngayon")
# A period word next to one of these means another day or a range.
_RANGE_BEFORE = {"after", "before", "from", "until", "till", "since",
                 "starting", "except", "but", "not", "hanggang", "simula",
                 "mula", "bago", "maliban"}
_RANGE_AFTER = {"until", "till", "hanggang"}
# "linggo" is left out: it is also "week".
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday",
             "saturday", "sunday", "lunes", "martes", "miyerkules",
             "huwebes", "biyernes", "sabado")
# "bukas" is also "open": "may bukas pang slot".
# "Last weeks visits" is the apostrophe left out, and only where something of
# that week's follows; "in the last weeks" is several of them.
_LOST_APOSTROPHE = re.compile(
    r"(?<! the)( (?:last|this) (?:week|month|year)| next week)s"
    r"(?= (?:visits?|sessions?|appointments?|schedule|bookings?|intakes?"
    r"|closures|flags|cases) )")
_OPEN_BUKAS = re.compile(r"(?<= may) bukas(?= )|(?<= mga) bukas(?= )"
                         r"| bukas(?= (?:na|pa|pang) )")

_BREAKDOWN_LEAD = {"by", "per", "each", "every", "kada", "bawat"}
_BREAKDOWN_WORDS = {
    "case type": "case_type", "type": "case_type", "age": "age_band",
    "age group": "age_band", "sex": "sex", "gender": "sex", "kasarian": "sex",
    "psychologist": "psychologist", "psych": "psychologist", "reason": "reason",
        "month": "month",
    "buwan": "month", "status": "status",
}
# "Split between psychologists" is a breakdown as much as "by psychologist".
_SPLIT_BY = re.compile(
    r" (?:split|divided?|distributed|distribution|spread|shared|hati|hatiin"
    r"|pakihati|nahahati) (?:\w+ ){0,3}?(?:between|among|across|by)"
    r" (?:(?:the|our|their) )?(case type|age group|age|sex|gender|psychologist"
    r"|psych|reason|month|status(?:es)?)s? ")
_WHY = ("why", "bakit")

_CLOSED_WORDS = ("closed", "closure", "closures", "terminated", "isinara", "naisara")
_SESSION_WORDS = ("no show", "no shows", "noshow", "noshows", "attendance",
                  "sumipot", "natuloy", "missed session",
                  "missed sessions")
# Beside these the question is about a wait or a length of time, or about
# pre-assessments, and neither attendance nor closing words settle the measure.
_OTHER_MEASURE = ("wait", "waiting", "hintay", "first", "unang", "how long",
                  "gaano katagal", "pre assessment", "pre assessments")
# Words that ask for a total.
_PLAIN_TOTAL_MARK = ("how many", "ilan", "ilang", "total", "number", "count",
                     "how big", "gaano karami", "lahat")
_NEWLY = ("new children", "bagong bata", "bagong pasok", "bagong dating",
          "newly admitted", "new admissions")
_INTAKE_WORDS = ("intake", "intakes") + _NEWLY
# "came in last month": only with a period, but plain enough to overrule a
# model that answered with every child on record.
_ARRIVED_WORDS = ("came in",) + _NEWLY
# Arrived or still open: beside "closed", two things are named.
# "New admissions still active" asks who is open now, not who arrived.
_STILL_OPEN = ("active", "still", "open", "aktibo")
_OPENED_WORDS = ("opened", "admitted", "admission", "admissions", "new case",
                 "new cases", "active", "open", "reopened")
# A closures question that says the opposite.
_NEGATIONS = ("not", "never", "haven t", "hasn t", "isn t", "aren t",
              "wasn t", "weren t", "hindi", "di", "wala pang")

_CHILD_NOUNS = ("child", "children", "kid", "kids", "case", "cases", "bata",
                "batang", "kaso")
_CONSENT_WORDS = ("consent", "consents")
_ABSENT_WORDS = ("no", "without", "missing", "lack", "lacks", "lacking",
                 "unsigned", "wala", "walang", "kulang", "hasn t", "haven t",
                 "needs")
# Words a plain count of children is made of. One word outside this list
# ("waiting", "psych", "people") and it is asking something else.
_PLAIN_COUNT = frozenset((
    "how many ilan ilang ang na ng mga the a active total all do does i we "
    "have has my our ko natin namin akin ba po hawak are there is in right "
    "now currently ngayon assigned to me handling handle").split()) | set(_CHILD_NOUNS)
# What a plain "children by X" is made of. Anything else ("closing", "last
# year", "left care") may really be about closures.
_PLAIN_BREAKDOWN = _PLAIN_COUNT | _BREAKDOWN_LEAD | frozenset((
    "show me list give number of break down type types case age group sex "
    "gender kasarian psychologist").split())
# What a plain total is made of, in full.
_PLAIN_TOTAL = _PLAIN_COUNT | frozenset((
    "total lahat number of what s whats count caseload big gaano karami "
    "overall").split())
# What a plain count of pre-assessments still to do is made of. "Finished",
# "consent", "psychologist" or "appointment" asks something else.
_PLAIN_PRE_COUNT = _PLAIN_COUNT | frozenset((
    "pre assessment assessments pending unfinished incomplete open still not "
    "yet hindi pa tapos number of count their waiting").split())
# Consent said to be missing, right next to the word.
_CONSENT_MISSING = re.compile(
    r" (?:no|without|missing|lacks?|lacking|unsigned|wala|walang|kulang|needs?"
    r"|hasn t signed|haven t signed|(?:has|have) not signed)"
    r"(?: (?:a|an|the|any|signed|valid|pang|pa|ng|na|sa"
    r"|pirmadong|pirmado|pirma))* consents? ")
_WHO_WORDS = ("who", "which", "whose", "sino", "sinong", "kanino", "kaninong", "alin",
              "ilan", "ilang", "how many")
# A question about the form or the word, not about which children.
_ASKS_ABOUT = re.compile(
    r"^ (?:what|where|how(?! many)|is|ano|paano|saan|can|could|may|do|does"
    r"|should|why|bakit|pwede|kailangan|who (?:signs|can sign)) ")
# A count of pre-assessments, or of the children with one to do.
_PRE_COUNT = re.compile(
    r"(?: (?:how many|ilan|ilang|number of|count of)|^ count)"
    r"(?: (?:ang|na|ng|mga|of|the|pending|unfinished|open|active|pa|hindi|tapos))*"
    r" (?:pre assessments?|child|children|kids?|cases?|bata|batang|kaso) ")
_OTHER_GAPS = ("follow up", "follow ups", "report", "reports", "overdue")
_DURATION_WORDS = ("how long", "gaano katagal")
# A report that is late, said together: "overdue for a report", "report is
# missing". "Due to" is a reason, not lateness.
_REPORT_LATE = re.compile(
    r" (?:overdue|missing|due(?! to ))(?: (?:for|on|a|an|the|their|my|"
    r"psych|psychological))* reports? "
    r"| reports? (?:overdue|(?:is|are) (?:missing|due(?! to ))|(?:is|are) overdue) "
    r"| (?:no|without|walang|wala pang|wala pa)(?: (?:a|an|any|na))*"
    r"(?: (?:psych|psychological))? reports? "
    r"(?!(?:of|about|from|that|tungkol) )")
# Room said outright: a free slot, not what is already booked.
_FREE_ROOM = re.compile(
    r" (?:(?:open|free|available|vacant|libre|libreng|bakante|bakanteng)"
    r" (?:slots?|time|oras)|puwang|may bakante) ")
# Beside these, what is already in the diary may be what is asked.
_BOOKED_WORDS = ("booked", "took", "taken", "bookings", "naka book", "nakabook")
# The asker's own time, or how the screen works.
_OWN_OR_HOW = ("my", "ko", "ako", "do i", "am i", "i have", "how to", "how do",
               "paano", "what is", "what does")
# Every flag, the reviewed ones included: said as a plain listing, or with the
# reviewed ones asked for by name. "Have all been read?" and "all except the
# reviewed" are about what is left, so anything else keeps the model's state.
_EVERY_FLAG = re.compile(
    r" (?:all|every|lahat)(?: (?:ng|na|sa|of|the|my|self|report|mga))* flags? ")
_PLAIN_FLAG_LIST = frozenset((
    "show me us list give see view i want can you please pls po pakita ipakita "
    "mo ko all every lahat ng na sa mga the of my our self report flag flags "
    "today yesterday this last week month year ngayon ngayong nitong linggo "
    "buwan taon").split())
_REVIEWED_TOO = re.compile(
    r" (?:including|include|pati|kasama)(?: \w+){0,2}? reviewed ")
_LEFT_OUT = ("not", "don t", "dont", "no", "without", "huwag", "wag", "hindi")
# What a child said, beside the words for a flag.
_CHILD_SAID = ("say", "says", "saying", "told", "answer", "write", "writes",
               "own words", "sinabi", "sumagot", "isinulat")
# Any of these and the flags may really be what was asked about.
_SELF_REPORT_WORDS = ("flag", "flags", "flagged", "self report", "self reports",
                      "survey", "surveys", "wrote", "written", "worrying",
                      "worried", "answers", "answered", "said", "nakababahala",
                      "sagot")
_DONE_BY_ME = ("what did i do", "what have i done", "who did i see",
               "who have i seen", "ano ang ginawa ko", "ano ginawa ko",
               "ano ang mga ginawa ko", "ano mga ginawa ko",
               "sino ang nakita ko", "sino nakita ko",
               "sino ang mga nakita ko", "sino mga nakita ko") + tuple(
                   # "Which", never "how many": a count stays a count.
                   f"which {who} {seen}"
                   for who in ("child", "children", "kid", "kids", "cases")
                   for seen in ("did i see", "have i seen"))
# A follow-up that is missing or needed, not one the asker means to do.
_FOLLOW_UP_GAP = re.compile(
    r" (?:no|without|needs?|missing|walang|wala|overdue|due|not had"
    r"|hasn t had|haven t had)(?: (?:a|an|the|any|their|pa|ng|na))*"
    r" follow ?ups? | follow ?ups? (?:(?:is|are) )?(?:overdue|due|missing) "
    r"| (?:neglected|napabayaan|behind on|kasunod|not (?:been )?checked"
    r"|di (?:na )?check) ")
# Something the asker may have left undone.
_FORGOTTEN = re.compile(
    r" (?:anything|something) (?:(?:did|have|do) )?i (?:(?:might have|have) )?"
    r"(?:forgot|forgotten|forget|missed|miss|(?:still )?(?:have|need) to"
    r" (?:file|finish)|still (?:have|need) to do) "
    r"| what (?:did|have) i (?:forget|forgotten|miss|missed) "
    r"| did i (?:forget|miss) (?:anything|something) "
    r"| may nakalimutan (?:ba )?(?:ako|ko|kong) ")
# Any of these and "not yet assigned" may really be the question.
_ASSIGNING_WORDS = ("psychologist", "psychologists", "psych", "psychs", "psikologo",
                    "psychologo", "counselor", "counselors", "assign",
                    "assigned", "unassigned", "assignment", "given to",
                    "nobody", "no one", "handling", "handles", "hawak",
                    "may hawak", "naka assign", "nakaassign", "i assign", "assigning",
                    "therapist", "therapists", "counsellor", "counsellors",
                    "doctor", "humahawak", "someone", "matched")
# Wording that asks about a child, and nothing that asks to change one or how
# to do something.
_ABOUT_ONE = re.compile(
    r"^ (?:(?:and|so|ok|okay|hi|hello|good morning|please|pls|po|paki"
    r"|can you|could you|pwede mo bang) )*"
    r"(?:tell me(?: more)? about|how is|how s|how has|what about|what is .* like"
    r"|kumusta|kamusta|musta|(?:any )?(?:updates?|news) (?:on|about|for)"
    r"|status of|summary of|summari[sz]e|brief me on|balita kay|ano na si) "
    r"| (?:status|summary|updates?)(?: please| po)? $")
# Who the asker will see is their own calendar, not who has a free slot.
_TO_BE_SEEN_BY_ME = ("who am i seeing", "who will i see") + tuple(
    f"{see} {me}" for see in ("kikitain", "makikita", "kikitain ba", "makikita ba")
    for me in ("ako", "ko"))
# Asking for room in a diary, not for who is already in it.
_FREE_TIME_WORDS = ("psychologist", "psychologists", "psych", "psychs",
                    "psikologo", "book", "magbook", "mag book", "may oras",
                    "opening", "openings", "open", "room", "space", "gap",
                    "free", "available", "slot", "slots", "libre", "bakante",
                    "bakanteng")
# "Today" beside one of these says when the asker will read the flags, not
# which ones: leaving older unread flags out would hide them.
_TO_READ_WORDS = ("review", "read", "check", "unread", "still", "need",
                  "should", "have to", "dapat", "basahin", "kailangan")
# Something missing or late: that half of the question is a care gap.
_LACKING_WORDS = ("no", "not", "without", "missing", "due", "overdue", "still",
                  "wala", "walang", "kulang", "hindi")
_SESSION_NOUNS = ("session", "sessions", "appointment", "appointments")
_FLAGGED_WORDS = ("been flagged", "who flagged", "anything flagged")
_NOT_ABOUT_CHILDREN_FLAGS = ("mean", "means", "meaning", "ibig sabihin", "why",
                             "bakit", "account", "password")


# The asker saying who they saw or will see, or asking whether they are busy.
# "My sessions" or "my schedule" alone is not enough: it is as often about
# figures, care gaps or free time.
_MY_DIARY = re.compile(
    r" (?:did|do|will|am) i (?:(?:see|meet|seeing|meeting|sit down with|talk to)"
    r"|have (?:any )?(?:visitors|clients|sessions|anyone)) "
    r"| (?:nakita|nakausap|kikitain|makikita|kakausapin) (?:ba )?(?:ako|ko|kong) "
    r"| (?:recall|remember) (?:\w+ ){0,3}?(?:visits|sessions|appointments) "
    r"| natapos (?:ko|kong) (?:mga )?(?:session|sessions|appointment|appointments) "
    r"| who (?:are|is) my (?:clients|visitors|sessions|appointments) "
    r"| busy (?:ba )?(?:ko|ako) | am i busy ")
# The asker asking who is booked with them, unless it says who is not.
_BOOKED_WITH_ME = re.compile(
    r"(?<! hindi)(?<! hindi pa)(?<! di) (?:naka ?(?:book|sched|schedule)|na book"
    r"|nag ?book|nagpa ?book|booked|bookings?) "
    r"(?:(?:na|pa|po|ba|bang|bata|session|sessions|para) )*"
    r"(?:sa (?:akin|kin)|sakin) "
    r"|(?<! not)(?<! not yet)(?<! not been)(?<! t)(?<! t been)"
    r" (?:booked|scheduled) (?:in )?"
    r"(?:(?:with|for) me|to see me|on my (?:calendar|schedule)) "
    r"| am i booked "
    r"| (?:do|did) i have (?:(?:anything|something|anyone|someone) )?booked "
    r"| (?:anyone|anybody|who|someone) booked me ")
# "Ako" and "ko" say it of the asker only in a question: "naka-book na ako"
# states it, and then asks for something else.
_AM_I_BOOKED = re.compile(
    r"(?<! hindi)(?<! hindi pa)(?<! di) (?:naka ?(?:book|sched|schedule)"
    r"|booked|bookings?) (?:(?:na|pa|po|ba|bang|bata|session|sessions) )*"
    r"(?:ako|akong|ko) ")
_ASKING = re.compile(r" (?:ba|bang) |^ (?:sino|ano|may|meron) ")
_CAME_WORDS = ("attend", "attended", "come", "came", "show", "show up",
               "showed up", "present", "dumating")
# The same words where it is room that is asked for: beside what is booked, or
# hours that nobody has.
_ROOM_BY_BOOKED = re.compile(
    r" (?:bukod|besides|except|other than|aside|apart|fit|squeeze|kasya|isingit"
    r"|gaps?|tumanggap|magdagdag|fully booked|puwang|add|cover|replace|pwede"
    r"|pwedeng|iba|ibang|another|kahit|who else can) "
    r"| take (?:a|another|one more) "
    r"| (?:can|could|left to)(?: \w+){0,4}? be booked "
    r"| (?:when|kailan|what (?:time|times|hours|day|days)"
    r"|which (?:hours|times|day|days)|anong (?:oras|araw)|oras|araw)"
    r"(?: \w+){0,4}? (?:no one|nobody|nothing|walang|wala pang) ")
# "What time" and "ilang oras" ask about the diary; other counts are figures.
_WHAT_TIME = re.compile(r" (?:ilan|ilang|anong) (?:na )?oras | what time ")
_COUNT_WORDS = ("how many", "ilan", "ilang", "gaano karami", "number of",
                "count", "total", "rate", "average", "percent", "percentage",
                "more", "most", "how often", "breakdown", "statistics", "stats")
# Wording that asks for a child's story, sitting right before the name.
_STORY_OF = re.compile(
    r" (?:background|history|recap|rundown|summary|profile|kwento|brief)"
    r" (?:me )?(?:of|on|about|ni|kay) (?:si )?child ")
# Asking to be told about a child: the words, and then one of two things.
_CATCH_ME_UP = (
    r"(?:catch me up|fill me in|brief me|prep me"
    r"|(?:bring|get) me (?:up to (?:speed|date)|caught up)"
    r"|refresher|catch up|refresh (?:me|my memory)"
    r"|(?:what (?:else )?(?:should|do|must) (?:i|we)|anything i(?: should)?)"
    r" (?:(?:need|have) to )?know"
    r"|ano (?:po )?(?:ang )?(?:dapat|kailangan) (?:kong|ko) malaman)")
# Either they are attached to the child ("on CHILD's consent" is not)...
_ABOUT_THE_CHILD = re.compile(
    rf" (?:{_CATCH_ME_UP} (?:po )?"
    r"(?:on|about|of|with|regarding|kay|tungkol kay|tungkol sa) (?:si )?child "
    r"(?!s (?!(?:case|situation|progress) ))|prep me for child (?!s ))")
# ...or all else that is said is that the asker is meeting the child.
_SOON = (r"(?: (?:in a bit|in a while|later|today|tomorrow|soon|next|mamaya"
         r"|maya|bukas|this (?:morning|afternoon|week)|at \d+(?: ?[ap]m)?))*")
_MEETING = (
    r"(?:(?:i m|i am|im|i will be|i ll be|i) (?:about to )?"
    r"(?:meet|meeting|see|seeing|visit|visiting) child"
    r"|i (?:have|got|may) (?:(?:a )?(?:session|meeting|appointment|visit)"
    r" with )?child"
    r"|(?:may|mayroon) (?:a )?(?:session|meeting|appointment) (?:kami|ako)"
    r" (?:with|ni|kay) (?:si )?child"
    r"|(?:meeting|seeing) child"
    r"|(?:kikitain|kakausapin|kausapin|imi meet) ko (?:na )?si child"
    r"|before (?:i )?(?:see|meet|seeing|meeting)(?: with)? child"
    r"|(?:for )?(?:(?:my|our|the) )?(?:(?:tomorrow|today) s )?"
    r"(?:session|meeting|appointment) with child"
    r"|child is next|child)")
_ONLY_MEETING = re.compile(
    r"^(?: (?:ok|okay|hi|hello|hey|so|please|pls|po|can you|could you|paki"
    r"|thanks|salamat|first|quickly|now|then|just|lang|and"
    rf"|{_MEETING}{_SOON}))* $")
# With the words attached to the child, a second question still has its own
# tool.
_ASKS_BESIDE = re.compile(
    r" (?:is|are) child (?:\w+ ){0,2}?(?:booked|scheduled|coming|free) "
    r"| does child (?:have|still need) "
    r"| (?:do|did|am|will) i (?:see|seeing|meet|meeting) "
    r"| and my | still need | not done | from (?:child s |the )?"
    r"(?:survey|self report) "
    r"| (?:consent|flags?|flagged|answers|pending|tasks?|missing|lacking|kulang"
    r"|overdue|due|free|slot|openings?|booking) ")


def _wants_the_story(story):
    """Whether `story` asks to be told about the child in it and nothing
    else."""
    said = re.search(rf" {_CATCH_ME_UP} ", story)
    if not said or _ASKS_BESIDE.search(story):
        return False
    rest = story[:said.start()] + " " + story[said.end():]
    return bool(_ABOUT_THE_CHILD.search(story) or _ONLY_MEETING.search(rest))


# Cases nobody is keeping up with. Only what may follow "behind" is listed: a
# child behind in school, in growth or behind other children is a concern.
_FALLING_BEHIND = re.compile(
    # "Left behind" is also an abandoned child: only the cases themselves.
    r" (?:(?:fall|falls|falling|fallen|fell|lag|lags|lagging|run|running|slip"
    r"|slips|slipping|slipped|getting|are|i)|(?:cases|caseload)(?: \w+)? left)"
    r" behind "
    r"(?=$|(?:on )?(?:schedule|(?:(?:the|my|their) )?(?:cases|consents?|reports?"
    r"|follow ups?|pre assessments?|paperwork|referrals?|documents?|visits?))\b"
    r"|on any (?:of|case|cases) |on $|this (?:week|month) |today |lately "
    r"|right now |now |na |already |po |ba "
    r"|and (?:why|when|need(?:s|ing)? (?:a )?(?:visit|follow)))"
    r"| (?:fall|falls|falling|fallen|fell|slip|slips|slipping|slipped)"
    r" through the cracks "
    r"| (?:cases|clients|children|kids)(?: are| is)? lagging $"
    r"| (?:cases|caseload) (?:(?:are|is) )?being neglected "
    # A neglected child is a kind of case: only the cases themselves count.
    r"| (?:kaso|cases)(?: \w+){0,3} (?:napapabayaan|napabayaan|nahuhuli na) ")
_BEHIND_ELSEWHERE = (
    # Said first: "in school, who is falling behind".
    "school", "schoolwork", "class", "klase", "studies", "grades", "homework",
    "reading", "development", "parent", "parents", "payment", "payments",
    "session", "sessions", "appointment", "appointments", "in case",
    "milestones",
    # A figure or a breakdown is what is wanted.
    "trend", "share", "case type", "case types", "kind of case",
    # Staff and rules, not the asker's children.
    "managers", "office", "region", "policy", "protocol",
    # The child's own words, not the record's.
    "said", "says", "talk", "talked", "reported")
_ADVICE = re.compile(
    r"^ (?:how|why|bakit|paano|when|if|what (?:do i do|should|if|happens|does)) ")
# Unless it is the child's diary or flags that are asked for.
_CHILD_DIARY = re.compile(
    r" child (?:s )?(?:(?:next|last|upcoming|recent) )?"
    r"(?:sessions?|appointments?|schedule) "
    r"| (?:sessions?|appointments?|schedule) (?:history|summary|recap|rundown) "
    r"| (?:sessions?|appointments?|schedule) (?:in|for) (?:the )?case "
    r"| (?:flags?|flagged) ")
_WHO_CAN = re.compile(
    r" (?:sino(?:ng)? (?:ang )?pwede|who can|who s got room|who has room"
    r"|may bakante) ")
_TAKE_A_CHILD = re.compile(
    # "The schedule" and "sa schedule" are the diary, not an order to add.
    r"(?<! the)(?<! sa) (?:schedule|book|magbook|i ?book|i ?schedule)\b"
    r"(?! (?:ko|namin)\b)"
    r"| take (?:(?:a|the|another) )?(?:new )?(?:child|kid) ")
# Feeling and behaviour words, and what to search the recorded concerns for.
_CONCERNS = {concern: tuple(said.split(",")) for concern, said in (
    ("anxiety", "anxiety,anxious,nababalisa,balisa,takot,natatakot,scared,afraid"),
    ("sleep", "sleep,sleeping,insomnia,tulog,pagtulog,makatulog"),
    ("withdrawal", "withdrawn,withdrawal,isolated,isolating,umiiwas"),
    ("school attendance", "skipping school,school refusal,ayaw pumasok,"
                          "hindi pumapasok,absent sa school"),
    ("expressing emotion", "emotion,emotions,emosyon,damdamin,feelings"),
    ("adjustment", "adjusting,adjustment,mag adjust"),
    ("sadness", "sad,sadness,malungkot,nalulungkot,lungkot"),
    ("aggression", "aggressive,aggression,angry,galit,nananakit"),
    ("bullying", "bullied,bullying,binubully"),
    ("grief", "grief,grieving,nagluluksa"),
    ("trauma", "trauma,traumatized"),
    ("crying", "crying,umiiyak,iyak"),
)}
# What, beside the feeling, leaves a question about flags a question about
# concerns. "Reported", "nagsabi" or a questionnaire is the child's own words.
_PLAIN_WHICH_ONES = frozenset((
    "who which any are is there among them they of our my the a an ones alin "
    "sino sinong ang mga bata bang ba may na si sila lagi palagi").split()
) | set(_CHILD_NOUNS) | {word for said in _CONCERNS.values()
                         for phrase in said for word in phrase.split()}
_ASKS_WHICH_ONES = ("are there", "is there", "any", "may", "sino", "sinong",
                    "who", "which", "alin")
# The question is about the weather or the like itself. One that only mentions
# it ("who is free despite the typhoon") is left alone.
_ASKS_ELSEWHERE = re.compile(
    r"^ (?:(?:is|are) (?:there|it) |will it |may |meron |how(?: is| s)? the "
    r"|what(?: is| s)?(?: time is)? the |anong oras ang )?"
    r"(?:(?:going to|a|an|any|the|next|last) )*"
    r"(?:rain|raining|ulan|uulan|umuulan|weather|bagyo|typhoon|bus|jeep|jeepney"
    r"|flight|traffic|movie|recipe|exchange rate) ")
# Any of these and it may be about the agency's work after all.
_AGENCY_WORDS = _ABOUT_CHILDREN + _SESSION_NOUNS + _PEOPLE_WHO_WORK_HERE + (
    "sessions", "schedule", "calendar", "visit", "visits", "consent", "report",
    "reports", "referral", "intake", "closure", "survey", "flag", "flags",
    "pre assessment", "pre assessments", "i", "my", "ko", "ako", "who", "sino")
_ROLE_WORDS = {
    "psychologist": ("psychologist", "psychologists", "psych", "psychs",
                     "psikologo"),
    "staff": ("staff", "social worker", "social workers", "sw"),
    # A bare "isa" is Tagalog for "one".
    "administrator": ("admin", "admins", "administrator", "administrators",
                      "the isa", "isas", "many isa"),
}
# A group word that only finishes a role's name.
_ROLE_GROUP = re.compile(
    r" (?:%s) (?:users?|accounts|workers)(?= )"
    % "|".join(name for names in _ROLE_WORDS.values() for name in names))


def _named(words, phrases):
    """Whether any of the phrases is in `words` as whole words."""
    return any(f" {phrase} " in words for phrase in phrases)


def _period_named(words):
    """The one period the question names, or None for none, two different, or
    one that is part of a longer phrase ("the day after tomorrow")."""
    if " after next " in words:
        return None
    for phrase in _SO_FAR:
        words = words.replace(f" {phrase} ", " | ")
    words = _OPEN_BUKAS.sub(" |", words)
    words = _LOST_APOSTROPHE.sub(r"\1", words)
    found = set()
    # Longest first, and a bare "ngayon" last of all: it counts only when
    # nothing else is named.
    for phrase in sorted(_PERIOD_WORDS,
                         key=lambda p: (p != "ngayon", len(p)), reverse=True):
        if phrase == "ngayon" and found:
            continue
        padded = f" {phrase} "
        while padded in words:
            before, _, after = words.partition(padded)
            before = [w for w in before.split() if w != "the"]
            # "Noong buwan ng Marso" names that month, not the last one.
            if (phrase.startswith(("noong ", "nung ")) and len(phrase.split()) == 2
                    and after.split()[:1] in (["ng"], ["na"])):
                return None
            if (_RANGE_BEFORE.intersection(before[-1:])
                    or _RANGE_AFTER.intersection(after.split()[:1])):
                return None
            found.add(_PERIOD_WORDS[phrase])
            words = words.replace(padded, " | ", 1)
    if found <= {"today"} and _named(words, _WEEKDAYS):
        return None
    return found.pop() if len(found) == 1 else None


def _breakdown_named(words):
    """The one breakdown asked for with "by", "per", "kada"..., or None."""
    parts = words.split()
    found = set()
    for i, word in enumerate(parts):
        noun = " ".join(parts[i:i + 2])
        if noun not in _BREAKDOWN_WORDS:
            noun = word.removesuffix("s") if word != "sex" else word
        if word == "status":
            noun = word
        if not i or noun not in _BREAKDOWN_WORDS:
            continue
        # "by" must sit on the noun ("seen by a psychologist" and "by month
        # end" are no breakdown); "this month" is a period.
        said = ((parts[i - 1] == "by" and parts[i + 1:i + 2] != ["end"])
                or (_BREAKDOWN_LEAD - {"by"}).intersection(parts[max(i - 2, 0):i]))
        if (said and parts[i - 1] not in ("this", "last", "next")
                and not {"not", "hindi"}.intersection(parts[max(i - 3, 0):i])):
            found.add(_BREAKDOWN_WORDS[noun])
    for noun in _SPLIT_BY.findall(words):
        found.add(_BREAKDOWN_WORDS["status" if noun.startswith("status") else noun])
    return found.pop() if len(found) == 1 else None


# Asking what the assistant itself is for, English and Tagalog. The whole
# question has to be this, so nothing longer is ever taken over.
_FILLERS = re.compile(r" (?:po|ba|naman|please|here)(?= )")
_ASKS_WHAT_IT_DOES = re.compile(r"""
    (?:\ (?:hi|hello|hey|good\ (?:morning|afternoon|evening)|kumusta|
          magandang\ (?:umaga|hapon|gabi)|ok))*
    \ (?:
        help(?:\ me)?
      | what(?:\ else)?\ can\ you\ do(?:\ for\ me)?
      | what\ do\ you\ do
      | what\ (?:can|should)\ i\ ask(?:\ you(?:\ about)?)?
      | how\ can\ you\ help(?:\ me)?
      | what\ can\ you\ help(?:\ me)?\ with
      | what\ are\ you\ (?:able\ to\ do|for)
      | what\ questions\ can\ i\ ask
      | (?:anong|ano(?:\ ang)?)(?:\ mga)?\ (?:
            kaya\ mo(?:ng\ gawin)?
          | (?:pwede|puwede)(?:ng|\ kong)\ itanong(?:\ (?:sa\ iyo|sa\ yo|sayo))?
          | (?:nagagawa|magagawa)\ mo
          | maitutulong\ mo(?:\ sa\ akin)?)
      | paano\ ka\ makakatulong(?:\ sa\ akin)?
    )\ """, re.VERBOSE)


def _asks_what_it_does(words):
    """`words` is a question as _plain() gives it."""
    return bool(_ASKS_WHAT_IT_DOES.fullmatch(_FILLERS.sub("", words)))


def _rerouted(words, call, children, story):
    """(tool, args) where the words say the model took the wrong tool."""
    reason = call.args.get("reason")
    if _asks_what_it_does(words):
        # These reasons already answer with what can be asked.
        if (call.ok and call.tool == "answer_directly"
                and reason in (None, "unsupported", "general_knowledge")):
            return None
        return "answer_directly", {"reason": "unsupported"}
    period = _period_named(words)

    # A child's summary or a concern search may be about a child called Rain,
    # or one who is afraid of typhoons.
    if (call.tool not in ("answer_directly", "get_child_summary",
                          "search_children_by_concern")
            and not children
            and _ASKS_ELSEWHERE.search(words)
            and not _named(words, _AGENCY_WORDS)):
        return "answer_directly", {"reason": "unsupported"}

    if (len(children) == 1
            and call.tool not in ("answer_directly", "get_child_summary")
            and _STORY_OF.search(story) and not _CHILD_DIARY.search(story)):
        return "get_child_summary", {"name": children[0]}

    if (len(children) == 1 and call.tool != "get_child_summary"
            and reason != "general_knowledge"
            and _wants_the_story(story) and not _CHILD_DIARY.search(story)):
        return "get_child_summary", {"name": children[0]}

    if (call.tool == "list_my_appointments" and period in BOOKING_PERIODS
            and _WHO_CAN.search(words) and _TAKE_A_CHILD.search(words)
            and not _named(words, ("my",))):
        return "find_availability", {"when": period}

    # A group word or an exclusion beside the role: the model's reading stands.
    if (call.tool == "count_people" and not _named(words, _NEGATIONS + (
            "except", "other than", "besides", "including", "excluding",
            "aside", "apart", "maliban", "bukod", "non"))
            # "Staff accounts" is one role; "users" on its own is everybody.
            and not _named(_ROLE_GROUP.sub(" ", words), (
                "user", "users", "accounts", "everyone", "people", "workers"))):
        said = [role for role, names in _ROLE_WORDS.items()
                if _named(words, names)]
        # Caseloads and "each psychologist" are about the children, below.
        if (len(said) == 1 and call.args.get("role") != said[0]
                and not _named(words, _CHILD_NOUNS + ("caseload", "caseloads"))):
            return "count_people", {"role": said[0]}

    # Only a plain count of children, or the unassigned list, is taken over: a
    # closures, intake or wait figure was asked for by name.
    if ((call.tool == "list_unassigned_children"
         or (call.tool == "list_self_report_flags"
             and _PLAIN_WHICH_ONES.issuperset(words.split()))
         or (call.tool == "get_statistics"
             and call.args.get("measure") in (None, "children")))
            and _named(words, _ASKS_WHICH_ONES)
            and not _named(words, _COUNT_WORDS + _CLOSED_WORDS + _INTAKE_WORDS)
            and not _breakdown_named(words)
            and not (call.tool == "list_unassigned_children"
                     and _named(words, _ASSIGNING_WORDS))):
        concern = [c for c, said in _CONCERNS.items() if _named(words, said)]
        if concern:
            return "search_children_by_concern", {"concern": concern[0]}

    # The model guesses a different figure from one run to the next.
    if (_FALLING_BEHIND.search(words) and not children
            and (call.tool == "list_unassigned_children"
                 or (call.tool in ("get_statistics", "count_people")
                     and not _named(words, _SESSION_WORDS + _OTHER_MEASURE))
                 or (call.tool == "answer_directly"
                     and reason != "general_knowledge"))
            # "Is my 3pm case running behind" is the clock.
            and not re.search(r" \d+ ?[ap]m ", words)
            and _named(words, _CHILD_NOUNS + ("client", "clients"))
            and (_named(words, _ASKS_WHICH_ONES + (
                    "my", "our", "show", "list", "ano", "anong", "mga",
                    "do i have", "what cases", "give me"))
                 or words.startswith((" cases ", " kids ")))
            and not _named(words, _COUNT_WORDS + _ASSIGNING_WORDS + _NEGATIONS
                           + _CLOSED_WORDS + _PEOPLE_WHO_WORK_HERE
                           + _BEHIND_ELSEWHERE)
            and not _ADVICE.search(words)
            and not _breakdown_named(words)):
        return "list_care_gaps", {}

    by_psychologist = {"measure": "children", "by": "psychologist"}
    how_many_psychologists = [
        f"{count} {who}" for count in ("how many", "ilan", "ilang", "ilan ang",
                                       "number of", "total", "count of")
        for who in ("psychologist", "psychologists", "psych", "psychs")]
    if (call.tool == "count_people" and call.args.get("role") == "psychologist"
            and not _named(words, how_many_psychologists)
            and (_named(words, ("caseload", "caseloads"))
                 or (_named(words, _CHILD_NOUNS)
                     and _breakdown_named(words) == "psychologist"))):
        return "get_statistics", by_psychologist

    # "Cases by type" answered with closures: the breakdown asked for is one
    # only the children have, and the question says nothing else.
    if (call.tool == "get_statistics" and call.args.get("measure") == "closures"
            and _named(words, _CHILD_NOUNS)
            and _PLAIN_BREAKDOWN.issuperset(words.split())):
        by = _breakdown_named(words)
        if by in STAT_BY["children"] - STAT_BY["closures"]:
            return "get_statistics", {"measure": "children", "by": by}

    # A missing follow-up is a care gap, not a child with no psychologist.
    if (call.tool == "list_unassigned_children"
            and _FOLLOW_UP_GAP.search(words)
            and not _named(words, _ASSIGNING_WORDS)):
        return "list_care_gaps", {}

    # A plain count of children answered as a count of colleagues, or as the
    # list of those with no psychologist.
    if (call.tool in ("count_people", "list_unassigned_children")
            and _named(words, ("how many", "ilan", "ilang"))
            and _named(words, _CHILD_NOUNS)
            and _PLAIN_COUNT.issuperset(words.split())):
        return "get_statistics", {}

    if (not children and _named(words, _CONSENT_WORDS)
            and (_CONSENT_MISSING.search(words)
                 # "no show" is attendance, not an absence.
                 or (_named(words, _WHO_WORDS)
                     and _named(words.replace(" no show", " "), _ABSENT_WORDS)))
            and call.tool not in ("list_care_gaps", "get_child_summary")
            # "Sessions today with no consent" is the calendar's question.
            and not (call.tool == "list_my_appointments"
                     and _named(words, _SESSION_NOUNS) and _period_named(words))
            and not (call.tool == "search_children_by_concern"
                     and _named(words, ("without their", "without his", "without her")))
            and not (call.tool == "answer_directly"
                     and (reason == "general_knowledge" or _ASKS_ABOUT.search(words)))):
        return "list_care_gaps", {}

    if (_PRE_COUNT.search(words)
            and _named(words, ("pre assessment", "pre assessments"))
            and _PLAIN_PRE_COUNT.issuperset(words.split())
            # "Tapos" alone is finished; only "hindi pa tapos" is pending.
            and (_named(words, ("hindi",)) or not _named(words, ("tapos",)))
            and (call.tool in ("list_unassigned_children", "count_people",
                               "list_care_gaps")
                 or (call.tool == "answer_directly" and reason != "general_knowledge"))):
        return "get_statistics", {"measure": "pre_assessments"}

    # A list with no psychologist that no word about assigning asked for.
    if (call.tool == "list_unassigned_children"
            and _named(words, ("follow up", "follow ups", "pre assessment",
                               "pre assessments", "report", "reports"))
            and not _named(words, _ASSIGNING_WORDS)):
        return "list_care_gaps", {}

    if (call.tool == "answer_directly" and reason != "general_knowledge"
            and not children and _FORGOTTEN.search(words)
            and not _named(words, ("how to", "how do", "system", "password",
                                   "account", "login"))):
        return "list_care_gaps", {}

    # The asker's own diary for a named period.
    mine = (_named(words, _DONE_BY_ME + _TO_BE_SEEN_BY_ME)
            or _MY_DIARY.search(words))
    mine = mine or (
        (_BOOKED_WITH_ME.search(words)
         or (_AM_I_BOOKED.search(words) and _ASKING.search(words)))
        and not _ROOM_BY_BOOKED.search(words)
        # Who came, or how long they waited, is a figure.
        and not (call.tool == "get_statistics"
                 and _named(words, _OTHER_MEASURE + _CAME_WORDS)))
    # "My bookings" are sessions already booked, not room or figures.
    mine = mine or (call.tool in ("find_availability", "get_statistics")
                    and _named(words, ("my bookings", "bookings ko")))
    # "For my report" is what the answer is wanted for, not what is asked.
    purpose = words.replace(" for my report ", " ").replace(" for the report ", " ")
    # "Naka book" is booked already, not asking to book.
    purpose = re.sub(r" (?:naka|na|nag|nagpa) book(?= )", " naka", purpose)
    if (period in APPOINTMENT_PERIODS and mine
            and (not call.ok
                 or call.tool in ("get_statistics", "find_availability")
                 # Care gaps only for "what did I do": "did I see them all?"
                 # asks who was missed.
                 or (call.tool == "list_care_gaps"
                     and _named(words, _DONE_BY_ME)
                     and not _named(words, _LACKING_WORDS)))
            and (_WHAT_TIME.search(words) or not _named(words, _COUNT_WORDS))
            and not _named(purpose, _FREE_TIME_WORDS + _PEOPLE_WHO_WORK_HERE
                           + _SESSION_WORDS + _CLOSED_WORDS + (
                               "new", "bagong", "consent", "report", "reports",
                               "pre assessment", "pre assessments"))
            and not _WHO_CAN.search(words)
            and not _breakdown_named(words)):
        return "list_my_appointments", {"when": period}

    if (period in BOOKING_PERIODS and _FREE_ROOM.search(words)
            and not _named(words, _OWN_OR_HOW)
            and ((call.tool == "list_my_appointments"
                  and not _named(words, _SESSION_NOUNS + _BOOKED_WORDS))
                 or (call.tool == "answer_directly"
                     and reason != "general_knowledge"))):
        return "find_availability", {"when": period}

    if (call.tool == "list_self_report_flags" and _REPORT_LATE.search(words)
            and not _named(words, _SELF_REPORT_WORDS)):
        return "list_care_gaps", {}

    if (call.tool == "answer_directly" and reason != "general_knowledge"
            and _named(words, _FLAGGED_WORDS)
            and not _named(words, _NOT_ABOUT_CHILDREN_FLAGS)
            and not words.startswith(" what does ")):
        # Flags only look back.
        if period in FUTURE_ONLY or (
                period == "today" and _named(words, _TO_READ_WORDS)):
            period = None
        return "list_self_report_flags", {"period": period} if period else {}

    # One child named, nothing picked and the wording asks about somebody:
    # the question is about that child. Last, so every rule above has had its
    # say.
    if (call.ok and call.tool == "answer_directly" and len(children) == 1
            and reason != "general_knowledge" and _ABOUT_ONE.search(words)
            and not _named(words, ("how to",))):
        return "get_child_summary", {"name": children[0]}
    return None


def correct_from_words(question, call, raw_args, *, children=(), masked=None):
    """`call`, with what the question says outright put right.

    Reads the question as typed, on this machine. `children` holds what each
    child named in it stands for, in the masker's words, and `masked` is the question
    with the masker's tokens, for the rules that ask where a name sits (without
    it the question already holds them). `call` may be one validate() refused; it
    is replaced only by a call validate() accepts. Unlike the
    guards below, this can send a question to another tool: every tool is
    read-only and takes its scope from request.user, so no re-route can show
    anybody anything they could not already ask for.
    """
    words = _plain(question)
    other = _rerouted(words, call, children,
                      words if masked is None else _plain(masked))
    if other:
        fixed = validate(*other)
        return fixed if fixed.ok else call

    spec = REGISTRY.get(call.tool)
    if spec is None:
        return call
    args = {_clean_key(k): v for k, v in (raw_args or {}).items()}
    changed = False
    period = _period_named(words)

    if call.tool == "get_statistics":
        # An optional argument holding no listed value is dropped, so that it
        # does not take the rest of the call with it.
        for name in ("by", "status"):
            if (not call.ok and name in args
                    and not validate(call.tool, {name: args[name]}).ok):
                del args[name]
                changed = True
        sent = str(args.get("measure") or "").strip().lower()
        # A breakdown written into `measure` ("sex") is no measure at all.
        misplaced = (sent not in STAT_MEASURES and sent not in ALIASES["measure"]
                     and (sent in STAT_BREAKDOWNS or sent in ALIASES["by"])
                     and _breakdown_named(words))
        if misplaced:
            args.pop("measure")
            changed, sent = True, ""
        # A breakdown asked for that the new measure does not have keeps the
        # model's measure: moving it would drop the table.
        by = validate(call.tool, {"by": args.get("by") or "none"}).args.get("by")
        wanted = by if by not in (None, "none") else _breakdown_named(words)
        found = []
        arrivals = not _named(words, _STILL_OPEN)
        if sent == "children" and period and arrivals and _named(words, _ARRIVED_WORDS):
            found = ["intake"]
        elif sent in ("", "any", "all"):
            found = [measure for measure, said in (
                ("closures", period and _named(words, _CLOSED_WORDS)
                 and not _named(words, _NEGATIONS)),
                ("sessions", _named(words, _SESSION_WORDS)),
                ("intake", arrivals and (
                    _named(words, _INTAKE_WORDS)
                    or (period and _named(words, _ARRIVED_WORDS))))) if said]
        else:
            # A measure said outright beats a contradicting one.
            had = validate(call.tool, {"measure": sent}).args.get("measure")
            if (had in ("children", "intake", "closures", "sessions")
                    and not _named(words, _OTHER_MEASURE)):
                if _named(words, _SESSION_WORDS):
                    # "Attendance at school" is not about sessions.
                    # Intake named beside a no-show: two things.
                    if not _named(words, _CLOSED_WORDS + _INTAKE_WORDS + ("school",)):
                        found = ["sessions"]
                elif (period and _named(words, _CLOSED_WORDS)
                      and not _named(words, _NEGATIONS + _SESSION_NOUNS
                                     + _INTAKE_WORDS + _ARRIVED_WORDS
                                     + _OPENED_WORDS)):
                    found = ["closures"]
            elif (had == "pre_assessments" and period and arrivals
                    and _named(words, _INTAKE_WORDS)
                    and not _named(words, _OTHER_MEASURE + ("pending",))):
                found = ["intake"]
            found = [measure for measure in found if measure != had]
        if len(found) == 1 and (not wanted or wanted in STAT_BY[found[0]]):
            args["measure"], changed = found[0], True
        # The measure as it now stands, before a breakdown or period is added.
        now = validate(call.tool, {"measure": args.get("measure", "children")})
        measure = now.args.get("measure")
        if misplaced or str(args.get("by") or "none").strip().lower() == "none":
            by = _breakdown_named(words)
            if measure == "closures" and not by and _named(words, _WHY):
                by = "reason"
            if by and by in STAT_BY.get(measure, ()) and args.get("by") != by:
                args["by"], changed = by, True
        elif (_named(words, _PLAIN_TOTAL_MARK)
              and _PLAIN_TOTAL.issuperset(words.split())):
            args["by"], changed = "none", True
        param = "period" if measure in STAT_DATED else None
    else:
        param = next((p for p in ("when", "period") if p in spec["schema"]), None)

    if (call.tool == "list_self_report_flags"
            and ((_EVERY_FLAG.search(words)
                  and _PLAIN_FLAG_LIST.issuperset(words.split()))
                 or (_REVIEWED_TOO.search(words)
                     and not _named(words, _LEFT_OUT)))
            and call.args.get("state") != "all"):
        args["state"], changed = "all", True

    # What is looked back over (flags, dated counts) has no future.
    if param == "period" and period in FUTURE_ONLY:
        period = None
    if (call.tool == "list_self_report_flags" and period == "today"
            and _named(words, _TO_READ_WORDS)):
        period = None
    # A bare "ngayon" is also just "now": it fills a gap, and replaces nothing.
    if (period == "today" and call.ok and param in call.args
            and _period_named(words.replace(" ngayon ", " | ")) is None):
        period = None

    if (param and period in spec["schema"][param]["enum"]
            and call.args.get(param) != period):
        args[param], changed = period, True

    if not changed:
        return call
    fixed = validate(call.tool, args)
    return fixed if fixed.ok else call


# Imperatives, not topics. "schedule" is absent on purpose — it appears in
# "what is my schedule today?", which is a question this assistant answers.
# "send" is deliberately absent. "Send me the list of children needing
# follow-up" is a request for information, and refusing it with "I can't
# change anything" is worse than the rare "send the report" this would catch.
_ACTION_VERBS = (
    "book", "cancel", "create", "add", "delete", "remove", "reset", "update",
    "edit", "assign", "reassign", "upload", "approve", "deactivate",
    "magdagdag", "magbook", "burahin", "palitan", "tanggalin", "idagdag",
    "change", "reschedule", "resched", "move", "terminate", "reopen", "transfer",
    "lipat", "ilipat", "kansela", "kanselahin",
)
# Said before the verb, and no part of it.
_POLITE = {"please", "pls", "plz", "kindly", "paki", "pa", "po", "mo", "nyo",
           "niyo", "ba", "bang", "naman", "pwede", "puwede", "hi", "hello",
           "ok", "okay", "i"}
# The verb after "i", "pa" or "paki", which may be joined to it.
_JOINED = ("paki", "pa", "i")
# These verbs also open a noun phrase ("transfer requests", "move in dates").
_NOUN_VERBS = ("change", "reschedule", "resched", "move", "terminate", "reopen",
               "transfer")
_NOUN_AFTER = {"of", "in", "requests", "history", "status", "dates", "list",
               "cases"}
# "Update me/us", or "update" on somebody: asking for news, unless a field of
# the record is named, which makes it an edit.
_FILLER = ("po", "naman", "nga", "please", "pls", "ko", "ako", "kami", "daw")
_NEWS_ON = ("on", "for", "of", "sa", "kay", "ni", "about", "regarding", "tungkol")
_FIELDS = ("address", "birthday", "birthdate", "contact", "number", "custodian",
           "section", "name", "spelling", "file")
_WHO_IS_FREE = re.compile(
    r" (?:who(?: is| s)? (?:free|available)|sino(?:ng)? (?:ang )?"
    r"(?:pwede|libre|bakante|available)|full) ")


# A question about room that follows "I need to book...". Not "in any slot",
# which says where to put the booking.
_ANY_ROOM = re.compile(
    r"(?<! in)(?<! into)(?<! sa) (?:any|are there|is there|which|what|may|meron)"
    r"(?: (?:ba|pa|bang|na|ng|open|free|available|vacant))*"
    r" (?:openings?|slots?|bakante|libre) ")


def after_politeness(parts, more=()):
    """`parts`, a question's words, from the first that is not politeness.
    `more` are a caller's own extra polite words (howto.for_action)."""
    while parts:
        if parts[:3] in (["i", "need", "to"], ["i", "want", "to"]):
            parts = parts[3:]
        elif parts[0] in ("can", "could", "will", "would") and parts[1:2] == ["you"]:
            parts = parts[2:]
        elif parts[0] in _POLITE or parts[0] in more:
            parts = parts[1:]
        else:
            break
    return parts


def _ordered(words):
    """Whether the question opens with an order to change something.

    Politeness is stepped over ("can you", "I need to"), and so is a Tagalog
    "i-", "pa" or "paki", apart or joined to its verb.
    """
    parts = after_politeness(words.split())
    if not parts:
        return False
    verb, rest = parts[0], parts[1:]
    if verb not in _ACTION_VERBS:
        verb = next((verb[len(p):] for p in _JOINED
                     if verb.startswith(p) and verb[len(p):] in _ACTION_VERBS), None)
    if verb is None:
        return False
    if verb in _NOUN_VERBS and _NOUN_AFTER.intersection(rest[:1]):
        return False
    if verb == "add" and rest[:1] == ["up"]:
        return False
    if verb == "update":
        rest = [w for w in rest if w not in _FILLER]
        if rest[:1] in (["me"], ["us"]):
            return False
        if rest[:1] and rest[0] in _NEWS_ON and not _named(words, _FIELDS):
            return False
    if verb in ("book", "magbook"):
        # "Pwede bang magbook bukas?" asks whether there is room; "pwede mo"
        # asks for it to be done.
        asks = (_named(words, ("pwede", "puwede"))
                and not _named(words, ("mo", "nyo", "niyo")))
        return not (asks or _WHO_IS_FREE.search(words) or _WHO_CAN.search(words))
    return True


def correct_action_request(question, call):
    """Answer "book Ana for Friday" with "I can't change anything".

    Measured: the model routes that to list_my_appointments 3 times out of 3,
    so a request to CREATE a booking was answered with a LIST of bookings.
    Guarding only answer_directly never fired, because the model had already
    picked a data tool.

    So this downgrades whatever was chosen, exactly as
    correct_obvious_misroute does for a staff question. The safety property is
    unchanged and is the reason both are allowed to exist: they can only make
    the assistant decline, never make it assert anything.

    `action_request` is server-side only: this constructs its ToolCall
    directly, so validate() never sees the value and the schema the model
    reads does not grow by it.
    """
    if not call.ok:
        return call
    words = _plain(question)
    # The model's free times change nothing, so a question about room keeps them.
    if call.tool == "find_availability" and (
            _ANY_ROOM.search(words) or _WHO_IS_FREE.search(words)
            or _WHO_CAN.search(words)):
        return call
    if _ordered(words):
        return ToolCall(tool="answer_directly",
                        args={"reason": "action_request"}, echo="")
    return call


# Openings and sign-offs, English and Tagalog.
_GREETING_WORDS = (
    "hello", "hi", "hey", "good", "morning", "afternoon", "evening",
    "thanks", "thank", "cheers", "bye", "goodbye", "ok", "okay", "noted",
    "salamat", "magandang", "kumusta", "kamusta", "paalam", "sige", "opo",
)


def correct_greeting(question, call):
    """Recover greeting_or_closing when the model left `reason` out.

    Measured: on "Good morning!" the model omits `reason` 2 times in 3. The
    argument is optional on purpose — requiring it turned a correct routing
    decision into a failed turn — so the reason has to be recoverable without
    the model, or the greeting reply is dead code most of the time and
    "salamat po" still gets a list of features.

    Short questions only: "Good morning, how many children do I have?" is a
    question with a greeting attached, not a greeting. Five words, because
    "Magandang umaga po sa inyo" is a greeting and nothing else.
    """
    if not call.ok or call.tool != "answer_directly":
        return call
    if call.args.get("reason") == "action_request":
        return call                       # already classified, and not a greeting
    if _asks_what_it_does(_plain(question)):
        return call                       # "Hi, what can you do?"
    words = _PUNCT.sub(" ", str(question or "").lower()).split()
    if words and len(words) <= 5 and words[0] in _GREETING_WORDS:
        return ToolCall(tool="answer_directly",
                        args={"reason": "greeting_or_closing"}, echo="")
    return call


# --- resolvers ------------------------------------------------------------
# Each takes (request, validated args) and returns a plain dict the frontend
# renders. The model never sees any of this — which is precisely why a
# hallucinated child name is impossible here: names come out of the database.
#
# Scope is taken from request.user through the same helper the rest of the app
# uses. No resolver reads scope from the model's arguments.

# Periods. Weeks, months and years are calendar-aligned; days are offsets.
# Rolling windows ("today through +7") do not survive `last_month`, and mixing
# the two would have "this week" and "this month" answering on different logic.
PERIODS = ("today", "yesterday", "tomorrow",
           "this_week", "last_week", "next_week",
           "this_month", "last_month",
           "this_year", "last_year")

# Appointments stop at the month. Measured: offering the year sent "what have
# I got this year?" to list_care_gaps 3 times out of 3, and no psychologist
# asks to see a year of appointments anyway — the value bought nothing and
# cost a misroute. Review questions about flags do reach a year, so the full
# vocabulary stays available there.
APPOINTMENT_PERIODS = tuple(p for p in PERIODS if not p.endswith("_year"))

# Periods that contain no past day. Everything else contains one — `today`
# included, because a session completed this morning belongs in the answer.
FUTURE_ONLY = {"tomorrow", "next_week"}

# How many sessions a single schedule answer lists. `total` carries the rest.
APPOINTMENT_PAGE = 25


def _week_start(day):
    """The Sunday on or before `day`.

    Sunday because Schedule.jsx builds its calendar with date-fns startOfWeek
    under the en-US locale, and the chatbot must agree with the screen the user
    is looking at. Python's weekday() is Monday=0..Sunday=6, so the number of
    days since Sunday is (weekday() + 1) % 7.
    """
    return day - timedelta(days=(day.weekday() + 1) % 7)


def _month_start(day):
    return day.replace(day=1)


def _next_month(first):
    return date(first.year + (first.month == 12),
                1 if first.month == 12 else first.month + 1, 1)


def _previous_month(first):
    return date(first.year - (first.month == 1),
                12 if first.month == 1 else first.month - 1, 1)


def period_range(period, today=None):
    """(start, end) for a period name. End is EXCLUSIVE.

    `today` is injectable so tests can pin a weekday instead of depending on
    the day the suite happens to run.
    """
    if today is None:
        from django.utils import timezone
        today = timezone.localdate()

    if period == "today":
        return today, today + timedelta(days=1)
    if period == "yesterday":
        return today - timedelta(days=1), today
    if period == "tomorrow":
        return today + timedelta(days=1), today + timedelta(days=2)

    week = _week_start(today)
    if period == "this_week":
        return week, week + timedelta(days=7)
    if period == "last_week":
        return week - timedelta(days=7), week
    if period == "next_week":
        return week + timedelta(days=7), week + timedelta(days=14)

    month = _month_start(today)
    if period == "this_month":
        return month, _next_month(month)
    if period == "last_month":
        return _previous_month(month), month

    if period == "this_year":
        return date(today.year, 1, 1), date(today.year + 1, 1, 1)
    if period == "last_year":
        return date(today.year - 1, 1, 1), date(today.year, 1, 1)

    raise KeyError(period)

# What each role can actually ask, in its own words. Built here rather than in
# the prompt because the model never sees it: role-awareness therefore costs
# nothing, and CHAT_SYSTEM stays byte-identical so the prefix cache stays warm.
_CAN_ASK = {
    "Psychologist": (
        "your schedule, numbers about your caseload — how many children, by "
        "case type, age or sex, new intakes or closures, your "
        "attendance and no-shows, how long your children waited for a "
        "first session, and how long pre-assessments took — children "
        "with a particular concern, a summary of one child, who needs "
        "follow-up, and which children have flagged something in their own "
        "words"),
    "Administrator": (
        "the agency's schedule, the agency's numbers — children by case type, "
        "age, sex or psychologist, new intakes, closures and why, "
        "attendance and no-shows, the wait for a first session, and time in "
        "pre-assessment — "
        "children with a particular concern, a summary of one child, who needs "
        "follow-up, and which children have flagged something in their own "
        "words"),
    "Staff": (
        "your children's schedule, the numbers for your records — children "
        "by case type, age, sex or psychologist, new intakes, closures "
        "and why, "
        "attendance and no-shows, the wait for a first session, and time in "
        "pre-assessment — "
        "children with a particular concern, a summary of one child, who "
        "needs follow-up, and which children have flagged something in their "
        "own words"),
    # The RACC Officer works every record, so the agency's schedule and the
    # numbers for every record; the same questions the others have.
    "Officer": (
        "the agency's schedule, the numbers for every record — children by "
        "case type, age, sex or psychologist, new intakes, closures "
        "and why, "
        "attendance and no-shows, the wait for a first session, and time in "
        "pre-assessment — "
        "children with a particular concern, a summary of one child, who "
        "needs follow-up, and which children have flagged something in their "
        "own words"),
}
# Deliberate else: a role with no entry above reads the psychologist's wording.
# What it may actually ask is the tools' own scoping, not this sentence.
_CAN_ASK_DEFAULT = _CAN_ASK["Psychologist"]

# Shown in the empty panel. Questions, not features — someone who arrives by
# clicking a button has typed nothing and needs a starting point, not a menu.
#
# Each is (label, tool, args): the panel runs it through /assistant/followup/,
# WITHOUT the model, so a starter answers in milliseconds, still answers when
# the model is stopped, and cannot be misrouted. The label is what the person
# sees as having asked. They are still ai_eval cases (CHAT_CASES) where the
# label is a question a person might type - a starter that routes wrong when
# typed is worse than no starter - and capability_examples() puts every one
# through the validator, so one the server would refuse cannot be offered.
_EXAMPLES = {
    "Psychologist": [("Who am I seeing today?", "list_my_appointments", {"when": "today"}),
                     ("How many children do I have?", "get_statistics", {}),
                     ("Who flagged something worrying?", "list_self_report_flags", {}),
                     ("Who needs follow-up?", "list_care_gaps", {})],
    # One statistics question per role that has the Agency Summary, taken
    # from what that screen answers.
    "Administrator": [("Who needs follow-up?", "list_care_gaps", {}),
                      ("Who flagged something worrying?", "list_self_report_flags", {}),
                      ("Active children by case type?", "get_statistics", {"by": "case_type"}),
                      ("What was scheduled last week?", "list_my_appointments",
                       {"when": "last_week"})],
    # "Tell me about a child by name" went: it is an instruction, not a
    # question, and typed as-is it names no child. The care-gap list is a social
    # worker's to-do list, so it leads.
    "Staff": [("What do I need to do?", "list_care_gaps", {}),
              ("Any children with anxiety?", "search_children_by_concern",
               {"concern": "anxiety"}),
              ("What's on this week?", "list_my_appointments", {"when": "this_week"}),
              ("Caseload per psychologist?", "get_statistics", {"by": "psychologist"})],
    # The RACC Officer: every label is a question already in ai_eval's
    # CHAT_CASES, and each tool answers the Officer over every record.
    "Officer": [("Who still needs a follow-up?", "list_care_gaps", {}),
                ("Which children have no psychologist?", "list_unassigned_children", {}),
                ("What's on this week?", "list_my_appointments", {"when": "this_week"}),
                ("Active children by case type?", "get_statistics", {"by": "case_type"})],
}

GREETING_REPLY = "Hello — what would you like to look up?"

ACTION_REPLY = (
    "I can look things up, but I can't change anything. Bookings, records and "
    "accounts are edited on their own screens.")


def capability_text(role):
    """One sentence naming what this role can ask. Public because the panel
    serves it too — there must not be a server answer and a frontend one."""
    return f"You can ask me about {_CAN_ASK.get(role, _CAN_ASK_DEFAULT)}."


def capability_examples(role):
    """[{label, tool, args}] for the empty panel, the args as the validator
    returns them (defaults filled), exactly what a chip sends back."""
    out = []
    # Deliberate default: a role with no entry gets the psychologist's starters;
    # each is still validated below.
    for label, tool, args in _EXAMPLES.get(role, _EXAMPLES["Psychologist"]):
        call = validate(tool, args)
        if not call.ok:             # a bad table entry is a bug, never a quiet gap
            raise ValueError(f"Starter question {label!r} is not a valid call: {call.error}")
        out.append({"label": label, "tool": tool, "args": call.args})
    return out


def _scope(request):
    return visible_children(request)


def _scope_appointments(request, qs):
    """(queryset, own) under the Dashboard's schedule rule: a psychologist
    sees their own calendar, a social worker their own children's sessions
    (24 Sep 2026 - each SW keeps their own records), an administrator the
    agency's. One copy, used by the schedule answer and by the attendance
    numbers, so the two cannot scope a session differently."""
    from accounts.models import Role
    from accounts.scoping import role_of
    role = role_of(request)
    if role == Role.PSYCHOLOGIST:
        return qs.filter(psychologist=request.user), True
    if role == Role.STAFF:
        # A social worker's own children, as on their Dashboard (24 Sep 2026).
        # A single comparison on purpose: a role that holds no records must
        # not be narrowed by this branch.
        return qs.filter(child__social_worker=request.user), True
    if role in capabilities.SEES_EVERY_RECORD:
        return qs, False
    # A role no branch names is answered nothing.
    return qs.none(), True


def _when(start):
    """"Wed 30 Sep, 2:00 PM" - the 12-hour clock, as every screen writes it."""
    from django.utils import timezone
    local = timezone.localtime(start)
    return f"{local:%a %d %b}, {clock(local)}"


def _resolve_appointments(request, args):
    """The schedule, scoped the way the Dashboard scopes it.

    A psychologist sees their own sessions, and a social worker the sessions
    of their own children. Administrators hold none, so they see the agency's
    — which is what the Dashboard's schedule strip already shows them, and
    what the panel's own suggested questions ask for:
    "What was scheduled last week?" is an administrator's example. Filtering
    every role by `psychologist=request.user` answered that example "Nothing
    recorded" for two roles out of three, while the screen behind the panel
    listed the day's sessions. A confident empty answer contradicting the
    screen is the worst failure this chatbot has.

    Paged like the flags, and for the same reason: a month across the agency
    runs to hundreds of rows, and a list cut short without saying so reads as
    the whole schedule. `total` always carries the real count.
    """
    from django.utils import timezone
    from scheduling.models import Appointment

    period = args["when"]
    start, end = period_range(period)

    # A period with no past day is a plan, so only what is still going to
    # happen belongs in it. Any other period has finished work in it, and
    # hiding that answers "what did I do this week" with silence. CANCELLED is
    # excluded either way: a cancelled appointment is not a session.
    statuses = ([Appointment.SCHEDULED] if period in FUTURE_ONLY
                else [Appointment.SCHEDULED, Appointment.COMPLETED,
                      Appointment.NO_SHOW])

    appts, own = _scope_appointments(request, Appointment.objects.filter(
        status__in=statuses, start__date__gte=start, start__date__lt=end))
    from scheduling import visibility
    appts = appts.select_related("child", "child__social_worker", "psychologist").order_by("start")

    total = appts.count()
    page = list(appts[:APPOINTMENT_PAGE])
    # A session kept from before a transfer names a child whose record the
    # psychologist can no longer open.
    openable = set(visible_children(request).filter(pk__in=[a.child_id for a in page])
                   .values_list("pk", flat=True))
    return {"kind": "appointments", "when": period,
            "scope": "own" if own else "agency", "total": total, "items": [
                # The calendar's rule (scheduling/visibility.py). A social
                # worker is only answered about their own children here.
                {"child": visibility.label(request.user, a.child),
                 "psychologist": display_name(a.psychologist),
                 "when": _when(a.start),
                 "purpose": a.get_purpose_display(),
                 "status": a.status,
                 "id": a.id,
                 # None where the row cannot link through.
                 "child_id": (a.child_id if a.child_id in openable
                              and visibility.shows_name(request.user, a.child) else None),
                 "start": timezone.localtime(a.start).isoformat()}
                for a in page]}


# --- statistics -------------------------------------------------------------
#
# Only numbers a screen already shows, counted the way that screen counts them,
# so the chatbot and the screen cannot disagree:
#
#   children by case type ............... the Dashboard's census
#   children by age group, sex, psychologist  the Agency Summary
#   intake and closures by month ............ the Dashboard's intake vs termination
#   closures by reason ...................... the Agency Summary
#   pending pre-assessments ................. the Dashboard
#   sessions and the no-show rate ........... the Agency Summary's attendance
#   the wait for a first session ............ the Agency Summary's wait card
#   time in pre-assessment .................. the Agency Summary's pre-assessment card
#
# A measure no screen has defined yet waits until one does, or the two will
# count it differently. The no-show rate waited for exactly that: its
# definition lives in clinical.reports.attendance, and the screen came first.

STAT_MEASURES = ("children", "intake", "closures", "pre_assessments", "sessions",
                 "first_session_wait", "pre_assessment_duration")
STAT_BREAKDOWNS = ("none", "case_type", "age_band", "sex",
                   "psychologist", "reason", "month", "status")
STAT_BY = {
    "children": {"none", "case_type", "age_band", "sex", "psychologist"},
    "intake": {"none", "month"},
    "closures": {"none", "reason", "month"},
    "pre_assessments": {"none"},
    # Attendance, by clinical.reports.attendance — the Agency Summary's card.
    # Deliberately no "by psychologist": a no-show is the child's absence, and
    # a table of no-show rates per psychologist reads as a scorecard of the
    # psychologists. That is a decision for the agency, not for a chatbot.
    "sessions": {"none", "status"},
    # By clinical.reports.first_session_wait — the Agency Summary's wait card.
    # No "by psychologist", for attendance's reason: a wait is the agency's.
    "first_session_wait": {"none"},
    # By clinical.reports.pre_assessment_duration, the Agency Summary's card.
    "pre_assessment_duration": {"none"},
}
# Events in time. Children and pending pre-assessments are counted as of today.
# A wait is dated by the day it ended: the child's first completed session.
# A pre-assessment's duration likewise, by the day it was completed.
STAT_DATED = {"intake", "closures", "sessions", "first_session_wait",
              "pre_assessment_duration"}

_BY_WORDS = {"case_type": "case type",
             "age_band": "age group", "sex": "sex", "psychologist": "psychologist",
             "reason": "reason", "month": "month", "status": "status"}
_MEASURE_WORDS = {"children": "children", "intake": "new intakes",
                  "closures": "case closures", "pre_assessments": "pending pre-assessments",
                  "sessions": "sessions",
                  "first_session_wait": "waits for a first session",
                  "pre_assessment_duration": "time in pre-assessment"}
# Not categories, so they sort last whatever their count.
_LEFTOVERS = {"Unspecified", "Unassigned"}

_DASHBOARD = {"label": "Dashboard", "path": "/"}
_SUMMARY = {"label": "Agency Summary", "path": "/reports/summary"}


def _stat_screen(measure, by, role):
    """The screen that shows this number, if the caller can open it."""
    summary = ((measure == "children" and by in ("age_band", "sex", "psychologist"))
               or (measure == "closures" and by == "reason")
               or measure in ("sessions", "first_session_wait", "pre_assessment_duration"))
    if not summary:
        return _DASHBOARD
    # The Agency Summary is Administrators and Staff only. A link somebody
    # cannot open is worse than no link.
    return _SUMMARY if role in capabilities.KEEPS_RECORDS else None


def _stat_subject(measure, status, by, span, total):
    """What the number counts — "active children, by case type". Built once
    here so the panel cannot word it differently; the headline is the total
    followed by this, and the panel shows the two apart for a plain total."""
    one = total == 1
    if measure == "children":
        head = {"active": f"active {'child' if one else 'children'}",
                "terminated": f"{'child' if one else 'children'} with a closed case",
                "any": f"{'child' if one else 'children'} on record"}[status]
    elif measure == "intake":
        head = f"new {'child' if one else 'children'} added"
    elif measure == "closures":
        head = f"{'case' if one else 'cases'} closed"
    elif measure == "sessions":
        head = "session" if one else "sessions"
    elif measure == "first_session_wait":
        head = f"{'child' if one else 'children'} seen for a first session"
    elif measure == "pre_assessment_duration":
        head = f"pre-assessment{'' if one else 's'} completed"
    else:
        head = f"pending pre-assessment{'' if one else 's'}"
    if measure in STAT_DATED:
        # `span` is the window actually counted, never the one asked for: a
        # by-month answer with no period counts six months, and saying "all
        # time" over it would state a number for a window it did not count.
        head += span
    if by != "none":
        head += f", by {_BY_WORDS[by]}"
    return head


def _sorted_rows(counts, order=None):
    """Rows in a stated order, or most first with the leftovers last."""
    if order is not None:
        rows = [(label, counts.get(label, 0)) for label in order]
        rows += [(label, n) for label, n in counts.items() if label not in order and n]
    else:
        rows = sorted(counts.items(),
                      key=lambda kv: (kv[0] in _LEFTOVERS, -kv[1], kv[0]))
    return [{"label": label, "count": n} for label, n in rows]


def _child_rows(children, by, today):
    """Children counted by one attribute, each the way its screen counts it."""
    from clinical.reports import AGE_BANDS, UNSPECIFIED_AGE, age_band

    counts, order = {}, None
    for c in children:
        if by == "case_type":                      # Dashboard census
            label = c.case_type or "Unspecified"
        elif by == "age_band":                     # Agency Summary, shared rule
            label = age_band(c.birth_date, today)
        elif by == "sex":                          # Agency Summary
            label = c.gender if c.gender in ("Male", "Female") else "Unspecified"
        else:                                      # psychologist — Agency Summary
            label = display_name(c.assigned_psychologist) or "Unassigned"
        counts[label] = counts.get(label, 0) + 1

    # The official form's order for age, and every band shown even at zero,
    # because the form shows them all. Stages and sexes likewise.
    if by == "age_band":
        order = [label for label, _, _ in AGE_BANDS] + (
            [UNSPECIFIED_AGE] if counts.get(UNSPECIFIED_AGE) else [])
    elif by == "sex":
        order = ["Male", "Female"] + (["Unspecified"] if counts.get("Unspecified") else [])
    return _sorted_rows(counts, order)


def _month_rows(dates, start, end, today):
    """Month by month, oldest first, zero months included — a month with no
    intakes is part of the answer. Never past the current month."""
    from clinical.reports import bucket
    stop = min(end, _next_month(_month_start(today)))
    counts = {}
    for d in dates:
        key = bucket(d, "monthly")
        counts[key] = counts.get(key, 0) + 1
    rows, m = [], _month_start(start)
    while m < stop:
        rows.append({"label": m.strftime("%b %Y"),
                     "count": counts.get(bucket(m, "monthly"), 0)})
        m = _next_month(m)
    return rows


def _resolve_statistics(request, args):
    """Counts and breakdowns, scoped exactly as the screens scope them.

    Replaces count_my_children, which is `measure=children` here with its
    defaults filled in. A breakdown a measure does not have, or a period on
    something counted as of today, is answered with the total and a note —
    never refused, because the routing was right and the question deserves
    its number.
    """
    from django.utils import timezone
    from accounts.models import Role
    from accounts.scoping import role_of, scope_to_visible
    from children.models import Child, TerminationRecord
    from clinical.models import PreAssessment

    measure, status = args.get("measure", "children"), args.get("status", "active")
    by, period = args.get("by", "none"), args.get("period")
    today = timezone.localdate()
    notes = []

    if by not in STAT_BY[measure]:
        notes.append(f"{_MEASURE_WORDS[measure].capitalize()} can't be broken down "
                     f"by {_BY_WORDS[by]} yet, so this is the total.")
        by = "none"
    if period and measure not in STAT_DATED:
        notes.append("Counted as of today — a period doesn't apply. For children "
                     "added in a period, ask about new intakes.")
        period = None
    start = end = None
    if period:
        start, end = period_range(period, today)
    elif by == "month":
        # No period asked for: the last six months, as the Dashboard shows.
        start = _month_start(today)
        for _ in range(5):
            start = _previous_month(start)
        end = _next_month(_month_start(today))

    # `median` is (days, what) for a measure the question asks about in days.
    rows, median = [], None
    if measure == "children":
        qs = scope_to_visible(Child.objects.all(), request, path=None)
        if status == "active":
            qs = qs.filter(status=Child.ACTIVE)
        elif status == "terminated":
            qs = qs.exclude(status=Child.ACTIVE)
        if by == "psychologist":
            qs = qs.select_related("assigned_psychologist")
        children = list(qs)
        total = len(children)
        if by != "none":
            rows = _child_rows(children, by, today)
    elif measure == "intake":
        qs = scope_to_visible(Child.objects.all(), request, path=None)
        if start:
            qs = qs.filter(created_at__date__gte=start, created_at__date__lt=end)
        dates = [timezone.localtime(c.created_at).date() for c in qs.only("created_at")]
        total = len(dates)
        if by == "month":
            rows = _month_rows(dates, start, end, today)
    elif measure == "closures":
        qs = scope_to_visible(TerminationRecord.objects.all(), request)
        if start:
            qs = qs.filter(date__gte=start, date__lt=end)
        closures = list(qs.only("date", "reason_category"))
        total = len(closures)
        if by == "reason":                         # Agency Summary
            counts = {}
            for t in closures:
                counts[t.reason_category] = counts.get(t.reason_category, 0) + 1
            rows = _sorted_rows(counts)
        elif by == "month":
            rows = _month_rows([t.date for t in closures], start, end, today)
    elif measure == "sessions":                    # Agency Summary's attendance card
        from clinical.reports import attendance
        from scheduling.models import Appointment
        qs, _own = _scope_appointments(request, Appointment.objects.only("status", "start"))
        if start:
            qs = qs.filter(start__date__gte=start, start__date__lt=end)
        att = attendance(qs, timezone.now())
        total = att["sessions"]
        if by == "status":
            rows = [{"label": label, "count": att[key]} for label, key in (
                ("Completed", "completed"), ("No-show", "no_show"),
                ("Not yet recorded", "unrecorded"), ("Upcoming", "upcoming"))
                if att[key] or key in ("completed", "no_show")]
        notes.insert(0, _attendance_note(att))
    elif measure == "first_session_wait":          # Agency Summary's wait card
        from clinical.reports import first_session_wait
        wait = first_session_wait(scope_to_visible(Child.objects.all(), request, path=None),
                                  today, start, end)
        total = wait["seen"]
        notes.insert(0, _wait_note(wait, dated=start is not None))
        median = (wait["median_days"], "median wait for a first session")
    elif measure == "pre_assessment_duration":     # Agency Summary's pre-assessment card
        from clinical.reports import pre_assessment_duration
        dur = pre_assessment_duration(scope_to_visible(PreAssessment.objects.all(), request),
                                      start, end)
        total = dur["completed"]
        notes.insert(0, _duration_note(dur, dated=start is not None))
        median = (dur["median_days"], "median time in pre-assessment")
    else:                                          # pending pre-assessments — Dashboard
        # Children, by the census's rule: not started, in progress or
        # re-assessing, over the asker's own active children.
        from clinical.reports import count_pre_assessments_not_finished
        total = count_pre_assessments_not_finished(
            scope_to_visible(Child.objects.all(), request, path=None), request)

    if period:
        span = " " + period.replace("_", " ")
    elif start:
        span = " in the last six months"
    else:
        span = ", all time"
    screen = _stat_screen(measure, by, role_of(request))
    if screen is _SUMMARY and role_of(request) == Role.STAFF:
        # A social worker is answered over their own records, and the Agency
        # Summary counts the whole agency (the owner's choice, 24 Sep 2026).
        # The link stays - the breakdown is on that screen - but a number
        # that disagrees with the screen it links to, unexplained, reads as
        # a wrong answer.
        notes.append("These are your own records. The Agency Summary counts the "
                     "whole agency, so its figures can be larger.")
    subject = _stat_subject(measure, status, by, span, total)
    # The figure the question asked for, when it is not the count: "how long
    # do children wait?" is answered in days. `total` stays the number of
    # children or pre-assessments behind it, so an answer about nobody still
    # reads as empty.
    figure = None
    if median and median[0] is not None:
        figure = {"value": _days(median[0]), "label": median[1] + span}
    return {"kind": "breakdown", "measure": measure, "by": by,
            "status": status if measure == "children" else None,
            "period": period, "total": total, "rows": rows,
            "subject": subject, "title": f"{total} {subject}",
            "note": " ".join(notes), "figure": figure, "screen": screen}


def _attendance_note(att):
    """The rate, and what it leaves out — said every time, because a rate whose
    denominator nobody can see invites the wrong reading."""
    parts = []
    if att["took_place"]:
        parts.append(f"No-show rate {att['no_show_rate']}% — {att['no_show']} of the "
                     f"{att['took_place']} sessions that took place.")
    else:
        parts.append("No session in this period has taken place yet, so there is "
                     "no no-show rate.")
    if att["unrecorded"]:
        parts.append(f"{att['unrecorded']} past "
                     f"{'session has' if att['unrecorded'] == 1 else 'sessions have'} "
                     "not been recorded yet and "
                     f"{'is' if att['unrecorded'] == 1 else 'are'} left out of the rate.")
    if att["cancelled"]:
        parts.append(f"{att['cancelled']} cancelled, not counted.")
    return " ".join(parts)


def _days(n):
    return f"{n} {'day' if n == 1 else 'days'}"


def _wait_note(wait, dated):
    """Who the median is about and who it leaves out — said every time, for
    the reason the no-show rate states its denominator."""
    seen = wait["seen"]
    if seen:
        parts = [f"{seen} {'child' if seen == 1 else 'children'} seen, counted from the "
                 "day the record was created to the first completed session. "
                 f"Longest wait {_days(wait['longest_days'])}."]
    elif dated:
        parts = ["No child had a first completed session in this period, so there "
                 "is no wait to measure."]
    else:
        parts = ["No child has had a completed session yet, so there is no wait "
                 "to measure."]
    if wait["waiting"]:
        n = wait["waiting"]
        parts.append(f"{n} active {'child is' if n == 1 else 'children are'} still "
                     f"waiting, the longest for {_days(wait['longest_waiting_days'])} "
                     "so far — not in the median.")
    if wait["before_record"]:
        n = wait["before_record"]
        parts.append(f"{n} not counted: the first session is dated before the "
                     f"record was created.")
    return " ".join(parts)


def _duration_note(dur, dated):
    """What the median counts and what it leaves out, as the wait's note does."""
    n = dur["completed"]
    if n:
        parts = [f"{n} {'pre-assessment' if n == 1 else 'pre-assessments'} completed, "
                 "counted from the start date to the day it was completed. "
                 f"Longest {_days(dur['longest_days'])}."]
    elif dated:
        parts = ["No pre-assessment was completed in this period, so there is no "
                 "time to measure."]
    else:
        parts = ["No pre-assessment has been completed yet, so there is no time "
                 "to measure."]
    if dur["open"]:
        parts.append(f"{dur['open']} still open — not counted until completed.")
    if dur["no_completion_date"]:
        parts.append(f"{dur['no_completion_date']} completed with no completion date "
                     "recorded — not counted.")
    if dur["completed_before_start"]:
        k = dur["completed_before_start"]
        parts.append(f"{k} marked completed before {'its' if k == 1 else 'their'} start "
                     "date — not counted.")
    return " ".join(parts)


def _stats_echo(a):
    """Built from the arguments alone, like every echo — it cannot see the
    caller, so it never says "your"."""
    measure = a.get("measure", "children")
    what = (f"{a.get('status', 'active')} children" if measure == "children"
            else _MEASURE_WORDS[measure])
    if a.get("period"):
        what += " " + a["period"].replace("_", " ")
    if a.get("by", "none") != "none":
        what += f" by {_BY_WORDS[a['by']]}"
    return f"Looking up: {what}"


def _singular(word):
    """"emotions" -> "emotion", "difficulties" -> "difficulty".

    icontains only looks one way: a record reading "expressing emotion" does
    not contain "emotions", so the plural the user typed has to be reduced
    before it is matched. Observed live on exactly that question.
    """
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith("ss") and len(word) > 4:
        return word[:-1]
    return word


def _stem_ing(word):
    """"sleeping" -> "sleep".

    icontains only matches a shorter needle in a longer record, so the record
    "Sleep disturbance" does not contain "sleeping". Measured: "Who has trouble
    sleeping?" returned nothing 3 times out of 3 for exactly that reason, which
    is the confident-empty answer this search already exists to prevent.
    """
    if word.endswith("ing") and len(word) > 5:
        return word[:-3]
    return word


# Function words long enough to survive the length filter and carry no
# clinical meaning. "with" is the one that was measured doing damage: it is a
# substring of "Withdrawal from peers", so "struggling with emotions" listed 10
# of 34 children whose actual concern was withdrawal — a confident, specific,
# wrong answer. Anything added here must be a word no concern is ever recorded
# as; "sleep" and "school" are not stopwords however common they look.
_CONCERN_STOPWORDS = {
    "with", "that", "this", "these", "those", "they", "them", "their",
    "there", "here", "have", "having", "been", "being", "from", "about",
    "what", "when", "which", "whom", "does", "doing", "will", "would",
    "could", "should", "than", "then", "also", "very", "much", "more",
    "most", "just", "like", "into", "onto", "upon", "your", "yours",
    "kung", "para", "yung", "iyong", "nila", "siya", "ang", "mga", "nang",
}


def _search_words(term):
    """Words worth matching on, singular and un-inflected forms included.

    Short words are dropped: "of" and "the" appear inside so many records that
    matching them would return the whole caseload as a false hit. Length alone
    is not enough — see _CONCERN_STOPWORDS.
    """
    words = {w for w in re.findall(r"[\w']+", term.lower())
             if len(w) >= 4 and w not in _CONCERN_STOPWORDS}
    return sorted(words | {_singular(w) for w in words}
                  | {_stem_ing(w) for w in words})


# Articles and honorifics that arrive attached to a name: "si Maria",
# "kay Ana po". They are not part of anybody's name.
_NAME_NOISE = {"si", "ni", "kay", "kina", "sina", "po", "ho", "ang", "yung",
               "iyong", "mr", "ms", "mrs", "sir", "maam", "ma"}


def _name_words(term):
    """Words from a name worth matching on.

    _search_words is not reusable here: it drops anything under four
    characters, which discards "Ana", "Jun" and "Lito" — exactly the names
    people are most likely to type on their own.
    """
    words = {w for w in re.findall(r"[\w']+", str(term or "").lower())
             if len(w) >= 2}
    return sorted(words - _NAME_NOISE)


# How many problem descriptions a child's row carries, and how many recorded
# concerns are offered as chips when a search finds nothing.
MATCHED_PROBLEMS = 3
AVAILABLE_CONCERNS = 12


def _resolve_concern(request, args):
    """Match on shared words, not on the whole phrase.

    Measured against live data: the model says "school refusal"; this agency
    records "School attendance difficulty". An exact substring search connects
    those never — it returned zero for the English term as readily as for the
    Tagalog one, and a confident empty answer is the worst kind.

    Matching any significant word bridges the two vocabularies. When nothing
    matches at all, the recorded concerns are returned instead, so a dead end
    becomes something the user can act on — which is also what catches a
    Tagalog phrase the model did not translate.
    """
    from django.db.models import Q
    from clinical.models import ProblemEntry

    term = args["concern"]
    open_problems = (ProblemEntry.objects
                     .filter(child__in=_scope(request), resolved=False)
                     .select_related("child"))

    hits = []
    query = Q()
    for word in _search_words(term):
        query |= Q(description__icontains=word) | Q(category__icontains=word)
    if query:
        hits = list(open_problems.filter(query).order_by("identified_on", "id"))

    # The matched problem is carried beside each name: a list of names alone
    # cannot be acted on, and "Separation anxiety" is what the reader wanted to
    # confirm. Problems are not an opinion record - ProblemEntryViewSet has
    # hides_history = False and the child's page shows them whoever logged them
    # - so the carry-history control has nothing to hide here. Scope is the
    # `child__in=_scope(request)` above, as for every tool. Case notes
    # (remarks) are what that control covers, and none is read here.
    found = {}
    for p in hits:
        entry = found.setdefault(p.child_id, {"id": p.child_id, "name": p.child.fullname,
                                              "problems": []})
        if (p.description and p.description not in entry["problems"]
                and len(entry["problems"]) < MATCHED_PROBLEMS):
            entry["problems"].append(p.description)
    items = sorted(found.values(), key=lambda i: (i["name"].casefold(), i["id"]))

    out = {"kind": "children", "concern": term, "items": items}
    if not items:
        out["available"] = sorted(
            {p.description for p in open_problems if p.description})[:AVAILABLE_CONCERNS]
    return out


def _child_ref(child):
    from scheduling.visibility import case_ref
    return case_ref(child)


def _record_link(child_id):
    return {"label": "Open record", "path": f"/report/child/{child_id}"}


def _resolve_summary(request, args):
    """"Tell me about <child>": the facts the brief panel opens with
    (assistant/brief_facts.py - the same dict, under the same scope and the
    same carry-history rules, with the record's social worker's next steps),
    the latest case notes, and a link to the record.

    `child_id` is a chip's: it names the child outright, so two children with
    one name are not "several" and a chip needs no name. It is looked up in the
    asker's scope like the name is, so a number that is not theirs is "none".
    """
    from assistant.brief_facts import brief_facts
    from assistant.redact import fold
    from assistant.views import _brief_only_author, _role

    child_id = args.get("child_id")
    if child_id is not None:
        matches = list(_scope(request).filter(pk=child_id)[:1])
        if not matches:
            return {"kind": "summary", "match": "none", "name": ""}
    else:
        # Names are compared as the masker compares them (case and accents
        # folded), here rather than in the query: a name typed without its
        # enye must still find the child.
        #
        # First, a name that is EXACTLY one child's recorded name means that
        # child, even when it also sits inside another record - "Maria Santos"
        # inside "Maria Santos-Cruz". Without this, choosing a name from the
        # "which one?" list asked the same question again. Two children
        # recorded under the identical name still come back as "several": a
        # name cannot tell them apart, and guessing between them would be worse
        # (the chips tell them apart by number).
        #
        # Then whole words: a record holding every word asked for. One that
        # lacks a word ("Maria Reyes" for "Maria Santos", "Ana" inside
        # "Mariana") is only a guess: it is offered ("near"), never answered
        # about as if it were the child named.
        asked = fold(args["name"])[0].strip()
        words = set(_name_words(asked))
        # "Kay" typed with a capital is a first name, not the particle.
        if re.search(r"\bK(?:ay|AY)\b", args["name"]):
            words.add("kay")
        if not words:
            return {"kind": "summary", "match": "none", "name": args["name"]}
        # The middle name is matched too: the full name holds only its initial.
        records = [(c, fold(c.fullname)[0], fold(c.middle_name)[0])
                   for c in _scope(request)]
        exact = [c for c, name, _ in records if name == asked]
        # Where the record has a middle name, an initial typed must begin one
        # of its words; where it has none, an initial says nothing.
        initials = [w for w in re.findall(r"[\w']+", asked) if len(w) == 1]

        # An initial where the first name goes ("K. Ulep") is checked even so.
        # A "c" with no full stop is the texting spelling of "si".
        first = re.match(r"(?!c(?![\w'.]))(\w)(?![\w'])", asked)

        def holds(name, middle):
            said = re.findall(r"[\w']+", f"{name} {middle}")
            if first and not any(w.startswith(first[1]) for w in said):
                return False
            return words <= set(said) and (not middle or all(
                any(w.startswith(i) for w in said) for i in initials))

        matches = exact if len(exact) == 1 else [
            c for c, name, middle in records if holds(name, middle)]
        near = not matches
        if near:
            matches = [c for c, name, _ in records if any(w in name for w in words)]
        if not matches:
            return {"kind": "summary", "match": "none", "name": args["name"]}
        matches = matches[:6]
        if near or len(matches) > 1:
            several = {"kind": "summary", "match": "several", "name": args["name"],
                       "items": [{"id": c.id, "name": c.fullname, "ref": _child_ref(c)}
                                 for c in matches]}
            if near:
                several["near"] = True
            return several

    child = matches[0]
    remarks = child.remarks.select_related("author")
    only = _brief_only_author(child, request.user, _role(request))
    if only is not None:
        remarks = remarks.filter(author=only)
    return {"kind": "summary", "match": "one", "child": {
        "id": child.id, "name": child.fullname, "status": child.status,
        "ref": _child_ref(child),
        "psychologist": display_name(child.assigned_psychologist) or None},
        "facts": brief_facts(request, child),
        "link": _record_link(child.id),
        "remarks": [{"date": str(r.date), "text": r.text} for r in remarks[:5]]}


# How many children one care-gap answer lists. The ISA's list covers the whole
# agency, and a long list cut short without saying so reads as the whole list;
# `total` and `gap_total` always carry the real counts.
CARE_GAP_CHILDREN = 15


def _resolve_care_gaps(request, args):
    """The care gaps for the caller, by role: `clinical.care_gaps.alerts_for`,
    which is the same call the Dashboard's care-gap card makes, so the chatbot
    can never disagree with the card the user is looking at.

    Grouped by child, because "what do I need to do?" is answered one child at
    a time: the children are in order of their most urgent gap, and a child's
    gaps are in the card's own order. `message` is carried through rather than
    `type`: the type is a slug ("consent_missing") that means nothing to a
    psychologist, while the message is the sentence the screen already shows
    them. `child_id` is there so the panel can link the row, and the panel
    sends each gap where the Dashboard's card sends it (config/careGaps.js).

    `child_id` is a chip's (see validate): the same answer for that one child
    in the asker's scope, empty when it is not theirs.

    A social worker's answer carries its own empty sentence, as
    `_resolve_unassigned_children` does: "Nobody is overdue" is not what their
    rules check.
    """
    from accounts.models import Role
    from accounts.scoping import role_of
    from clinical.care_gaps import alerts_for

    scope = _scope(request)
    if args.get("child_id") is not None:
        scope = scope.filter(pk=args["child_id"])
    alerts = alerts_for(request, scope)

    by_child = {}
    for a in alerts:         # already most urgent first, so a child's first gap ranks it
        key = a.get("child_id") or a.get("child_name") or a.get("child")
        entry = by_child.setdefault(key, {
            "child_id": a.get("child_id"),
            "child": a.get("child_name") or a.get("child"), "gaps": []})
        entry["gaps"].append({"type": a.get("type"), "message": a.get("message"),
                              "severity": a.get("severity")})
    groups = list(by_child.values())
    out = {"kind": "care_gaps", "total": len(groups), "gap_total": len(alerts),
           "groups": groups[:CARE_GAP_CHILDREN]}
    if role_of(request) == Role.STAFF:
        out["empty"] = "Nothing outstanding in your records."
    elif role_of(request) == Role.OFFICER:
        # The Officer is answered over every record, so "your records" would
        # be wrong for them.
        out["empty"] = "Nothing outstanding in any record."
    return out


# How many flags a single answer shows. The rest are counted, never silently
# dropped.
FLAG_PAGE = 20

# Role names as the model may say them, mapped to what the database stores.
_COUNTABLE_ROLES = {"psychologist": "Psychologist", "staff": "Staff",
                    "administrator": "Administrator"}


# Booking looks forward. "Who was free last week" is not a question anyone
# asks, and a past window cannot be booked — the serializer refuses a start in
# the past — so offering one produces a slot that can only be declined.
BOOKING_PERIODS = ("today", "tomorrow", "this_week", "next_week")


def _resolve_availability(request, args):
    """Which psychologists can take a child, and when.

    Staff and administrators see everyone, because staff are the ones who
    book. A psychologist sees their own, matching the calendar they manage.

    The windows come from scheduling.availability — the same function behind
    the booking screen's slot hints — so the assistant can never offer a slot
    the booking endpoint would then refuse.
    """
    from accounts.models import Role
    from assistant.views import _role
    from django.contrib.auth import get_user_model
    from scheduling import availability     # the module, so a test can patch it

    start, end = period_range(args["when"])
    people = get_user_model().objects.filter(
        role__role_name=Role.PSYCHOLOGIST, status="active")
    role = _role(request)
    if role == Role.PSYCHOLOGIST:
        people = people.filter(pk=request.user.pk)
    elif role in capabilities.EVERY_ROLE:
        pass  # every active psychologist
    else:
        people = people.none()

    items = []
    for person in people.order_by("last_name", "first_name"):
        for window in availability.free_windows(person, start, end):
            items.append({
                "psychologist": display_name(person),
                "email": person.email,
                **window,
            })
    return {"kind": "availability", "when": args["when"], "total": len(items),
            "items": items[:25]}


def _resolve_count_people(request, args):
    """How many colleagues, by role.

    This is the question the assistant used to refuse. "How many psychologists
    are in the system?" came back "40 active children" in the browser, and the
    fix was a guard forcing it into a refusal — the right call for a missing
    tool, and the wrong one once the tool exists.

    Not scoped by caller: headcount is not case data, and refusing a
    psychologist the number of psychologists would be privacy theatre. Active
    accounts only, which is how the Users screen counts.
    """
    from django.contrib.auth import get_user_model

    role = args.get("role", "anyone")
    qs = get_user_model().objects.filter(status="active")
    if role != "anyone":
        qs = qs.filter(role__role_name=_COUNTABLE_ROLES[role])
    return {"kind": "people_count", "role": role, "count": qs.count()}


def _resolve_unassigned_children(request, args):
    """Children with no psychologist — a gap somebody has to close.

    Runs through _scope like everything else, which means a psychologist gets
    an empty list: their scope is children assigned to them, so an unassigned
    child cannot be in it. Empty is the honest answer, and the alternative
    would hand them the agency's whole caseload.
    """
    from accounts.models import Role
    from accounts.scoping import role_of
    from children.models import Child

    qs = (_scope(request)
          .filter(assigned_psychologist__isnull=True, status=Child.ACTIVE)
          .order_by("fullname"))
    # Carries its own empty sentence. This reuses the `children` kind for the
    # list itself, and that renderer's own "no open concern matches that
    # wording" is about a different question entirely — seen in the browser
    # answering "which children have no psychologist?" with it.
    #
    # And the sentence is about what was searched. It said "Every active child
    # has a psychologist assigned" to everyone, which for a psychologist - who
    # can never have an unassigned child in view - was a claim about the
    # agency made from a query that could not see it.
    role = role_of(request)
    if role == Role.PSYCHOLOGIST:
        empty = ("You see only the children assigned to you, so none of them is "
                 "unassigned. The ISA assigns new children.")
    elif role == Role.STAFF:
        empty = "Every active child in your records has a psychologist assigned."
    elif role in capabilities.SEES_EVERY_RECORD:
        empty = "Every active child has a psychologist assigned."
    else:
        empty = ""      # a role no branch names gets no claim about the agency
    return {"kind": "children", "concern": "no assigned psychologist",
            "empty": empty, "total": qs.count(),
            "items": [{"id": c.id, "name": c.fullname} for c in qs[:40]]}


def _resolve_self_report_flags(request, args):
    """Children who said something worth reading, in their own words.

    Self-reports are exempt from the carry-history control: a child's own
    words are not a previous psychologist's opinions, so no author filter
    applies here. Scope still does, through the same helper as every other
    tool.

    The answer text is included because the child report screen already shows
    these expanded above the case notes, and a flag without the words is not
    something anyone can act on.
    """
    from django.utils import timezone
    from clinical.models import SelfReportFlag

    state = args.get("state", "unreviewed")
    qs = (SelfReportFlag.objects
          .filter(child__in=_scope(request))
          .select_related("child"))
    if state != "all":
        qs = qs.filter(reviewed_at__isnull=True)

    period = args.get("period")
    if period:
        start, end = period_range(period)
        qs = qs.filter(created_at__date__gte=start, created_at__date__lt=end)

    # The count comes back with the rows. Twenty of a hundred and sixty, shown
    # without saying so, reads as "twenty children flagged something" — and
    # these are children reporting distress, so a reader who believes they
    # have seen the whole list has been misled about the thing that matters
    # most here. The panel says how many were not shown.
    total = qs.count()
    return {"kind": "self_report_flags", "state": state, "total": total, "items": [
        {"child_id": f.child_id, "child": f.child.fullname,
         "question": f.question, "answer": f.answer,
         "date": str(timezone.localtime(f.created_at).date()),
         "reviewed": f.reviewed_at is not None}
        for f in qs[:FLAG_PAGE]]}


def _resolve_direct(request, args):
    from assistant.views import _role          # local: avoids a cycle

    reason = args.get("reason", "unsupported")
    if reason == "greeting_or_closing":
        text = GREETING_REPLY
    elif reason == "action_request":
        text = ACTION_REPLY
    else:
        text = capability_text(_role(request))
    return {"kind": "message", "reason": reason, "text": text}


def _flags_echo(args):
    state = "all" if args.get("state") == "all" else "unreviewed"
    period = args.get("period")
    when = period.replace("_", " ") if period else "any time"
    return f"Looking up: {state} flagged self-reports, {when}"


REGISTRY = {
    "list_my_appointments": {
        "description": (
            # The past half of this was missing. The enum grew to cover
            # yesterday and last week while the description still described
            # only what was coming, so "What did I do last week?" went to
            # list_care_gaps 3 times out of 3 — the tool could answer it and
            # never said so.
            "The signed-in user's own schedule AND their session history: "
            "appointments, sessions and visits — who they ARE SEEING on a "
            "coming day, and what they ALREADY DID on a past one. Use for any "
            "question about the calendar, the schedule, or work already done "
            "in a period. Do NOT use this to search for children."),
        "schema": {"when": {"enum": list(APPOINTMENT_PERIODS), "required": True}},
        # Not "your": the echo sees only the arguments, and an administrator
        # asking this is looking at the agency's calendar, not their own.
        "echo": lambda a: f"Looking up: appointments {a['when'].replace('_', ' ')}",
        "resolve": _resolve_appointments,
    },
    "get_statistics": {
        # Replaces count_my_children, which is measure=children here, in the
        # same position in the tools array.
        #
        # Deliberately no "use for questions starting 'how many'". That phrase
        # in count_my_children's description is what answered "how many
        # psychologists are in the system?" with a child count. What this
        # counts is named by its subject, children and cases, not by the shape
        # of the question.
        "description": (
            "Numbers about children and cases: the count of children, and how "
            "they break down by case type, age group, sex or the "
            "psychologist they are assigned to; new intakes and case closures "
            "in a period, and closures by reason; pre-assessments still "
            "pending; attendance — sessions held, no-shows and the no-show "
            "rate in a period; how long children wait for a first session; "
            "how long pre-assessments take from start to completion. Use for a "
            "count of children or cases, for attendance, waiting times or "
            "pre-assessment times, or for breaking them down by a category or "
            "by month."),
        "schema": {
            "measure": {"enum": list(STAT_MEASURES), "required": False,
                        "default": "children"},
            "status": {"enum": ["active", "terminated", "any"], "required": False,
                       "default": "active"},
            "by": {"enum": list(STAT_BREAKDOWNS), "required": False,
                   "default": "none"},
            "period": {"enum": list(PERIODS), "required": False},
        },
        "echo": _stats_echo,
        "resolve": _resolve_statistics,
    },
    "search_children_by_concern": {
        "description": (
            # An example here becomes an argument: adding 'trouble sleeping'
            # made the model pass it verbatim, and "sleeping" does not match
            # the recorded "Sleep disturbance" — 3 empty answers out of 3. Any
            # example added here has to exist in the agency's own vocabulary.
            "Find children whose presenting concern or problem matches a "
            "description, for example 'school refusal', 'anxiety', "
            "'withdrawal', 'struggling with emotions'. "
            "This is the tool for ANY question about what children are "
            "struggling with, however it is worded. "
            "Always pass the concern the user named."),
        "schema": {"concern": {"required": True}},
        "echo": lambda a: f"Looking up: children with '{a['concern']}'",
        "resolve": _resolve_concern,
    },
    "get_child_summary": {
        "description": (
            "The case summary for ONE named child. Use whenever the user names "
            "a specific child and wants their history, rundown or summary."),
        # `child_id` is a chip's, never the model's: internal entries are not in
        # the tools array and are dropped from a typed question's arguments (see
        # validate). It means no description change, and a chip needs no name.
        "schema": {"name": {"required": True, "unless": "child_id"},
                   "child_id": {"type": "int", "required": False, "internal": True}},
        "echo": lambda a: (f"Looking up: {a['name']}" if a.get("name")
                           else "Looking up: the child you chose"),
        "resolve": _resolve_summary,
    },
    "list_care_gaps": {
        "description": (
            # The second sentence is new (Oct 2026): what is LEFT TO DO on a
            # user's cases is this tool's answer too - the Dashboard's list of
            # gaps is exactly that. English only, and no "not for": a Tagalog
            # example attracts by shape and a negation is dropped by the router.
            "Children with overdue follow-ups, missing pre-assessments or "
            "missing reports, and what is left to do on the signed-in user's "
            "cases. Use for 'who needs follow-up', 'who is overdue', 'what do "
            "I need to do', 'what is left to do on my cases'."),
        "schema": {"child_id": {"type": "int", "required": False, "internal": True}},
        "echo": lambda a: "Looking up: children needing follow-up",
        "resolve": _resolve_care_gaps,
    },
    "find_availability": {
        "description": (
            # The distinction that matters is booked versus bookable.
            # list_my_appointments answers what is already ON the calendar;
            # this answers what is still OPEN on it.
            "FREE slots that can still be BOOKED — which psychologists have "
            "room to take a child, and when. Use for 'who is free', 'who is "
            "available', 'when can we book'. Do NOT use for what is already "
            "scheduled; list_my_appointments answers that."),
        "schema": {"when": {"enum": list(BOOKING_PERIODS), "required": True}},
        "echo": lambda a: f"Looking up: free slots {a['when'].replace('_', ' ')}",
        "resolve": _resolve_availability,
    },
    "count_people": {
        "description": (
            "How many PEOPLE WHO WORK HERE — psychologists, staff, "
            "administrators, user accounts. Use for 'how many psychologists', "
            "'ilan ang staff', 'how many users are in the system'. This "
            "counts colleagues, never children."),
        "schema": {"role": {"enum": ["psychologist", "staff", "administrator",
                                     "anyone"], "required": True}},
        "echo": lambda a: (f"Looking up: how many {a['role']}s"
                           if a["role"] != "anyone"
                           else "Looking up: how many people work here"),
        "resolve": _resolve_count_people,
    },
    "list_unassigned_children": {
        "description": (
            # No Tagalog example here, deliberately. 'sino ang walang
            # psychologist' pulled "sino ang mga bata na ayaw pumasok sa
            # eskwela" — a concern question — into this tool 3 times out of 3,
            # because the model matched the shape of the phrase rather than its
            # subject. CHAT_SYSTEM carries the Tagalog framing for every tool;
            # a niche tool does not need its own.
            "Children who have NO PSYCHOLOGIST ASSIGNED to them — an "
            "assignment gap, not a clinical concern. Use only for 'who is "
            "unassigned' or 'which children have no psychologist yet'. For "
            "what a child is struggling with, use "
            "search_children_by_concern."),
        "schema": {},
        "echo": lambda a: "Looking up: children with no psychologist",
        "resolve": _resolve_unassigned_children,
    },
    "list_self_report_flags": {
        "description": (
            # Purely positive, and it names no clinical vocabulary at all.
            # A "Do NOT use for anxiety, emotions, sleep" clause was measured
            # WORSE: the router reads the keywords and drops the negation, so
            # listing what this tool is not for is how it got picked for
            # "struggling with emotions" 3 times in 3.
            "Children flagged from a survey THE CHILD FILLED IN THEMSELVES. "
            "Use only when the question asks what has been 'flagged', or what "
            "children have said or written about themselves in their own "
            "words."),
        "schema": {
            "state": {"enum": ["unreviewed", "all"], "required": False},
            "period": {"enum": list(PERIODS), "required": False},
        },
        "echo": _flags_echo,
        "resolve": _resolve_self_report_flags,
    },
    "answer_directly": {
        "description": (
            # It used to claim "how many psychologists, staff or users" as
            # well — written before count_people existed, and never removed
            # when that tool took the question over. Two descriptions claiming
            # one question is a routing coin-toss, and the tools array is read
            # as one prompt.
            "Use when NO other tool fits: greetings, thanks, sign-offs, general "
            "knowledge, questions about what words mean, questions about the "
            "system itself, or anything not about this user's schedule, "
            "children or caseload."),
        # `reason` is telemetry, not logic — the response is the same fixed
        # copy either way. Requiring it turned the one case in 28 where the
        # model omitted it into a failed turn, so it defaults instead.
        "schema": {"reason": {"enum": ["greeting_or_closing", "general_knowledge",
                                       "unsupported"],
                              "required": False}},
        "echo": lambda a: "",
        "resolve": _resolve_direct,
    },
}


# --- follow-ups -------------------------------------------------------------
#
# Refinements of an answer, offered as ready-made calls the panel runs WITHOUT
# the model: "By sex?", "This week?", a name from a "which one?" list. They
# cannot misroute because nothing routes them, and they answer in milliseconds
# rather than seconds.
#
# They are not a new trust boundary. The model's output was always untrusted
# input to validate(); a call the panel sends goes through the same validator,
# and every resolver takes scope from request.user, never from arguments — so a
# forged chip reaches nothing a perfectly behaved model could not.

FOLLOWUP_LIMIT = 4

# Periods one step either side, for the schedule and availability answers.
_NEAR_WHEN = {
    "today": ("tomorrow", "this_week"), "tomorrow": ("today", "this_week"),
    "yesterday": ("today", "last_week"), "this_week": ("last_week", "next_week"),
    "last_week": ("this_week", "last_month"), "next_week": ("this_week",),
    "this_month": ("last_month", "this_week"), "last_month": ("this_month",),
}
_NEAR_BOOKING = {"today": ("tomorrow", "this_week"), "tomorrow": ("this_week", "next_week"),
                 "this_week": ("next_week",), "next_week": ("this_week",)}
_PERIOD_CHIP = {p: p.replace("_", " ").capitalize() + "?" for p in PERIODS}
_BY_CHIP = {"case_type": "By case type?", "age_band": "By age group?", "sex": "By sex?",
            "psychologist": "By psychologist?",
            "reason": "By reason?", "month": "Month by month?", "status": "By status?"}
# Most asked-for first: the NACC form's own breakdowns, then caseload.
_BY_ORDER = ("case_type", "age_band", "sex", "psychologist",
             "reason", "month", "status")


def _followup_statistics(args, result, role):
    from accounts.models import Role
    measure, by = result["measure"], result["by"]
    for b in _BY_ORDER:
        # A psychologist's "by psychologist" is one row with their own name.
        if (b in STAT_BY[measure] and b != by
                and not (b == "psychologist" and role == Role.PSYCHOLOGIST)):
            yield _BY_CHIP[b], {**args, "by": b}
    if measure in STAT_DATED:
        for p in ("this_month", "this_year", "last_year"):
            if p != result["period"]:
                yield _PERIOD_CHIP[p], {**args, "period": p}


def _followup_appointments(args, result, role):
    for p in _NEAR_WHEN.get(args["when"], ()):
        yield _PERIOD_CHIP[p], {"when": p}


def _followup_availability(args, result, role):
    for p in _NEAR_BOOKING.get(args["when"], ()):
        yield _PERIOD_CHIP[p], {"when": p}


def _followup_flags(args, result, role):
    if args.get("state", "unreviewed") != "all":
        yield "Include reviewed ones?", {**args, "state": "all"}
    for p in ("this_month", "this_year"):
        if p != args.get("period"):
            yield _PERIOD_CHIP[p], {**args, "period": p}


def _followup_summary(args, result, role):
    # "Several children match — which one?" becomes a choice, not a retype. A
    # chip carries the child's NUMBER (the server's own argument, see validate):
    # two children recorded under one name are both offered, told apart by case
    # number, and a chip never has to put a name through a lookup again.
    if result.get("match") == "several":
        names = [item["name"] for item in result["items"]]
        for item in result["items"]:
            label = (item["name"] if names.count(item["name"]) == 1
                     else f"{item['name']} ({item['ref']})")
            yield label, {"child_id": item["id"]}


def _followup_concern(args, result, role):
    # A search that found nothing lists what the agency does record; each is a
    # chip that searches for exactly that, with no model to translate it.
    if result.get("kind") == "children" and not result.get("items"):
        for term in result.get("available") or []:
            yield term, {"concern": term}


def _no_followups(args, result, role):
    return ()


_FOLLOWUPS = {
    "get_statistics": _followup_statistics,
    "list_my_appointments": _followup_appointments,
    "find_availability": _followup_availability,
    "list_self_report_flags": _followup_flags,
    "get_child_summary": _followup_summary,
    "search_children_by_concern": _followup_concern,
    # Starter questions and "Ask about this child" run these without the model;
    # nothing is offered after them.
    "list_care_gaps": _no_followups,
    "list_unassigned_children": _no_followups,
}
# The only tools the follow-up endpoint will run: the ones chips come from, and
# the ones the starter questions are made of.
FOLLOWUP_TOOLS = frozenset(_FOLLOWUPS)

# Most chips an answer offers. A choice between children and the recorded
# concerns are lists to pick from, so they run longer than a refinement.
_FOLLOWUP_LIMITS = {"get_child_summary": 6, "search_children_by_concern": AVAILABLE_CONCERNS}


def followups(call, result, role):
    """Refinements of this answer as [{label, tool, args}], ready to send back.

    Each offer is put through validate() before it is made, so a chip can never
    produce a call the server would refuse — and the args sent back are the
    validated ones, defaults and all.
    """
    make = _FOLLOWUPS.get(call.tool)
    if not call.ok or make is None or result.get("kind") == "message":
        return []
    limit = _FOLLOWUP_LIMITS.get(call.tool, FOLLOWUP_LIMIT)
    out = []
    for label, raw in make(call.args, result, role):
        offer = validate(call.tool, raw, allow_internal=True)
        if offer.ok:
            out.append({"label": label, "tool": call.tool, "args": offer.args})
        if len(out) == limit:
            break
    return out


def args_used(call, result):
    """The arguments the answer was really built from. Statistics falls back to
    the total when asked for a breakdown or period it does not have."""
    if result.get("kind") != "breakdown":
        return call.args
    args = {**call.args, "by": result["by"]}
    if not result["period"]:
        args.pop("period", None)
    return args


_PAST_PERIODS = tuple(p for p in PERIODS if p not in FUTURE_ONLY)
_PERIOD_LABEL = {p: p.replace("_", " ").capitalize() for p in PERIODS}
_BY_LABEL = {b: f"By {word}" for b, word in _BY_WORDS.items()}


def _filter(param, label, current, values, names, blank=None):
    """One select. `blank` labels the value-null option, which means "leave the
    argument out"; a value already chosen but not listed is kept selectable."""
    if current and current not in values:
        values = (*values, current)
    options = [{"value": None, "label": blank}] if blank else []
    options += [{"value": v, "label": names[v]} for v in values]
    return {"param": param, "label": label, "value": current, "options": options}


def filters(call, role):
    """Which arguments of this answer the screen can change in place: enum
    arguments of the follow-up tools only, never free text or internal ones.
    `call.args` must be the arguments the answer used (args_used)."""
    from accounts.models import Role

    args = call.args
    if not call.ok or call.tool not in FOLLOWUP_TOOLS:
        return []
    out = []
    if call.tool in ("list_my_appointments", "find_availability"):
        values = REGISTRY[call.tool]["schema"]["when"]["enum"]
        out.append(_filter("when", "When", args["when"], tuple(values), _PERIOD_LABEL))
    elif call.tool == "list_self_report_flags":
        state = args.get("state")
        out.append(_filter("state", "Show", "all" if state == "all" else None, ("all",),
                           {"all": "Including reviewed"}, blank="Not yet reviewed"))
        out.append(_filter("period", "Period", args.get("period"), _PAST_PERIODS,
                           _PERIOD_LABEL, blank="Any time"))
    elif call.tool == "get_statistics":
        measure = args.get("measure", "children")
        by = args.get("by", "none")
        breakdowns = tuple(b for b in _BY_ORDER if b in STAT_BY[measure]
                           # One row with their own name.
                           and not (b == "psychologist" and role == Role.PSYCHOLOGIST))
        out.append(_filter("by", "Break down by", None if by == "none" else by,
                           breakdowns, _BY_LABEL, blank="Total only"))
        if measure in STAT_DATED:
            # Only sessions can be counted ahead of time.
            periods = PERIODS if measure == "sessions" else _PAST_PERIODS
            out.append(_filter("period", "Period", args.get("period"), periods,
                               _PERIOD_LABEL,
                               blank="Last six months" if by == "month" else "All time"))
    return [f for f in out if len(f["options"]) > 1]


def result_size(result):
    """How much a lookup found. One definition, used by the chat log and by
    ai_eval, so "answered with nothing" means the same thing in both.

    None when the reply was not a lookup at all: a greeting or a refusal has
    no size, and counting it as 0 would file every "salamat po" under the
    empty answers.

    A found child is ONE answer, not zero. The summary has no `items` when it
    finds exactly one, and an item count read "Tell me about Maria" — answered
    in full — as found nothing.
    """
    kind = result.get("kind")
    if kind == "message":
        return None
    if kind == "summary":
        match = result.get("match")
        if match == "one":
            return 1
        return len(result.get("items", [])) if match == "several" else 0
    # Counts are the answer themselves; paged lists carry their real total.
    for key in ("count", "total"):
        if key in result:
            return result[key]
    return len(result.get("items", []))


def ollama_payload():
    """The tools array for /api/chat, derived from REGISTRY.

    Built rather than hand-written so a tool cannot be added to one and
    forgotten in the other.
    """
    out = []
    for name, spec in REGISTRY.items():
        props, required = {}, []
        for param, meta in spec["schema"].items():
            if meta.get("internal"):
                continue                      # the server's own: the model never reads it
            prop = {"type": "string"}
            if "enum" in meta:
                prop["enum"] = meta["enum"]
            props[param] = prop
            if meta.get("required"):
                required.append(param)
        out.append({"type": "function", "function": {
            "name": name, "description": spec["description"],
            "parameters": {"type": "object", "properties": props,
                           "required": required}}})
    return out
