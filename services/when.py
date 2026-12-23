from datetime import datetime


def when_text(time: datetime | None, now: datetime | None = None) -> str:
    """A date and time the way people say it, such as "Today 14:05"."""
    if time is None:
        return ""
    now = now or datetime.now()
    clock = f"{time:%H:%M}"
    days = (now.date() - time.date()).days
    if days == 0:
        return f"Today {clock}"
    if days == 1:
        return f"Yesterday {clock}"
    day = f"{time:%b} {time.day}"
    return f"{day}, {clock}" if time.year == now.year else f"{day}, {time.year}"


def duration_text(seconds: float) -> str:
    """A length of time in its two largest units at most, such as "1 h 5 min"."""
    minutes = round(seconds / 60)
    if seconds < 60 or not minutes:
        return f"{seconds:.0f} s"
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60:,} h {minutes % 60} min"
