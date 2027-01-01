"""Answers to "how do I ...": fixed steps, no model, no records.

The screens these describe are the authority. LABELS lists every button or
screen name quoted as **x** with the frontend file that draws it, and
test_howto.py reads those files, so a renamed button fails there.

recognise() is strict on purpose: a fixed opening and then nothing but the
topic's own action. Anything else in the question sends it to the model.
"""
import re

from accounts import capabilities
from accounts.models import Role

from . import tools

HOWTO_MODEL = "how-to (no model)"
ACTION_LEAD = "I can't change a record, but here is how."

ADMIN = Role.ADMINISTRATOR
OFFICER = Role.OFFICER
PSYCH = Role.PSYCHOLOGIST
STAFF = Role.STAFF
# A topic's `roles` names roles and capability lists; roles_of() reads them
# when asked, never at import.
EVERYONE = "EVERY_ROLE"
KEEPERS = "KEEPS_RECORDS"

# Label -> the file, or files, under frontend/src that draw it.
LABELS = {
    "Records": "config/nav.js",
    "Calendar & booking": "config/nav.js",
    "Results & Reports": "config/nav.js",
    "Progress Monitoring": "config/nav.js",
    "Pre-Assessment": "config/nav.js",
    "User Management": "config/nav.js",
    "Dashboard": "config/nav.js",
    "Add record": "pages/Children.jsx",
    "Save Record": "pages/children/ChildForm.jsx",
    "Add case referral": "pages/Report.jsx",
    "Upload the file": "components/UploadDrawer.jsx",
    "Type the details": "components/UploadDrawer.jsx",
    "File the referral": "components/UploadDrawer.jsx",
    "Edit": "pages/children/ChildDrawer.jsx",
    "Assignment": "pages/children/ChildForm.jsx",
    "Waiting for your answer": "components/AssignmentRequests.jsx",
    "Accept": "components/AssignmentRequests.jsx",
    "Decline": "components/AssignmentRequests.jsx",
    "Book appointment": "pages/schedule/ScheduleToolbar.jsx",
    "Reschedule": "pages/schedule/AppointmentCard.jsx",
    "Cancel": "pages/schedule/AppointmentCard.jsx",
    "Completed": "pages/schedule/AppointmentCard.jsx",
    "No-show": "pages/schedule/AppointmentCard.jsx",
    "To mark": "pages/Schedule.jsx",
    "Held": "pages/schedule/ToMarkTab.jsx",
    "Missed": "pages/schedule/ToMarkTab.jsx",
    "Availability": "pages/Schedule.jsx",
    "Add availability": "pages/schedule/AvailabilityPanel.jsx",
    "Save Availability": "pages/schedule/AvailabilityForm.jsx",
    "Away & leave": "pages/schedule/AvailabilityPanel.jsx",
    "Record leave": "pages/schedule/AvailabilityPanel.jsx",
    "Record it": "pages/schedule/LeaveForm.jsx",
    "Resume": "pages/PreAssessment.jsx",
    "Mark as completed": "pages/PreAssessment.jsx",
    "Upload report": "pages/Report.jsx",
    "Upload": "components/UploadDrawer.jsx",
    "Add remark": "pages/Monitoring.jsx",
    "Open full record": "pages/children/ChildDrawer.jsx",
    "Child's voice": "pages/ChildProgressReport.jsx",
    "New QR Survey": "pages/ChildProgressReport.jsx",
    "Show QR": "pages/ChildProgressReport.jsx",
    "Print": "pages/ChildProgressReport.jsx",
    "Terminate Case": "pages/children/ChildDrawer.jsx",
    "Terminate": "pages/children/ChildDrawer.jsx",
    "Archived": "pages/Children.jsx",
    "Reopen Case": "pages/children/ChildDrawer.jsx",
    "Transfer records": ("pages/dashboard/ConsoleActions.jsx",
                         "pages/dashboard/CaseworkDesk.jsx"),
    "Move a psychologist's children": ("pages/dashboard/ConsoleActions.jsx",
                                       "pages/dashboard/CaseworkDesk.jsx"),
    "Remove duplicate record…": "pages/children/ChildDrawer.jsx",
    "Remove the record": "pages/children/RemoveDuplicateDialog.jsx",
    "Mark as verified": "pages/Users.jsx",
    "Invite someone": "pages/Users.jsx",
    "Send invitation": "pages/Users.jsx",
    "Issue temporary password": "pages/Users.jsx",
    "Deactivate account": "pages/Users.jsx",
    "Deactivate": "pages/Users.jsx",
    "Change password": "components/AppHeader.jsx",
}


