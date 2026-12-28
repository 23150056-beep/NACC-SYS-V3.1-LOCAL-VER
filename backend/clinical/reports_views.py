"""V2 report endpoints: per-child chart view, cross-child monitoring, agency
summary, and the (interim) dashboard — all sourced from clinical records."""

from django.db.models import Max, Prefetch
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts import capabilities
from accounts.display import display_name
from accounts.models import Role
from accounts.scoping import (hide_earlier_history, role_of as _role, scope_to_visible,
                              visible_pre_assessments)
from accounts.permissions import CanViewResults, KeepsRecords
from children.models import Child, TerminationRecord
from children.serializers import ChildSerializer, terminations_with_who
from clinical import reports
from clinical.models import (
    CaseReferral, PreAssessment, ResultEntry, RemarkNote, PsychologicalReport,
)
from clinical.serializers import (
    PreAssessmentSerializer, ResultEntrySerializer, RemarkNoteSerializer,
    TreatmentPlanSerializer, PsychologicalReportSerializer, ProblemEntrySerializer,
    CaseReferralSerializer, OpinionnaireInviteSerializer, ClinicalInterviewRecordSerializer,
    SelfReportFlagSerializer,
)
from config.clock import clock




class ChildReportView(generics.GenericAPIView):
    """Chart view of one child: profile + pre-assessment log + clinical interviews
    + result entries + report files + remarks + treatment plan + open problems."""
    permission_classes = [CanViewResults]

    def get(self, request, child_id):
        # The shared rule (accounts/scoping.py), not a psychologist check of
        # its own: this checked only psychologists, which was the whole rule
        # while staff saw every child and was a side door once they did not.
        try:
            # One read of the pre-assessments serves both the child's own
            # fields (status, progress, instruments used) and the list below:
            # the same carry-history rule, with the joins the list needs added
            # to the prefetch instead of the whole set being read a second time.
            # The model's own order is kept for the child's fields; the list
            # is put in its page order in Python.
            child = (scope_to_visible(Child.objects.all(), request, path=None)
                     .select_related("assigned_psychologist", "social_worker")
                     .prefetch_related(Prefetch("pre_assessments", queryset=hide_earlier_history(
                         PreAssessment.objects
                         .select_related("consent", "interview", "psychologist")
                         .prefetch_related("instruments", "step_times"),
                         request, "psychologist")),
                         # Also answers the child's has_case_referral chip.
                         Prefetch("case_referrals", queryset=CaseReferral.objects.select_related("uploaded_by")),
                         terminations_with_who())
                     .get(pk=child_id))
        except Child.DoesNotExist:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)

        pas = child.pre_assessments.all()
        results = child.result_entries.select_related("instrument", "entered_by")
        remarks = child.remarks.select_related("author")
        plans = child.treatment_plans.select_related("author")
        files = child.psych_reports.select_related("author")
        problems = child.problems.select_related("logged_by")
        case_referrals = child.case_referrals.all()
        opinionnaires = child.opinionnaire_invites.select_related("template")
        interviews = child.clinical_interviews.select_related("template", "interviewer")
        self_report_flags = child.self_report_flags.select_related("reviewed_by")

        # Carry-history control: a newly assigned psychologist without history
        # sees only records they authored themselves. The same helper the
        # record endpoints apply, so this page and /api/remarks/ cannot
        # disagree about a row again - they did until 27 Sep 2026.
        #
        # self_report_flags is deliberately absent from this block. Self-reports
        # are the child's own words, not a colleague's prior opinions, and the
        # person responsible for her now must see them. Problems and case
        # referrals likewise. The omissions are decisions, not oversights.
        results = hide_earlier_history(results, request, "entered_by")
        remarks = hide_earlier_history(remarks, request, "author")
        plans = hide_earlier_history(plans, request, "author")
        files = hide_earlier_history(files, request, "author")
        interviews = hide_earlier_history(interviews, request, "interviewer")

        # Last in, first out on the child's page: the most recently edited
        # record first (updated_at where the model keeps one, else when it was
        # filed), id as the tie-break. Applied AFTER the carry-history control
        # above, which only filters. Screens that read best oldest-first (the
        # printed report) sort for themselves rather than lean on this order.
        pas = sorted(pas, key=lambda p: (p.updated_at, p.id), reverse=True)
        interviews = interviews.order_by("-updated_at", "-id")
        results = results.order_by("-created_at", "-id")
        remarks = remarks.order_by("-updated_at", "-id")
        plans = plans.order_by("-updated_at", "-id")
        files = files.order_by("-created_at", "-id")
        # Open problems stay above resolved ones, newest edit first within each.
        problems = problems.order_by("resolved", "-updated_at", "-id")
        case_referrals = sorted(case_referrals, key=lambda r: (r.created_at, r.id), reverse=True)
        opinionnaires = opinionnaires.order_by("-created_at", "-id")
        self_report_flags = self_report_flags.order_by("-created_at", "-id")

        return Response({
            "child": ChildSerializer(child).data,
            "pre_assessments": PreAssessmentSerializer(pas, many=True).data,
            "interviews": ClinicalInterviewRecordSerializer(interviews, many=True).data,
            "result_entries": ResultEntrySerializer(results, many=True).data,
            "remarks": RemarkNoteSerializer(remarks, many=True).data,
            "treatment_plans": TreatmentPlanSerializer(plans, many=True).data,
            "reports": PsychologicalReportSerializer(
                files, many=True, context={"request": request}).data,
            "problems": ProblemEntrySerializer(problems, many=True).data,
            "case_referrals": CaseReferralSerializer(
                case_referrals, many=True, context={"request": request}).data,
            "opinionnaires": OpinionnaireInviteSerializer(opinionnaires, many=True).data,
            "self_report_flags": SelfReportFlagSerializer(self_report_flags, many=True).data,
        })


