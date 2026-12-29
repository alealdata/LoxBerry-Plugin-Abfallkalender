"""Minimal iCalendar (RFC 5545) reader for waste calendars.

Supports: line unfolding, VEVENT with DTSTART as date or date-time (TZID ignored - the date counts),
SUMMARY (escaped text), RRULE FREQ=DAILY/WEEKLY/MONTHLY/YEARLY with INTERVAL, COUNT, UNTIL, BYDAY (weekly),
EXDATE, STATUS:CANCELLED. Result: [{"date": "YYYY-MM-DD", "name", "code": ""}] in a date window.
"""
import datetime
import re

DAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def unfold(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"\n[ \t]", "", text).split("\n")


def unescape(v):
    return re.sub(r"\\([\\;,nN])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), v).strip()


def parse_date(v):
    m = re.match(r"(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?(Z)?)?", v.strip())
    if not m:
        return None
    d = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if m.group(4) and m.group(7):          # UTC time: date in Austria (+1/+2 h)
        dt = datetime.datetime(d.year, d.month, d.day, int(m.group(4)), int(m.group(5))) + datetime.timedelta(hours=1)
        d = dt.date()
    return d


def _events(lines):
    ev, out = None, []
    for line in lines:
        if line == "BEGIN:VEVENT":
            ev = {}
        elif line == "END:VEVENT":
            if ev is not None:
                out.append(ev)
            ev = None
        elif ev is not None and ":" in line:
            head, val = line.split(":", 1)
            name = head.split(";", 1)[0].upper()
            if name == "EXDATE":
                ev.setdefault("EXDATE", []).extend(val.split(","))
            else:
                ev[name] = val
    return out


def _add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    m += 1
    try:
        return datetime.date(y, m, d.day)
    except ValueError:              # e.g. the 31st in a short month: RFC 5545 skips it
        return None


def expand(start, rule, until_window, exdates):
    parts = dict(p.split("=", 1) for p in rule.split(";") if "=" in p)
    freq = parts.get("FREQ", "").upper()
    interval = max(1, int(parts.get("INTERVAL", "1") or 1))
    count = int(parts["COUNT"]) if parts.get("COUNT", "").isdigit() else None
    until = parse_date(parts["UNTIL"]) if parts.get("UNTIL") else None
    end = min(until, until_window) if until else until_window
    byday = [DAYS[x[-2:]] for x in parts.get("BYDAY", "").split(",") if x[-2:] in DAYS]
    out, n = [], 0
    if freq == "WEEKLY":
        days = sorted(byday) or [start.weekday()]
        week0 = start - datetime.timedelta(days=start.weekday())
        w = 0
        while True:
            base = week0 + datetime.timedelta(weeks=w)
            if base > end:
                break
            for wd in days:
                d = base + datetime.timedelta(days=wd)
                if d < start or d > end:
                    continue
                n += 1
                if count and n > count:
                    return out
                if d not in exdates:
                    out.append(d)
            w += interval
        return out
    i = 0
    while i < 5000:
        if freq == "DAILY":
            d = start + datetime.timedelta(days=i * interval)
        elif freq == "MONTHLY":
            d = _add_months(start, i * interval)
        elif freq == "YEARLY":
            d = _add_months(start, 12 * i * interval)
        else:
            return [start] if start not in exdates else []
        i += 1
        if d is None:
            continue
        if d > end:
            break
        n += 1
        if count and n > count:
            break
        if d not in exdates:
            out.append(d)
    return out


def _esc(s):
    return str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line):
    """lines longer than 75 octets, never inside a UTF-8 character (Outlook is strict)"""
    raw = line.encode("utf-8")
    out = []
    while len(raw) > 75:
        cut = 75
        while cut > 1 and (raw[cut] & 0xC0) == 0x80:
            cut -= 1
        out.append(raw[:cut].decode("utf-8"))
        raw = b" " + raw[cut:]
    out.append(raw.decode("utf-8"))
    return "\r\n".join(out)


def build(events, calname="Abfallkalender", alarm_hour=18, stamp=None, slug=None):
    """all-day events -> iCalendar text (same format as api.php?format=ics)"""
    stamp = stamp or datetime.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    slug = slug or (lambda s: re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_"))
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//LoxBerry//Abfallkalender//DE", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             "X-WR-CALNAME:" + _esc(calname), "X-WR-TIMEZONE:Europe/Vienna", "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H"]
    for e in events:
        d = datetime.date.fromisoformat(e["date"])
        lines += ["BEGIN:VEVENT", "UID:%s-%s@abfallkalender.loxberry" % (d.strftime("%Y%m%d"), slug(e["name"])), "DTSTAMP:" + stamp,
                  "DTSTART;VALUE=DATE:" + d.strftime("%Y%m%d"), "DTEND;VALUE=DATE:" + (d + datetime.timedelta(days=1)).strftime("%Y%m%d"),
                  "SUMMARY:" + _esc(e["name"]), "CATEGORIES:Abfall", "TRANSP:TRANSPARENT", "X-MICROSOFT-CDO-BUSYSTATUS:FREE",
                  "X-MICROSOFT-CDO-ALLDAYEVENT:TRUE"]
        if alarm_hour and 1 <= int(alarm_hour) <= 23:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + _esc("Morgen: " + e["name"]),
                      "TRIGGER:-PT%dH" % (24 - int(alarm_hour)), "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


def parse(text, today=None, days_ahead=500, keep_past_days=0):
    today = today or datetime.date.today()
    lo = today - datetime.timedelta(days=keep_past_days)
    hi = today + datetime.timedelta(days=days_ahead)
    out, seen = [], set()
    for ev in _events(unfold(text)):
        if ev.get("STATUS", "").upper() == "CANCELLED" or "DTSTART" not in ev:
            continue
        start = parse_date(ev["DTSTART"])
        if not start:
            continue
        name = unescape(ev.get("SUMMARY", "")) or "Abfuhr"
        ex = {d for d in (parse_date(x) for x in ev.get("EXDATE", [])) if d}
        dates = expand(start, ev["RRULE"], hi, ex) if ev.get("RRULE") else [start]
        for d in dates:
            if lo <= d <= hi and (d, name) not in seen:
                seen.add((d, name))
                out.append({"date": d.isoformat(), "name": name, "code": ""})
    out.sort(key=lambda e: (e["date"], e["name"]))
    return out