def _link(label, to, child_to=None, child_label=None):
    """`child_label` is the button's words on a child's own page."""
    return {"label": label, "to": to, "child_to": child_to, "child_label": child_label}


def _t(id, group, title, roles, steps, link=None, note=""):
    return {"id": id, "group": group, "title": title, "roles": roles,
            "steps": steps, "link": link, "note": note}


# `steps`, `link` and `note` may be a dict by role where the screens differ.
TOPICS = (
    _t("add_child", "Records", "Add a child", (KEEPERS,),
       ("Open **Records** and press **Add record**.",
        "Fill in the four steps of the form.",
        "Press **Save Record**."),
       _link("Open the new record form", "/children?openCreate=1")),
    _t("add_referral", "Records", "Add a case referral", (KEEPERS,),
       ("Open **Results & Reports** and press **Add case referral**.",
        "Pick the child, then choose **Upload the file** or **Type the details**.",
        "Press **Upload** or **File the referral**."),
       _link("Add a referral", "/reports?upload=1", "/reports?upload=1&child={child}", "Add a referral for this child")),
    _t("ask_psychologist", "Records", "Ask a psychologist", (KEEPERS,),
       ("Open **Records**, open the child and press **Edit**.",
        "On the **Assignment** step, pick a psychologist and press **Save Record**.",
        "The child joins their records once they accept."),
       _link("Open Records", "/children", "/children?edit={child}", "Edit this record")),
    _t("answer_request", "Records", "Answer a request", (PSYCH,),
       ("Open **Records** and look under **Waiting for your answer**.",
        "Press **Accept**, or press **Decline** and give a reason."),
       _link("Open Records", "/children")),
    _t("book_session", "Sessions and surveys", "Book a session", (EVERYONE,),
       ("Open **Calendar & booking** and press **Book appointment**.",
        "Pick the child, the psychologist, the day and a time.",
        "Save the booking."),
       _link("Open the booking form", "/schedule?book=1",
             "/schedule?book=1&child={child}", "Book for this child"),
       "The child needs a case referral on file before a session can be booked."),
    _t("move_session", "Sessions and surveys", "Move or cancel a session", (EVERYONE,),
       ("Open **Calendar & booking** and press the session.",
        "Press **Reschedule** to move it, or **Cancel** to cancel it."),
       _link("Open the calendar", "/schedule"),
       {OFFICER: "You can cancel only a session that is still scheduled.",
        STAFF: "You can cancel only a session that is still scheduled."}),
    _t("mark_session", "Sessions and surveys", "Mark a session held or missed",
       ("WRITES_CLINICAL",),
       {PSYCH: ("Open **Calendar & booking** and choose the **To mark** tab.",
                "Press **Held** or **Missed** beside the session."),
        ADMIN: ("Open **Calendar & booking** and press the session.",
                "Press **Completed** or **No-show**.")},
       {PSYCH: _link("Open To mark", "/schedule?panel=mark"),
        ADMIN: _link("Open the calendar", "/schedule")}),
    _t("post_availability", "Sessions and surveys", "Post availability", ("MANAGES_AVAILABILITY",),
       ("Open **Calendar & booking** and choose the **Availability** tab.",
        "Press **Add availability**.",
        "Set the days, the times and the sessions a day, then press **Save Availability**."),
       _link("Add availability", "/schedule?availability=1")),
    _t("record_leave", "Sessions and surveys", "Record leave", ("MANAGES_AVAILABILITY",),
       {PSYCH: ("Open **Calendar & booking** and choose the **Availability** tab.",
                "Press **Away & leave**, then **Record leave**.",
                "Set the dates and press **Record it**."),
        ADMIN: ("Open **Calendar & booking** and choose the **Availability** tab.",
                "Open the psychologist and press **Record leave**.",
                "Set the dates and press **Record it**.")},
       _link("Open availability", "/schedule?panel=availability")),
    _t("pre_assessment", "Reports and cases", "Do a pre-assessment", (PSYCH,),
       ("Open **Pre-Assessment** and pick the child, or press **Resume**.",
        "Go through the six steps.",
        "On the last step press **Mark as completed**."),
       _link("Open Pre-Assessment", "/pre-assessment")),
    _t("upload_report", "Reports and cases", "Upload a report", (PSYCH,),
       ("Open **Results & Reports** and press **Upload report**.",
        "Pick the child and your Word or PDF file.",
        "Press **Upload**."),
       _link("Upload a report", "/reports?upload=1", "/reports?upload=1&child={child}", "Upload a report for this child")),
    _t("write_remark", "Reports and cases", "Write a remark", (PSYCH,),
       ("Open **Progress Monitoring** and press **Add remark** on the child's row.",
        "Type the remark and press **Add remark**."),
       _link("Open Progress Monitoring", "/monitoring", "/report/child/{child}", "Open this child's page")),
    _t("qr_survey", "Sessions and surveys", "Start a QR survey", (EVERYONE,),
       ("Open **Records**, open the child and press **Open full record**.",
        "Choose the **Child's voice** tab and press **New QR Survey**.",
        "Let the child scan the code. **Show QR** brings it back."),
       _link("Open Records", "/children", "/report/child/{child}?tab=voice", "Open this child's survey tab")),
    _t("close_case", "Reports and cases", "Close a case", ("OVERSEES_CASEWORK", PSYCH),
       ("Open **Records**, open the child and press **Terminate Case**.",
        "Pick the reasons, say where the child goes, and press **Terminate**."),
       _link("Open Records", "/children"),
       {PSYCH: "A psychological report must be on file first."}),
    _t("reopen_case", "Reports and cases", "Reopen a case", (KEEPERS,),
       ("Open **Records** and choose the **Archived** tab.",
        "Open the child and press **Reopen Case**."),
       _link("Open closed records", "/children?status=inactive")),
    _t("transfer_records", "Staff and caseloads", "Transfer records", ("OVERSEES_CASEWORK",),
       ("On the **Dashboard**, press **Transfer records**.",
        "Pick who to move from and to, and tick the records.",
        "Press the move button and confirm."),
       _link("Transfer records", "/?do=transfer")),
    _t("move_caseload", "Staff and caseloads", "Move a psychologist's children",
       ("OVERSEES_CASEWORK",),
       ("On the **Dashboard**, press **Move a psychologist's children**.",
        "Pick the two psychologists and the children, then send the request.",
        "Each child moves only when the new psychologist accepts."),
       _link("Move children", "/?do=caseload")),
    _t("remove_duplicate", "Records", "Remove a duplicate record", ("OVERSEES_CASEWORK",),
       ("Open **Records** and open the record made by mistake.",
        "Press **Remove duplicate record…**.",
        "Type its case number and press **Remove the record**."),
       _link("Open Records", "/children"),
       "Only a record holding nothing but what adding it makes can be removed."),
    _t("verify_psychologist", "Accounts", "Verify a psychologist", (ADMIN,),
       ("Open **User Management** and open the psychologist's account.",
        "Press **Mark as verified**."),
       _link("Show who needs verifying", "/users?tile=verify")),
    _t("invite_user", "Accounts", "Invite someone", (ADMIN,),
       ("Open **User Management** and press **Invite someone**.",
        "Enter their Gmail address, name and role.",
        "Press **Send invitation**."),
       _link("Invite someone", "/users?new=1")),
    _t("temp_password", "Accounts", "Issue a temporary password", (ADMIN,),
       ("Open **User Management** and open the account's menu.",
        "Press **Issue temporary password**."),
       _link("Open User Management", "/users"),
       "Only for an account that has a password."),
    _t("deactivate_account", "Accounts", "Deactivate an account", (ADMIN,),
       ("Open **User Management** and open the account's menu.",
        "Press **Deactivate account**, then **Deactivate**."),
       _link("Open User Management", "/users")),
    _t("password", "Accounts", "Make or change your password", (EVERYONE,),
       ("Press your picture in the top bar, then **Change password**.",
        "Follow the steps in the box that opens."),
       _link("Open password settings", "/profile?tab=notifications&password=1")),
    _t("print_record", "Records", "Print a record", (EVERYONE,),
       ("Open **Records**, open the child and press **Open full record**.",
        "Press **Print**."),
       _link("Open Records", "/children", "/report/child/{child}",
             "Open this child's page")),
)
BY_ID = {t["id"]: t for t in TOPICS}


