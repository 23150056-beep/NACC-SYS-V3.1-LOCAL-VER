"""'Did you mean' for a question the assistant could not answer.

The typed words are only scored against a fixed list of ready questions. A
label always comes from that list, never from what was typed, and choosing one
runs no model (/followup/, or a how-to topic).
"""
import re

from accounts.models import Role

from . import howto, tools

PSYCH = Role.PSYCHOLOGIST
EVERYONE = (howto.EVERYONE,)
KEEPERS = (howto.KEEPERS,)
LIMIT = 3

# Words of the agency's own work; one must match. "today", "who" and "how many"
# are not in any of these: they only break ties.
_SESSIONS = (r"sessions?|appointments?|calendar|seeing|booked|naka ?book|sesyon|"
             r"iskedyul|schedule(?:d)?|meetings? with")
_CHILDREN = r"child(?:ren)?|kids?|bata|caseload|cases?|kaso"


# A count is only offered to somebody counting children or cases: a sentence
# about a child ("how many times was the child hit") must never be met with one.
_COUNT = (r"(?:how many|ilang?|count|total|number of)(?: (?:of|my|the|active|ang|mga|na))* "
          rf"(?:{_CHILDREN})|(?:{_CHILDREN}) count|caseload")
_ASKING_WHO = r"child(?:ren)?|kids?|bata|who|any|sino(?:ng)?"
# A question about how to do something gets the how-to first.
_HOW_TO = re.compile(r"^ (?:(?:hi|hello|po) )*(?:how (?:do|can|should|to)|where|paano|pano|saan) ")


def _tool(label, roles, words, tool, args=None, extra="", need=""):
    """`words` offers it; `need`, where given, must also be there."""
    return {"label": label, "roles": roles, "tool": tool, "args": args or {},
            "words": words, "extra": extra, "need": need}


def _topic(topic_id, words, never=""):
    return {"howto": topic_id, "label": howto.BY_ID[topic_id]["title"],
            "roles": howto.BY_ID[topic_id]["roles"], "words": words, "extra": "",
            "never": never}


def _when(label, when, roles, extra):
    return _tool(label, roles, _SESSIONS, "list_my_appointments", {"when": when}, extra)


_ENTRIES = [
    _when("Who am I seeing today?", "today", (PSYCH,), r"today|ngayon|mamaya"),
    _when("What's on today?", "today", KEEPERS, r"today|ngayon|mamaya"),
    _when("What's on tomorrow?", "tomorrow", EVERYONE, r"tomorrow|bukas"),
    _when("What's on this week?", "this_week", EVERYONE, r"week|linggo"),
    _when("What was scheduled last week?", "last_week", EVERYONE,
          r"last week|nakaraang linggo"),
    _tool("Who needs follow-up?", EVERYONE,
          r"follow ?ups?|overdue|gaps?|to do|gagawin|kulang|left to do|natitira|pending",
          "list_care_gaps"),
    _tool("Who flagged something worrying?", EVERYONE,
          r"flag(?:s|ged)?|worrying|self ?reports?|nakakabahala|sumbong",
          "list_self_report_flags"),
    _tool("How many children do I have?", (PSYCH, "HOLDS_RECORDS"), _COUNT, "get_statistics"),
    _tool("How many active children?", ("SEES_EVERY_RECORD",), _COUNT, "get_statistics"),
    _tool("Active children by case type?", EVERYONE,
          r"case ?types?|uri ng (?:kaso|case)",
          "get_statistics", {"by": "case_type"}),
    _tool("Which children have no psychologist?", KEEPERS,
          r"unassigned|no psychologist|walang psychologist|without (?:a )?psychologist",
          "list_unassigned_children"),
    _tool("Who is free this week?", KEEPERS,
          r"free|available|availability|slots?|bakante|libre",
          "find_availability", {"when": "this_week"},
          need=r"who|sino(?:ng)?|may|meron|when|psychologists?|slots?|sessions?|"
               r"appointments?|book(?:ing)?"),
    _tool("Caseload per psychologist?", KEEPERS,
          r"caseload|per psychologist|bawat psychologist",
          "get_statistics", {"by": "psychologist"}),
] + [
    _tool(f"Any children with {concern}?", EVERYONE,
          "|".join(re.escape(w) for w in said),
          "search_children_by_concern", {"concern": concern}, need=_ASKING_WHO)
    for concern, said in tools._CONCERNS.items()
] + [
    _topic("add_child", r"add (?:child|record|bata)|register|intake|new record"),
    _topic("add_referral", r"referrals?"),
    _topic("ask_psychologist", r"assign(?:ment)?|psychologist to"),
    _topic("answer_request", r"accept|decline|requests?"),
    _topic("book_session", r"book(?:ing)?|mag ?book"),
    _topic("move_session", r"reschedule|cancel|postpone"),
    _topic("mark_session", r"no ?shows?|attendance|held|missed"),
    _topic("post_availability", r"availability|available hours"),
    _topic("record_leave", r"leave|day off"),
    _topic("pre_assessment", r"pre ?assessments?"),
    _topic("upload_report", r"reports?|upload"),
    _topic("write_remark", r"remarks?|progress note"),
    _topic("qr_survey", r"surveys?|qr"),
    _topic("close_case", r"close|terminate|isara"),
    _topic("reopen_case", r"reopen|closed case"),
    _topic("transfer_records", r"transfer"),
    _topic("move_caseload", r"caseload"),
    _topic("remove_duplicate", r"duplicates?"),
    _topic("verify_psychologist", r"verify|verification"),
    _topic("invite_user", r"invite"),
    _topic("temp_password", r"temporary password"),
    _topic("deactivate_account", r"deactivate|archive account"),
    _topic("password", r"password", never=r"wifi|wi fi"),
    _topic("print_record", r"print(?:ing)?"),
]
for _e in _ENTRIES:
    for _key in ("words", "extra", "need", "never"):
        _e[_key] = re.compile(rf" (?:{_e[_key]})(?= )") if _e.get(_key) else None


def _offer(e):
    if "howto" in e:
        return {"label": e["label"], "howto": e["howto"]}
    return {"label": e["label"], "tool": e["tool"], "args": dict(e["args"])}


def suggestions(question, role):
    """At most three ready questions close to these words; none if nothing is."""
    words = tools._plain(question)
    if tools._ASKS_ELSEWHERE.search(words) or tools._asks_what_it_does(words):
        return []
    how_first = bool(_HOW_TO.search(words))
    scored = []
    for order, e in enumerate(_ENTRIES):
        if role not in howto.roles_of(e["roles"]):
            continue
        hits = e["words"].findall(words)
        if not hits or (e["need"] and not e["need"].search(words)) \
                or (e["never"] and e["never"].search(words)):
            continue
        # Longer matches are more specific; the period settles between twins.
        score = sum(len(h.split()) for h in hits) * 2
        if e["extra"] and e["extra"].search(words):
            score += 1
        scored.append((not (how_first and "howto" in e), -score, order, e))
    return [_offer(s[-1]) for s in sorted(scored, key=lambda s: s[:-1])[:LIMIT]]
