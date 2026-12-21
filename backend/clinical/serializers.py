from rest_framework import serializers
from django.utils import timezone

from clinical.models import (
    InstrumentCatalog, AgencyFormTemplate, ConsentRecord,
    ClinicalInterviewRecord, ProblemEntry, PreAssessment,
    PsychologicalReport, RemarkNote, TreatmentPlan, ResultEntry, CaseReferral,
    OpinionnaireInvite, SelfReportFlag,
)

ALLOWED_REPORT_EXTENSIONS = ("pdf", "doc", "docx")
MAX_REPORT_BYTES = 15 * 1024 * 1024

# A consent scan is a photograph or scan of signed paper, so images belong
# here in a way they do not for a report. What matters is what is NOT on the
# list: the consent download is served inline, and the frontend previews it in
# an iframe from a blob: URL, which inherits the app's own origin. An .html or
# .svg accepted here would therefore run as the application — reading the
# tokens in localStorage — for whoever opened the preview next. Anything added
# to this tuple has to be safe to render, not merely useful to upload.
ALLOWED_CONSENT_EXTENSIONS = ("pdf", "jpg", "jpeg", "png", "webp", "heic", "heif")
MAX_CONSENT_BYTES = 15 * 1024 * 1024


class InstrumentCatalogSerializer(serializers.ModelSerializer):
    owner_name = serializers.CharField(source="owner.fullname", read_only=True, default=None)

    class Meta:
        model = InstrumentCatalog
        fields = ["id", "title", "publisher", "category", "audience", "age_range", "notes",
                  "owner", "owner_name", "active", "updated_at"]


class AgencyFormTemplateSerializer(serializers.ModelSerializer):
    owner_name = serializers.CharField(source="owner.fullname", read_only=True, default=None)
    fields = serializers.JSONField(required=False, default=list)

    class Meta:
        model = AgencyFormTemplate
        fields = ["id", "form_type", "title", "body", "fields", "version",
                  "owner", "owner_name", "attestation", "attested_at",
                  "active", "updated_at"]
        read_only_fields = ["attested_at", "version"]

    def validate_attestation(self, value):
        if not value:
            raise serializers.ValidationError(
                "You must attest that this form is agency-authored or an official "
                "government form, not a published assessment instrument.")
        return value

    def create(self, validated_data):
        validated_data["attested_at"] = timezone.now()
        return super().create(validated_data)

    def update(self, instance, validated_data):
        # Any content edit bumps the version; re-attestation is enforced by the field validator.
        content_changed = (
            ("fields" in validated_data and validated_data["fields"] != instance.fields)
            or ("body" in validated_data and validated_data["body"] != instance.body))
        if content_changed:
            instance.version += 1
            validated_data["attested_at"] = timezone.now()
        return super().update(instance, validated_data)


class ConsentRecordSerializer(serializers.ModelSerializer):
    child_name = serializers.CharField(source="child.fullname", read_only=True)
    template_title = serializers.CharField(source="template.title", read_only=True, default=None)
    recorded_by_name = serializers.CharField(source="recorded_by.fullname", read_only=True, default=None)
    has_scan = serializers.SerializerMethodField()
    scan_filename = serializers.SerializerMethodField()

    class Meta:
        model = ConsentRecord
        fields = ["id", "child", "child_name", "template", "template_title",
                  "signer_name", "signer_relationship", "date", "scan", "has_scan",
                  "scan_filename", "status", "recorded_by", "recorded_by_name",
                  "created_at"]
        read_only_fields = ["recorded_by"]
        extra_kwargs = {"scan": {"write_only": True, "required": False}}

    def validate(self, attrs):
        # A completed pre-assessment was completed on a signed consent.
        if (self.instance and "status" in attrs and attrs["status"] != "signed"
                and self.instance.pre_assessments.filter(status="completed").exists()):
            from clinical.lifecycle import CONSENT_STAYS_SIGNED
            raise serializers.ValidationError({"status": CONSENT_STAYS_SIGNED})
        return attrs

    def get_has_scan(self, obj):
        return bool(obj.scan)

    def get_scan_filename(self, obj):
        return obj.scan.name.rsplit("/", 1)[-1] if obj.scan else ""

    def validate_scan(self, f):
        """The same gate the report and referral uploads have had all along.

        Its absence here was the one door in: this field took any file type,
        and this is the only upload the API serves back inline.
        """
        if f is None:
            return f
        ext = (f.name.rsplit(".", 1)[-1] if "." in f.name else "").lower()
        if ext not in ALLOWED_CONSENT_EXTENSIONS:
            raise serializers.ValidationError(
                "Upload a PDF or a photo of the signed paper "
                "(.pdf, .jpg, .png, .webp, .heic).")
        if f.size > MAX_CONSENT_BYTES:
            raise serializers.ValidationError("File too large (max 15 MB).")
        return f


