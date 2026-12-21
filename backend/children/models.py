from django.db import models
from django.utils import timezone


def middle_initial_of(middle_name):
    """The middle name as it appears in a child's display name: "Dela Cruz"
    gives "D.". A value already written as an initial - "R", "DC." - is what
    every record from before 24 Sep 2026 holds, and is kept as it was written,
    so no existing name changes shape the next time its record is saved."""
    middle = (middle_name or "").strip()
    if not middle:
        return ""
    bare = middle.replace(".", "").replace(" ", "")
    if len(bare) <= 3 and not any(ch.islower() for ch in bare):
        return f"{middle.rstrip('.')}."
    return f"{middle[0].upper()}."


# The pre-assessment wizard's steps, in order: a literal copy of
# clinical.PreAssessment.STEP_CHOICES (this app never imports clinical; a test
# pins the two together). The wizard shows "step N of 6" with Child as step 1.
PA_STEPS = (
    ("consent", "Consent"),
    ("interview", "Clinical interview"),
    ("instruments", "Instruments"),
    ("problems", "Presenting problems"),
    ("review", "Review"),
)
PA_STEP_LABELS = dict(PA_STEPS)
PA_TOTAL_STEPS = 6


def _pa_step_entries(pa):
    """The tracker's five entries for one pre-assessment (all null when there
    is none), worked out from its step_times - read through .all() so the
    visible_pre_assessments prefetch keeps list views flat. Literal copy of
    clinical.step_times.entries (this app never imports clinical)."""
    by_step = {r.step: r for r in pa.step_times.all()} if pa is not None else {}
    out = []
    for key, label in PA_STEPS:
        r = by_step.get(key)
        started = r.started_at if r else None
        done = r.done_at if r else None
        edited = r.last_edited_at if r else None
        out.append({
            "step": key, "label": label,
            "started_at": started.isoformat() if started else None,
            "last_edited_at": edited.isoformat() if edited else None,
            "done_at": done.isoformat() if done else None,
            "seconds": (max(0, int((done - started).total_seconds()))
                        if started and done else None),
        })
    return out


def live_open_pre_assessments(pas):
    """The open pre-assessments among `pas` that are still live.

    An open row older than the newest completed one is abandoned: only a row
    started after the last completion is a live re-assessment. The one place
    this rule is written; the child's progress, the care gaps and the wizard's
    resume all read it. Status strings are literals so this app never imports
    clinical.
    """
    pas = list(pas)
    open_ = [p for p in pas if p.status != "completed"]
    done = [p for p in pas if p.status == "completed"]
    if done:
        last_done = max((p.created_at, p.id) for p in done)
        open_ = [p for p in open_ if (p.created_at, p.id) > last_done]
    return open_


