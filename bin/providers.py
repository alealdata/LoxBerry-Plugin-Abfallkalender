"""Sources of the pickup dates and their detection for a municipality.

source = {"type": ..., "label": ...}
  gem2go     {"page_url", "menuonr", "typids"}   GEM2GO Müllabfrage (address) or Terminliste/calendar widget
  zerowaste  {"base", "address_id"}              zerowaste.io (Umweltverband Vorarlberg: abfallv.zerowaste.io, key = GKZ)
  ooeuv      {"gkz", "street", "house", "intervals"}   OÖ Umweltverbände, all districts of Upper Austria (uvooe.py)
  verband    {"provider", "gkz", "path", "intervals"}   waste associations: Burgenland, NÖ, Salzburg, Innsbruck (verband.py)
  ical       {"url"}                             any iCal/webcal link of the municipality or its waste association

detect(gemeinde) looks at the municipality's website (only a few pages) and lists what it found.
"""
import html
import json
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import gem2go
import ics
import uvooe
import verband

ZEROWASTE = {"8": "https://abfallv.zerowaste.io"}          # first digit of the GKZ -> instance
KEYWORDS = r"abfall|müll|muell|mist|abfuhr|entsorg|tonne|recycl"
MAX_PAGES = 8

# Statutory cities: where the city itself publishes its waste calendar (hint for the user)
CITY_HINTS = {
    "90001": "Wien: Die MA 48 veröffentlicht keine adressbezogenen Abfuhrtermine (die Hausverwaltung organisiert die Abholung). "
             "Mistplätze werden im Umkreis angezeigt.",
}


def _get(url, getter=None):
    return (getter or gem2go.http_get)(url)


