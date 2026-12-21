import logging

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import viewsets, status, mixins
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.negotiation import BaseContentNegotiation
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts import capabilities
from accounts.models import Role
from accounts.scoping import hide_earlier_history, role_of as _role, scope_to_visible
from children.models import live_open_pre_assessments
from accounts.permissions import CanManageInstruments, ProgressRecordAccess, writes_case_referrals
from activity.models import ActivityLog
from activity.services import log_activity, tell_record_holder
from clinical.models import (
    InstrumentCatalog, AgencyFormTemplate, ConsentRecord,
    ClinicalInterviewRecord, ProblemEntry, PreAssessment,
    PsychologicalReport, RemarkNote, TreatmentPlan, ResultEntry, CaseReferral,
    OpinionnaireInvite, SelfReportFlag, ReportView,
)
# The extensions a consent scan may be, and the exact type each is served
# as. Keyed off the stored name rather than anything the browser guesses.
_CONSENT_CONTENT_TYPES = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg", "jpeg": "image/jpeg",
    "png": "image/png", "webp": "image/webp",
    "heic": "image/heic", "heif": "image/heif",
}

from clinical import form_import, step_times
from clinical import lifecycle as pa_rules
from clinical.lifecycle import PRE_ASSESSMENT_LIFECYCLE
from clinical.serializers import (
    ALLOWED_CONSENT_EXTENSIONS,
    InstrumentCatalogSerializer, AgencyFormTemplateSerializer,
    ConsentRecordSerializer, ClinicalInterviewRecordSerializer,
    ProblemEntrySerializer, PreAssessmentSerializer,
    PsychologicalReportSerializer, RemarkNoteSerializer,
    TreatmentPlanSerializer, ResultEntrySerializer, CaseReferralSerializer,
    OpinionnaireInviteSerializer, SelfReportFlagSerializer,
)
from clinical.self_report_detection import detect_concerns
from clinical.survey_lifecycle import INVITE_DAYS, INVITE_LIFECYCLE
from clinical.self_report_model_check import start_model_check
from clinical.services import ensure_text, extract_text, readable

logger = logging.getLogger(__name__)

# How much of a Word file the upload check hands back for the form to show.
PREVIEW_CHARS = 20000

# The one answer to "may this record move to another child?" - no, for anyone:
# the owner's decision, 24 Sep 2026. Shared by the clinical records and the
# case referral, which have separate viewsets and must not drift apart.
_STAYS_WITH_CHILD = {"child": "A record stays with the child it was filed for. "
                              "File it again for the right child."}


def _refuse_a_move(serializer):
    """Refuse an update that changes the record's child. Naming the same
    child again is not a move, so a client that sends the whole row back
    still saves."""
    moving_to = serializer.validated_data.get("child")
    if moving_to is not None and moving_to != serializer.instance.child:
        raise ValidationError(_STAYS_WITH_CHILD)


def _serve_attachment(obj):
    """Authenticated download of an uploaded file. MEDIA_URL is never exposed
    directly, so the viewset's queryset scoping is what decides who gets the
    bytes - by the time this runs, that decision is already made.

    The consent scan deliberately does NOT come through here. It is served
    INLINE so the frontend can preview it in a blob viewer, and inline is
    precisely what makes an uploaded .html dangerous - so it carries its own
    content-type allowlist and nosniff header. That is a security decision,
    not a duplication waiting to be folded in.
    """
    from django.http import FileResponse
    if not obj.file:
        # A case referral can be typed details with no file (21 Dec 2026).
        return Response({"detail": "This referral has no file."},
                        status=status.HTTP_404_NOT_FOUND)
    try:
        handle = obj.file.open("rb")
    except (FileNotFoundError, ValueError):
        return Response({"detail": "File is missing from storage."},
                        status=status.HTTP_404_NOT_FOUND)
    return FileResponse(
        handle, as_attachment=True,
        filename=obj.original_filename or obj.file.name.rsplit("/", 1)[-1])




class _OwnedCatalogViewSet(viewsets.ModelViewSet):
    """The two owner-scoped catalogs: instrument titles, and agency forms.

    These were two classes of sixty-odd lines that differed in four strings and
    one default. Everything else - the include_inactive filter, the
    psychologist visibility clause, the ownership check, the forced owner on
    update, deactivate - was duplicated verbatim, comments included. That
    matters more than the line count, because `perform_update`'s comment
    describes a SECURITY control: without the forced owner a psychologist can
    hand their own row into the admin-only shared pool by sending owner=null.
    A control with two implementations is a control that can be fixed in one of
    them.

    The one real difference is kept as a flag rather than smoothed away. When
    an administrator creates a row with no owner, an INSTRUMENT becomes
    agency-wide shared (owner stays null) while a FORM TEMPLATE becomes the
    administrator's own. That asymmetry looks like an oversight and is not:
    the instrument catalog is governance, the form list is authorship.
    """

    permission_classes = [CanManageInstruments]
    pagination_class = None

    model = None
    entity_type = ""            # what the activity log calls one of these
    denied_message = ""         # what a psychologist is told when refused
    owner_defaults_to_creator = False

    def get_queryset(self):
        qs = self.model.objects.all()
        if self.request.query_params.get("include_inactive") != "true":
            qs = qs.filter(active=True)
        if _role(self.request) == Role.PSYCHOLOGIST:
            qs = qs.filter(Q(owner=self.request.user) | Q(owner__isnull=True))
        return qs

    def _log(self, obj, action_name):
        log_activity(self.request.user, action_name, ActivityLog.RECORD,
                     entity_type=self.entity_type, entity_label=obj.title,
                     entity_id=obj.id)

    def _assert_can_write(self, obj):
        # Shared (owner=None) rows are admin-managed; a psychologist may only
        # modify what they own.
        if _role(self.request) == Role.PSYCHOLOGIST and obj.owner_id != self.request.user.id:
            raise PermissionDenied(self.denied_message)

    def perform_create(self, serializer):
        if _role(self.request) == Role.PSYCHOLOGIST:
            obj = serializer.save(owner=self.request.user)
        else:
            owner = serializer.validated_data.get("owner")
            if owner is None and self.owner_defaults_to_creator:
                owner = self.request.user
            obj = serializer.save(owner=owner)
        self._log(obj, ActivityLog.CREATED)

    def perform_update(self, serializer):
        self._assert_can_write(serializer.instance)
        if _role(self.request) == Role.PSYCHOLOGIST:
            # Force the owner so a psychologist cannot self-promote their own
            # row into the admin-only shared pool via owner=null, or hand it to
            # another user, by supplying "owner" in the body.
            obj = serializer.save(owner=self.request.user)
        else:
            obj = serializer.save()
        self._log(obj, ActivityLog.UPDATED)

    def perform_destroy(self, instance):
        self._assert_can_write(instance)
        instance.delete()

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        obj = self.get_object()
        self._assert_can_write(obj)
        obj.active = False
        obj.save(update_fields=["active", "updated_at"])
        self._log(obj, ActivityLog.ARCHIVED)
        return Response({"active": False}, status=status.HTTP_200_OK)


