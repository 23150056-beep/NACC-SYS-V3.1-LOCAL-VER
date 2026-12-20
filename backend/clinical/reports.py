"""Aggregation helpers for V2 reports. Sessions are completed pre-assessments;
clinical judgment lives in the psychologist's own result entries — the system
never computes scores."""
from accounts.display import display_name


# NACC-SAMD-GF-000's "Service Users" age groups, in the form's own order.
# Shared by the Agency Summary and the assistant's statistics: two copies of
# this rule would eventually put the same child in two different bands.
AGE_BANDS = [
    ("Infants and Young Children (0-6)", 0, 6),
    ("Middle Childhood (7-11)", 7, 11),
    ("Adolescents (12-17)", 12, 17),
    ("Young Adults (18+)", 18, None),
]
UNSPECIFIED_AGE = "Unspecified age"


def count_pre_assessments_not_finished(children, request=None):
    """Active children in `children` whose pre-assessment is not finished
    (Child.pre_assessment_not_finished: not started, in progress, or
    re-assessing). The Agency Summary, the assistant and the Dashboard census
    all count this way. With `request`, pre-assessments are read through the
    carry-history rule exactly as the census does; without it every row is
    read. One query for the children and one for their pre-assessments."""
    from django.db.models import Prefetch

    from accounts.scoping import hide_earlier_history
    from children.models import Child
    from clinical.models import PreAssessment

    pas = PreAssessment.objects.all()
    if request is not None:
        pas = hide_earlier_history(pas, request, "psychologist")
    rows = children.filter(status=Child.ACTIVE).prefetch_related(
        Prefetch("pre_assessments", queryset=pas))
    return sum(1 for c in rows if c.pre_assessment_not_finished())


def age_on(birth_date, today):
    """Whole years on `today`, or None when there is no birth date."""
    if not birth_date:
        return None
    return today.year - birth_date.year - (
        (today.month, today.day) < (birth_date.month, birth_date.day))


def age_band(birth_date, today):
    """The AGE_BANDS label a birth date falls in, or UNSPECIFIED_AGE.

    A missing birth date and one that gives no band (a date in the future)
    both land in UNSPECIFIED_AGE, which is where the census always put them.
    """
    age = age_on(birth_date, today)
    if age is not None:
        for label, lo, hi in AGE_BANDS:
            if age >= lo and (hi is None or age <= hi):
                return label
    return UNSPECIFIED_AGE


# Attendance, defined once. The Agency Summary shows it and the assistant
# counts it, and the two must never define "no-show rate" differently.
#
# A session took place if its time has passed and somebody recorded it as
# COMPLETED (attended) or NO_SHOW (missed). The rate is missed over those two.
# Left out of the rate, on purpose:
#
#   * CANCELLED - called off in advance. Nobody failed to attend.
#   * time passed, still SCHEDULED - nobody recorded what happened. That is a
#     gap in the record, not an attendance outcome, so it is counted on its
#     own ("not yet recorded") instead of being guessed into either side.
#
# `sessions` is everything that is not cancelled, which is what the schedule
# answer calls a session too.
def attendance(appointments, now):
    """Counts and the no-show rate (whole percent, or None) for Appointment rows."""
    from scheduling.models import Appointment

    out = {"completed": 0, "no_show": 0, "unrecorded": 0, "upcoming": 0, "cancelled": 0}
    for a in appointments:
        if a.status == Appointment.CANCELLED:
            out["cancelled"] += 1
        elif a.status == Appointment.COMPLETED:
            out["completed"] += 1
        elif a.status == Appointment.NO_SHOW:
            out["no_show"] += 1
        elif a.start < now:
            out["unrecorded"] += 1
        else:
            out["upcoming"] += 1
    took_place = out["completed"] + out["no_show"]
    out["took_place"] = took_place
    out["sessions"] = took_place + out["unrecorded"] + out["upcoming"]
    out["no_show_rate"] = round(100 * out["no_show"] / took_place) if took_place else None
    return out


