"""ASZ / Recyclinghöfe / Mistplätze and composting plants around a point from OpenStreetMap (Overpass API).

Data © OpenStreetMap contributors, ODbL. Overpass servers are often busy: several endpoints are tried,
the result is cached by the caller (search again weekly/monthly).
opening_hours: the common subset of the OSM syntax is converted to the plugin's hours
("Mo-Fr 08:00-12:00,13:00-17:30; Sa 08:00-12:00; PH off", "Mar 01-Nov 15: Tu,Th,Fr 13:00-19:00").
"""
import json
import re
import urllib.parse
import urllib.request

ENDPOINTS = ["https://overpass-api.de/api/interpreter", "https://z.overpass-api.de/api/interpreter",
             "https://lz4.overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
UA = "LoxBerry-Abfallkalender (LoxBerry plugin)"
DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
KOMPOST = re.compile(r"kompost|grünschnitt|gruenschnitt|strauchschnitt|grüngut|grünabfall|biomasse", re.I)


def query(lat, lon, radius_m):
    a = "(around:%d,%.6f,%.6f)" % (radius_m, lat, lon)
    return ("[out:json][timeout:25];("
            "nwr[amenity=recycling][recycling_type=centre]%s;"
            "nwr[amenity=waste_transfer_station][name]%s;"
            "nwr[industrial=composting]%s;"
            "nwr[amenity=recycling][name~\"Kompost|Grünschnitt|Strauchschnitt|Grüngut\",i]%s;"
            "nwr[landuse][name~\"Kompost\",i]%s;"
            ");out center tags;") % (a, a, a, a, a)


def overpass(q, timeout=35, opener=None, max_endpoints=3):
    """busy servers answer 502/504 quickly or not at all: short timeout, a few endpoints"""
    errors = []
    for ep in ENDPOINTS[:max_endpoints]:
        try:
            req = urllib.request.Request(ep, data=urllib.parse.urlencode({"data": q}).encode(),
                                         headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"})
            raw = (opener or urllib.request.urlopen)(req, timeout=timeout).read()
            return json.loads(raw.decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            errors.append("%s: %s" % (ep.split("/")[2], e))
    raise RuntimeError("OpenStreetMap (Overpass) nicht erreichbar – " + "; ".join(errors))


def classify(tags):
    name = tags.get("name", "")
    if tags.get("industrial") == "composting" or KOMPOST.search(name) or (tags.get("landuse") and KOMPOST.search(name)):
        return "kompost"
    if tags.get("amenity") == "recycling" and tags.get("recycling_type") == "centre":
        if tags.get("opening_hours") == "24/7" and not re.search(r"asz|altstoff|recycling|mistplatz|wertstoff|sammel", name, re.I):
            return None                                       # unattended collection island, not an ASZ
        return "asz"
    if tags.get("amenity") == "waste_transfer_station":
        return "asz"
    return None


def address(tags):
    street = " ".join(x for x in (tags.get("addr:street") or tags.get("addr:place"), tags.get("addr:housenumber")) if x)
    city = " ".join(x for x in (tags.get("addr:postcode"), tags.get("addr:city")) if x)
    return ", ".join(x for x in (street, city) if x)


def elements_to_facilities(data):
    out = []
    for e in data.get("elements", []):
        tags = e.get("tags") or {}
        kind = classify(tags)
        if not kind:
            continue
        lat = e.get("lat", (e.get("center") or {}).get("lat"))
        lon = e.get("lon", (e.get("center") or {}).get("lon"))
        if lat is None or lon is None:
            continue
        name = tags.get("name") or tags.get("operator") or ("Kompostieranlage" if kind == "kompost" else "Altstoffsammelzentrum")
        out.append({"osm": "%s/%s" % (e.get("type"), e.get("id")), "kind": kind, "name": name, "lat": lat, "lon": lon,
                    "address": address(tags), "phone": tags.get("phone") or tags.get("contact:phone") or "",
                    "url": tags.get("website") or tags.get("contact:website") or tags.get("url") or "",
                    "opening_hours": tags.get("opening_hours", ""), "operator": tags.get("operator", "")})
    return out


# ---------------------------------------------------------------- opening_hours

def _days(spec):
    out = []
    for part in spec.split(","):
        part = part.strip()
        m = re.fullmatch(r"(Mo|Tu|We|Th|Fr|Sa|Su)(?:-(Mo|Tu|We|Th|Fr|Sa|Su))?", part)
        if not m:
            return None
        a = DAYS.index(m.group(1))
        b = DAYS.index(m.group(2)) if m.group(2) else a
        out.extend(range(a, b + 1) if a <= b else list(range(a, 7)) + list(range(0, b + 1)))
    return out


def _times(spec):
    out = []
    for part in spec.split(","):
        m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\+?\s*", part)
        if not m:
            return None
        out.append(["%02d:%s" % (int(m.group(1)), m.group(2)), "%02d:%s" % (int(m.group(3)), m.group(4))])
    return out


def parse_opening_hours(oh):
    """-> (hours, season or None) or None when the expression is not understood"""
    oh = (oh or "").strip()
    if not oh:
        return None
    if oh == "24/7":
        return {str(d): [["00:00", "24:00"]] for d in range(7)}, None
    season = None
    m = re.match(r"^(%s) (\d{2})\s*-\s*(%s) (\d{2})\s*:?\s*(.*)$" % ("|".join(MONTHS), "|".join(MONTHS)), oh)
    if m:
        season = ["%02d-%s" % (MONTHS.index(m.group(1)) + 1, m.group(2)), "%02d-%s" % (MONTHS.index(m.group(3)) + 1, m.group(4))]
        oh = m.group(5)
    hours = {}
    for rule in [r.strip() for r in oh.split(";") if r.strip()]:
        if re.fullmatch(r"(PH|SH)(,\s*(PH|SH))?\s+(off|closed)", rule) or re.search(r"\bPH\b", rule) and re.search(r"off|closed", rule):
            continue
        m = re.fullmatch(r"([A-Za-z,\- ]+?)\s+(off|closed)", rule)
        if m:
            days = _days(m.group(1).replace(" ", ""))
            if days is None:
                return None
            for d in days:
                hours.pop(str(d), None)
            continue
        m = re.fullmatch(r"([A-Za-z,\-]+(?:,PH)?)\s+(\d.*)", rule)
        if not m:
            return None
        days = _days(m.group(1).replace(",PH", ""))
        times = _times(m.group(2))
        if days is None or times is None:
            return None
        for d in days:
            hours[str(d)] = times                       # later rules override earlier ones (OSM semantics)
    if not hours:
        return None
    return hours, season
