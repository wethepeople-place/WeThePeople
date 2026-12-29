"""UTC boundaries for modern congressional terms and regular session imports."""
from datetime import date, datetime, timedelta, timezone


def instant(moment=None):
    if moment is None:
        return datetime.now(timezone.utc)
    if not isinstance(moment, datetime):
        return datetime.combine(moment, datetime.min.time(), tzinfo=timezone.utc)
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def january_cutoff(year):
    return datetime(year, 1, 3, 17, tzinfo=timezone.utc)


def term(moment: date | None = None):
    now = instant(moment)
    year = now.year - int(now < january_cutoff(now.year))
    return (year - 1789) // 2 + 1, 1 if year % 2 else 2


def current_congress(moment=None):
    return term(moment)[0]


def outgoing_congress(moment=None):
    now = instant(moment)
    start = january_cutoff(now.year)
    if now.year % 2 and start <= now < start + timedelta(days=45):
        return current_congress(now) - 1
    return None


def vote_sessions(congress, session=None, moment=None):
    if session is not None:
        return [session]
    active, regular = term(moment)
    return [1] if congress == active and regular == 1 else [1, 2]


if __name__ == "__main__":
    print(*term())