class InstrumentCatalogViewSet(_OwnedCatalogViewSet):
    """Title-only instrument catalog. Psychologists manage their own entries,
    administrators manage all of them (catalog governance).

    There is no `activate` counterpart to deactivate, and there was not really
    one before either: the endpoint existed, no screen called it and no test
    covered it. If reactivating an instrument is wanted, it wants a button.
    """

    model = InstrumentCatalog
    serializer_class = InstrumentCatalogSerializer
    entity_type = "Instrument"
    denied_message = "Shared instruments are managed by the administrator."
    # owner_defaults_to_creator stays False: an administrator creating one with
    # no owner is creating an agency-wide shared instrument, deliberately.


class AgencyFormTemplateViewSet(_OwnedCatalogViewSet):
    """Agency-authored form templates (consent, clinical interview, ...).
    Same ownership rules as the catalog; attestation enforced by the serializer."""

    model = AgencyFormTemplate
    serializer_class = AgencyFormTemplateSerializer
    entity_type = "AgencyForm"
    denied_message = "Official agency forms can only be edited by an administrator."
    # Unlike the catalog: an ownerless form an administrator creates is theirs.
    owner_defaults_to_creator = True

    def get_queryset(self):
        qs = super().get_queryset()
        form_type = self.request.query_params.get("type")
        return qs.filter(form_type=form_type) if form_type else qs

    @action(detail=False, methods=["post"], url_path="import",
            parser_classes=[MultiPartParser, FormParser])
    def import_file(self, request):
        """Read an uploaded form (Word or PDF) and propose a template from it
        - the Clinical interview step's "Upload a template". Saves nothing:
        the draft goes to a review dialog, and saving is the ordinary create
        above, attestation and ownership included (clinical/form_import.py).
        """
        upload = request.FILES.get("file")
        if upload is None:
            return Response({"file": "Choose the form to upload."}, status=400)
        name = (upload.name or "").lower()
        if name.endswith(".doc"):
            return Response({"file": "Word 97-2003 files (.doc) cannot be read. "
                                     "Open it in Word and save it as .docx, then upload that."},
                            status=400)
        if not readable(name):
            return Response({"file": "Upload the form as a Word (.docx) or PDF file."}, status=400)
        if upload.size > form_import.MAX_UPLOAD_BYTES:
            return Response({"file": "The file is over 5 MB. A form this size is "
                                     "not a form - check it is the right file."}, status=400)
        form_type = request.data.get("form_type") or AgencyFormTemplate.CLINICAL_INTERVIEW
        if form_type not in dict(AgencyFormTemplate.TYPE_CHOICES):
            return Response({"form_type": "Unknown form type."}, status=400)
        text = extract_text(upload, name)
        if not text:
            return Response({"file": "No text could be read from this file. If it is a "
                                     "scan, type the form in on the Instruments page instead."},
                            status=400)
        stem = (upload.name or "").rsplit(".", 1)[0].replace("-", " ").replace("_", " ").strip()
        draft = form_import.draft_from_text(text, fallback_title=stem)
        if not draft["fields"]:
            return Response({"file": "No questions were found in this file. Each "
                                     "question should be on its own line."}, status=400)
        return Response({**draft, "form_type": form_type, "source": upload.name})