class ClinicalInterviewRecordSerializer(serializers.ModelSerializer):
    child_name = serializers.CharField(source="child.fullname", read_only=True)
    template_title = serializers.CharField(source="template.title", read_only=True, default=None)
    interviewer_name = serializers.CharField(source="interviewer.fullname", read_only=True, default=None)
    answers = serializers.JSONField(required=False, default=dict)

    class Meta:
        model = ClinicalInterviewRecord
        fields = ["id", "child", "child_name", "template", "template_title",
                  "answers", "respondent", "interviewer", "interviewer_name",
                  "date", "created_at"]
        read_only_fields = ["interviewer"]


class PreAssessmentSerializer(serializers.ModelSerializer):
    child_name = serializers.CharField(source="child.fullname", read_only=True)
    psychologist_name = serializers.CharField(source="psychologist.fullname", read_only=True, default=None)
    instrument_titles = serializers.SerializerMethodField()
    consent_status = serializers.CharField(source="consent.status", read_only=True, default=None)
    interview_respondent = serializers.CharField(
        source="interview.respondent", read_only=True, default=None)
    step_times = serializers.SerializerMethodField()
    outcome_label = serializers.CharField(source="get_outcome_display", read_only=True)
    outcome_by_name = serializers.CharField(
        source="outcome_by.fullname", read_only=True, default=None)

    class Meta:
        model = PreAssessment
        fields = ["id", "child", "child_name", "psychologist", "psychologist_name",
                  "date", "status", "instruments", "instrument_titles",
                  "consent", "consent_status", "interview", "interview_respondent",
                  "notes", "current_step", "step_times", "completed_at",
                  "outcome", "outcome_label", "outcome_at", "outcome_by_name",
                  "created_at", "updated_at"]
        read_only_fields = ["psychologist", "status", "completed_at", "updated_at",
                            "outcome", "outcome_at"]

    def get_step_times(self, obj):
        from clinical.step_times import entries
        return entries(obj.step_times.all())

    def get_instrument_titles(self, obj):
        return [i.title for i in obj.instruments.all()]

    def validate(self, attrs):
        # Linked consent/interview must belong to the same child.
        child = attrs.get("child") or (self.instance.child if self.instance else None)
        consent = attrs.get("consent")
        interview = attrs.get("interview")
        if consent and child and consent.child_id != child.id:
            raise serializers.ValidationError({"consent": "That consent belongs to a different child."})
        if interview and child and interview.child_id != child.id:
            raise serializers.ValidationError({"interview": "That interview belongs to a different child."})
        if self.instance and self.instance.status == "completed":
            if "current_step" in attrs and attrs["current_step"] != self.instance.current_step:
                raise serializers.ValidationError({
                    "current_step": "This pre-assessment is completed; its step no longer changes."})
            # Notes and the like stay editable; the evidence it was completed
            # with does not. Resending the same values is not a change.
            from clinical.lifecycle import KEEPS_EVIDENCE
            changes_consent = "consent" in attrs and (
                getattr(attrs["consent"], "pk", None) != self.instance.consent_id)
            changes_instruments = "instruments" in attrs and (
                {i.pk for i in attrs["instruments"]}
                != {i.pk for i in self.instance.instruments.all()})
            if changes_consent or changes_instruments:
                raise serializers.ValidationError(
                    {"consent" if changes_consent else "instruments": KEEPS_EVIDENCE})
        return attrs


class _DraftSummaryForWritersOnly:
    """An unconfirmed `ai_summary` goes only to those who may confirm it.

    A confirmed summary is the writer's own words, for every reader. An
    unconfirmed one is a model's draft awaiting them: the child's page showed
    it only to the document's writers, but until 27 Sep 2026 every reader's
    API response carried it - a social worker received the psychologist's
    report draft, a psychologist the social worker's referral draft. The rule
    is the one the summary endpoints apply (assistant/views.py _DOC_KINDS), and
    with no request known the draft is left out.
    """

    def may_write(self, request, obj):
        raise NotImplementedError

    def to_representation(self, obj):
        data = super().to_representation(obj)
        if data.get("ai_summary") and not obj.ai_summary_confirmed:
            request = self.context.get("request")
            if request is None or not self.may_write(request, obj):
                data["ai_summary"] = None
        return data