class MonitoringListView(generics.GenericAPIView):
    """Cross-child monitoring table, role-scoped. V2 columns: last activity /
    next appointment / flags — no engine scores exist."""
    permission_classes = [CanViewResults]

    def get(self, request):
        children = (Child.objects.exclude(status=Child.INACTIVE)
                    .select_related("assigned_psychologist")
                    .prefetch_related(visible_pre_assessments(request), "consents"))
        children = scope_to_visible(children, request, path=None)
        children = list(children)
        ids = [c.id for c in children]

        from django.utils import timezone as tz
        from scheduling.models import Appointment
        next_appt = {}
        for a in (Appointment.objects
                  .filter(child_id__in=ids, status=Appointment.SCHEDULED, start__gte=tz.now())
                  .order_by("start")):
            next_appt.setdefault(a.child_id, a.start)

        # When each case was last touched, for the list's order (newest edit
        # first). Folded into the queries below rather than asked again, and
        # the records a reader may not see never count: a hidden note must not
        # lift its child to the top.
        touched = {}

        def touch(child_id, stamp):
            if stamp and (child_id not in touched or stamp > touched[child_id]):
                touched[child_id] = stamp

        for child_id, stamp in (Appointment.objects.filter(child_id__in=ids)
                                .values_list("child_id").annotate(Max("updated_at"))):
            touch(child_id, stamp)

        # The latest remark and classification are opinions, and the report
        # count stands for a list: each goes through the carry-history
        # control, so a newly assigned psychologist is not quoted the previous
        # psychologist's last note here while the child's page hides it.
        latest_result = {}
        for r in hide_earlier_history(ResultEntry.objects.filter(child_id__in=ids),
                                      request, "entered_by").order_by("date", "id"):
            latest_result[r.child_id] = r
            # Result entries and report files record only when they were filed.
            touch(r.child_id, r.created_at)
        # The note itself, not just its date: monitoring shows the psychologist's
        # most recent remark, and re-querying per row would be N+1.
        last_remark = {}
        for r in hide_earlier_history(RemarkNote.objects.filter(child_id__in=ids),
                                      request, "author").order_by("date", "id"):
            last_remark[r.child_id] = r
            touch(r.child_id, r.updated_at)
        report_counts = {}
        for r in hide_earlier_history(PsychologicalReport.objects.filter(child_id__in=ids),
                                      request, "author"):
            report_counts[r.child_id] = report_counts.get(r.child_id, 0) + 1
            touch(r.child_id, r.created_at)

        rows = []
        for c in children:
            completed = [p for p in c.pre_assessments.all() if p.status == "completed"]
            last_pa = max((p.date for p in completed), default=None)
            res = latest_result.get(c.id)
            remark = last_remark.get(c.id)
            candidates = [d for d in (last_pa,
                                      remark.date if remark else None,
                                      res.date if res else None) if d]
            last_activity = max(candidates) if candidates else None
            psy = c.assigned_psychologist
            touch(c.id, c.updated_at)
            for p in c.pre_assessments.all():
                touch(c.id, p.updated_at)
            last_updated = touched.get(c.id)
            rows.append({
                "child_id": c.id,
                "child_name": c.fullname,
                "case_ref": f"C-{c.id:04d}",
                "case_type": c.case_type or None,
                "psychologist_name": display_name(psy) or None,
                "pre_assessment_status": c.pre_assessment_status(),
                "pre_assessment_progress": c.pre_assessment_progress(),
                "latest_classification": (res.classification or None) if res else None,
                "latest_remark": (remark.text or None) if remark else None,
                "last_activity": last_activity.isoformat() if last_activity else None,
                "last_updated": last_updated.isoformat() if last_updated else None,
                "next_session": (f"{tz.localtime(next_appt[c.id]):%Y-%m-%d} "
                                 f"{clock(tz.localtime(next_appt[c.id]))}"
                                 if c.id in next_appt else None),
                "report_count": report_counts.get(c.id, 0),
                "pre_assessment_count": len(completed),
            })
        # Last in, first out: the case edited most recently comes first; a case
        # with nothing recorded goes last. Ties fall back to name, then id.
        rows.sort(key=lambda r: ((r["child_name"] or "").lower(), r["child_id"]))
        rows.sort(key=lambda r: r["last_updated"] or "", reverse=True)
        return Response(rows)