class Child(models.Model):
    ACTIVE = "active"
    INACTIVE = "inactive"
    STATUS_CHOICES = [(ACTIVE, "Active"), (INACTIVE, "Inactive")]

    # Case tracker: every open case is pre_assessment; terminate sets
    # terminated (and inactive) and reopen puts it back. There is no
    # counseling stage (removed 2 Nov 2026).
    STAGE_PRE_ASSESSMENT = "pre_assessment"
    STAGE_TERMINATED = "terminated"
    CASE_STATUS_CHOICES = [
        (STAGE_PRE_ASSESSMENT, "Pre-Assessment"),
        (STAGE_TERMINATED, "Terminated"),
    ]

    # V2 case types per the psychologist interview ("active/adoption,
    # active/foster care"). This placement-track list is now corroborated by
    # NACC-SAMD-GF-000 KRA III (transition strategies: adoption, kinship/foster
    # care, family reunification, independent living); final wording still
    # pending RACCO I confirmation.
    # "Family Tracing & Reunification" and "Independent Living" were retired on
    # 14 Nov 2026 (children/intake.py RETIRED_CASE_TYPES): they stay here so an
    # older record keeps a valid value; the serializer refuses them as a new pick.
    CASE_TYPE_CHOICES = [
        ("Adoption", "Adoption"),
        ("Foster Care", "Foster Care"),
        ("Kinship Care", "Kinship Care"),
        ("Residential Care", "Residential Care"),
        ("Family Tracing & Reunification", "Family Tracing & Reunification"),
        ("Independent Living", "Independent Living"),
    ]

    # "Category" per the agency's official Identifying Information intake
    # form (2026-07 revision). Replaces the earlier, broader NACC-SAMD-GF-000
    # 18-item Service-Users list at the product owner's direction — existing
    # records holding one of the removed values (e.g. "Trafficked") keep that
    # stored value, it just won't appear as a pickable option anymore.
    CASE_CATEGORY_CHOICES = [
        ("Surrendered", "Surrendered"),
        ("Abandoned", "Abandoned"),
        ("Dependent", "Dependent"),
        ("Neglected", "Neglected"),
        ("Foundling", "Foundling"),
        ("Orphaned", "Orphaned"),
    ]

    # New fields below match the agency's official "I. Identifying
    # Information" intake form (2026-07), which the agency's Social Case Study
    # Report (SCSR) repeats as its Part I. "N/A" became "Unknown" on 24 Sep
    # 2026; "Child" was retired that day, offered again on 7 Oct 2026 and
    # retired again on 15 Nov 2026 (intake.RETIRED_BIRTH_STATUSES). "Marital"
    # and "Non-Marital" became "Marital Child" and "Non-Marital Child" that
    # day (children 0036). "Unknown" stays.
    BIRTH_STATUS_CHOICES = [
        ("Marital Child", "Marital Child"),
        ("Non-Marital Child", "Non-Marital Child"),
        ("Unknown", "Unknown"),
    ]
    # The SCSR's "Health Condition (healthy or with special needs, specify)".
    HEALTH_CONDITION_CHOICES = [
        ("Healthy", "Healthy"),
        ("With special needs", "With special needs"),
    ]
    LEGAL_STATUS_CHOICES = [
        ("With Issued CDCLAA", "With Issued CDCLAA"),
        ("With IVC", "With IVC"),
        ("Judicially Declared Abandoned", "Judicially Declared Abandoned"),
    ]
    # Who referred the child to the agency (owner's list, 24 Sep 2026).
    REFERRAL_SOURCE_CHOICES = [
        ("RACCO", "RACCO"),
        ("LGU", "LGU"),
        ("CCA", "CCA"),
        ("RCF", "RCF"),
    ]
    # In the SCSR's order. SIBRA and ICA Relative were retired on 24 Sep 2026
    # and offered again on 7 Oct 2026 (owner); "Relative (Without 2-yr
    # custody)" is the agency's own addition and stays.
    TYPE_OF_ADOPTION_CHOICES = [
        ("Regular", "Regular"),
        ("Domestic Relative", "Domestic Relative"),
        ("Relative (Without 2-yr custody)", "Relative (Without 2-yr custody)"),
        ("Step-parent", "Step-parent"),
        ("Adult", "Adult"),
        ("SIBRA", "SIBRA"),
        ("ICA Relative", "ICA Relative"),
        ("IP", "IP"),
        ("Foster-Adopt", "Foster-Adopt"),
    ]

    # The one link between a child and the psychologist responsible for
    # them. Every scoping rule, permission class and report reads it -
    # see accounts/scoping.py.
    assigned_psychologist = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="assigned_children",
    )
    # The social worker whose record this is (owner's decision, 24 Sep 2026):
    # each SW keeps their own records, and a staff account sees only the
    # children it holds here - accounts/scoping.py. Set to whoever adds the
    # record; only an administrator moves it to someone else. Null means no
    # social worker yet, which only an administrator sees.
    social_worker = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="social_work_records",
    )
    # Set at (re)assignment: does the current assignee see the child's prior assessments.
    assignee_sees_history = models.BooleanField(default=True)
    # Name parts (adviser): fullname stays as the composed display column so
    # every existing consumer keeps working.
    first_name = models.CharField(max_length=100, blank=True)
    # The whole middle name since 24 Sep 2026 - it was a middle initial, and
    # records from before still hold just the initial.
    middle_name = models.CharField(max_length=100, blank=True)
    last_name = models.CharField(max_length=100, blank=True)
    fullname = models.CharField(max_length=150)
    birth_date = models.DateField(null=True, blank=True)
    # For a foundling, the day the child was found. The birth date beside it
    # is then an estimate, and this is the date that is actually known.
    date_found = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=10, blank=True)
    # The street address, in front of the three PSGC levels below.
    house_number = models.CharField(max_length=50, blank=True)
    street = models.CharField(max_length=150, blank=True)
    landmark = models.CharField(max_length=200, blank=True)
    # Structured location pickers (Province / Municipality-City / Barangay).
    province = models.CharField(max_length=100, blank=True)
    municipality = models.CharField(max_length=100, blank=True)
    barangay = models.CharField(max_length=100, blank=True)
    address = models.CharField(max_length=150, blank=True)

    # The PSGC codes behind the three names above. Kept alongside the text
    # rather than replacing it: a place can be renamed or merged upstream, and
    # what a case worker actually wrote down at intake is part of the record.
    # The names are what a person reads; the codes are what survives a rename
    # and what national-office reporting is keyed on. Blank where an address
    # predates the picker, or was only ever partially filled in.
    psgc_province = models.CharField(max_length=12, blank=True, db_index=True)
    psgc_municipality = models.CharField(max_length=12, blank=True, db_index=True)
    psgc_barangay = models.CharField(max_length=12, blank=True, db_index=True)
    case_type = models.CharField(max_length=150, blank=True, choices=CASE_TYPE_CHOICES)
    # Official agency "Identifying Information" intake form Category list.
    case_category = models.CharField(max_length=50, blank=True, choices=CASE_CATEGORY_CHOICES)
    # The CUSTODIAN: who the child lives with now - a name and relationship,
    # or the facility - on the form's Present Environment step. Until 29 Sep
    # 2026 this was "Previous Custodian", who had the child before; the owner
    # retired that ("the current custodian is mostly the case"), so the field
    # was renamed and the old placeholder values (Social Worker / Police /
    # Relatives) were cleared by children 0028. The column keeps its old name,
    # `surrendered_by`, so the rename needed no change to the database and no
    # deploy window in which a release still running could break on it.
    custodian_name = models.CharField(max_length=150, blank=True,
                                      db_column="surrendered_by")
    # The custodian's mobile, for appointment texts (children/custodian.py).
    # Stored as +639XXXXXXXXX (accounts/phone.py). Nothing is texted unless
    # the custodian agreed. Since 2 Nov 2026 saving a fresh agreement texts the
    # number once ("Not you?") instead of confirming it with a code.
    custodian_contact = models.CharField(max_length=16, blank=True)
    custodian_sms_consent = models.BooleanField(default=False)
    custodian_sms_consent_at = models.DateTimeField(null=True, blank=True)
    custodian_sms_consent_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+")
    # Unused since 2 Nov 2026 (the code confirmation was retired); kept so no
    # column is dropped.
    custodian_contact_verified_at = models.DateTimeField(null=True, blank=True)
    # Remaining "I. Identifying Information" fields not already covered above.
    place_of_birth_or_found = models.CharField(max_length=150, blank=True)
    birth_status = models.CharField(max_length=20, blank=True, choices=BIRTH_STATUS_CHOICES)
    legal_status = models.CharField(max_length=50, blank=True, choices=LEGAL_STATUS_CHOICES)
    # When that status was issued (the SCSR asks for the CDCLAA's date).
    # Optional, and blank whenever there is no legal status.
    legal_status_date = models.DateField(null=True, blank=True)
    date_of_admission = models.DateField(null=True, blank=True)
    date_of_placement_to_custodian = models.DateField(null=True, blank=True)
    type_of_adoption = models.CharField(max_length=50, blank=True, choices=TYPE_OF_ADOPTION_CHOICES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=ACTIVE)
    case_status = models.CharField(
        max_length=20, choices=CASE_STATUS_CHOICES, default=STAGE_PRE_ASSESSMENT)
    # V2 profiling fields (exact list pending confirmation with the psychologist).
    photo = models.ImageField(upload_to="children/photos/", null=True, blank=True)
    # Picked from the four since 24 Sep 2026; typed before that, and a record
    # keeps what was typed until somebody changes it.
    referral_source = models.CharField(
        max_length=150, blank=True, choices=REFERRAL_SOURCE_CHOICES)
    referral_reason = models.TextField(blank=True)
    # "Educational Placement" - asked on Child's Profile, and required there,
    # since 24 Sep 2026. "Not in school" is an answer.
    education_level = models.CharField(max_length=100, blank=True)
    # "Current Whereabouts". Taken off the form and every screen on 24 Sep
    # 2026, and asked again from 7 Oct 2026 (owner), as the SCSR does; what was
    # recorded in between was kept, so it shows again.
    current_placement = models.CharField(max_length=150, blank=True)
    # The SCSR's Health Condition, and what the special needs are when there
    # are any (children/intake.py: required with "With special needs", cleared
    # otherwise).
    health_condition = models.CharField(
        max_length=30, blank=True, choices=HEALTH_CONDITION_CHOICES)
    special_needs = models.CharField(max_length=300, blank=True)
    # Beside the name, for a foundling: the SCSR asks for the
    # given first and last name "and alias, if applicable". The form shows it
    # for that category only; a value saved stays if the category changes.
    alias = models.CharField(max_length=150, blank=True)
    medical_notes = models.TextField(blank=True)
    # Free-text recommendations + fields not part of the agency's intake
    # interview live under the "Recommendation" section in the UI.
    recommendation = models.TextField(blank=True)
    # Which submission of Add Record made this row (children/duplicates.py).
    # The form makes one token when it opens and sends it with every attempt
    # to save, so the same submission arriving twice - a double click, or a
    # retry after a response that never came back - is recognised instead of
    # adding the child twice. Null for every record made any other way, and
    # unique, which is what settles two requests that arrive together.
    intake_token = models.CharField(
        max_length=64, null=True, blank=True, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tbl_child"

    # Derived 4-state pre-assessment pipeline. Ordered: No Consent Yet →
    # Not Yet Pre-Assessed → In Progress → Completed. Never stored — always
    # computed from consent/PA data.
    PA_NO_CONSENT = "No Consent Yet"
    PA_NOT_YET = "Not Yet Pre-Assessed"
    PA_IN_PROGRESS = "In Progress"
    PA_COMPLETED = "Completed"

    def pre_assessment_status(self):
        """Mutually exclusive pipeline state. A completed pre-assessment
        outranks a newer in-progress re-assessment (the child HAS answered),
        whatever the case tracker says. Status strings are compared as literals
        so this app never imports clinical. Iterates .all() so callers'
        prefetch_related keeps list views at O(1) queries per child."""
        pas = self.pre_assessments.all()
        if any(p.status == "completed" for p in pas):
            return self.PA_COMPLETED
        if pas:
            return self.PA_IN_PROGRESS
        if any(c.status == "signed" for c in self.consents.all()):
            return self.PA_NOT_YET
        return self.PA_NO_CONSENT

    def needs_consent(self):
        """The one consent rule: no signed consent on file (any of them, not
        only the newest) and no completed pre-assessment, which itself
        required one. The social worker's no_signed_consent care gap, the
        Records and Monitoring tiles and the brief's consent step all read
        this. Literals, never an import of clinical; iterates .all() so
        prefetches keep list views flat."""
        if any(p.status == "completed" for p in self.pre_assessments.all()):
            return False
        return not any(c.status == "signed" for c in self.consents.all())

    def pre_assessment_not_finished(self):
        """True when the pre-assessment is not finished: not started, in
        progress, or a Completed child with a live re-assessment open (the
        census's not_started + in_progress + reassessing). The same rule as
        pre_assessment_progress()["state"] != "completed" (pinned by
        NotFinishedRuleTest); the one place the
        Agency Summary, the assistant and the census read. Iterates .all() so
        a prefetch keeps list views flat."""
        pas = list(self.pre_assessments.all())
        if any(p.status == "completed" for p in pas):
            return bool(live_open_pre_assessments(pas))
        return True

    def pre_assessment_progress(self):
        """Where the psychologist is in the pre-assessment, for the child's
        page, Monitoring and the wizard's list. Same keys in every state.
        Pending and in-progress rows both count as open; the newest open one
        wins, and a completed one before it makes it a re-assessment. Literals
        again, never an import of clinical. Iterates .all() so prefetches
        keep list views flat."""
        pas = list(self.pre_assessments.all())
        done = [p for p in pas if p.status == "completed"]
        keys = {"state": None, "label": None, "step": None, "step_label": None,
                "step_number": None, "total_steps": PA_TOTAL_STEPS,
                "reassessment": False, "updated_at": None, "completed_at": None,
                "steps": _pa_step_entries(None), "step_edited_at": None}
        open_ = live_open_pre_assessments(pas)
        if open_:
            newest = max(open_, key=lambda p: (p.created_at, p.id))
            step = newest.current_step or "consent"
            if step not in PA_STEP_LABELS:
                step = "consent"
            started = step == "consent" and newest.consent_id is None
            label = PA_STEP_LABELS[step]
            keys.update(
                state="started" if started else "in_progress",
                step=step, step_label=label,
                step_number=[k for k, _ in PA_STEPS].index(step) + 2,
                label=f"{'Started' if started else 'In progress'} \u00b7 {label}",
                reassessment=bool(done),
                updated_at=newest.updated_at.isoformat() if newest.updated_at else None,
                steps=_pa_step_entries(newest))
            current = next((e for e in keys["steps"] if e["step"] == step), None)
            keys["step_edited_at"] = (
                current and (current["last_edited_at"] or current["started_at"]))
            return keys
        if done:
            stamps = [p.completed_at for p in done if p.completed_at]
            newest_done = max(done, key=lambda p: (p.created_at, p.id))
            keys.update(state="completed", label="Completed",
                        completed_at=max(stamps).isoformat() if stamps else None,
                        steps=_pa_step_entries(newest_done))
            return keys
        keys.update(state="not_started", label="Not started")
        return keys

    def save(self, *args, **kwargs):
        if self.first_name or self.last_name:
            mi = middle_initial_of(self.middle_name)
            self.fullname = " ".join(p for p in (self.first_name, mi, self.last_name) if p)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.fullname


class TerminationRecord(models.Model):
    """Archive/termination of a case, always with a reason. Creating one sets
    the child to inactive. Reason categories pending RACCO I confirmation.

    Two lists since 28 Sep 2026 (children/termination.py): the ISA closes a
    case for where the child went, a psychologist for where the clinical
    work ended - and a psychologist's reasons are offered only when the
    record bears them out. frontend/src/config/caseData.js mirrors both."""
    CASE_OUTCOMES = [
        "Reunified with family",
        "Adoption finalized",
        "Transferred to another agency",
        "Aged out of program",
        "Services completed",
        "Other",
    ]
    CLINICAL = [
        "Sessions completed",
        "Favorable pre-assessment, no sessions needed",
        "Pre-assessment only, evaluation completed",
        "Sessions discontinued",
        "Referred to another specialist or service",
        "Other",
    ]
    REASON_CHOICES = [(r, r) for r in dict.fromkeys(CASE_OUTCOMES + CLINICAL)]

    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="terminations")
    terminated_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="terminations_made")
    date = models.DateField(default=timezone.localdate)
    # The first reason picked; the archive filter and exports key off it.
    reason_category = models.CharField(max_length=50, choices=REASON_CHOICES)
    # Every reason ticked (20 Dec 2026), in the order picked.
    reasons = models.JSONField(default=list, db_default=[], blank=True)
    # Where / who / when the child or case goes next, typed by whoever closes.
    referral_where = models.CharField(max_length=200, blank=True, default="", db_default="")
    referral_who = models.CharField(max_length=200, blank=True, default="", db_default="")
    referral_when = models.DateField(null=True, blank=True)
    note = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def all_reasons(self):
        """`reasons`, or the single category for a row with an empty list."""
        return list(self.reasons) if self.reasons else (
            [self.reason_category] if self.reason_category else [])

    class Meta:
        db_table = "tbl_termination_record"
        ordering = ["-created_at"]