def _for(value, role):
    return value.get(role, "") if isinstance(value, dict) and "to" not in value else value


def roles_of(spec):
    roles = set()
    for item in spec:
        roles.update(getattr(capabilities, item) if item.isupper() else (item,))
    return roles


def topic_for(topic_id, role):
    """The topic as this role sees it, or None if this role cannot do it."""
    t = BY_ID[topic_id]
    if role not in roles_of(t["roles"]):
        return None
    return {"id": t["id"], "title": t["title"], "steps": list(_for(t["steps"], role)),
            "note": _for(t["note"], role), "link": _for(t["link"], role) or None}


def browse(role):
    """The topics this role can do, by group, in table order."""
    groups = {}
    for t in TOPICS:
        topic = topic_for(t["id"], role)
        if topic:
            groups.setdefault(t["group"], []).append(topic)
    return [{"group": g, "topics": topics} for g, topics in groups.items()]


_DOERS = {STAFF: "the social worker", PSYCH: "a psychologist",
          OFFICER: "the RACC Officer", ADMIN: "the ISA"}


def _who(roles):
    names = [name for role, name in _DOERS.items() if role in roles]
    joined = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"
    return f"{joined[0].upper()}{joined[1:]} does this."


# --- matching ---------------------------------------------------------------

# Words that change nothing about which action is asked. Whose account or
# password ("someone", "niya") is not one of them.
_FILLER = frozenset((
    "a an the my our new this that another s ang ng sa yung ung yong mga isang "
    "bagong ko namin natin po ba naman lang ako akong tayo tayong mo please pls "
    "thanks thank salamat").split())

