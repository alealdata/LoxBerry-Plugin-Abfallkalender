"""GEM2GO (RIS/Umweltprofis) waste calendar: address list and pickup dates.

The municipality page "Müllabfrage" contains a street select and a JavaScript array
`strassenArr = [[streetId, [[hnrId, 'label', 'typid,typid,...'], ...]], ...]`.
The pickup dates come from /system/web/kalender.aspx?menuonr=<m>&typids=<ids>
as an HTML table (25 rows per page, page=0,1,...); past dates are never listed.
No cookie or login is needed.
"""
import datetime
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (X11; Linux) LoxBerry-Abfallkalender"
TIMEOUT = 25
MAX_PAGES = 30

WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def http_get(url, timeout=TIMEOUT):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*", "Accept-Language": "de-AT,de"})
    return open_text(req, urllib.request.urlopen, timeout)  # noqa: S310 - URL from the plugin config (http/https only)


def open_text(req, opener, timeout=TIMEOUT, pause=2):
    """text of the answer; one more try after a short network or server problem"""
    for last in (False, True):
        try:
            with opener(req, timeout=timeout) as r:
                raw = r.read()
                charset = r.headers.get_content_charset() or "utf-8"
            return raw.decode(charset, errors="replace")
        except urllib.error.HTTPError as e:
            if last or (e.code < 500 and e.code != 429):
                raise
        except OSError:                     # URLError, timeout, connection reset
            if last:
                raise
        time.sleep(pause)


def check_url(url):
    p = urllib.parse.urlparse((url or "").strip())
    if p.scheme not in ("http", "https") or not p.netloc:
        raise ValueError("Ungültige Adresse der Müllabfrage-Seite (muss mit http:// oder https:// beginnen)")
    return p


def base_url(url):
    p = check_url(url)
    return "%s://%s" % (p.scheme, p.netloc)


