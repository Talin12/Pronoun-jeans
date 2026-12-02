"""
The two-calendar-day claim window, in one place.

The published policy (Frontend/src/content/legalContent.js → EXCHANGE_POLICY)
says: "Any claim for damaged or wrong goods must be reported within 2 calendar
days from the date of delivery." This module is the server-side half of that
sentence, and the only place the number and the cut-off arithmetic live.

Reading of "2 calendar days from the date of delivery": the clock is a date,
not a 48-hour stopwatch — "calendar days" is there to say weekends count, not
to make the hour of delivery matter. So a parcel delivered at 09:00 and one
delivered at 23:00 on the same day get the same deadline: the end of the
second day after the delivery date, in India Standard Time.

    delivered Mon 14 Dec, any hour  →  claim until Wed 16 Dec, 23:59:59 IST

Change WINDOW_DAYS alone and both the API and the dashboard follow; the
customer-facing policy text is generated from the frontend constant, so the
two must be edited together.
"""

import datetime

from django.utils import timezone

WINDOW_DAYS = 2


def closes_at(delivered_at):
    """The last instant a claim can be filed, or None if not yet delivered.

    `delivered_at` is an aware datetime; the returned cut-off is aware too,
    pinned to the end of the calendar day in the project's timezone (IST).
    """
    if not delivered_at:
        return None
    tz       = timezone.get_current_timezone()
    last_day = timezone.localtime(delivered_at, tz).date() + datetime.timedelta(days=WINDOW_DAYS)
    # Start of the following day, so "before this instant" is the whole of the
    # last day — no 23:59:59.999999 gap to lose a claim in.
    return datetime.datetime.combine(
        last_day + datetime.timedelta(days=1),
        datetime.time.min,
        tzinfo=tz,
    )


def is_open(delivered_at, now=None):
    """True while a claim may still be filed for a parcel delivered then."""
    deadline = closes_at(delivered_at)
    if deadline is None:
        return False
    return (now or timezone.now()) < deadline


def hours_left(delivered_at, now=None):
    """Whole hours remaining in the window; 0 once it has closed."""
    deadline = closes_at(delivered_at)
    if deadline is None:
        return 0
    remaining = deadline - (now or timezone.now())
    return max(int(remaining.total_seconds() // 3600), 0)