def _links(page, base):
    out = []
    for href, txt in re.findall(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', page, re.S | re.I):
        t = re.sub(r"<[^>]+>|\s+", " ", html.unescape(txt)).strip()
        u = urllib.parse.urljoin(base, html.unescape(href))
        if u.startswith(("http://", "https://")):
            out.append((u, t))
    return out


def _same_site(a, b):
    ha = urllib.parse.urlparse(a).netloc.lower().replace("www.", "")
    hb = urllib.parse.urlparse(b).netloc.lower().replace("www.", "")
    return ha == hb


def ical_links(page, base):
    found = []
    for u, t in _links(page, base):
        low = u.lower()
        if low.startswith("webcal://"):
            u = "https://" + u[9:]
        if re.search(r"\.ics(\?|$)|/ical\b|webcal|format=ical|icalendar", low):
            found.append({"url": u, "label": t[:60] or "iCal"})
    for m in re.findall(r"webcal://[^\"'<>\s]+", page):
        found.append({"url": "https://" + html.unescape(m)[9:], "label": "iCal"})
    seen, out = set(), []
    for f in found:
        if f["url"] not in seen:
            seen.add(f["url"])
            out.append(f)
    return out


def classify_gem2go(page, url):
    """GEM2GO page -> source candidate or None"""
    if "boxmuellkalenderstrassedd" in page:
        res = gem2go.parse_address_page(page)
        if res["streets"] and res["menuonr"]:
            return {"type": "gem2go", "kind": "muellabfrage", "page_url": url, "menuonr": res["menuonr"],
                    "streets": res["streets"], "label": "GEM2GO-Müllabfrage"}
    ids = gem2go.find_calendar_ids(page)
    if ids and re.search(KEYWORDS, page[:200000], re.I):
        return {"type": "gem2go", "kind": "terminliste", "page_url": url, "menuonr": ids[0], "typids": ids[1],
                "label": "GEM2GO-Abfuhrtermine"}
    return None


def detect(gem, getter=None, uv_http=None):
    """the website of the municipality and the OÖ Umweltverbände at the same time (getter without uv_http: tests, no internet)"""
    gkz = str(gem.get("gkz") or "")
    with ThreadPoolExecutor(max_workers=4) as pool:
        uv = pool.submit(lambda: uvooe.Session(uv_http).streets(gkz)) if uvooe.supported(gkz) and (uv_http or not getter) else None
        vb = [(p, pool.submit(verband.step, {"provider": p, "gkz": gkz}, uv_http)) for p in (verband.providers_for(gkz) if uv_http or not getter else [])]
        res = _detect_site(gem, getter, pool)
        for p, job in vb:
            label = verband.name_of(p)
            try:
                f = job.result().get("field") or {}
                # two associations share a district: only the one that knows the municipality
                if len(vb) == 1 or f.get("suggest"):
                    res["candidates"].append({"type": "verband", "kind": "verband", "provider": p, "gkz": gkz, "label": label})
            except Exception as e:  # noqa: BLE001
                res["errors"].append("%s: %s" % (label, e))
        if uv:
            try:
                n = len(uv.result())
                if n:
                    res["candidates"].append({"type": "ooeuv", "kind": "ooeuv", "gkz": gkz, "count": n, "label": "OÖ Umweltverbände (Straße und Hausnummer)"})
            except Exception as e:  # noqa: BLE001
                res["errors"].append("OÖ Umweltverbände: %s" % e)
    # exact per address first, then lists
    order = {"muellabfrage": 0, "ooeuv": 1, "verband": 2, "zerowaste": 3, "terminliste": 4}
    res["candidates"].sort(key=lambda c: order.get(c.get("kind"), 9))
    return res


def _detect_site(gem, getter, pool):
    """-> {"website", "gem2go": bool, "candidates": [...], "pages": [waste pages], "ical": [...], "hint", "errors"}"""
    res = {"website": gem.get("website") or "", "gem2go": False, "candidates": [], "pages": [], "ical": [], "hint": "", "errors": []}
    gkz = str(gem.get("gkz") or "")
    res["hint"] = CITY_HINTS.get(gkz) or uvooe.EXTERNAL.get(gkz[:3], "")
    zw = ZEROWASTE.get(gkz[:1])
    if zw:
        try:
            streets = zerowaste_addresses(zw, gkz, getter=getter)
            if streets:
                res["candidates"].append({"type": "zerowaste", "kind": "zerowaste", "base": zw, "gkz": gkz,
                                          "label": "Abfallkalender des Umweltverbands (zerowaste.io)", "count": len(streets)})
        except Exception as e:  # noqa: BLE001
            res["errors"].append("zerowaste.io: %s" % e)
    site = res["website"]
    if not site:
        return res
    try:
        home = _get(site, getter)
    except Exception as e:  # noqa: BLE001
        res["errors"].append("%s: %s" % (site, e))
        return res
    res["gem2go"] = "GEM2GO" in home or "/system/web/" in home
    todo = []
    if res["gem2go"]:
        c = classify_gem2go(home, site)
        if c and c["kind"] == "muellabfrage":
            res["candidates"].append(c)
    for u, t in _links(home, site):
        if _same_site(u, site) and re.search(KEYWORDS, u + " " + t, re.I) and not re.search(r"\.(pdf|jpe?g|png|docx?)(\?|$)", u, re.I):
            if u not in [x[0] for x in todo]:
                todo.append((u, t))
    res["ical"].extend(ical_links(home, site))
    seen_kinds = {(c.get("kind"), c.get("menuonr"), c.get("typids")) for c in res["candidates"]}
    jobs = [(u, t, pool.submit(_get, u, getter)) for u, t in todo[:MAX_PAGES]]
    for u, t, job in jobs:
        try:
            p = job.result()
        except Exception as e:  # noqa: BLE001
            res["errors"].append("%s: %s" % (u, e))
            continue
        res["pages"].append({"url": u, "label": t[:60]})
        if res["gem2go"]:
            c = classify_gem2go(p, u)
            if c and (c.get("kind"), c.get("menuonr"), c.get("typids")) not in seen_kinds:
                seen_kinds.add((c.get("kind"), c.get("menuonr"), c.get("typids")))
                res["candidates"].append(c)
        for f in ical_links(p, u):
            if f["url"] not in [x["url"] for x in res["ical"]]:
                res["ical"].append(f)
    return res


def probe_url(url, getter=None):
    """address typed by the user: iCal link or a GEM2GO page -> candidate"""
    url = (url or "").strip()
    if url.lower().startswith("webcal://"):
        url = "https://" + url[9:]
    gem2go.check_url(url)
    page = _get(url, getter)
    if "BEGIN:VCALENDAR" in page[:3000].upper():
        n = len(ics.parse(page))
        return {"type": "ical", "kind": "ical", "url": url, "label": "iCal-Kalender", "count": n}
    c = classify_gem2go(page, url)
    if c:
        return c
    found = ical_links(page, url)
    if found:
        return {"type": "links", "kind": "links", "ical": found}
    raise ValueError("Unter dieser Adresse wurde weder ein iCal-Kalender noch eine GEM2GO-Abfuhrterminseite gefunden")


# ---------------------------------------------------------------- zerowaste.io

def zerowaste_addresses(base, gkz, parent=None, getter=None):
    """streets of a town (or house numbers of a street): [{"id", "name", "parent": bool}]"""
    if not re.fullmatch(r"\d{5}", str(gkz)) or (parent and not re.fullmatch(r"\d+", str(parent))):
        raise ValueError("Ungültige Kennziffer/Adresse")
    url = "%s/web-reminder/addresses/%s%s?ic-request=true" % (base.rstrip("/"), gkz, "/%s" % parent if parent else "")
    page = _get(url, getter)
    out = []
    for cls, attrs in re.findall(r'<a[^>]+class="(select-address|select-parent)"([^>]*)>', page):
        v = re.search(r'data-value="(\d+)"', attrs)
        n = re.search(r'data-name="([^"]*)"', attrs)
        if v and n:
            out.append({"id": v.group(1), "name": html.unescape(n.group(1)), "parent": cls == "select-parent"})
    return out


def zerowaste_ical(base, address_id):
    return "%s/ical/%s" % (base.rstrip("/"), int(address_id))


# ---------------------------------------------------------------- fetch

def fetch(source, today=None, getter=None):
    t = (source or {}).get("type")
    if t == "gem2go":
        return gem2go.fetch_events(source["page_url"], source["menuonr"], source["typids"], today=today, getter=getter)
    if t == "zerowaste":
        return ics.parse(_get(zerowaste_ical(source["base"], source["address_id"]), getter), today=today)
    if t == "ooeuv":
        return uvooe.fetch(source, today=today)
    if t == "verband":
        return verband.fetch(source, today=today)
    if t == "ical":
        url = source["url"].strip()
        if url.lower().startswith("webcal://"):
            url = "https://" + url[9:]
        gem2go.check_url(url)
        text = _get(url, getter)
        if "BEGIN:VCALENDAR" not in text[:2000].upper():
            raise ValueError("Die Adresse liefert keinen iCal-Kalender")
        return ics.parse(text, today=today)
    raise ValueError("Keine Quelle für die Abfuhrtermine eingestellt – bitte unter „Ort & Quelle“ wählen")


def source_key(source):
    s = source or {}
    key = "|".join(str(s.get(k, "")) for k in ("type", "page_url", "menuonr", "typids", "base", "address_id", "url"))
    if s.get("type") == "ooeuv":
        key += "|".join([str(s.get(k, "")) for k in ("gkz", "street", "house")] + ["%s=%s" % x for x in sorted((s.get("intervals") or {}).items())])
    if s.get("type") == "verband":
        key += "|" + json.dumps([s.get("provider"), s.get("path"), s.get("intervals")], sort_keys=True, ensure_ascii=False)
    return key