_ROLE_LABELS = {"Administrator": "ISA", "Staff": "SW", "Psychologist": "Psychologist"}


def _role_label(user):
    role = getattr(getattr(user, "role", None), "role_name", "")
    return _ROLE_LABELS.get(role, role or "")


class PsychologicalReportSerializer(_DraftSummaryForWritersOnly, serializers.ModelSerializer):
    child_name = serializers.CharField(source="child.fullname", read_only=True)
    author_name = serializers.CharField(source="author.fullname", read_only=True, default=None)
    has_text = serializers.SerializerMethodField()
    check_findings = serializers.SerializerMethodField()
    seen_by = serializers.SerializerMethodField()

    class Meta:
        model = PsychologicalReport
        fields = ["id", "child", "child_name", "author", "author_name", "file",
                  "original_filename", "report_type", "coverage",
                  "ai_summary", "ai_summary_confirmed", "has_text",
                  "check_findings", "check_reviewed", "created_at", "seen_by"]
        read_only_fields = ["author", "original_filename", "ai_summary", "ai_summary_confirmed",
                            "check_reviewed"]
        extra_kwargs = {"file": {"write_only": True}}

    def get_has_text(self, obj):
        return bool(obj.extracted_text)

    def get_seen_by(self, obj):
        """Who else has opened this report, first opener first. The uploader's
        own opens are left out: a read receipt is for the others. Read from the
        prefetch when the viewset made one. Names are the typed ones."""
        from accounts.display import entered_name
        rows = sorted(obj.views.all(), key=lambda v: (v.first_viewed_at, v.pk))
        return [{"user_id": v.user_id,
                 "name": entered_name(v.user, "A colleague"),
                 "role": _role_label(v.user),
                 "first_viewed_at": v.first_viewed_at,
                 "last_viewed_at": v.last_viewed_at}
                for v in rows if v.user_id != obj.author_id]

    def may_write(self, request, obj):
        from accounts.permissions import is_admin_or_assignee
        return is_admin_or_assignee(request, obj.child)

    def get_check_findings(self, obj):
        """What the check found, minus any other child the READER cannot see.

        The check named children the uploader could see. The reader may be
        somebody else - the psychologist a child was reassigned to - and
        "Mentions Juan Cruz, another child on record" would tell them the
        agency holds a record for a child who is not theirs. With no reader
        known, those findings are left out rather than shown to anyone.
        """
        from clinical.report_check import OTHER_CHILD
        findings = obj.check_findings or []
        if not any(f.get("kind") == OTHER_CHILD for f in findings):
            return findings
        visible = self._visible_child_ids()
        return [f for f in findings
                if f.get("kind") != OTHER_CHILD or visible is None or f.get("child") in visible]

    def _visible_child_ids(self):
        """None for "every child"; else the ids this request may see. Worked
        out once per response, however many reports it lists."""
        if "_visible_child_ids" not in self.context:
            from accounts import capabilities
            from accounts.scoping import role_of, visible_children
            request = self.context.get("request")
            if request is None:
                ids = set()
            elif role_of(request) in capabilities.SEES_EVERY_RECORD:
                ids = None
            else:
                # Psychologists and, since 24 Sep 2026, social workers see only
                # some children - a finding naming any other stays hidden.
                ids = set(visible_children(request).values_list("id", flat=True))
            self.context["_visible_child_ids"] = ids
        return self.context["_visible_child_ids"]

    def validate_file(self, f):
        ext = (f.name.rsplit(".", 1)[-1] if "." in f.name else "").lower()
        if ext not in ALLOWED_REPORT_EXTENSIONS:
            raise serializers.ValidationError("Upload a PDF or Word document (.pdf, .doc, .docx).")
        if f.size > MAX_REPORT_BYTES:
            raise serializers.ValidationError("File too large (max 15 MB).")
        return f

    def validate(self, attrs):
        # The file is what the report's text, its check and its summary were
        # read from. Swapped on an update, all three would describe a file
        # that is no longer there - and a clean file could be filed, then
        # replaced by one the check would have flagged.
        if self.instance is not None and "file" in attrs:
            raise serializers.ValidationError(
                {"file": "A filed report's file cannot be replaced. Upload the new version as a new report."})
        return attrs