# A suffix that says which child, and no more: "for a child", "sa bata".
_CH = r"(?: (?:(?:for|to|of|on|with|para) )?(?:child|kid|bata))?"
_PRE = r"(?:(?:child|kid|bata) )?"
_ADD = (r"(?:add|create|register|encode|make|mag add|magadd|i add|magdagdag|"
        r"mag dagdag|gumawa|mag encode|mag register|maglagay|ilagay)")
_UP = r"(?:upload|file|attach|submit|mag upload|magupload|i upload|mag attach|mag submit|magpasa)"
_WHOSE = r"(?:(?:someone|somebody|their|his|her|niya|nya) )?"

_ACTIONS = {
    "add_child": rf"{_ADD} (?:child|kid|bata)(?: record)?|{_ADD} record(?: (?:child|bata))?|{_ADD} intake",
    "add_referral": rf"(?:{_ADD}|{_UP}) {_PRE}(?:case )?referral{_CH}",
    "ask_psychologist": (
        rf"(?:ask|assign|request|change|switch|mag assign|i assign|magtalaga|humiling) "
        rf"psychologist(?: to take (?:child|case))?{_CH}|"
        rf"assign {_PRE}to psychologist"),
    "answer_request": (
        r"(?:accept|decline|tanggapin|tumanggap|mag accept|i accept|mag decline|"
        r"i decline|tanggihan) (?:(?:case|assignment) )?(?:request|case|child|bata)|"
        # "answer a child" is talking to them, not a request.
        r"(?:answer|sagutin) (?:(?:case|assignment) )?(?:request|case)"),
    "book_session": (
        rf"(?:book|mag book|magbook|i book|ibook)(?: (?:{_PRE}(?:s )?(?:session|appointment|"
        rf"follow up|counseling session)|child|bata))?{_CH}|"
        rf"(?:schedule|set|set up|mag schedule|magschedule|mag set|magset) "
        rf"(?:session|appointment){_CH}|"
        rf"(?:make|gumawa) (?:appointment|booking){_CH}|schedule (?:child|bata)"),
    "move_session": (
        rf"(?:reschedule|mag reschedule|i reschedule|ireschedule)(?: {_PRE}(?:session|appointment|booking))?{_CH}|"
        rf"(?:move|cancel|change|mag cancel|i cancel|ikansela|kanselahin|ilipat|maglipat) "
        rf"(?:(?:time|date|day) (?:of )?)?{_PRE}(?:session|appointment|booking){_CH}|"
        rf"(?:move or cancel|reschedule or cancel) (?:session|appointment){_CH}"),
    "mark_session": (
        rf"(?:mark|mag mark|i mark|imark|markahan) {_PRE}(?:session|appointment)"
        rf"(?: (?:as )?(?:held|missed|done|completed|attended|no show))?(?: or (?:held|missed))?{_CH}|"
        rf"(?:mark|record|mag mark|i mark|imark) (?:as )?(?:no show|attendance){_CH}|"
        rf"mark (?:as )?(?:held|missed)"),
    "post_availability": (
        r"(?:post|add|set|put|change|edit|update|mag add|magdagdag|maglagay|ilagay|mag set|"
        r"magset|i set|baguhin) (?:availability|available hours|available times|working hours)"),
    "record_leave": (
        r"(?:record|add|file|log|declare|put|mag file|i record|maglagay|mag add) "
        r"(?:leave|time off|day off)|(?:mag leave|magleave)"),
    "pre_assessment": (
        rf"(?:do|start|conduct|begin|run|make|complete|finish|continue|mag|gumawa|"
        rf"magsimula|simulan|i start|mag conduct|tapusin|mag start) pre assessment{_CH}"),
    "upload_report": rf"{_UP} {_PRE}(?:psychological |psych )?report{_CH}",
    "write_remark": (
        rf"(?:write|add|make|put|enter|mag add|magdagdag|maglagay|magsulat|sumulat|"
        rf"mag remark) {_PRE}(?:remark|remarks|progress note){_CH}|mag remark{_CH}"),
    "qr_survey": (
        rf"(?:start|create|make|send|generate|do|mag|gumawa|mag start|magpa) "
        rf"{_PRE}(?:qr )?(?:survey|qr code){_CH}"),
    "close_case": (
        rf"(?:close|terminate|mag close|i close|isara|magsara|mag terminate|i terminate) "
        rf"{_PRE}(?:case|kaso){_CH}"),
    "reopen_case": (
        rf"(?:reopen|re open|mag reopen|i reopen|ireopen|buksan ulit|muling buksan) "
        rf"{_PRE}(?:closed )?(?:case|kaso|record){_CH}"),
    "transfer_records": (
        r"(?:transfer|move|reassign|hand over|mag transfer|i transfer|ilipat|maglipat) "
        r"(?:(?:case )?records|caseload of social worker)(?: to (?:social worker))?"),
    "move_caseload": (
        r"(?:move|transfer|reassign|ilipat|maglipat) (?:all )?"
        r"(?:psychologist (?:children|caseload)|children of psychologist|"
        r"(?:bata|child) psychologist)(?: to psychologist)?"),
    "remove_duplicate": (
        r"(?:remove|delete|mag delete|i delete|burahin|tanggalin|alisin|i remove) "
        r"duplicate(?: (?:record|child|bata))?"),
    "verify_psychologist": (
        r"(?:verify|mag verify|i verify|iverify) (?:account of )?psychologist(?: account)?"),
    "invite_user": (
        rf"(?:invite|mag invite|i invite)(?: {_WHOSE}(?:new )?(?:user|staff|social worker|"
        rf"psychologist|account))?|invite someone|"
        # "add a psychologist" can mean to a child, so it is not here.
        rf"{_ADD} (?:user|staff|account|user account)"),
    "temp_password": (
        r"(?:issue|give|send|create|set|mag issue|magbigay) (?:user )?temporary password|"
        r"(?:reset|change|i reset|mag reset|palitan) (?:(?:someone|somebody|user|their|his|her) "
        r"password|password (?:of (?:user|someone)|niya|nya|of somebody))"),
    "deactivate_account": (
        rf"(?:deactivate|disable|mag deactivate|i deactivate) {_WHOSE}"
        rf"(?:account|user|staff|social worker|psychologist)|deactivate (?:someone|somebody)|"
        rf"(?:remove|tanggalin) {_WHOSE}(?:account|user)"),
    "password": (
        r"(?:make|create|change|set|reset|update|mag change|magpalit|palitan|baguhin|mag reset|"
        r"i reset|gumawa|mag set|magset) password"),
    "print_record": (
        rf"(?:print|mag print|i print|iprint)(?: (?:record|profile|child|{_PRE}record|bata)){_CH}"),
}
_ACTIONS = {k: re.compile(v) for k, v in _ACTIONS.items()}