class _ChildScopedClinicalViewSet(viewsets.ModelViewSet):
    """Shared behavior for per-child clinical records (consent, interview,
    problems): read admin/staff/psychologist (psychologist scoped to assigned
    children); write admin or the child's assigned psychologist."""
    permission_classes = [ProgressRecordAccess]
    pagination_class = None
    model = None
    author_field = None  # set by subclass: who recorded the row
    # The carry-history control (accounts.scoping.hide_earlier_history). On by
    # default so a new record type is covered unless it says otherwise; only
    # the child's page applied it until 27 Sep 2026, and every endpoint here
    # served the rows that page hid - to read, to download and to edit.
    hides_history = True

    def get_queryset(self):
        # The author comes along with the child, because every serializer in
        # this family renders `author.fullname`. Without it the list runs one
        # extra query per row: /api/remarks/ measured 306 queries for 303
        # rows, and 3 with this line. Locally that is cheap SQLite; in
        # production it is one network round-trip each, to another region.
        qs = self.model.objects.select_related("child")
        if self.author_field:
            qs = qs.select_related(self.author_field)
        child_id = self.request.query_params.get("child")
        if child_id:
            if not str(child_id).isdigit():
                return qs.none()
            qs = qs.filter(child_id=child_id)
        qs = scope_to_visible(qs, self.request)
        if self.hides_history:
            qs = hide_earlier_history(qs, self.request, self.author_field)
        return qs

    def _assert_can_write(self, child):
        role = _role(self.request)
        if role == Role.ADMINISTRATOR:
            return
        if role == Role.PSYCHOLOGIST and child.assigned_psychologist_id == self.request.user.id:
            return
        raise PermissionDenied("You can only manage clinical records for your assigned children.")

    def perform_create(self, serializer):
        self._assert_can_write(serializer.validated_data["child"])
        obj = serializer.save(**{self.author_field: self.request.user})
        log_activity(self.request.user, ActivityLog.CREATED, ActivityLog.RECORD,
                     entity_type=self.model.__name__, entity_label=obj.child.fullname,
                     entity_id=obj.id, recipient=obj.child.assigned_psychologist)

    def perform_update(self, serializer):
        self._assert_can_write(serializer.instance.child)
        # A record stays with the child it was filed for, whoever asks - the
        # owner's decision, 24 Sep 2026. `child` is writable on update, and
        # checking only where a record WAS once let one PATCH put a report on a
        # child who was not the editor's; even between an editor's own children
        # a move would leave one child's record in another's file, logged only
        # as "updated".
        _refuse_a_move(serializer)
        obj = serializer.save()
        log_activity(self.request.user, ActivityLog.UPDATED, ActivityLog.RECORD,
                     entity_type=self.model.__name__, entity_label=obj.child.fullname,
                     entity_id=obj.id, recipient=obj.child.assigned_psychologist)