# The wait for a first session, defined once and by the owner's choice: from
# the day the child's record was created in this system to the day of their
# first session recorded as COMPLETED. A booking that has not happened yet, a
# no-show and a cancellation are not a first session.
#
# Left out of the figure, on purpose, and counted on their own:
#
#   * a first completed session dated BEFORE the record was created. That is
#     a file typed in after care had already started. A negative wait is not a
#     wait, and calling it zero would be a guess.
#   * an active child with no completed session yet. Their wait has not ended,
#     so it has no length; they are counted with the longest wait so far,
#     because a median over only the children who were seen says nothing about
#     the ones who were not.
#
# `start` and `end` (end exclusive, either may be None) pick children by the
# day of that first session: a wait is counted when it ends. Still-waiting is
# always as of today.
def first_session_wait(children, today, start=None, end=None):
    """Median and longest wait in days for a Child queryset already scoped to
    the caller, with the children left out of it counted beside it."""
    from statistics import median

    from django.db.models import Min, Q
    from django.utils import timezone

    from children.models import Child
    from scheduling.models import Appointment

    waits, waiting, before_record = [], [], 0
    rows = children.annotate(first=Min(
        "appointments__start",
        filter=Q(appointments__status=Appointment.COMPLETED),
    )).values_list("created_at", "first", "status")
    for created, first, status in rows:
        opened = timezone.localtime(created).date()
        if first is None:
            if status == Child.ACTIVE:
                waiting.append((today - opened).days)
            continue
        seen = timezone.localtime(first).date()
        if (start is not None and seen < start) or (end is not None and seen >= end):
            continue
        if seen < opened:
            before_record += 1
        else:
            waits.append((seen - opened).days)

    mid = median(waits) if waits else None
    return {
        "seen": len(waits),
        # A whole number of days, or a half when the count is even.
        "median_days": int(mid) if mid is not None and mid == int(mid) else mid,
        "longest_days": max(waits) if waits else None,
        "before_record": before_record,
        "waiting": len(waiting),
        "longest_waiting_days": max(waiting) if waiting else None,
    }


# Time in pre-assessment, defined once and by the owner's choice: from the
# pre-assessment's own start date (the day somebody started it here) to the
# day it was completed. Pending and in-progress ones are left out until they
# are completed; they are counted as still open, as of today, and nothing more.
#
# Also left out, and counted beside the figure:
#
#   * completed with no completion time recorded. The app stamps one on every
#     completion, so this is an imported or older row. It has no end to
#     measure to.
#   * completed before its own start date. The start date stays editable after
#     completion, so this can be typed. A negative duration is not a duration.
#
# `start` and `end` (end exclusive, either may be None) pick pre-assessments by
# the day they were completed. The undated ones cannot be placed in a window,
# so they are counted whatever the window: they may belong to it.
def pre_assessment_duration(pre_assessments, start=None, end=None):
    """Median and longest days from start to completion for a PreAssessment
    queryset already scoped to the caller, with what it leaves out beside it."""
    from statistics import median

    from django.utils import timezone

    from clinical.models import PreAssessment

    days, undated, before_start = [], 0, 0
    for began, done in (pre_assessments.filter(status=PreAssessment.COMPLETED)
                        .values_list("date", "completed_at")):
        if done is None:
            undated += 1
            continue
        finished = timezone.localtime(done).date()
        if (start is not None and finished < start) or (end is not None and finished >= end):
            continue
        if finished < began:
            before_start += 1
        else:
            days.append((finished - began).days)

    mid = median(days) if days else None
    return {
        "completed": len(days),
        "median_days": int(mid) if mid is not None and mid == int(mid) else mid,
        "longest_days": max(days) if days else None,
        "no_completion_date": undated,
        "completed_before_start": before_start,
        "open": pre_assessments.exclude(status=PreAssessment.COMPLETED).count(),
    }


def bucket(d, rng):
    if rng == "yearly":
        return str(d.year)
    if rng == "quarterly":
        return f"{d.year}-Q{(d.month - 1) // 3 + 1}"
    if rng == "weekly":
        return d.strftime("%Y-W%U")
    return d.strftime("%Y-%m")  # monthly (default)


def summary(pre_assessments, rng="monthly"):
    """Aggregates over completed PreAssessment rows (with child + psychologist
    select_related)."""
    total = len(pre_assessments)
    by_case_type, per_psy, trend = {}, {}, {}

    for p in pre_assessments:
        ct = p.child.case_type or "—"
        by_case_type[ct] = by_case_type.get(ct, 0) + 1
        name = display_name(p.psychologist, "—")
        slot = per_psy.setdefault(name, {"name": name, "count": 0})
        slot["count"] += 1
        b = bucket(p.date, rng)
        trend[b] = trend.get(b, 0) + 1

    return {
        "total": total,
        "children": len({p.child_id for p in pre_assessments}),
        "by_case_type": by_case_type,
        "per_psychologist": sorted(per_psy.values(), key=lambda x: -x["count"]),
        "trend": [{"bucket": k, "count": trend[k]} for k in sorted(trend)],
    }