def _nacc_service_users():
    """Point-in-time census block mirroring the "Service Users" section of
    NACC-SAMD-GF-000 (June 2025). Always computed over ACTIVE children —
    unlike the rest of the summary, it is NOT filtered by the `range` param."""
    from django.utils import timezone as tz
    # The bands live in clinical.reports because the assistant's statistics
    # use the same rule, and must never put a child in a different band.
    from clinical.reports import AGE_BANDS, UNSPECIFIED_AGE, age_band
    today = tz.localdate()

    age_rows = {label: {"label": label, "male": 0, "female": 0, "total": 0}
                for label, _, _ in AGE_BANDS}
    unspecified_age_row = {"label": UNSPECIFIED_AGE, "male": 0, "female": 0, "total": 0}
    has_unspecified_age = False

    category_counts = {}
    unspecified_category_count = 0

    for c in Child.objects.filter(status=Child.ACTIVE):
        label = age_band(c.birth_date, today)
        if label == UNSPECIFIED_AGE:
            row = unspecified_age_row
            has_unspecified_age = True
        else:
            row = age_rows[label]
        if c.gender == "Male":
            row["male"] += 1
        elif c.gender == "Female":
            row["female"] += 1
        row["total"] += 1

        if c.case_category:
            category_counts[c.case_category] = category_counts.get(c.case_category, 0) + 1
        else:
            unspecified_category_count += 1

    age_groups = [age_rows[label] for label, _, _ in AGE_BANDS]
    if has_unspecified_age:
        age_groups.append(unspecified_age_row)

    # Preserve the official form order; drop zero-count categories.
    case_categories = [
        {"label": label, "count": category_counts[label]}
        for label, _ in Child.CASE_CATEGORY_CHOICES
        if category_counts.get(label)
    ]
    if unspecified_category_count:
        case_categories.append({"label": "Unspecified", "count": unspecified_category_count})

    return {"age_groups": age_groups, "case_categories": case_categories}