_HELLO = (r"(?:(?:hi|hello|hey|kumusta|good (?:morning|afternoon|evening)|"
          r"magandang (?:umaga|hapon|gabi)|excuse me|sir|maam) )*")
_FORGOT = r"(?:(?:i forgot|i forget|nakalimutan ko|nakalimot ako)(?: na| kung)? )?"
_OPENING = re.compile(
    rf"{_HELLO}{_FORGOT}(?P<how>how (?:do|can) (?:i|we)|how to|where do (?:i|we)|"
    rf"saan|paano|pano)(?: (?P<rest>.*))?")

# --- orders: "book CHILD for Friday" ----------------------------------------

# Polite words before an order, beside the ones tools.after_politeness knows.
_ASKING = ("gusto", "ko", "kong", "pwedeng", "mong", "hey", "good", "morning",
           "afternoon", "evening", "magandang", "umaga", "hapon", "gabi")
# After an action: words that say nothing, then the only words that may follow.
_SOFT = frozenset("please pls thanks thank salamat po naman ba na nga daw lang ko s".split())
_NEXT = frozenset((
    "for to of on at with sa ni kay para si niya nya "
    "today tomorrow tonight now again next this every later "
    "monday tuesday wednesday thursday friday saturday sunday "
    "ngayon bukas mamaya lunes martes miyerkules huwebes biyernes sabado linggo").split())