class _StepMoved(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = ("This pre-assessment was moved to another step in another "
                      "tab. Reload to continue.")


class _LostTheRace(Exception):
    """Somebody completed the pre-assessment first."""


class _NoInstruments(Exception):
    pass


class _ConsentUnsigned(Exception):
    """The linked consent stopped being signed while it was completed."""


class PreAssessmentViewSet(_ChildScopedClinicalViewSet):
    model = PreAssessment
    serializer_class = PreAssessmentSerializer
    author_field = "psychologist"

    def get_queryset(self):
        return (super().get_queryset().prefetch_related("instruments", "step_times")
                .select_related("consent", "interview"))

    def create(self, request, *args, **kwargs):
        """Resume the psychologist's own in-progress pre-assessment for this
        child instead of starting a duplicate — the wizard calls this every
        time it's (re)opened for a child, including after navigating away."""
        child_id = request.data.get("child")
        if child_id and str(child_id).isdigit():
            # Through get_queryset() so assignment scoping still applies if the
            # child has since been reassigned away from this psychologist.
            # Only an OPEN row (pending or in progress) that is newer than the
            # child's newest completed pre-assessment is resumed - the same
            # rule Child.pre_assessment_progress() uses. An older open row is
            # abandoned; resuming it would show a finished child as mid-way.
            visible = list(self.get_queryset().filter(child_id=child_id))
            mine = [p for p in live_open_pre_assessments(visible)
                    if p.psychologist_id == request.user.id]
            existing = max(mine, key=lambda p: (p.created_at, p.id), default=None)
            if existing:
                return Response(self.get_serializer(existing).data, status=status.HTTP_200_OK)
        return super().create(request, *args, **kwargs)

    def perform_update(self, serializer):
        """Write only the fields this request changed, and never over a
        completion that landed in between.

        serializer.save() writes every column of the row it loaded, so a PATCH
        of the wizard step that was read before /complete/ committed wrote
        status back to in_progress and cleared completed_at. A row that was
        open when read is updated only while it is still open in the database.
        """
        instance = serializer.instance
        self._assert_can_write(instance.child)
        _refuse_a_move(serializer)
        data = dict(serializer.validated_data)
        data.pop("child", None)
        instruments = data.pop("instruments", None)
        was_open = instance.status != PreAssessment.COMPLETED
        now = timezone.now()
        with transaction.atomic():
            rows = PreAssessment.objects.filter(pk=instance.pk)
            if was_open:
                rows = rows.exclude(status=PreAssessment.COMPLETED)
            moves_step = bool(data.get("current_step")) and \
                data["current_step"] != instance.current_step
            if moves_step:
                # Based on a stale read (another tab moved it): match nothing.
                rows = rows.filter(current_step=instance.current_step)
            if not rows.update(updated_at=now, **data):
                if moves_step and PreAssessment.objects.filter(pk=instance.pk).exclude(
                        status=PreAssessment.COMPLETED).exists():
                    raise _StepMoved()
                raise ValidationError({
                    "detail": "This pre-assessment is completed; it no longer changes."})
            instruments_changed = False
            if instruments is not None:
                before = {i.pk for i in instance.instruments.all()}
                instance.instruments.set(instruments)
                instruments_changed = before != {i.pk for i in instruments}
            # The tracker: same transaction, same instant, only for a write
            # that really landed on an open row, and only for a field the
            # request actually changed (the wizard resends what it holds).
            new_step = data.get("current_step")
            if new_step and new_step != instance.current_step:
                step_times.entered(instance, new_step, now)
                step_times.moved_past(instance, instance.current_step, new_step, now)
            for field, step in (("consent", "consent"), ("interview", "interview"),
                                ("notes", "review")):
                if field in data and data[field] != getattr(instance, field):
                    step_times.edited(instance, step, now)
            if instruments_changed:
                step_times.edited(instance, "instruments", now)
        for name, value in data.items():
            setattr(instance, name, value)
        instance.updated_at = now
        log_activity(self.request.user, ActivityLog.UPDATED, ActivityLog.RECORD,
                     entity_type="PreAssessment", entity_label=instance.child.fullname,
                     entity_id=instance.id, recipient=instance.child.assigned_psychologist)

    def perform_create(self, serializer):
        self._assert_can_write(serializer.validated_data["child"])
        obj = serializer.save(psychologist=self.request.user, status=PreAssessment.IN_PROGRESS)
        log_activity(self.request.user, ActivityLog.CREATED, ActivityLog.RECORD,
                     entity_type="PreAssessment", entity_label=obj.child.fullname,
                     entity_id=obj.id, recipient=obj.child.assigned_psychologist)
        step_times.entered(obj, PreAssessment.STEP_CONSENT, obj.created_at or timezone.now())

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        """Mark the pre-assessment completed. Requires a SIGNED consent and at
        least one instrument title selected."""
        obj = self.get_object()
        self._assert_can_write(obj.child)
        if obj.status == PreAssessment.COMPLETED:
            return Response({"detail": "Already completed."}, status=status.HTTP_400_BAD_REQUEST)
        problems = pa_rules.completion_problems(obj)
        if problems:
            field, sentence = problems[0]
            return Response({field: sentence}, status=status.HTTP_400_BAD_REQUEST)
        try:
            with transaction.atomic():
                # Lock the consent first, as the consent edit and delete do, so
                # the three take their locks in the same order.
                if obj.consent_id:
                    list(ConsentRecord.objects.select_for_update().filter(pk=obj.consent_id))
                moved = PRE_ASSESSMENT_LIFECYCLE.move(
                    obj, PreAssessment.COMPLETED, extra={"completed_at": timezone.now()})
                if not moved:
                    raise _LostTheRace()
                # The consent and the instruments can change between the check
                # above and the move. Look again, as they are now, and take the
                # completion back if either no longer holds.
                consent_id = (PreAssessment.objects.filter(pk=obj.pk)
                              .values_list("consent_id", flat=True).first())
                signed = ConsentRecord.objects.filter(
                    pk=consent_id, status=ConsentRecord.SIGNED).exists()
                if not signed:
                    raise _ConsentUnsigned()
                if not PreAssessment.instruments.through.objects.filter(
                        preassessment_id=obj.pk).exists():
                    raise _NoInstruments()
                # The tracker closes the last step in the same transaction, so
                # a completion taken back above leaves no stamp behind.
                step_times.finished(obj, obj.completed_at)
        except _LostTheRace:
            return Response({"detail": pa_rules.LOST_RACE}, status=status.HTTP_409_CONFLICT)
        except _NoInstruments:
            return Response({"instruments": pa_rules.INSTRUMENT_REQUIRED},
                            status=status.HTTP_400_BAD_REQUEST)
        except _ConsentUnsigned:
            return Response({"consent": pa_rules.CONSENT_REQUIRED},
                            status=status.HTTP_400_BAD_REQUEST)
        # The prefetch was read before the stamp; serve the new one.
        getattr(obj, "_prefetched_objects_cache", {}).pop("step_times", None)
        log_activity(request.user, ActivityLog.UPDATED, ActivityLog.RECORD,
                     entity_type="PreAssessment", entity_label=obj.child.fullname,
                     entity_id=obj.id, recipient=obj.child.assigned_psychologist)
        return Response(PreAssessmentSerializer(obj).data)

    def destroy(self, request, *args, **kwargs):
        """A completed pre-assessment is part of the record. The delete is
        conditional on it still being open, so one completed a moment ago is
        refused too."""
        obj = self.get_object()
        self._assert_can_write(obj.child)
        if obj.status == PreAssessment.COMPLETED:
            return Response({"detail": pa_rules.CANNOT_DELETE}, status=status.HTTP_409_CONFLICT)
        with transaction.atomic():
            gone, _ = (PreAssessment.objects.filter(pk=obj.pk)
                       .exclude(status=PreAssessment.COMPLETED).delete())
        if not gone:
            return Response({"detail": pa_rules.CANNOT_DELETE}, status=status.HTTP_409_CONFLICT)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ConsentRecordViewSet(_ChildScopedClinicalViewSet):
    model = ConsentRecord
    serializer_class = ConsentRecordSerializer
    author_field = "recorded_by"
    # A guardian's signature is not a colleague's opinion, and the next
    # psychologist's pre-assessment needs it on file.
    hides_history = False
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def perform_update(self, serializer):
        """Lock the consent, then look again at whether a completed
        pre-assessment rests on it; the check in validate() ran unlocked."""
        self._assert_can_write(serializer.instance.child)
        _refuse_a_move(serializer)
        with transaction.atomic():
            list(ConsentRecord.objects.select_for_update().filter(pk=serializer.instance.pk))
            new_status = serializer.validated_data.get("status")
            if (new_status and new_status != ConsentRecord.SIGNED
                    and serializer.instance.pre_assessments.filter(
                        status=PreAssessment.COMPLETED).exists()):
                raise ValidationError({"status": pa_rules.CONSENT_STAYS_SIGNED})
            obj = serializer.save()
        log_activity(self.request.user, ActivityLog.UPDATED, ActivityLog.RECORD,
                     entity_type=self.model.__name__, entity_label=obj.child.fullname,
                     entity_id=obj.id, recipient=obj.child.assigned_psychologist)

    def destroy(self, request, *args, **kwargs):
        """A consent a completed pre-assessment was completed with is its
        evidence; deleting it would unlink it (SET_NULL) from the record."""
        obj = self.get_object()
        self._assert_can_write(obj.child)
        with transaction.atomic():
            list(ConsentRecord.objects.select_for_update().filter(pk=obj.pk))
            if obj.pre_assessments.filter(status=PreAssessment.COMPLETED).exists():
                return Response({"detail": pa_rules.CONSENT_IS_EVIDENCE},
                                status=status.HTTP_409_CONFLICT)
            obj.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        """Authenticated serving of the signed-consent scan. Served inline
        (not as an attachment) so the frontend can preview it in a blob
        viewer/iframe instead of triggering a file download."""
        from django.http import FileResponse
        obj = self.get_object()
        if not obj.scan:
            return Response({"detail": "No scan attached to this consent."},
                            status=status.HTTP_404_NOT_FOUND)
        try:
            handle = obj.scan.open("rb")
        except (FileNotFoundError, ValueError):
            return Response({"detail": "File is missing from storage."},
                            status=status.HTTP_404_NOT_FOUND)

        # Inline is what makes the preview work, and it is also what makes an
        # uploaded .html dangerous: the frontend renders this response in an
        # iframe from a blob: URL, and a blob inherits the app's origin. The
        # upload is now restricted (ConsentRecordSerializer.validate_scan), but
        # rows predating that restriction are still in storage, so the decision
        # is made again here on the way out rather than trusted from the way in.
        name = obj.scan.name.rsplit("/", 1)[-1]
        ext = (name.rsplit(".", 1)[-1] if "." in name else "").lower()
        previewable = ext in ALLOWED_CONSENT_EXTENSIONS
        response = FileResponse(
            handle,
            as_attachment=not previewable,
            filename=name,
            # Never let the browser pick: a guessed text/html renders, and
            # nosniff only stops the guess when the header is already right.
            content_type=(_CONSENT_CONTENT_TYPES.get(ext) if previewable
                          else "application/octet-stream"),
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


class ClinicalInterviewRecordViewSet(_ChildScopedClinicalViewSet):
    model = ClinicalInterviewRecord
    serializer_class = ClinicalInterviewRecordSerializer
    author_field = "interviewer"


class ProblemEntryViewSet(_ChildScopedClinicalViewSet):
    model = ProblemEntry
    serializer_class = ProblemEntrySerializer
    author_field = "logged_by"
    # The presenting problems are the case, not an opinion about it; the
    # child's page has always shown them whoever logged them.
    hides_history = False

    # The tracker: a problem added, changed or removed while the psychologist
    # is on the "Presenting problems" step is an edit of that step.
    def _track(self, child_id):
        pa = step_times.open_pre_assessment_at_problems(child_id, self.request.user)
        if pa is not None:
            step_times.edited(pa, "problems", timezone.now())

    def perform_create(self, serializer):
        super().perform_create(serializer)
        self._track(serializer.instance.child_id)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        self._track(serializer.instance.child_id)

    def perform_destroy(self, instance):
        child_id = instance.child_id
        super().perform_destroy(instance)
        self._track(child_id)


def _record_view(report, user):
    """Note that `user` opened `report` (file or text). One row per person;
    a repeat moves the last time and the count with one UPDATE, so two opens at
    once both count. Never raises: a receipt must not stop somebody reading."""
    from django.db import IntegrityError
    from django.db.models import F
    try:
        now = timezone.now()
        rows = ReportView.objects.filter(report=report, user=user)
        if rows.update(last_viewed_at=now, views=F("views") + 1):
            return
        try:
            with transaction.atomic():
                ReportView.objects.create(report=report, user=user,
                                          first_viewed_at=now, last_viewed_at=now)
        except IntegrityError:
            rows.update(last_viewed_at=now, views=F("views") + 1)
    except Exception:                                            # noqa: BLE001
        logger.exception("Could not record that a report was opened")


class PsychologicalReportViewSet(_ChildScopedClinicalViewSet):
    model = PsychologicalReport
    serializer_class = PsychologicalReportSerializer
    author_field = "author"
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        # `check` is also the Word preview for case referrals, which a social
        # worker uploads, so Staff may POST to it (and only it). Everything
        # else on this viewset keeps ProgressRecordAccess.
        if getattr(self, "action", None) == "check":
            return [IsAuthenticated()]
        return super().get_permissions()

    def get_queryset(self):
        return super().get_queryset().prefetch_related("views__user__role")

    def _findings(self, text, child):
        """clinical.report_check against the children this caller can see -
        never wider, or the check would answer "is there a record for this
        name?" for children the caller has no access to."""
        from clinical.report_check import check_for
        return check_for(self.request, text, child)

    def perform_create(self, serializer):
        child = serializer.validated_data["child"]
        self._assert_can_write(child)
        upload = serializer.validated_data["file"]
        extracted = extract_text(upload)
        obj = serializer.save(author=self.request.user,
                              original_filename=upload.name,
                              extracted_text=extracted,
                              check_findings=self._findings(extracted, child))
        log_activity(self.request.user, ActivityLog.CREATED, ActivityLog.RECORD,
                     entity_type="PsychologicalReport", entity_label=obj.child.fullname,
                     entity_id=obj.id, recipient=obj.child.assigned_psychologist)
        self._tell_social_worker(obj)

    def _tell_social_worker(self, obj):
        """The child's social worker is told a report was filed: a bell line
        addressed to them (their feed shows only Child, Assignment and
        CaseStudy lines of their records, so the psychologist's line never
        reaches it) and the `report_filed` email. Not for their own upload."""
        from accounts import email_notifications
        worker = obj.child.social_worker
        if worker is None or not worker.is_active or worker.pk == self.request.user.pk:
            return
        log_activity(self.request.user, ActivityLog.CREATED, ActivityLog.RECORD,
                     entity_type="PsychologicalReport", entity_label=obj.child.fullname,
                     entity_id=obj.id, recipient=worker)
        email_notifications.report_filed(obj, worker, by=self.request.user)

    @action(detail=False, methods=["post"])
    def check(self, request):
        """What the check says about a file before it is filed. Saves nothing.

        The upload form asks this first, so a report carrying another child's
        name is caught while it can still be swapped for the right file,
        rather than after it is in the case file.
        """
        from children.models import Child
        child_id = request.data.get("child")
        child = (scope_to_visible(Child.objects.all(), request, path=None)
                 .filter(pk=child_id).first() if str(child_id).isdigit() else None)
        if child is None:
            return Response({"child": "Choose a child."}, status=status.HTTP_400_BAD_REQUEST)
        # A social worker reaches this only to preview a Word CASE REFERRAL
        # (the upload drawer shares this endpoint). They may not write reports,
        # so the write check is skipped; the child is already narrowed to their
        # own records above, and the report check never runs for them.
        is_staff = _role(request) in capabilities.SOCIAL_WORK
        if not is_staff:
            self._assert_can_write(child)
        upload = request.FILES.get("file")
        if upload is None:
            return Response({"file": "Choose a file."}, status=status.HTTP_400_BAD_REQUEST)
        self.get_serializer().validate_file(upload)
        text = extract_text(upload)
        # The same words the /text/ endpoint gives for a Word file, so the form
        # can show the file before it is filed. A PDF is shown by the browser
        # from the chosen file, so it carries no text here.
        preview = text[:PREVIEW_CHARS] if text and upload.name.lower().endswith(".docx") else ""
        return Response({"readable": bool(text),
                         "findings": [] if is_staff or not text else self._findings(text, child),
                         "preview_text": preview})

    @action(detail=True, methods=["post"], url_path="review-check")
    def review_check(self, request, pk=None):
        """Somebody who may edit this report has looked at what the check
        found. The findings stay on the row; only the flag goes."""
        obj = self.get_object()
        self._assert_can_write(obj.child)
        obj.check_reviewed = True
        obj.save(update_fields=["check_reviewed"])
        return Response(self.get_serializer(obj).data)

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        obj = self.get_object()
        response = _serve_attachment(obj)
        if response.status_code == 200:
            _record_view(obj, request.user)
        return response

    @action(detail=True, methods=["get"])
    def text(self, request, pk=None):
        """The report's words, for reading it on screen without downloading
        the file (24 Sep 2026). Same object, same scope as `download`: whoever
        may fetch the file may read its text, nobody else. A Word 97-2003 file
        cannot be read and says so; the screen then offers the download.
        Opening it is recorded, as the download is."""
        obj = self.get_object()
        body = ensure_text(obj)
        _record_view(obj, request.user)
        return Response({"filename": obj.original_filename, "text": body,
                         "readable": bool(body.strip())})


class _TakeFirstRenderer(BaseContentNegotiation):
    """DRF reads `?format=` as a renderer suffix and answers 404 for one it has
    no renderer for. The document route uses `format` for docx/pdf itself, so
    negotiation must not look at it."""

    def select_parser(self, request, parsers):
        return parsers[0]

    def select_renderer(self, request, renderers, format_suffix=None):
        return renderers[0], renderers[0].media_type


class CaseReferralViewSet(viewsets.ModelViewSet):
    """The social worker's side of the split-view document area:
    write admin/staff, read all three roles (psychologist scoped to
    assigned children)."""
    permission_classes = [IsAuthenticated]
    pagination_class = None
    serializer_class = CaseReferralSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        qs = CaseReferral.objects.select_related("child", "uploaded_by")
        child_id = self.request.query_params.get("child")
        if child_id:
            if not str(child_id).isdigit():
                return qs.none()
            qs = qs.filter(child_id=child_id)
        qs = scope_to_visible(qs, self.request)
        return qs

    def _assert_can_write(self):
        if not writes_case_referrals(self.request):
            raise PermissionDenied("Only social workers or administrators upload case referrals.")

    def perform_create(self, serializer):
        self._assert_can_write()
        # A social worker files referrals for their own records only - the
        # referral is what unlocks a child's calendar, and a record they
        # cannot open is not theirs to unlock (accounts/scoping.py).
        from children.models import Child
        child = serializer.validated_data["child"]
        if not scope_to_visible(Child.objects.filter(pk=child.pk), self.request,
                                path=None).exists():
            raise PermissionDenied("You can only file a referral for a child in your own records.")
        upload = serializer.validated_data.get("file")
        if upload is not None:
            obj = serializer.save(uploaded_by=self.request.user,
                                  original_filename=upload.name,
                                  extracted_text=extract_text(upload))
        else:
            # Typed details only: no file, no text, nothing to summarise.
            obj = serializer.save(uploaded_by=self.request.user, file=None,
                                  original_filename="", extracted_text="")
        # Worded as the file one is: the child, never the referrer's name.
        log_activity(self.request.user, ActivityLog.CREATED, ActivityLog.RECORD,
                     entity_type="CaseReferral", entity_label=obj.child.fullname,
                     entity_id=obj.id, recipient=obj.child.assigned_psychologist)
        tell_record_holder(self.request.user, ActivityLog.CREATED, child=obj.child,
                           entity_type="CaseReferral", entity_label=obj.child.fullname,
                           entity_id=obj.id)

    def perform_update(self, serializer):
        self._assert_can_write()
        # Fixed to its child like every clinical record. A referral is also
        # what lets a child's sessions be booked, so a moved one would quietly
        # unlock one child's calendar and lock another's.
        _refuse_a_move(serializer)
        serializer.save()

    def perform_destroy(self, instance):
        self._assert_can_write()
        instance.delete()

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        return _serve_attachment(self.get_object())

    @action(detail=True, methods=["get"], content_negotiation_class=_TakeFirstRenderer)
    def document(self, request, pk=None):
        """GET /api/case-referrals/<id>/document/?format=docx|pdf - the typed
        details as a printable Case Referral form (21 Dec 2026). Same queryset
        as `download`, so whoever can see the referral may get the form. Built
        from what is on file each time; nothing is stored."""
        from django.http import HttpResponse
        from clinical import referral_document
        obj = self.get_object()
        fmt = request.query_params.get("format", "pdf")
        if fmt not in ("docx", "pdf"):
            raise ValidationError({"format": ["Choose docx or pdf."]})
        if not obj.referrer_name.strip():
            return Response({"detail": "This referral has no typed details to put in a form."},
                            status=status.HTTP_404_NOT_FOUND)
        if fmt == "docx":
            data = referral_document.render_docx(obj)
            ctype = ("application/vnd.openxmlformats-officedocument."
                     "wordprocessingml.document")
        else:
            data = referral_document.render_pdf(obj)
            ctype = "application/pdf"
        response = HttpResponse(data, content_type=ctype)
        name = referral_document.filename(obj, fmt)
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        response["Cache-Control"] = "no-store"
        return response


class RemarkNoteViewSet(_ChildScopedClinicalViewSet):
    model = RemarkNote
    serializer_class = RemarkNoteSerializer
    author_field = "author"


class TreatmentPlanViewSet(_ChildScopedClinicalViewSet):
    model = TreatmentPlan
    serializer_class = TreatmentPlanSerializer
    author_field = "author"


class ResultEntryViewSet(_ChildScopedClinicalViewSet):
    model = ResultEntry
    serializer_class = ResultEntrySerializer
    author_field = "entered_by"

    def get_queryset(self):
        return super().get_queryset().select_related("instrument", "entered_by", "child")


def survey_templates_for(request, child):
    """The self-report forms this requester may send to this child.

    Active Self-Report (Government Form) templates only: shared ones (no
    owner), the child's assigned psychologist's, and the requester's own. An
    administrator, who can already read every template, may use any. This is
    the one rule behind both the picker (`templates/`) and invite creation,
    so a social worker - who may not read /form-templates/ and so cannot see
    a psychologist's private forms - can still start a survey without being
    shown, or able to attach, a form that is not for this child.
    """
    qs = AgencyFormTemplate.objects.filter(
        form_type=AgencyFormTemplate.SELF_REPORT_GOV, active=True)
    if _role(request) != Role.ADMINISTRATOR:
        allowed = Q(owner__isnull=True) | Q(owner=request.user)
        if child.assigned_psychologist_id:
            allowed |= Q(owner_id=child.assigned_psychologist_id)
        qs = qs.filter(allowed)
    return qs.order_by("title", "id")


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "That changed while you were looking at it."


class OpinionnaireInviteViewSet(viewsets.ModelViewSet):
    """QR survey invites. Created by staff/admin (intake) or the assigned
    psychologist; answers arrive through the public token endpoints."""
    permission_classes = [IsAuthenticated]
    pagination_class = None
    serializer_class = OpinionnaireInviteSerializer
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_queryset(self):
        qs = OpinionnaireInvite.objects.select_related("child", "template")
        child_id = self.request.query_params.get("child")
        if child_id:
            if not str(child_id).isdigit():
                return qs.none()
            qs = qs.filter(child_id=child_id)
        qs = scope_to_visible(qs, self.request)
        return qs

    def _assert_can_write(self, child):
        role = _role(self.request)
        if role == Role.ADMINISTRATOR:
            return
        # A social worker, for their own records (accounts/scoping.py); the
        # RACC Officer, for any record (capabilities.works_record).
        if capabilities.works_record(self.request.user, child):
            return
        if role == Role.PSYCHOLOGIST and child.assigned_psychologist_id == self.request.user.id:
            return
        raise PermissionDenied("You cannot create survey invites for this child.")

    @action(detail=False, methods=["get"], url_path="templates")
    def templates(self, request):
        """GET /api/opinionnaire-invites/templates/?child=<id> - the forms a
        survey for this child may use, as [{id, title}] and nothing more."""
        from children.models import Child
        child_id = request.query_params.get("child")
        if not str(child_id or "").isdigit():
            raise ValidationError({"child": "Say which child the survey is for."})
        child = get_object_or_404(scope_to_visible(Child.objects.all(), request, path=None),
                                  pk=child_id)
        self._assert_can_write(child)
        return Response([{"id": t.id, "title": t.title}
                         for t in survey_templates_for(request, child)])

    def perform_create(self, serializer):
        from datetime import timedelta
        from django.utils import timezone
        child = serializer.validated_data["child"]
        self._assert_can_write(child)
        if not survey_templates_for(self.request, child).filter(
                pk=serializer.validated_data["template"].pk).exists():
            raise ValidationError(
                {"template": "That form cannot be used for this child. "
                             "Choose one of the self-report forms offered for them."})
        obj = serializer.save(created_by=self.request.user,
                              expires_at=timezone.now() + timedelta(days=INVITE_DAYS))
        log_activity(self.request.user, ActivityLog.CREATED, ActivityLog.RECORD,
                     entity_type="OpinionnaireInvite", entity_label=obj.child.fullname,
                     entity_id=obj.id, recipient=obj.child.assigned_psychologist)
        tell_record_holder(self.request.user, ActivityLog.CREATED, child=obj.child,
                           entity_type="OpinionnaireInvite", entity_label=obj.child.fullname,
                           entity_id=obj.id)

    def perform_destroy(self, instance):
        self._assert_can_write(instance.child)
        if instance.status == OpinionnaireInvite.SUBMITTED:
            # Deleting it would cascade the child's flags with it.
            raise Conflict("A survey that was answered is part of the child's "
                           "record and cannot be deleted.")
        instance.delete()


def _flag_self_report(invite, answers):
    """Create a lexicon flag for every (question, answer) pair that fires.

    One flag per question: `matched` names the first phrase that fired, which
    is what a reviewer needs to see why. The unique constraint makes this safe
    to call again over the same submission.
    """
    for question, answer in (answers or {}).items():
        for hit in detect_concerns(question, answer):
            SelfReportFlag.objects.get_or_create(
                invite=invite, question=question,
                source=SelfReportFlag.LEXICON,
                defaults={"child": invite.child, "answer": answer,
                          "matched": hit["phrase"]})
            break


class PublicOpinionnaireView(viewsets.ViewSet):
    """Unauthenticated, token-gated survey endpoints for the child's device.
    Exposes the agency form fields and the child's FIRST NAME only."""
    permission_classes = []
    authentication_classes = []

    def _get_invite(self, token):
        try:
            return OpinionnaireInvite.objects.select_related("child", "template").get(token=token)
        except OpinionnaireInvite.DoesNotExist:
            return None

    def retrieve(self, request, pk=None):
        invite = self._get_invite(pk)
        if invite is None:
            return Response({"detail": "This survey link is not valid."},
                            status=status.HTTP_404_NOT_FOUND)
        if not invite.is_open:
            return Response({"detail": "This survey link has expired or was already answered."},
                            status=status.HTTP_410_GONE)
        return Response({
            "first_name": (invite.child.fullname or "").split(" ")[0],
            "title": invite.template.title,
            "fields": invite.template.fields,
        })

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        from django.utils import timezone
        invite = self._get_invite(pk)
        if invite is None:
            return Response({"detail": "This survey link is not valid."},
                            status=status.HTTP_404_NOT_FOUND)
        if not invite.is_open:
            return Response({"detail": "This survey link has expired or was already answered."},
                            status=status.HTTP_410_GONE)
        answers = request.data.get("answers")
        if not isinstance(answers, dict) or not answers:
            return Response({"answers": "Provide the survey answers."},
                            status=status.HTTP_400_BAD_REQUEST)
        # Keep only answers for fields defined on the template; cap length.
        labels = {f.get("label") for f in (invite.template.fields or [])}
        cleaned = {k: str(v)[:2000] for k, v in answers.items() if k in labels}
        if not cleaned:
            # Nothing matches the form as it is now: keep the link for another go.
            return Response(
                {"detail": "The questions changed while this page was open. "
                           "Reload the page to answer them again."},
                status=status.HTTP_400_BAD_REQUEST)
        now = timezone.now()
        lifecycle = INVITE_LIFECYCLE
        if not lifecycle.allows(OpinionnaireInvite.PENDING, OpinionnaireInvite.SUBMITTED):
            raise ValueError("survey link table forbids answering")
        # Conditional on still pending and still within its expiry, so a second
        # device or a double send loses and nothing below runs twice.
        won = OpinionnaireInvite.objects.filter(
            pk=invite.pk, status=OpinionnaireInvite.PENDING, expires_at__gt=now,
        ).update(status=OpinionnaireInvite.SUBMITTED, answers=cleaned, submitted_at=now)
        if not won:
            # Still pending means the link expired between the read and the
            # write: nothing was stored, so the child must not be thanked.
            still_pending = OpinionnaireInvite.objects.filter(
                pk=invite.pk, status=OpinionnaireInvite.PENDING).exists()
            if still_pending:
                return Response({"detail": "This survey link has expired or was already answered."},
                                status=status.HTTP_410_GONE)
            return Response({"detail": "These answers were already sent."},
                            status=status.HTTP_409_CONFLICT)

        # The lexicon runs here: deterministic, sub-millisecond, and the floor
        # that holds when the model is unavailable. Nothing it does may fail
        # the request — losing a child's answers to a detector bug would be far
        # worse than missing a flag.
        try:
            _flag_self_report(invite, cleaned)
        except Exception:                                    # noqa: BLE001
            logger.exception("Self-report flagging failed for invite %s", invite.pk)

        # The model runs out of band. A child on her own device does not wait.
        try:
            start_model_check(invite.pk)
        except Exception:                                    # noqa: BLE001
            logger.exception("Self-report model check could not start")

        return Response({"status": "submitted"})


class SelfReportFlagViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """A child's own words, flagged as worth reading.

    Deliberately NOT a `_ChildScopedClinicalViewSet`: self-reports are exempt
    from the carry-history control. That control spares a newly assigned
    psychologist a colleague's prior opinions; it must not hide the child from
    the person now responsible for her.
    """
    serializer_class = SelfReportFlagSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        qs = (SelfReportFlag.objects
              .select_related("child", "reviewed_by").order_by("-created_at"))
        child_id = self.request.query_params.get("child")
        if child_id:
            if not str(child_id).isdigit():
                return qs.none()
            qs = qs.filter(child_id=child_id)
        # Scope from the caller, never from a parameter.
        qs = scope_to_visible(qs, self.request)
        return qs

    @action(detail=True, methods=["post"])
    def acknowledge(self, request, pk=None):
        flag = self.get_queryset().filter(pk=pk).first()
        if flag is None:
            return Response({"detail": "Not found."},
                            status=status.HTTP_404_NOT_FOUND)
        # First acknowledgement wins: a conditional UPDATE, so the first reader
        # is never overwritten by whoever clicked next, even at the same moment.
        SelfReportFlag.objects.filter(pk=flag.pk, reviewed_at__isnull=True).update(
                reviewed_by=request.user, reviewed_at=timezone.now(),
                review_note=str(request.data.get("note") or "")[:2000])
        flag = self.get_queryset().get(pk=flag.pk)
        return Response(SelfReportFlagSerializer(flag).data)