class AssignmentRequest(models.Model):
    """A psychologist asked to take a child, and their answer (28 Sep 2026).

    Assigning is asking: picking a psychologist on a record writes one of
    these, and `Child.assigned_psychologist` changes only when the
    psychologist accepts. Every scoping rule reads that field, so leaving it
    alone until then is what keeps a pending child out of the psychologist's
    records - see children/assignment.py and the design in
    docs/superpowers/specs/2026-09-28-assignment-acceptance-design.md.
    """
    PENDING, ACCEPTED, DECLINED, WITHDRAWN = "pending", "accepted", "declined", "withdrawn"
    STATUS_CHOICES = [
        (PENDING, "Pending"), (ACCEPTED, "Accepted"),
        (DECLINED, "Declined"), (WITHDRAWN, "Withdrawn"),
    ]

    child = models.ForeignKey(Child, on_delete=models.CASCADE,
                              related_name="assignment_requests")
    psychologist = models.ForeignKey(
        "accounts.User", on_delete=models.CASCADE,
        related_name="assignment_requests")
    requested_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="assignment_requests_made")
    # Who held the child when this was asked, so a transfer reads as one.
    previous_psychologist = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+")
    # The carry-history choice, applied to the child at acceptance. Applied at
    # the request it would change what the CURRENT psychologist sees before
    # anybody had agreed to anything.
    carry_history = models.BooleanField(default=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+")
    # The answer has been dealt with by email: sent, or deliberately not (the
    # social worker switched it off, no mail service is set up, nobody to tell).
    # A decline is stamped when it is made. An ACCEPTANCE is not: its email
    # waits for the first session the psychologist books, or for the dialog to
    # end, or for the sweep (accounts/email_notifications.py), so NULL on an
    # accepted request means that email is still owed. Whoever sets it first
    # sends, by one conditional UPDATE (`claim_answer_mail`).
    answer_mailed_at = models.DateTimeField(null=True, blank=True)
    # A wish, not a booking (20 Dec 2026): the first session the asker would
    # like, picked from this psychologist's availability. Nothing is booked
    # from it; the psychologist books it (or another time) after accepting.
    preferred_start = models.DateTimeField(null=True, blank=True)
    preferred_duration = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        db_table = "tbl_assignment_request"
        ordering = ["-created_at", "-id"]
        constraints = [
            # One question open per child at a time. Asking someone else
            # withdraws the earlier request first (children/assignment.py).
            models.UniqueConstraint(
                fields=["child"], condition=models.Q(status="pending"),
                name="one_pending_assignment_per_child"),
        ]

    def __str__(self):
        return f"{self.child_id} -> {self.psychologist_id} ({self.status})"


# V2: v1's ProgressNote and Goal were replaced by clinical.RemarkNote and
# clinical.TreatmentPlan per the psychologist interview.


class CustodianContactCheck(models.Model):
    """UNUSED since 2 Nov 2026: the social worker no longer confirms a
    custodian's number with a code (the custodian agrees in person and saving
    the consent texts the number once). The model and its table are kept so no
    migration drops anything; nothing reads or writes it.

    A one-time code texted to a custodian's number, and its answer
    (29 Sep 2026, children/custodian.py).

    The social worker asks for a code while the custodian is present, the
    custodian reads it back, and the record may then text that number. One
    row per staff member, the way PhoneVerification is one per account: the
    code and its resend limits live in the database, not the per-process
    cache, for the reasons given there.

    """
    requested_by = models.OneToOneField(
        "accounts.User", on_delete=models.CASCADE,
        related_name="custodian_contact_check")
    number = models.CharField(max_length=16, blank=True, default="")
    code = models.CharField(max_length=12, blank=True, default="")
    tries = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField(null=True, blank=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)
    window_started_at = models.DateTimeField(null=True, blank=True)
    sent_in_window = models.PositiveSmallIntegerField(default=0)
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "tbl_custodian_contact_check"
