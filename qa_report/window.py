from datetime import datetime, timedelta, timezone

from .models import Window


def week_window(week_start=None, tz_hours=8, now=None):
    """The reporting week: Monday 00:00 local time up to now (or the next Monday).

    week_start: "YYYY-MM-DD" of a Monday, to rebuild an older week. If it isn't
    given, the current week is used.
    """
    tz = timezone(timedelta(hours=tz_hours))
    now = (now or datetime.now(tz)).astimezone(tz)
    if week_start:
        d = datetime.strptime(week_start, "%Y-%m-%d")
        if d.weekday() != 0:
            raise ValueError(f"--week-start must be a Monday, but {week_start} is not")
        start = d.replace(tzinfo=tz)
    else:
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        start = today - timedelta(days=today.weekday())
    full_end = start + timedelta(days=7)
    end = min(full_end, now) if now > start else full_end
    return Window(start=start, end=end)