def strip_tags(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def slugify(name):
    s = (name or "").strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s[:30] or "abfall"


# ---------------------------------------------------------------- address page

def parse_address_page(page):
    """-> {"menuonr": str|None, "streets": [{"id", "name", "numbers": [{"id", "label", "typids"}]}]}"""
    names = {}
    m = re.search(r'<select[^>]+id="\d+_boxmuellkalenderstrassedd"[^>]*>(.*?)</select>', page, re.S)
    if m:
        for v, label in re.findall(r'<option[^>]*value="(\d+)"[^>]*>(.*?)</option>', m.group(1), re.S):
            names[v] = strip_tags(label)
    numbers = {}
    m = re.search(r"var\s+strassenArr\s*=\s*(\[.*?\])\s*;", page, re.S)
    arr = m.group(1) if m else ""
    starts = [(mm.start(), mm.group(1)) for mm in re.finditer(r"\[\s*(\d+)\s*,\s*\[", arr)]
    for i, (pos, sid) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(arr)
        chunk = arr[pos:end]
        lst = []
        for hid, label, typids in re.findall(r"\[\s*(\d+)\s*,\s*'((?:[^'\\]|\\.)*)'\s*,\s*'([\d,\s]*)'\s*\]", chunk):
            lst.append({"id": hid, "label": html.unescape(label.replace("\\'", "'")), "typids": re.sub(r"\s+", "", typids)})
        numbers[sid] = lst
    streets = []
    for sid in list(names) + [s for s in numbers if s not in names]:
        streets.append({"id": sid, "name": names.get(sid, sid), "numbers": numbers.get(sid, [])})
    menuonr = None
    m = re.search(r"kalender\.aspx\?[^'\"]*?menuonr=(\d+)", page)
    if m:
        menuonr = m.group(1)
    return {"menuonr": menuonr, "streets": streets}


def load_addresses(page_url):
    check_url(page_url)
    res = parse_address_page(http_get(page_url))
    if not res["streets"]:
        raise ValueError("Auf der Seite wurde keine GEM2GO-Müllabfrage gefunden (Straßenauswahl fehlt)")
    if not res["menuonr"]:
        raise ValueError("Kalender-Kennung (menuonr) nicht gefunden")
    return res


# ---------------------------------------------------------------- calendar pages

def parse_calendar_page(page):
    """-> (events, has_next). events: [{"date": "YYYY-MM-DD", "name", "code"}]"""
    events = []
    m = re.search(r'<table class="ris_table">(.*?)</table>', page, re.S)
    body = m.group(1) if m else ""
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S):
        cells = [strip_tags(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) < 2:
            continue
        dm = re.match(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", cells[0])
        if not dm or not cells[1]:
            continue
        try:
            d = datetime.date(int(dm.group(3)), int(dm.group(2)), int(dm.group(1)))
        except ValueError:
            continue
        events.append({"date": d.isoformat(), "name": cells[1], "code": cells[2] if len(cells) > 2 else ""})
    has_next = bool(re.search(r'<a[^>]+rel="Next"', page))
    return events, has_next


def _json_array_after(page, marker):
    i = page.find(marker)
    if i < 0:
        return None
    start = page.find("[", i)
    depth, j, instr, esc = 0, start, False, False
    while 0 <= j < len(page):
        ch = page[j]
        if instr:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                instr = False
        elif ch == '"':
            instr = True
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                break
        j += 1
    try:
        return json.loads(page[start:j + 1])
    except ValueError:
        return None


def parse_schedule_json(page):
    """calendar widget (ejSchedule) instead of the list: appointments embedded as JSON"""
    arr = _json_array_after(page, '"dataSource":ej.isJSON(') or []
    out = []
    for a in arr:
        if not isinstance(a, dict):
            continue
        m = re.search(r"-?\d+", str(a.get("StartTime") or ""))
        if not m:
            continue
        # milliseconds of local midnight (Vienna) -> +3 h is safely within the same day, also in UTC
        d = (datetime.datetime(1970, 1, 1) + datetime.timedelta(milliseconds=int(m.group()), hours=3)).date()
        name = strip_tags(a.get("Subject") or "")
        if name:
            out.append({"date": d.isoformat(), "name": name, "code": ""})
    return out


def find_calendar_ids(page):
    """(menuonr, typids) from kalender.aspx links of a GEM2GO page (Terminliste without address selection)"""
    for href in re.findall(r"kalender\.aspx\?([^\"'<>\s]+)", page.replace("\\u0026", "&").replace("&amp;", "&")):
        q = urllib.parse.parse_qs(href)
        mo, ty = (q.get("menuonr") or [""])[0], (q.get("typids") or [""])[0]
        if re.fullmatch(r"\d+", mo) and re.fullmatch(r"\d+(,\d+)*", ty):
            return mo, ty
    return None


def calendar_url(base, menuonr, typids, page, today):
    q = urllib.parse.urlencode([
        ("bdatum", "31.12.9999"), ("blnr", ""), ("gnr_search", "0"), ("menuonr", menuonr), ("page", str(page)),
        ("typids", typids), ("umkreis", ""), ("useronr", "0"), ("vdatum", today.strftime("%d.%m.%Y")),
    ])
    return "%s/system/web/kalender.aspx?%s" % (base, q)


def fetch_events(page_url, menuonr, typids, today=None, getter=None):
    """All coming pickups (sorted, without duplicates)."""
    if not re.fullmatch(r"\d+", str(menuonr or "")):
        raise ValueError("menuonr fehlt – bitte die Adresse neu auswählen")
    if not re.fullmatch(r"\d+(,\d+)*", str(typids or "")):
        raise ValueError("Kalendertypen fehlen – bitte die Adresse neu auswählen")
    getter = getter or http_get
    today = today or datetime.date.today()
    base = base_url(page_url)
    seen, out = set(), []
    first_key = None
    for page in range(MAX_PAGES):
        html_page = getter(calendar_url(base, menuonr, typids, page, today))
        evs, has_next = parse_calendar_page(html_page)
        if not evs and page == 0:
            evs, has_next = parse_schedule_json(html_page), False      # calendar widget instead of the list
        if not evs:
            break
        key = (evs[0]["date"], evs[0]["name"])
        if page > 0 and key == first_key:      # beyond the last page the server repeats page 0
            break
        if page == 0:
            first_key = key
        for e in evs:
            k = (e["date"], e["name"])
            if k not in seen:
                seen.add(k)
                out.append(e)
        if not has_next:
            break
    out.sort(key=lambda e: (e["date"], e["name"]))
    return out


# ---------------------------------------------------------------- values

LOX_EPOCH = datetime.date(2009, 1, 1)


def compute_values(events, now, hidden=(), reminder_hour=18, reminder_end_hour=9, known=None):
    """Per waste type and overall values for MQTT / Loxone. now: datetime (local).
    known: {slug: name} of types seen before; without a coming date they get tage=-1 instead of keeping the last value in Loxone"""
    today = now.date()
    types = {}
    for e in events:
        slug = slugify(e["name"])
        if slug in hidden:
            continue
        types.setdefault(slug, {"name": e["name"], "dates": []})["dates"].append(e["date"])
    vals = {}
    per_type = []
    day_names = {}
    for slug, t in sorted(types.items()):
        coming = sorted(d for d in set(t["dates"]) if d >= today.isoformat())
        if not coming:
            continue
        d = datetime.date.fromisoformat(coming[0])
        days = (d - today).days
        rem = (days == 1 and now.hour >= reminder_hour) or (days == 0 and now.hour < reminder_end_hour)
        v = {
            "name": t["name"],
            "tage": days,
            "datum": d.strftime("%d.%m.%Y"),
            "wochentag": WEEKDAYS[d.weekday()],
            "lox": (d - LOX_EPOCH).days * 86400,
            "heute": 1 if days == 0 else 0,
            "morgen": 1 if days == 1 else 0,
            "erinnerung": 1 if rem else 0,
            "danach": datetime.date.fromisoformat(coming[1]).strftime("%d.%m.%Y") if len(coming) > 1 else "",
        }
        for k, x in v.items():
            vals["%s_%s" % (slug, k)] = x
        per_type.append((slug, v))
        day_names.setdefault(days, []).append(t["name"])
    gone = sorted(s for s in (known or {}) if s not in hidden and "%s_tage" % s not in vals)
    for slug in gone:
        for k, x in (("name", known[slug]), ("tage", -1), ("datum", ""), ("wochentag", ""), ("lox", 0), ("heute", 0), ("morgen", 0),
                     ("erinnerung", 0), ("danach", "")):
            vals["%s_%s" % (slug, k)] = x
    if per_type:
        nd = min(day_names)
        d = today + datetime.timedelta(days=nd)
        vals["naechste_tage"] = nd
        vals["naechste_datum"] = d.strftime("%d.%m.%Y")
        vals["naechste_art"] = ", ".join(day_names[nd])
        vals["naechste_text"] = "%s %s: %s" % (WEEKDAYS[d.weekday()][:2], d.strftime("%d.%m."), vals["naechste_art"])
    else:
        vals.update({"naechste_tage": -1, "naechste_datum": "", "naechste_art": "", "naechste_text": "Keine Termine"})
    vals["heute_text"] = ", ".join(day_names.get(0, []))
    vals["morgen_text"] = ", ".join(day_names.get(1, []))
    rem = [v["name"] for _, v in per_type if v["erinnerung"]]
    vals["erinnerung_gesamt"] = 1 if rem else 0      # not "erinnerung": Loxone would also find it in "<art>_erinnerung="
    vals["erinnerung_text"] = ", ".join(rem)
    return vals, sorted([s for s, _ in per_type] + gone)