class CaseReferralSerializer(_DraftSummaryForWritersOnly, serializers.ModelSerializer):
    """A case referral is a file, typed details of who referred the child, or
    both (21 Dec 2026). The server is the authority on that rule: a file, or a
    name AND a role. Any typed detail given makes name and role both required.
    A typed-only referral has no file, no text and no summary, and it counts
    as "a case referral on file" for every rule that asks (booking, care gaps,
    Records), because it is a row like any other."""
    child_name = serializers.CharField(source="child.fullname", read_only=True)
    uploaded_by_name = serializers.CharField(source="uploaded_by.fullname", read_only=True, default=None)
    has_text = serializers.SerializerMethodField()
    kind = serializers.SerializerMethodField()
    referrer_role_label = serializers.SerializerMethodField()
    file = serializers.FileField(required=False, allow_null=True, write_only=True)
    referrer_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    referrer_office = serializers.CharField(required=False, allow_blank=True, max_length=150)

    TYPED = ("referrer_name", "referrer_role", "referred_on", "referrer_office")

    class Meta:
        model = CaseReferral
        fields = ["id", "child", "child_name", "uploaded_by", "uploaded_by_name",
                  "file", "original_filename", "description",
                  "referrer_name", "referrer_role", "referrer_role_label",
                  "referred_on", "referrer_office", "kind",
                  "ai_summary", "ai_summary_confirmed", "has_text", "created_at"]
        read_only_fields = ["uploaded_by", "original_filename", "ai_summary", "ai_summary_confirmed"]

    def get_has_text(self, obj):
        return bool(obj.extracted_text)

    def get_kind(self, obj):
        return obj.kind

    def get_referrer_role_label(self, obj):
        return dict(CaseReferral.REFERRER_ROLE_CHOICES).get(obj.referrer_role, "")

    def may_write(self, request, obj):
        from accounts.permissions import writes_case_referrals
        return writes_case_referrals(request)

    def validate_file(self, f):
        if f is None:
            return f
        ext = (f.name.rsplit(".", 1)[-1] if "." in f.name else "").lower()
        if ext not in ALLOWED_REPORT_EXTENSIONS:
            raise serializers.ValidationError("Upload a PDF or Word document (.pdf, .doc, .docx).")
        if f.size > MAX_REPORT_BYTES:
            raise serializers.ValidationError("File too large (max 15 MB).")
        return f

    def validate_referrer_name(self, value):
        from accounts.names import refuse_unreadable
        return refuse_unreadable(value)

    def validate_referrer_office(self, value):
        from accounts.names import refuse_unreadable
        return refuse_unreadable(value)

    def validate(self, attrs):
        # As for reports: the text and the summary were read from this file.
        # The screens replace a referral by filing a new one and deleting the
        # old, never by swapping the file underneath them. The typed details
        # follow the same rule: set when filed, never edited after.
        if self.instance is not None:
            if "file" in attrs:
                raise serializers.ValidationError(
                    {"file": "A filed referral's file cannot be replaced. Upload the new version as a new referral."})
            for field in self.TYPED:
                if field not in attrs:
                    continue
                sent = attrs[field].strip() if isinstance(attrs[field], str) else attrs[field]
                if sent != getattr(self.instance, field) and (sent or getattr(self.instance, field)):
                    raise serializers.ValidationError(
                        {field: "A filed referral's details cannot be edited. File a new referral instead."})
            return attrs

        errors = {}
        name = (attrs.get("referrer_name") or "").strip()
        role = attrs.get("referrer_role") or ""
        office = (attrs.get("referrer_office") or "").strip()
        referred_on = attrs.get("referred_on")
        has_file = attrs.get("file") is not None
        typed = bool(name or role or office or referred_on)
        if typed:
            if not name:
                errors["referrer_name"] = ["Type the full name of who referred the child."]
            if not role:
                errors["referrer_role"] = ["Choose the role of who referred the child."]
        elif not has_file:
            errors["file"] = ["Attach the case referral file or type who referred the child."]
        if referred_on is not None:
            child = attrs.get("child")
            if referred_on > timezone.localdate():
                errors["referred_on"] = ["The date of the referral cannot be in the future."]
            elif child is not None and child.birth_date and referred_on < child.birth_date:
                errors["referred_on"] = ["The date of the referral cannot be before the child was born."]
        if errors:
            raise serializers.ValidationError(errors)
        attrs["referrer_name"], attrs["referrer_office"] = name, office
        return attrs