def _summary_csv(data):
    import csv
    from django.http import HttpResponse
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = 'attachment; filename="agency-summary.csv"'
    w = csv.writer(resp)
    w.writerow(["Metric", "Value"])
    w.writerow(["Completed pre-assessments", data["total"]])
    w.writerow(["Children seen", data["children"]])
    w.writerow(["Pending pre-assessments", data["pending_pre_assessments"]])
    w.writerow([])
    w.writerow(["Case type", "Count"])
    for k, v in data["by_case_type"].items():
        w.writerow([k, v])
    w.writerow([])
    w.writerow(["Psychologist", "Pre-assessments"])
    for p in data["per_psychologist"]:
        w.writerow([p["name"], p["count"]])
    w.writerow([])
    w.writerow(["Termination reason", "Count"])
    for k, v in data["terminations_by_reason"].items():
        w.writerow([k, v])
    w.writerow([])
    att = data["attendance"]
    w.writerow(["Attendance", "Count"])
    for label, key in (("Completed", "completed"), ("No-show", "no_show"),
                       ("Not yet recorded", "unrecorded"), ("Upcoming", "upcoming"),
                       ("Cancelled (not counted)", "cancelled")):
        w.writerow([label, att[key]])
    w.writerow(["No-show rate (%)", "" if att["no_show_rate"] is None else att["no_show_rate"]])
    w.writerow([])
    wait = data["first_session_wait"]
    w.writerow(["Wait for a first session", "Value"])
    for label, key in (("Children seen for a first session", "seen"),
                       ("Median days from record created to first completed session",
                        "median_days"),
                       ("Longest wait (days)", "longest_days"),
                       ("Active children still waiting", "waiting"),
                       ("Longest wait so far (days)", "longest_waiting_days"),
                       ("First session dated before the record (not counted)",
                        "before_record")):
        w.writerow([label, "" if wait[key] is None else wait[key]])
    w.writerow([])
    dur = data["pre_assessment_duration"]
    w.writerow(["Time in pre-assessment", "Value"])
    for label, key in (("Pre-assessments completed", "completed"),
                       ("Median days from start date to completion", "median_days"),
                       ("Longest (days)", "longest_days"),
                       ("Still open (not counted)", "open"),
                       ("Completed with no completion date (not counted)",
                        "no_completion_date"),
                       ("Completed before the start date (not counted)",
                        "completed_before_start")):
        w.writerow([label, "" if dur[key] is None else dur[key]])
    w.writerow([])
    w.writerow(["NACC Service Users by Age Group"])
    w.writerow(["Age Group", "Male", "Female", "Total"])
    for row in data["nacc_service_users"]["age_groups"]:
        w.writerow([row["label"], row["male"], row["female"], row["total"]])
    w.writerow([])
    w.writerow(["NACC Service Users by Case Category"])
    w.writerow(["Category", "Count"])
    for row in data["nacc_service_users"]["case_categories"]:
        w.writerow([row["label"], row["count"]])
    return resp


class SummaryReportView(generics.GenericAPIView):
    """Agency Summary (admin + staff): census KPIs over a date range."""
    permission_classes = [KeepsRecords]

    def get(self, request):
        rng = request.query_params.get("range", "monthly")
        qs = (PreAssessment.objects.filter(status=PreAssessment.COMPLETED)
              .select_related("child", "psychologist").order_by("date", "id"))
        frm, to = request.query_params.get("from"), request.query_params.get("to")
        if frm:
            qs = qs.filter(date__gte=frm)
        if to:
            qs = qs.filter(date__lte=to)
        data = reports.summary(list(qs), rng)

        term_qs = TerminationRecord.objects.all()
        if frm:
            term_qs = term_qs.filter(date__gte=frm)
        if to:
            term_qs = term_qs.filter(date__lte=to)
        by_reason = {}
        for t in term_qs:
            by_reason[t.reason_category] = by_reason.get(t.reason_category, 0) + 1
        data["terminations_by_reason"] = by_reason
        # Children whose pre-assessment is not finished, agency-wide (the
        # Summary is counts with no names), by the census's own rule.
        data["pending_pre_assessments"] = reports.count_pre_assessments_not_finished(
            Child.objects.all())
        # Per-psychologist active caseload (children assigned).
        caseload = {}
        for c in (Child.objects.filter(status=Child.ACTIVE)
                  .select_related("assigned_psychologist")):
            if not c.assigned_psychologist_id:
                continue
            name = display_name(c.assigned_psychologist)
            caseload[name] = caseload.get(name, 0) + 1
        data["caseload_per_psychologist"] = [
            {"name": k, "caseload": v}
            for k, v in sorted(caseload.items(), key=lambda kv: -kv[1])]
        data["nacc_service_users"] = _nacc_service_users()

        # Attendance over the same from/to window as the rest of the summary,
        # by the one definition in clinical.reports that the assistant's
        # statistics also use. Agency-wide: this screen is Admin and Staff.
        from django.utils import timezone as tz
        from scheduling.models import Appointment
        appts = Appointment.objects.only("status", "start")
        if frm:
            appts = appts.filter(start__date__gte=frm)
        if to:
            appts = appts.filter(start__date__lte=to)
        data["attendance"] = reports.attendance(appts, tz.now())

        # The wait for a first session, over the same window, counted by the
        # day it ended. `to` is inclusive here and the definition's end is not.
        from datetime import date, timedelta
        data["first_session_wait"] = reports.first_session_wait(
            Child.objects.all(), tz.localdate(),
            start=date.fromisoformat(frm) if frm else None,
            end=date.fromisoformat(to) + timedelta(days=1) if to else None)
        # Time in pre-assessment, the same window, by the day each was completed.
        data["pre_assessment_duration"] = reports.pre_assessment_duration(
            PreAssessment.objects.all(),
            start=date.fromisoformat(frm) if frm else None,
            end=date.fromisoformat(to) + timedelta(days=1) if to else None)

        # NB: `format` is reserved by DRF content negotiation, so use `export`.
        if request.query_params.get("export") == "csv":
            return _summary_csv(data)
        return Response(data)


