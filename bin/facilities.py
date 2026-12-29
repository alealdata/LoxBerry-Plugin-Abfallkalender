"""Opening hours of the ASZ (Altstoffsammelzentren) and composting plants.

Hours: {"0": [["08:00", "12:00"], ["13:00", "17:30"]], ...}  (0 = Monday)
Read from the internet weekly or monthly (setting "hours_update"):
- ASZ: altstoffsammelzentrum.at (hours + notice such as "Das ASZ hat am Samstag 02.01.27 geschlossen!")
- composting plants: GEM2GO page of the municipality ("Einrichtung"): the structured block
  "Zeiten" (ris_oz_list) when present, otherwise the description text (optionally cut between
  two marker words); season ("01. März bis 15. November") and dated special openings
  ("Freitag, 04. DEZEMBER 2026 -> von 13:00 bis 18:00 Uhr") from the description.
"""
import datetime
import html
import re

DAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
DAYS_LONG = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]

# Stand 26.11.2026 (altstoffsammelzentrum.at, eberschwang.at, hohenzell.at) - fallback when a page cannot be read
DEFAULT_FACILITIES = [
    {
        "id": "asz_ried", "kind": "asz", "name": "ASZ Region Ried",
        "address": "Danner 78A, 4971 Aurolzmünster", "phone": "+43 7752 80214",
        "url": "https://www.altstoffsammelzentrum.at/wo_wann_was/asz/show/Asz/region_ried.html", "parser": "asz",
        "lat": 48.229576, "lon": 13.474365,
        "hours": {"0": [["08:00", "12:00"], ["13:00", "17:30"]], "1": [["08:00", "12:00"], ["13:00", "17:30"]],
                  "2": [["08:00", "12:00"], ["13:00", "17:30"]], "3": [["08:00", "12:00"], ["13:00", "17:30"]],
                  "4": [["08:00", "12:00"], ["13:00", "17:30"]], "5": [["08:00", "12:00"]]},
        "info": "",
    },
    {
        "id": "asz_eberschwang", "kind": "asz", "name": "ASZ Eberschwang",
        "address": "Nr. 83, 4906 Eberschwang", "phone": "+43 7753 2077",
        "url": "https://www.altstoffsammelzentrum.at/wo_wann_was/asz/show/Asz/eberschwang.html", "parser": "asz",
        "lat": 48.157312, "lon": 13.559348,
        "hours": {"0": [["08:00", "12:00"]], "4": [["08:00", "12:00"], ["13:00", "18:00"]]},
        "info": "",
    },
    {
        "id": "kompost_eberschwang", "kind": "kompost", "name": "Kompostieranlage Eberschwang",
        "address": "Königsberg 1 (Güterweg Reifetsham), 4906 Eberschwang", "phone": "0650 2326296",
        "url": "https://www.eberschwang.at/Kompostieranlage_10", "parser": "gem2go",
        "lat": 48.166323, "lon": 13.56668,
        "hours": {"1": [["13:00", "19:00"]], "3": [["13:00", "19:00"]], "4": [["13:00", "19:00"]], "5": [["08:00", "19:00"]]},
        "season": ["03-01", "11-15"],
        "offseason": "Winter: geschlossen",
        "info": "Grün- und Baumschnitt, bis 2 m³ pro Woche gebührenfrei (Eberschwanger Haushalte).",
    },
    {
        "id": "kompost_hohenzell", "kind": "kompost", "name": "Kompostieranlage Hohenzell (Hilprechting)",
        "address": "Hilprechting 15, 4921 Hohenzell", "phone": "0699 16184656",
        "url": "https://www.hohenzell.at/Kompostieranlage_Hilprechting", "parser": "gem2go",
        "lat": 48.203753, "lon": 13.520595,
        "section": ["Anlieferung", "Abholung"],
        "hours": {"0": [["07:00", "19:00"]], "1": [["07:00", "19:00"]], "2": [["07:00", "19:00"]], "3": [["07:00", "19:00"]],
                  "4": [["07:00", "19:00"]], "5": [["07:00", "15:00"]]},
        "info": "Zeiten = Anlieferung. Abholung Mo–Fr 08:00–12:00, 13:00–16:15. Freimenge bis 2 m³ Strauch-/Grünschnitt je Haushalt und Woche.",
    },
]


def _hm(s):
    s = s.strip().replace(".", ":")
    if ":" not in s:
        s += ":00"
    h, m = s.split(":", 1)
    h, m = int(h), int(m or 0)
    if not (0 <= h <= 24 and 0 <= m < 60):
        raise ValueError(s)
    return "%02d:%02d" % (h, m)


RANGE = r"(\d{1,2}(?:[.:]\d{2})?)\s*(?:Uhr)?\s*[–\-—bis]+\s*(\d{1,2}(?:[.:]\d{2})?)"