class RemarkNoteSerializer(serializers.ModelSerializer):
    child_name = serializers.CharField(source="child.fullname", read_only=True)
    author_name = serializers.CharField(source="author.fullname", read_only=True, default=None)

    class Meta:
        model = RemarkNote
        fields = ["id", "child", "child_name", "author", "author_name",
                  "date", "text", "created_at"]
        read_only_fields = ["author"]


class TreatmentPlanSerializer(serializers.ModelSerializer):
    child_name = serializers.CharField(source="child.fullname", read_only=True)
    author_name = serializers.CharField(source="author.fullname", read_only=True, default=None)

    class Meta:
        model = TreatmentPlan
        fields = ["id", "child", "child_name", "author", "author_name",
                  "objectives", "interventions", "status", "review_date",
                  "created_at", "updated_at"]
        read_only_fields = ["author"]


class ResultEntrySerializer(serializers.ModelSerializer):
    child_name = serializers.CharField(source="child.fullname", read_only=True)
    child_case_type = serializers.CharField(source="child.case_type", read_only=True, default="")
    instrument_title = serializers.CharField(source="instrument.title", read_only=True, default=None)
    entered_by_name = serializers.CharField(source="entered_by.fullname", read_only=True, default=None)

    class Meta:
        model = ResultEntry
        fields = ["id", "child", "child_name", "child_case_type", "pre_assessment",
                  "instrument", "instrument_title", "summary", "classification",
                  "baseline_category", "date", "entered_by", "entered_by_name", "created_at"]
        read_only_fields = ["entered_by"]

    def validate(self, attrs):
        child = attrs.get("child") or (self.instance.child if self.instance else None)
        pa = attrs.get("pre_assessment")
        if pa and child and pa.child_id != child.id:
            raise serializers.ValidationError(
                {"pre_assessment": "That pre-assessment belongs to a different child."})
        return attrs


class OpinionnaireInviteSerializer(serializers.ModelSerializer):
    child_name = serializers.CharField(source="child.fullname", read_only=True)
    template_title = serializers.CharField(source="template.title", read_only=True)
    is_open = serializers.BooleanField(read_only=True)

    class Meta:
        model = OpinionnaireInvite
        fields = ["id", "child", "child_name", "template", "template_title",
                  "token", "status", "answers", "is_open",
                  "expires_at", "submitted_at", "created_at"]
        read_only_fields = ["token", "status", "answers", "expires_at", "submitted_at"]

    def validate_template(self, tpl):
        # Copyright boundary: only agency/government self-report forms may be
        # administered digitally.
        if tpl.form_type != AgencyFormTemplate.SELF_REPORT_GOV:
            raise serializers.ValidationError(
                "Only agency/government self-report forms can be sent to a child. "
                "Published instruments stay on paper.")
        if not tpl.active:
            raise serializers.ValidationError("That form template is inactive.")
        return tpl


class ProblemEntrySerializer(serializers.ModelSerializer):
    child_name = serializers.CharField(source="child.fullname", read_only=True)
    logged_by_name = serializers.CharField(source="logged_by.fullname", read_only=True, default=None)

    class Meta:
        model = ProblemEntry
        fields = ["id", "child", "child_name", "description", "category",
                  "identified_on", "resolved", "logged_by", "logged_by_name", "created_at"]
        read_only_fields = ["logged_by"]


class SelfReportFlagSerializer(serializers.ModelSerializer):
    """A child's own words, flagged as worth reading. Read-only: a flag is
    created by a detector and closed by an acknowledgement, never edited."""
    is_reviewed = serializers.BooleanField(read_only=True)
    child_name = serializers.CharField(source="child.fullname", read_only=True)
    reviewed_by_name = serializers.CharField(
        source="reviewed_by.fullname", read_only=True, default=None)

    class Meta:
        model = SelfReportFlag
        fields = ["id", "child", "child_name", "invite", "question", "answer",
                  "source", "matched", "created_at", "is_reviewed",
                  "reviewed_at", "reviewed_by_name", "review_note"]
        read_only_fields = fields