class DashboardView(generics.GenericAPIView):
    """Census Dashboard (athena pattern): census counts, today's schedule
    strip, availability at a glance, intake vs termination trend,
    deterministic care-gap alerts — all role-scoped."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from django.utils import timezone as tz
        from clinical.care_gaps import alerts_for
        from scheduling.models import Appointment, AvailabilityBlock

        role = _role(request)
        rng = request.query_params.get("range", "monthly")

        scoped_children = Child.objects.all()
        # Only the columns reports.summary reads.
        pas = (PreAssessment.objects.filter(status=PreAssessment.COMPLETED)
               .select_related("child", "psychologist")
               .only("date", "child", "psychologist", "child__case_type",
                     *(f"psychologist__{f}" for f in
                       ("first_name", "middle_initial", "last_name", "username"))))
        appts_today = (Appointment.objects
                       .filter(start__date=tz.localdate())
                       .exclude(status=Appointment.CANCELLED)
                       .select_related("child", "child__social_worker", "psychologist")
                       .order_by("start"))
        blocks = AvailabilityBlock.objects.filter(active=True).select_related("psychologist")
        scoped_children = scope_to_visible(scoped_children, request, path=None)
        pas = scope_to_visible(pas, request)
        # Appointments and availability belong to the psychologist directly,
        # not through a child, so they are a different rule and stay here.
        if role == Role.PSYCHOLOGIST:
            appts_today = appts_today.filter(psychologist=request.user)
            blocks = blocks.filter(psychologist=request.user)
        elif role == Role.STAFF:
            # The Dashboard is a social worker's own caseload (owner's
            # decision, 24 Sep 2026); the Calendar is where the agency's
            # sessions are, with other workers' children as case references.
            # A single comparison on purpose: whoever else holds records
            # (WP3's Officer holds none) must not be narrowed by this branch.
            appts_today = appts_today.filter(child__social_worker=request.user)
        elif role in capabilities.SEES_EVERY_RECORD:
            pass  # agency-wide
        else:
            # A role no branch names sees no sessions and no availability.
            appts_today = appts_today.none()
            blocks = blocks.none()
        pas = list(pas.order_by("date", "id"))

        # Fetched once and kept. This is the endpoint CensusContext calls on
        # every app load and every range change, and `active` used to be a
        # queryset that got iterated for the census below AND counted three
        # separate times in the response - four trips for one set of rows,
        # each of them a hop to another region on the hosted deployment.
        #
        # The pre-assessments are prefetched through the same carry-history
        # rule as everywhere else, but without their instruments and step
        # times: the census reads only each row's status.
        active_rows = list(scoped_children.filter(status=Child.ACTIVE)
                           .select_related("assigned_psychologist")
                           .prefetch_related(
                               Prefetch("pre_assessments", queryset=hide_earlier_history(
                                   PreAssessment.objects.all(), request, "psychologist")),
                               "consents"))
        active_count = len(active_rows)

        # Census: ACTIVE children per case type (the interview's
        # "active/adoption, active/foster care" view) + where each child is in
        # the pre-assessment (Child.pre_assessment_status, the same rule Records uses, read
        # through the carry-history prefetch above: any completed one is Completed).
        # `reassessing` is NOT a fourth bucket: it counts the Completed children
        # who also have a live re-assessment open (what Monitoring shows as
        # "In progress"), so the three buckets still sum to `active`.
        # Reassessing is read through Child.pre_assessment_not_finished() (the
        # one not-finished rule, equivalent to pre_assessment_progress()'s
        # state != completed, pinned by a test) on the prefetched rows,
        # because progress() would query each child's step times.
        census_by_case_type = {}
        by_pre_assessment = {"not_started": 0, "in_progress": 0, "completed": 0,
                            "reassessing": 0}
        pre_assessed_per_psy = {}
        for c in active_rows:
            ct = c.case_type or "Unspecified"
            census_by_case_type[ct] = census_by_case_type.get(ct, 0) + 1
            status = c.pre_assessment_status()
            if status == Child.PA_COMPLETED:
                state = "completed"
            elif status == Child.PA_IN_PROGRESS:
                state = "in_progress"
            else:
                state = "not_started"
            by_pre_assessment[state] += 1
            if state == "completed" and c.pre_assessment_not_finished():
                by_pre_assessment["reassessing"] += 1
            if state == "completed" and c.assigned_psychologist_id:
                name = display_name(c.assigned_psychologist)
                pre_assessed_per_psy[name] = pre_assessed_per_psy.get(name, 0) + 1

        # Intake vs termination trend (follows the range selector, last 6 buckets).
        # Dates only: whole rows were loaded to read one column. The same
        # pass counts the closed records, which used to be a query of its own.
        intake, term = {}, {}
        inactive_count = 0
        for created_at, child_status in scoped_children.values_list("created_at", "status"):
            b = reports.bucket(created_at.date(), rng)
            intake[b] = intake.get(b, 0) + 1
            if child_status == Child.INACTIVE:
                inactive_count += 1
        term_qs = scope_to_visible(TerminationRecord.objects.all(), request)
        for t_date in term_qs.values_list("date", flat=True):
            b = reports.bucket(t_date, rng)
            term[b] = term.get(b, 0) + 1
        months = sorted(set(intake) | set(term))[-6:]
        intake_vs_termination = [
            {"bucket": m, "intake": intake.get(m, 0), "terminations": term.get(m, 0)}
            for m in months]

        from scheduling.availability import blocks_for_day

        def _todays_blocks(all_blocks, day):
            # A dated window replaces the weekly one for that date, per person.
            by_person = {}
            for b in all_blocks:
                by_person.setdefault(b.psychologist_id, []).append(b)
            return [b for person in by_person.values()
                    for b in blocks_for_day(person, day)]

        availability_today = [{
            "psychologist": display_name(b.psychologist),
            "start": str(b.start_time)[:5], "end": str(b.end_time)[:5],
            "capacity": b.capacity,
        } for b in _todays_blocks(blocks, tz.localdate())]

        today = tz.localdate()

        def age(c):
            # A calendar age (reports.age_on). Days over 365 ran a few days
            # ahead of every birthday, one leap day per four years.
            years = reports.age_on(c.birth_date, today)
            return None if years is None else max(0, years)

        # The same rule as the calendar (scheduling/visibility.py). Staff see
        # only their own children here, so it names every one of them.
        from scheduling import visibility
        # A psychologist keeps a session booked before a transfer but cannot
        # open that child's record.
        openable = set(scoped_children.filter(pk__in=[a.child_id for a in appts_today])
                       .values_list("pk", flat=True))
        schedule_strip = [{
            "id": a.id,
            "child_id": a.child_id,
            "can_open": a.child_id in openable,
            **visibility.who(request.user, a.child),
            "age": age(a.child),
            "time": tz.localtime(a.start).strftime("%H:%M"),
            "duration_minutes": a.duration_minutes,
            "purpose": a.purpose,
            "status": a.status,
            "psychologist": display_name(a.psychologist),
        } for a in appts_today]

        agg = reports.summary(pas, rng)
        return Response({
            "census": {
                "active": active_count,
                "inactive": inactive_count,
                "by_case_type": census_by_case_type,
                "by_pre_assessment": by_pre_assessment,
            },
            "pre_assessed_per_psychologist": [
                {"name": k, "count": v}
                for k, v in sorted(pre_assessed_per_psy.items(), key=lambda kv: -kv[1])],
            "total_children": active_count,
            "today_schedule": schedule_strip,
            "availability_today": availability_today,
            "intake_vs_termination": intake_vs_termination,
            "trend": agg["trend"][-6:],
            "per_psychologist": agg["per_psychologist"],
            "by_case_type": agg["by_case_type"],
            "care_gaps": alerts_for(request, scoped_children, active_children=active_rows),
        })