def parse_ranges(text):
    return [[_hm(a), _hm(b)] for a, b in re.findall(RANGE, text)]


def day_index(word):
    w = word.strip().lower()[:2]
    for i, d in enumerate(DAYS):
        if d.lower() == w:
            return i
    return None


def parse_hours_text(text):
    """'Mo: 08:00-12:00, 13:00-17:30' per line (also 'Mo-Fr: ...', 'Montag 8.00 – 12.00 Uhr und ...')."""
    hours = {}
    for line in (text or "").splitlines():
        line = re.sub(r"\([^)]*\)", " ", line)     # "(Silofolienannahme 15.00 – 16.00 Uhr)" is no extra opening
        m = re.match(r"\s*([A-Za-zÄÖÜäöü]{2,10})\.?\s*(?:[-–]\s*([A-Za-zÄÖÜäöü]{2,10})\.?)?\s*:?\s*(.*)$", line)
        if not m:
            continue
        a = day_index(m.group(1))
        b = day_index(m.group(2)) if m.group(2) else a
        if a is None or b is None:
            continue
        ranges = parse_ranges(m.group(3))
        for d in range(a, b + 1):
            if ranges:
                hours.setdefault(str(d), []).extend(ranges)
    for k in hours:
        hours[k].sort()
    return hours


def hours_to_text(hours):
    lines = []
    for d in range(7):
        r = (hours or {}).get(str(d)) or []
        if r:
            lines.append("%s: %s" % (DAYS[d], ", ".join("%s-%s" % (a, b) for a, b in r)))
    return "\n".join(lines)


def parse_asz_page(page):
    """altstoffsammelzentrum.at detail page -> {"hours", "notice", "closed": [YYYY-MM-DD]}"""
    m = re.search(r"<strong>\s*Öffnungszeiten:?\s*</strong>(.*?)</div>", page, re.S)
    if not m:
        return None
    block = m.group(1)
    notice = " ".join(" ".join(html.unescape(re.sub(r"<[^>]+>", " ", n)).split())
                      for n in re.findall(r'<span class="additional-opening-time-info">(.*?)</span>', block, re.S)).strip()
    block = re.sub(r'<span class="additional-opening-time-info">.*?</span>', "", block, flags=re.S)
    lines = [" ".join(html.unescape(re.sub(r"<[^>]+>", " ", x)).split()) for x in re.split(r"<br\s*/?>", block)]
    hours = parse_hours_text("\n".join(lines))
    if not hours:
        return None
    return {"hours": hours, "notice": notice, "closed": closed_dates(notice)}


