"""A psychologist's open windows over a range of days, for the assistant.

No rule of its own: the diary and slot grid in scheduling/booking.py decide
what can be booked (leave, clashes, capacity, past times), so what is offered
here books.
"""
from datetime import timedelta

from django.utils import timezone


def blocks_for_day(blocks, day):
    """The windows that apply on one local date, from active `blocks`.

    A day holds one window. A one-off window on a date REPLACES that weekday's
    weekly window for that date only ("this Monday, 1-3 PM, 1 slot"), so the
    dated ones win when any exist and the weekly ones are the fallback. Every
    reader that needs "what is on this day" goes through here, so the booking
    rule, the slot grid, the month view and the assistant agree.
    """
    dated = [b for b in blocks if b.active and b.date == day]
    if dated:
        return dated
    return [b for b in blocks
            if b.active and b.date is None and b.weekday is not None
            and b.weekday == day.weekday()]


def free_windows(psychologist, start_date, end_date):
    """Windows with at least one bookable 60-minute start, [start, end).

    `remaining` is the places left in the window, counted by the sessions that
    start inside it. A window already begun today is offered only while a start
    in it is still ahead.
    """
    from scheduling import booking      # booking imports blocks_for_day

    first = max(start_date, timezone.localdate())      # the past is never bookable
    last = end_date - timedelta(days=1)
    if first > last:
        return []
    diary = booking.Diary.load(psychologist, None, first, last)

    windows, day = [], first
    while day <= last:
        starts = [slot["start"] for slot in booking.slots_on(diary, day)]
        for block in sorted(diary.blocks_on(day), key=lambda b: b.start_time):
            opens, closes = f"{block.start_time:%H:%M}", f"{block.end_time:%H:%M}"
            remaining = diary.capacity_left(block, day)
            if remaining > 0 and any(opens <= start < closes for start in starts):
                windows.append({
                    "date": day.isoformat(),
                    "weekday": day.strftime("%A"),
                    "start": opens,
                    "end": closes,
                    "remaining": remaining,
                })
        day += timedelta(days=1)
    return windows
