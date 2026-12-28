import time
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q
from django.http import Http404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from accounts import capabilities, email_notifications, sms_notifications
from accounts.capabilities import may_close_case
from accounts.display import display_name, entered_name
from accounts.models import Role
from accounts.permissions import ChildRecordAccess
from accounts.scoping import role_of, role_of_user, scope_to_visible, visible_pre_assessments
from activity.models import ActivityLog
from activity.services import log_activity
from children import assignment, caseload, custodian, duplicates, termination, transfer
from children.lifecycle import CHILD_LIFECYCLE, LOST_RACE
from children.models import AssignmentRequest, Child, TerminationRecord
from children.serializers import (ChildSerializer, check_preferred_duration,
                                  check_preferred_start, terminations_with_who)


# There used to be an _ArchivableViewSet above this, with one subclass and an
# `archive` action that set a child inactive. Nothing in the frontend ever
# called it - `terminate` is the path, and it demands a reason category and a
# note and writes a TerminationRecord. Worse, `archive` ran under
# RecordsAccess, whose write rule is Admin OR STAFF, so it was a
# staff-reachable way to end a case with none of that recorded - while both
# the terminate endpoint and the button in Children.jsx agree that staff do
# not end cases. A generalisation with one instance was not the problem; the
# second door was.
class ChildViewSet(viewsets.ModelViewSet):
    model = Child
    serializer_class = ChildSerializer
    permission_classes = [ChildRecordAccess]
    pagination_class = None
    # The throttle scope, set per action where one is wanted (`exported`). The
    # attribute has to exist here for an action to be allowed to name one.
    throttle_scope = None
    # No DELETE, for the reason written above it. RecordsAccess's write rule is
    # Admin OR STAFF, so DELETE was the archive action all over again: a
    # staff-reachable way to end a case with none of it recorded - except worse,
    # because every FK to Child is on_delete=CASCADE. One 204 took the child,
    # their appointments, remarks, referrals, consents, reports and the
    # TerminationRecords meant to outlive the case. Nothing was logged.
    #
    # `terminate` is the path: it demands a reason category and a note, writes
    # a TerminationRecord and keeps the history. It is not reachable by staff,
    # which is the rule DELETE walked around. `reopen` undoes it and erases
    # nothing, and since 24 Sep 2026 staff may reopen (see `reopen`).
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_permissions(self):
        # Terminate has its own rule (admin OR the child's assigned
        # psychologist), enforced in the action body - RecordsAccess would
        # block psychologists.
        if self.action in ("terminate", "presence", "reopen",
                           "closure_reasons", "remove_duplicate", "exported", "transfer_records",
                           "reassign_psychologist"):
            return [IsAuthenticated()]
        return super().get_permissions()

    def create(self, request, *args, **kwargs):
        """Add a record, once per submission (children/duplicates.py).

        The form sends the same token with every attempt to save, so a second
        attempt - a double click that got past the button, or a retry after a
        response that never arrived - is told the record was already saved,
        with its id when the requester may open it, rather than adding the
        child again. The token is looked up before anything is validated: the
        first attempt may have changed what the second would be checked
        against."""
        token = duplicates.token_in(request.data)
        if token:
            again = duplicates.already_saved(request, token)
            if again is not None:
                return again
        self._consent_text = False
        try:
            return self._with_consent_text(super().create(request, *args, **kwargs))
        except IntegrityError:
            # Two attempts arrived together: both found no record for the
            # token, and the unique column let one of them in. The loser gets
            # the same answer as a later retry. Anything else is not ours.
            again = duplicates.already_saved(request, token) if token else None
            if again is None:
                raise
            return again

    def _with_consent_text(self, response):
        """Say in the reply whether a confirmation text to the custodian was
        queued by this save, so the end dialog can tell the social worker."""
        if response.status_code in (200, 201) and isinstance(response.data, dict):
            response.data["custodian_consent_text"] = bool(
                getattr(self, "_consent_text", False))
        return response

    def _tell_custodian(self, before, obj):
        """A fresh agreement (children/custodian.py) texts the custodian once."""
        if custodian.is_fresh_agreement(before, obj):
            self._consent_text = sms_notifications.notify_custodian_consent(
                obj, by=self.request.user)

    def perform_create(self, serializer):
        # A record a social worker adds is theirs (accounts/scoping.py), and
        # nothing they send can make it someone else's. Anyone else who keeps
        # records takes the administrator's path: the record belongs to the
        # social worker the request names, or to nobody until one is assigned.
        # Naming one is a separate question, decided by validate_social_worker
        # (OVERSEES_CASEWORK), so a record keeper who oversees nothing adds a
        # record that belongs to nobody.
        #
        # The psychologist picked is ASKED, not assigned (children/
        # assignment.py): the record is saved with nobody, and the child joins
        # their records when they accept.
        role = role_of(self.request)
        if role not in capabilities.KEEPS_RECORDS:
            # Refused before anything is read or written: no other role adds
            # a record.
            raise PermissionDenied("You do not have permission to add records.")
        asked = serializer.validated_data.pop("assigned_psychologist", None)
        pref_start = serializer.validated_data.pop("preferred_start", None)
        pref_len = serializer.validated_data.pop("preferred_duration", None)
        # One record per child, whoever adds it. A new record for a child who
        # already has one is refused here and told where the first is; only
        # when the name parts and the birth date are all given - the
        # fullname-only door has neither (children/duplicates.py).
        data = serializer.validated_data
        refused = duplicates.refusal_for_second_record(
            self.request, data.get("first_name"), data.get("last_name"),
            data.get("birth_date"))
        if refused:
            raise ValidationError({"detail": refused})
        if role == Role.STAFF:
            obj = duplicates.save_new(serializer, social_worker=self.request.user)
        elif role in capabilities.KEEPS_RECORDS:
            obj = duplicates.save_new(serializer)
        else:
            raise PermissionDenied("You do not have permission to add records.")
        self._log(obj, ActivityLog.CREATED)
        self._tell_custodian(custodian.agreement_snapshot(None), obj)
        if asked is not None:
            assignment.request_assignment(
                obj, asked, by=self.request.user,
                preferred_start=pref_start, preferred_duration=pref_len)

    def perform_update(self, serializer):
        """`psychologist` in an edit says who the child SHOULD be with, and
        the server gets there by asking (children/assignment.py):

        - the psychologist already asked: nothing changes;
        - the one who holds the child: any open request is withdrawn;
        - nobody ("Leave unassigned"): the request is withdrawn and the
          assignment cleared, as it always was - no one needs asking to stop;
        - anyone else: they are asked, and the child stays where it is until
          they accept. The carry-history choice travels with the request.

        A psychologist cannot change it at all (the serializer refuses), so
        what a psychologist's edit resends is left alone.
        """
        data = serializer.validated_data
        instance = serializer.instance
        role = role_of(self.request)
        if role not in capabilities.KEEPS_RECORDS and role != Role.PSYCHOLOGIST:
            # Who reaches a plain edit today: the people who keep records and
            # the child's psychologist. Any other role is refused.
            raise PermissionDenied("You do not have permission to edit records.")
        before = custodian.agreement_snapshot(instance)
        # The carry-history choice belongs to a request and is applied when it
        # is accepted - never by an edit. Saved here it changed what the
        # CURRENT psychologist sees with nobody asked: pick someone else,
        # untick it, pick the holder back, and the holder lost the history.
        # Absent means unchanged (request_assignment), not "carry it".
        carry = data.pop("assignee_sees_history", None)
        said_pref = "preferred_start" in data
        pref_start = data.pop("preferred_start", None)
        pref_len = data.pop("preferred_duration", None)
        if (role not in capabilities.KEEPS_RECORDS
                or "assigned_psychologist" not in data):
            obj = serializer.save()
            self._log(obj, ActivityLog.UPDATED)
            self._tell_custodian(before, obj)
            return
        wanted = data.pop("assigned_psychologist")
        asking = wanted is not None and wanted.pk != instance.assigned_psychologist_id
        if asking and instance.status == Child.INACTIVE:
            raise ValidationError({
                "psychologist": "This case is closed. Reopen it before asking a psychologist."})
        if not asking:
            carry = None
        if wanted is None:
            data["assigned_psychologist"] = None
        obj = serializer.save()
        self._log(obj, ActivityLog.UPDATED)
        self._tell_custodian(before, obj)
        if wanted is None:
            assignment.withdraw_pending(obj, by=self.request.user)
        else:
            assignment.request_assignment(obj, wanted, by=self.request.user,
                                          carry_history=carry,
                                          preferred_start=(pref_start if said_pref
                                                           else assignment.UNSET),
                                          preferred_duration=pref_len)

    def get_queryset(self):
        # Inactive (terminated) cases stay reachable by id - the profile view
        # shows the termination details, and terminate itself must be able to
        # report "already inactive" rather than 404. Reopen also needs access
        # to inactive children by id, and so does presence: the drawer of an
        # archived record is where it is reopened from, and two people there
        # should see each other, not a silent 404 every ten seconds.
        qs = Child.objects.all().order_by("fullname")
        if self.action not in ("retrieve", "terminate", "reopen", "presence"):
            # The parameter is still called include_archived because the
            # frontend sends that name; the state it means is INACTIVE.
            if self.request.query_params.get("include_archived") != "true":
                qs = qs.exclude(status=Child.INACTIVE)
        # consents feed the derived pre_assessment_status (No Consent Yet, …).
        # case_referrals joins the prefetch so has_case_referral costs one
        # query for the page rather than one per child — the list returns
        # the whole caseload on several screens.
        # Pre-assessments under the carry-history control, because the
        # status and the instruments used are worked out from them.
        # assignment_requests for the Awaiting / Declined chips on the same
        # rows (ChildSerializer.pending_assignment).
        qs = qs.prefetch_related(
            visible_pre_assessments(self.request), terminations_with_who(), "consents",
            "case_referrals",
            Prefetch("assignment_requests",
                     queryset=AssignmentRequest.objects.select_related(
                         "psychologist", "requested_by")))
        # psychologist_name is rendered on every row, so without this the list
        # costs an extra query per child: 47 for 40 children, against 7 with
        # it. The guardian join went with guardian_name — nothing reads it.
        qs = qs.select_related("assigned_psychologist", "social_worker",
                               "custodian_sms_consent_by")
        return scope_to_visible(qs, self.request, path=None)

    def update(self, request, *args, **kwargs):
        expected = request.data.get("expected_updated_at")
        if expected:
            instance = self.get_object()
            # Serialize the current instance to get the updated_at in the same format as the client sees it
            serialized = self.get_serializer(instance).data
            actual = serialized.get("updated_at")
            if actual != expected:
                return Response(
                    {"detail": "This record was updated by someone else while you were editing.",
                     "current": serialized},
                    status=status.HTTP_409_CONFLICT)
        self._consent_text = False
        return self._with_consent_text(super().update(request, *args, **kwargs))

    PRESENCE_TTL = 30  # seconds a heartbeat stays visible

    @action(detail=True, methods=["get", "post"])
    def presence(self, request, pk=None):
        child = self.get_object()
        key = f"child-presence:{child.id}"
        now = time.time()
        entries = {k: v for k, v in (cache.get(key) or {}).items()
                   if now - v["ts"] < self.PRESENCE_TTL}
        if request.method == "POST":
            entries[str(request.user.id)] = {
                "name": display_name(request.user),
                "role": role_of(request) or "",
                "ts": now,
            }
            cache.set(key, entries, self.PRESENCE_TTL * 2)
        others = [{"name": v["name"], "role": v["role"]}
                  for k, v in entries.items() if k != str(request.user.id)]
        return Response({"others": others})

    def _log(self, obj, action_name):
        # Direct child-record notifications at the child's assigned psychologist.
        log_activity(
            self.request.user, action_name, ActivityLog.RECORD,
            entity_type="Child", entity_label=getattr(obj, "fullname", ""),
            entity_id=obj.id, recipient=obj.assigned_psychologist)

    @action(detail=True, methods=["post"])
    def terminate(self, request, pk=None):
        """Archive a case with a required reason (V2). Sets the child inactive
        and writes a TerminationRecord. The ISA, the RACC Officer or the assigned
        psychologist only (children/termination.py gives each their list)."""
        child = self.get_object()
        if not may_close_case(request, child):
            return Response({"detail": "Only the assigned psychologist, the RACC Officer or the ISA (Administrator) can terminate this case."},
                            status=status.HTTP_403_FORBIDDEN)
        if child.status == Child.INACTIVE:
            return Response({"detail": "This case is already inactive."},
                            status=status.HTTP_400_BAD_REQUEST)
        # The ISA's list, or the psychologist's - and a psychologist's reason
        # only when the record bears it out (children/termination.py).
        record, errors = termination.close(
            child, by=request.user, role=role_of(request), data=request.data)
        if errors:
            if errors.pop(termination.LOST_RACE_FLAG, False):
                return Response(errors, status=status.HTTP_409_CONFLICT)
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)
        return Response({
            "status": "inactive",
            "termination": {
                "date": record.date, "reason_category": record.reason_category,
                "reasons": record.all_reasons, "referral_where": record.referral_where,
                "referral_who": record.referral_who, "referral_when": record.referral_when,
                "note": record.note,
            },
        }, status=status.HTTP_200_OK)

    @action(detail=True, methods=["get"], url_path="closure-reasons")
    def closure_reasons(self, request, pk=None):
        """The reasons the terminate dialog offers this person for this child,
        and - for a psychologist - what the record shows, so each reason can
        say why it is or is not open. The terminate endpoint refuses by the
        same function (children/termination.py)."""
        child = self.get_object()
        if not may_close_case(request, child):
            return Response({"detail": "Only the assigned psychologist, the RACC Officer or the ISA (Administrator) can terminate this case."},
                            status=status.HTTP_403_FORBIDDEN)
        role = role_of(request)
        reasons, facts = termination.reasons_for(role, child, user=request.user)
        required = termination.report_required(role)
        return Response({"reasons": reasons, "facts": facts,
                         "report_required": required,
                         "report_on_file": bool(required and facts.get("report_on_file"))})

    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        """Staff or an administrator: a terminated child returned to the
        clinic. Reactivate the case on top of the archived record — history is
        retained, but the psychologist assignment is cleared: a reopened case
        returns to the pool for staff/admin to assign fresh.

        Administrator-only until 24 Sep 2026, when the owner opened it to
        staff: they run intake, a returning child arrives at intake, and
        reopening restores rather than erases. Terminating stays with the
        assigned psychologist or an administrator.

        Since 30 Sep 2026 a social worker may also reopen a terminated case
        held by another worker, or by nobody, and it becomes theirs - but only
        one found at intake: the request carries the name typed into Add
        Record (first_name, last_name, or last_name and birth_date), matched by
        the duplicate check's own rule. By id alone it stays a 404, so no
        worker can walk the ids and collect other workers' closed cases. An
        ACTIVE case held by someone else still goes to the RACC Officer or the ISA."""
        role = role_of(request)
        taking_over, previous = False, None
        try:
            child = self.get_object()
        except Http404:
            q = (_intake_match(request.data.get("first_name"), request.data.get("last_name"),
                               request.data.get("birth_date"))
                 if role == Role.STAFF else None)
            child = (Child.objects.filter(q, pk=pk, status=Child.INACTIVE)
                     .select_related("social_worker").first() if q is not None else None)
            if child is None:
                raise
            taking_over, previous = True, child.social_worker
        if role not in capabilities.KEEPS_RECORDS:
            return Response({"detail": "Only staff, the RACC Officer or the ISA (Administrator) can reopen a terminated case."},
                            status=status.HTTP_403_FORBIDDEN)
        if child.status != Child.INACTIVE:
            return Response({"detail": "This case is already active."},
                            status=status.HTTP_400_BAD_REQUEST)
        # Validated before anything changes. Same rule as the child payload.
        ask = request.data.get("ask_psychologist", True)
        ask = ask not in (False, "false", "False", "0", 0)
        errors, pref_start, pref_len = {}, None, None
        raw_start = request.data.get("preferred_start")
        if raw_start not in (None, ""):
            parsed = (raw_start if hasattr(raw_start, "tzinfo")
                      else parse_datetime(str(raw_start)))
            if parsed is None:
                errors["preferred_start"] = "Enter a valid date and time."
            else:
                if timezone.is_naive(parsed):
                    parsed = timezone.make_aware(parsed)
                try:
                    pref_start = check_preferred_start(parsed)
                except ValidationError as exc:
                    errors["preferred_start"] = str(exc.detail[0])
        raw_len = request.data.get("preferred_duration")
        if raw_len not in (None, ""):
            try:
                pref_len = check_preferred_duration(int(raw_len))
            except (TypeError, ValueError):
                errors["preferred_duration"] = "Enter the length in whole minutes."
            except ValidationError as exc:
                errors["preferred_duration"] = str(exc.detail[0])
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)
        # Terminate leaves the psychologist on the record: that is who had it.
        had = child.assigned_psychologist
        extra = {"case_status": Child.STAGE_PRE_ASSESSMENT,
                 "assigned_psychologist": None}
        if taking_over:
            extra["social_worker"] = request.user
        with transaction.atomic():
            moved = CHILD_LIFECYCLE.move(child, Child.ACTIVE, extra=extra)
        if not moved:
            return Response({"detail": LOST_RACE}, status=status.HTTP_409_CONFLICT)
        # Told: the worker who held it when it was taken over; otherwise the
        # record's social worker when somebody else (the ISA) reopened it.
        holder = child.social_worker
        if taking_over:
            told = previous
        elif holder is not None and holder.pk != request.user.pk and holder.is_active:
            told = holder
        else:
            told = None
        log_activity(request.user, ActivityLog.UPDATED, ActivityLog.RECORD,
                     entity_type="Child", entity_label=child.fullname, entity_id=child.id,
                     recipient=told)
        if taking_over and previous is not None:
            email_notifications.case_taken_over(child, previous, by=request.user)
        elif told is not None:
            email_notifications.case_reopened(child, told, by=request.user,
                                              at=timezone.now())
        # Ask the psychologist who had it, if wanted and possible. Only an
        # acceptance writes assigned_psychologist.
        asked, reason = None, ""
        if not ask:
            reason = "declined_by_user"
        elif had is None:
            reason = "none"
        elif not had.is_active or role_of_user(had) != Role.PSYCHOLOGIST:
            reason = "inactive"
        else:
            assignment.request_assignment(
                child, had, by=request.user,
                preferred_start=pref_start if pref_start is not None else assignment.UNSET,
                preferred_duration=pref_len)
            asked = {"id": had.pk, "name": entered_name(had, "The psychologist")}
        return Response({"status": child.status, "case_status": child.case_status,
                         "social_worker": child.social_worker_id,
                         "psychologist_asked": asked, "not_asked_reason": reason})

    @action(detail=True, methods=["post"], url_path="remove-duplicate")
    def remove_duplicate(self, request, pk=None):
        """The ISA or the RACC Officer takes out a record that was made by mistake for a child who
        already has one (children/duplicates.py has the rule).

        Body: duplicate_of, the id of the record this one repeats, and
        case_reference, the case number of THIS record typed out as the
        confirmation. Refused with one sentence unless the two match on first
        name, last name and birth date and this one holds nothing but what Add
        Record makes. Nothing else deletes a child.

        Checked before the record is looked up, so anyone else is told no
        whether or not the id exists."""
        if role_of(request) not in capabilities.OVERSEES_CASEWORK:
            return Response({"detail": "Only the RACC Officer or the ISA (Administrator) can remove a duplicate record."},
                            status=status.HTTP_403_FORBIDDEN)
        try:
            done = duplicates.remove(pk, request.data.get("duplicate_of"),
                                     request.data.get("case_reference"), by=request.user)
        except duplicates.Refused as refusal:
            return Response({"detail": str(refusal)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(done)

    @action(detail=False, methods=["post"], url_path="transfer")
    def transfer_records(self, request):
        """The ISA or the RACC Officer moves records from one social worker to another, many at a
        time (children/transfer.py has the rules).

        Body: from_social_worker, to_social_worker (account ids) and children
        (the ids to move, 1 to 1,000). All or nothing: 400 for a request that
        is malformed or names an account that cannot take part, 409 - with the
        case numbers - when a record on the list is no longer the first
        worker's active record. 200 gives the count, the receiving worker and
        the records moved.

        The role is checked before the body is read, so anyone else is told no
        whatever they send."""
        if role_of(request) not in capabilities.OVERSEES_CASEWORK:
            return Response({"detail": "Only the RACC Officer or the ISA (Administrator) can move records between social workers."},
                            status=status.HTTP_403_FORBIDDEN)
        try:
            done = transfer.move(request.user, *transfer.parse(request.data))
        except transfer.Refused as refusal:
            return Response(refusal.body, status=refusal.status)
        return Response(done)

    @action(detail=False, methods=["post"], url_path="reassign-psychologist")
    def reassign_psychologist(self, request):
        """The ISA or the RACC Officer asks one psychologist to take another's
        children, many at a time (children/caseload.py has the rules).

        Body: from_psychologist, to_psychologist (account ids), children (the
        ids, 1 to 1,000) and carry_history (optional, default true). It only
        ASKS: each child joins the new psychologist's records when they accept.
        400 for a malformed request or a psychologist who cannot be asked, 409
        - with the case numbers - when a child on the list is no longer the
        first psychologist's active child; nobody is asked then. 200 gives how
        many were asked, how many were already waiting and the psychologist.

        The role is checked before the body is read."""
        if role_of(request) not in capabilities.OVERSEES_CASEWORK:
            return Response({"detail": "Only the RACC Officer or the ISA (Administrator) can move a psychologist's children."},
                            status=status.HTTP_403_FORBIDDEN)
        try:
            done = caseload.ask(request.user, *caseload.parse(request.data))
        except caseload.Refused as refusal:
            return Response(refusal.body, status=refusal.status)
        return Response(done)

    # What a screen may say it exported, and how the audit line names it. A
    # closed list rather than free text: the line is written from the client's
    # word, and a caller must not be able to put its own sentence in the trail.
    EXPORT_LISTS = {"records": "the Records list", "results": "the result entries"}
    # Far above any real roster; it only stops a nonsense number being logged.
    EXPORT_MAX_ROWS = 1_000_000
    # A count written as digits is taken only if it is short enough to be one.
    # Python refuses to turn more than 4,300 digits into an integer and raises,
    # which is a 500 for whoever sent them.
    EXPORT_MAX_DIGITS = len(str(EXPORT_MAX_ROWS))

    # Per account, because the line is about the caller and anyone who can read
    # the list can write it: without a ceiling one signed-in account could fill
    # the ISA's security log with its own exports. The rate is `exports` in
    # settings (REST_FRAMEWORK, DEFAULT_THROTTLE_RATES).
    @action(detail=False, methods=["post"], url_path="exported", throttle_scope="exports")
    def exported(self, request):
        """A screen built a CSV of children in the browser; write down that it
        did, who did it and how many rows.

        There is no export endpoint to log (the file is made from the rows
        already on screen, so it can only hold what its maker could see), which
        left nobody able to say who took the Records list out of the system.
        The browser reports it after saving the file. Body: `rows`, and
        optionally `what` - "records" (the default) or "results".

        Any role that can read the list may say so; the line is about the
        caller, so it carries nobody else's name.
        """
        if role_of(request) not in capabilities.EVERY_ROLE:
            return Response({"detail": "Not allowed."}, status=status.HTTP_403_FORBIDDEN)
        data = request.data if hasattr(request.data, "get") else {}
        rows = data.get("rows")
        if (isinstance(rows, str) and rows.isascii() and rows.isdigit()
                and len(rows) <= self.EXPORT_MAX_DIGITS):
            rows = int(rows)
        if isinstance(rows, bool) or not isinstance(rows, int) or not 0 <= rows <= self.EXPORT_MAX_ROWS:
            return Response({"rows": "Say how many rows the file holds, as a whole number."},
                            status=status.HTTP_400_BAD_REQUEST)
        which = data.get("what") or "records"
        what = self.EXPORT_LISTS.get(which) if isinstance(which, str) else None
        if what is None:
            return Response({"what": "That is not a list that can be exported."},
                            status=status.HTTP_400_BAD_REQUEST)
        log_activity(
            request.user, ActivityLog.EXPORTED, ActivityLog.SECURITY,
            entity_type="Child",
            entity_label=f"Exported {what} (CSV, {rows} {'row' if rows == 1 else 'rows'})")
        return Response(status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"], url_path="check-duplicate")
    def check_duplicate(self, request):
        """Intake helper: does a record (active OR archived) already exist for
        this child? Staff/Admin only — powers the 'reopen instead of
        duplicating' warning on the Add Record form.

        It searches every record, not only the caller's: a child held by
        another social worker must not get a second record. Such a match says
        that it exists and who holds it - the owner's decision, 24 Sep 2026 -
        and nothing from the record itself: no id to open, no birth date, no
        psychologist. The searcher typed the name; the holder is who to ask.
        """
        role = role_of(request)
        if role not in capabilities.KEEPS_RECORDS:
            return Response({"detail": "Only staff, the RACC Officer or the ISA (Administrator) can check for a duplicate."},
                            status=status.HTTP_403_FORBIDDEN)
        q = _intake_match(request.query_params.get("first_name"),
                          request.query_params.get("last_name"),
                          request.query_params.get("birth_date"))
        if q is None:
            return Response({"matches": []})  # last name alone is too broad
        # select_related: every row below renders the psychologist's name, and
        # without the join that is an extra query per match - on an endpoint the
        # intake form calls while somebody is still typing a name.
        matches = (Child.objects.filter(q)
                   .select_related("assigned_psychologist", "social_worker")
                   .order_by("-updated_at")[:5])
        mine = set(scope_to_visible(Child.objects.filter(pk__in=[c.pk for c in matches]),
                                    request, path=None).values_list("pk", flat=True))

        def row(c):
            if c.pk in mine:
                return {"id": c.id, "fullname": c.fullname, "status": c.status,
                        "birth_date": c.birth_date,
                        "psychologist_name": display_name(c.assigned_psychologist) or None,
                        "social_worker_name": display_name(c.social_worker) or None,
                        "yours": True}
            held = {"yours": False, "held_by": display_name(c.social_worker) or None}
            # A TERMINATED case a social worker finds here they may reopen and
            # take over (owner, 30 Sep 2026): a returning child arrives at
            # whoever runs intake that day, not at the worker who closed it.
            # The id is only good together with the name typed (see reopen);
            # still no birth date and no psychologist.
            if c.status == Child.INACTIVE and role == Role.STAFF:
                held.update({"id": c.id, "fullname": c.fullname, "status": c.status,
                             "reopenable": True})
            return held
        return Response({"matches": [row(c) for c in matches]})


def _intake_match(first, last, birth):
    """The duplicate check's rule for "this is the same child", as a filter:
    last name and first name, or last name and birth date. None when what was
    typed is too little to say - a last name alone matches half a barangay.

    Shared with `reopen`, which lets a social worker take over another
    worker's TERMINATED case only by the name they typed at intake - so the
    case has to be found the way the duplicate check found it, not by id."""
    first, last, birth = (str(v or "").strip() for v in (first, last, birth))
    if not last:
        return None
    if first:
        return Q(last_name__iexact=last, first_name__iexact=first)
    if birth:
        return Q(last_name__iexact=last, birth_date=birth)
    return None