MONTHS = {"jänner": 1, "jaenner": 1, "januar": 1, "feber": 2, "februar": 2, "märz": 3, "maerz": 3, "april": 4, "mai": 5,
          "juni": 6, "juli": 7, "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12}
_MON = r"(Jänner|Jaenner|Januar|Feber|Februar|März|Maerz|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember|\d{1,2}\.)"
_TIME = r"\d{1,2}[:.]\d{2}"
_TRANGE = r"(%s)\s*(?:Uhr)?\s*(?:-|–|—|bis)\s*(%s)\s*(?:Uhr)?" % (_TIME, _TIME)
_DAY = r"(?:(?i:Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag)|\b(?:MO|DI|MI|DO|FR|SA|SO|Mo|Di|Mi|Do|Fr|Sa|So)\b(?![a-zäöüß]))"
_DAYS_SHORT = {"mo": 0, "di": 1, "mi": 2, "do": 3, "fr": 4, "sa": 5, "so": 6}


def _month(tok):
    t = tok.strip().lower().rstrip(".")
    return int(t) if t.isdigit() else MONTHS.get(t)


def _text(fragment):
    s = re.sub(r"<br\s*/?>|</p>|</h\d>|</li>|</div>", "\n", fragment, flags=re.I)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return "\n".join(" ".join(line.split()) for line in s.splitlines() if line.strip())


def parse_season(text):
    """'von 01. März bis 15. November' -> ["03-01", "11-15"]"""
    m = re.search(r"(\d{1,2})\.\s*%s\s*(?:bis|-|–)\s*(\d{1,2})\.\s*%s" % (_MON, _MON), text, re.I)
    if not m:
        return None
    a, b = _month(m.group(2)), _month(m.group(4))
    try:
        datetime.date(2000, a, int(m.group(1)))
        datetime.date(2000, b, int(m.group(3)))
    except (TypeError, ValueError):
        return None
    return ["%02d-%02d" % (a, int(m.group(1))), "%02d-%02d" % (b, int(m.group(3)))]


_EXTRA = r"(?:%s\s*,?\s*)?(\d{1,2})\.\s*%s\s*(\d{4})\s*(?:->|→|:|-|–)?\s*(?:von\s*)?%s" % (_DAY, _MON, _TRANGE)


def parse_extra(text):
    """dated special openings -> {"YYYY-MM-DD": [["13:00", "18:00"]]}"""
    out = {}
    for d, mon, y, a, b in re.findall(_EXTRA, text, re.I):
        try:
            day = datetime.date(int(y), _month(mon) or 0, int(d))
            out.setdefault(day.isoformat(), []).append([_hm(a), _hm(b)])
        except (TypeError, ValueError):
            continue
    return out


def parse_free_hours(text):
    """'MO - FR: 07:00 - 19:00 Uhr SA: 07:00 - 15:00 Uhr', 'Dienstag, Donnerstag und Freitag 13:00 bis 19:00'"""
    tok = re.compile(r"(?P<tr>%s)|(?P<dr>(?P<d1>%s)\s*(?:-|–|bis)\s*(?P<d2>%s))|(?P<d>%s)" % (_TRANGE, _DAY, _DAY, _DAY))
    hours, cur, after_time = {}, [], False
    for m in tok.finditer(text):
        if m.group("tr"):
            a, b = re.findall(_TIME, m.group("tr"))[:2]
            for d in cur:
                hours.setdefault(str(d), []).append([_hm(a), _hm(b)])
            after_time = True
            continue
        if after_time:
            cur, after_time = [], False
        if m.group("dr"):
            x, y = day_index(m.group("d1")), day_index(m.group("d2"))
            if x is not None and y is not None and x <= y:
                cur.extend(range(x, y + 1))
        else:
            x = day_index(m.group("d"))
            if x is not None:
                cur.append(x)
    for k in hours:
        hours[k] = sorted({tuple(r) for r in hours[k]})
        hours[k] = [list(r) for r in hours[k]]
    return hours


def parse_gem2go_facility(page, section=None):
    """GEM2GO 'Einrichtung' page -> {"hours", "season", "extra", "notice"} or None"""
    hours = {}
    d0 = page.find("<!-- Detailansicht -->")
    # only the block under the "Zeiten" heading of the detail view (sidebars list e.g. office hours too)
    z = page.find("zeiten_ueberschrift", max(d0, 0)) if d0 >= 0 else -1
    m = re.match(r"[^<]*</h2>\s*<ul class=['\"]ris_oz_list['\"]>(.*?)</ul>", page[page.find(">", z) + 1:], re.S) if z >= 0 else None
    if m:
        for days, times in re.findall(r"<span class=['\"]ris_oz_days['\"]>(.*?)</span>\s*<span class=['\"]ris_oz_times['\"]>(.*?)</span>\s*</li>",
                                      m.group(1), re.S):
            ranges = parse_ranges(_text(times).replace("Uhr", ""))
            for d in parse_free_hours(_text(days) + " 00:00-00:01").keys():   # reuse the day list logic
                hours.setdefault(d, []).extend(ranges)
    # description = detail view up to the contact/times heading
    d1 = min([i for i in (page.find("kontakt_ueberschrift", d0), page.find("zeiten_ueberschrift", d0)) if i > 0] or [len(page)])
    desc = _text(page[d0:d1]) if d0 >= 0 else ""
    extra = parse_extra(desc)
    if not hours:
        txt = re.sub(_EXTRA, " ", desc, flags=re.I)          # special dates are no weekly hours
        if section:
            start, stop = (section + [None])[:2]
            i = txt.lower().find(start.lower()) if start else 0
            if i < 0:
                return None
            txt = txt[i:]
            if stop:
                j = txt.lower().find(stop.lower(), len(start or ""))
                if j > 0:
                    txt = txt[:j]
        hours = parse_free_hours(txt)
    if not hours:
        return None
    for k in hours:
        hours[k] = sorted(hours[k])
    return {"hours": hours, "season": parse_season(desc), "extra": extra, "notice": ""}


def extra_text(extra, today):
    items = []
    for d in sorted(extra or {}):
        if d < today.isoformat():
            continue
        day = datetime.date.fromisoformat(d)
        items.append("%s %s %s" % (DAYS[day.weekday()], day.strftime("%d.%m."), ", ".join("%s–%s" % (a, b) for a, b in extra[d])))
    return ("Sonderöffnungszeiten: " + "; ".join(items)) if items else ""


def closed_dates(notice, today=None):
    """dates in a notice that says 'geschlossen' ('02.01.27', '24.12.2026', '24. und 31.12.')."""
    if not notice or "geschlossen" not in notice.lower():
        return []
    today = today or datetime.date.today()
    out = []
    for d, mo, y in re.findall(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})?", notice):
        try:
            year = int(y) if y else today.year
            if year < 100:
                year += 2000
            out.append(datetime.date(year, int(mo), int(d)).isoformat())
        except ValueError:
            continue
    return sorted(set(out))


