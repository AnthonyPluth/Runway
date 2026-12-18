"""Recurring items' schedules: the dates an item is scheduled for (its frequency from its anchor date) and the days its
money actually moves (moved off weekends and bank holidays: bankdays). The forecast and the recurring items' matching
both use them."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Literal

from dateutil.rrule import MONTHLY, WEEKLY, YEARLY, rrule, rruleset

from . import bankdays
from ..dates import parse_day

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_dates(text: str, freq: str) -> list[tuple[int, int]]:
    """'04-15, 10-15' or 'Apr 15, Oct 15' -> [(4, 15), (10, 15)] for freq='dates'; '1, 15' -> [(0, 1), (0, 15)]
    for freq='semimonthly' (days of every month). Raises ValueError on anything it can't read."""
    out = []
    for part in [p.strip() for p in (text or "").replace(";", ",").split(",") if p.strip()]:
        if freq == "semimonthly":
            day = int(part.lower().rstrip("stndrh"))
            if not 1 <= day <= 31:
                raise ValueError(part)
            out.append((0, day))
            continue
        bits = part.replace("/", "-").replace(" ", "-").split("-")
        bits = [b for b in bits if b]
        if len(bits) != 2:
            raise ValueError(part)
        a, b = bits
        mo = MONTHS.get(a[:3].lower()) if not a.isdigit() else int(a)
        day = int(b.lower().rstrip("stndrh"))
        if not mo or not 1 <= mo <= 12 or not 1 <= day <= 31:
            raise ValueError(part)
        out.append((mo, day))
    if not out:
        raise ValueError("no dates")
    return sorted(set(out))


def _monthly_rule(freq: Literal[0, 1], interval: int, dtstart: datetime, day: int, **kw) -> rrule:
    """A rule on `day` of the month that falls back to the last day in shorter months (the 31st -> Feb 28)."""
    if day > 28:
        return rrule(freq, interval=interval, dtstart=dtstart, bymonthday=(day, -1), bysetpos=1, **kw)
    return rrule(freq, interval=interval, dtstart=dtstart, bymonthday=day, **kw)


def schedule(item: dict) -> rruleset:
    """A recurring item's dates, as a dateutil rule set starting at its anchor date."""
    anchor = datetime.combine(parse_day(item["anchor_date"]), datetime.min.time())
    freq = item["frequency"]
    rules = rruleset()
    if freq in ("weekly", "biweekly"):
        rules.rrule(rrule(WEEKLY, interval=1 if freq == "weekly" else 2, dtstart=anchor))
    elif freq in ("monthly", "quarterly", "semiannual", "yearly"):
        months = {"monthly": 1, "quarterly": 3, "semiannual": 6, "yearly": 12}[freq]
        rules.rrule(_monthly_rule(MONTHLY, months, anchor, anchor.day))
    elif freq == "once":
        rules.rdate(anchor)
    elif freq in ("semimonthly", "dates"):
        for month, day in parse_dates(item.get("dates") or "", freq):
            if freq == "semimonthly":
                rules.rrule(_monthly_rule(MONTHLY, 1, anchor, day))
            else:
                rules.rrule(_monthly_rule(YEARLY, 1, anchor, day, bymonth=month))
    return rules


def scheduled(item: dict, start: date, end: date) -> list[date]:
    """The dates in (start, end] a recurring item is scheduled for, before moving any off weekends and holidays."""
    stop = min(end, parse_day(item["end_date"])) if item.get("end_date") else end
    if stop <= start:
        return []
    lo = datetime.combine(start + timedelta(days=1), datetime.min.time())
    hi = datetime.combine(stop, datetime.min.time())
    return [d.date() for d in schedule(item).between(lo, hi, inc=True)]


def occurrences(item: dict, start: date, end: date) -> list[date]:
    """Dates in (start, end] on which a recurring item's money actually moves: its scheduled dates, moved off weekends
    and bank holidays (money in to the business day before, money out to the one after; see bankdays)."""
    stop = min(end, parse_day(item["end_date"])) if item.get("end_date") else end
    if stop <= start:
        return []
    money_in = (item.get("amount") or 0) > 0
    lo = datetime.combine(start - timedelta(days=6), datetime.min.time())
    hi = datetime.combine(stop + timedelta(days=6), datetime.min.time())
    out = []
    for d in schedule(item).between(lo, hi, inc=True):
        nominal = d.date()
        if item.get("end_date") and nominal > parse_day(item["end_date"]):
            continue
        moved = bankdays.settles(nominal, money_in)
        if start < moved <= end:
            out.append(moved)
    return sorted(out)