_OWN = ([], ["me"], ["my", "account"])
# Accounts and new records: never what an order naming a child means.
_NOT_OF_A_CHILD = ("add_child", "invite_user", "verify_psychologist", "deactivate_account")


def _strip(words):
    return " ".join(w for w in words.split() if w not in _FILLER)


def _answer(topic_id, role, lead=""):
    """`id` is for the log; the view takes it out before answering."""
    topic = topic_for(topic_id, role)
    return {"kind": "howto", "id": topic_id, "topic": topic,
            "who": "" if topic else _who(roles_of(BY_ID[topic_id]["roles"])),
            "lead": lead}


def recognise(question, role, names=()):
    """The how-to answer to this question, or None for the model to read it.

    `names` are the children's names, or masker tokens, found in it: a
    question that names a child is about that child.
    """
    if names:
        return None
    m = _OPENING.fullmatch(tools._plain(question).strip())
    if not m or not m["rest"]:
        return None
    rest = m["rest"]
    # "paano kung / na / ang ..." asks what happens, not how to do it.
    if m["how"] in ("paano", "pano", "saan") and \
            re.match(r"(?:(?:po|ba) )*(?:kung|na|ang)\b", rest):
        return None
    action = _strip(rest)
    for topic_id, pattern in _ACTIONS.items():
        if pattern.fullmatch(action):
            return _answer(topic_id, role)
    return None


def for_action(question, role, names=()):
    """A request to change something ("book CHILD for Friday"): the how-to for
    that action, only when what follows the action cannot change its meaning."""
    parts = tools.after_politeness(tools._plain(question).split(), _ASKING)
    if parts and parts[0].startswith("paki") and len(parts[0]) > 4:
        parts = [parts[0][4:], *parts[1:]]        # "pakibook"
    kept = [(i, w) for i, w in enumerate(parts) if w not in _FILLER]
    for topic_id, pattern in _ACTIONS.items():
        if names and topic_id in _NOT_OF_A_CHILD:
            continue
        n = next((n for n in range(len(kept), 0, -1)
                  if pattern.fullmatch(" ".join(w for _, w in kept[:n]))), 0)
        if not n:
            continue
        rest = [w for w in parts[kept[n - 1][0] + 1:] if w not in _SOFT]
        if rest and not (rest[0] in _NEXT or rest[0][0].isdigit()
                         or (names and rest[0] == "child")):
            continue
        # Somebody else's password is a temporary one the ISA issues.
        if topic_id == "password" and rest and (
                rest[0] in ("niya", "nya")
                or rest[0] in ("of", "for", "ni", "kay") and rest[1:] not in _OWN):
            topic_id = "temp_password"
        return _answer(topic_id, role, lead=ACTION_LEAD)
    return None