def in_season(fac, day):
    s = fac.get("season")
    if not s:
        return True
    md = day.strftime("%m-%d")
    a, b = s
    return a <= md <= b if a <= b else (md >= a or md <= b)


def day_hours(fac, day):
    extra = (fac.get("extra") or {}).get(day.isoformat())
    if extra:                      # dated special opening wins over season and weekly hours
        return extra
    if day.isoformat() in (fac.get("closed") or []):
        return []
    if not in_season(fac, day):
        return []
    return [r for r in (fac.get("hours") or {}).get(str(day.weekday()), [])]


def status(fac, now):
    """-> dict with offen, heute, naechste, text"""
    today = now.date()
    hm = now.strftime("%H:%M")
    if not any((fac.get("hours") or {}).values()) and not fac.get("extra"):
        return {"offen": 0, "heute": "unbekannt", "naechste": "", "naechste_lox": 0, "bis": "",
                "text": "Öffnungszeiten unbekannt", "hinweis": fac.get("notice") or ""}
    ranges = day_hours(fac, today)
    is_open = any(a <= hm < b for a, b in ranges)
    if today.isoformat() in (fac.get("extra") or {}):
        heute = ", ".join("%s–%s" % (a, b) for a, b in ranges) + " (Sonderöffnung)"
    elif today.isoformat() in (fac.get("closed") or []):
        heute = "geschlossen (Sondertermin)"
    elif not in_season(fac, today):
        heute = fac.get("offseason") or "geschlossen (Saisonende)"
    else:
        heute = ", ".join("%s–%s" % (a, b) for a, b in ranges) or "geschlossen"
    nxt = ""
    nxt_lox_day = None
    for i in range(0, 370):
        d = today + datetime.timedelta(days=i)
        for a, b in day_hours(fac, d):
            if i == 0 and a <= hm:      # already started (or over) today -> a later opening
                continue
            nxt = "%s %s %s" % (DAYS[d.weekday()], d.strftime("%d.%m."), a)
            if i == 0:
                nxt = "heute " + a
            elif i == 1:
                nxt = "morgen " + a
            nxt_lox_day = (d, a)
            break
        if nxt:
            break
    until = ""
    if is_open:
        until = next(b for a, b in ranges if a <= hm < b)
    if is_open:
        text = "geöffnet bis %s" % until
    elif nxt:
        text = "geschlossen, öffnet %s" % nxt
    else:
        text = heute
    if not is_open and not in_season(fac, today) and fac.get("offseason"):
        text = fac["offseason"] + ("; nächste Öffnung %s" % nxt if nxt else "")
    lox = 0
    if nxt_lox_day:
        d, a = nxt_lox_day
        h, m = a.split(":")
        lox = (d - datetime.date(2009, 1, 1)).days * 86400 + int(h) * 3600 + int(m) * 60
    hint = " ".join(x for x in (fac.get("notice") or "", extra_text(fac.get("extra"), today)) if x)
    return {"offen": 1 if is_open else 0, "heute": heute, "naechste": nxt, "naechste_lox": lox,
            "bis": until, "text": text, "hinweis": hint}


def merge(defaults, cfg_list, live):
    """defaults <- user config (hours/info/enabled/auto/url) <- live data (hours, season, extra, notice, closed)."""
    by_id = {f.get("id"): f for f in (cfg_list or []) if isinstance(f, dict)}
    out = []
    for d in defaults:
        f = dict(d)
        u = by_id.get(d["id"]) or {}
        for k in ("hours", "info", "enabled", "auto", "url", "parser"):
            if k in u and u[k] not in (None, ""):
                f[k] = u[k]
        f.setdefault("enabled", True)
        f.setdefault("auto", bool(f.get("url")) and (f.get("parser") in ("asz", "gem2go") or bool(f.get("live"))))
        lv = (live or {}).get(d["id"]) or {}
        if not lv.get("hours") and f.get("live"):        # data that came with the facility search
            lv = dict(f["live"], fetched=lv.get("fetched") or f["live"].get("fetched"), error=lv.get("error", ""))
        f.pop("live", None)
        if f["auto"]:
            if lv.get("hours"):
                f["hours"] = lv["hours"]
            if lv.get("season"):
                f["season"] = lv["season"]
            f["extra"] = lv.get("extra") or {}
            f["notice"] = lv.get("notice", "")
            f["closed"] = lv.get("closed", [])
            f["fetched"] = lv.get("fetched")
            f["error"] = lv.get("error", "")
        out.append(f)
    return out


def values(facs, now):
    vals = {}
    for f in facs:
        if not f.get("enabled", True):
            continue
        for k, v in status(f, now).items():
            vals["%s_%s" % (f["id"], k)] = v
    return vals
