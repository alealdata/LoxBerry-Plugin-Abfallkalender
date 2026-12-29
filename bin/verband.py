"""Waste associations outside Upper Austria (Upper Austria: uvooe.py). Every provider is a "walk": it asks for one
value after the other (place, street, house number ...) and ends with the dates of the address.

  bmv            Burgenländischer Müllverband, whole Burgenland (webudb.udb.at)
  infeo:<name>   cities on the infeo platform: Salzburg, Innsbruck, Abfallverband Schwechat (services.infeo.at)
  noe:<name>     NÖ Umweltverbände: search form or ICS files on the page of the association

step() returns the next question or, when the address is complete, the waste types (same form as uvooe.parse_calendar).
Only the chosen names are stored; ids are looked up again with every fetch.
The access to these services was worked out with the help of the Home Assistant project
hacs_waste_collection_schedule (MIT, see THIRD-PARTY.md).
"""
import datetime
import html
import http.cookiejar
import json
import re
import urllib.parse
import urllib.request

import gem2go
import ics
import places
import uvooe

BMV_URL = "https://webudb.udb.at/WasteManagementUDB/WasteManagementServlet"
INFEO_URL = "https://services.infeo.at/awm/api/%s/wastecalendar/"
INFEO = {"salzburg": "Stadt Salzburg", "ikb": "Innsbrucker Kommunalbetriebe", "av-schwechat": "Abfallverband Schwechat"}
SCHWECHAT = ("Ebergassing", "Fischamend", "Gerasdorf bei Wien", "Gramatneusiedl", "Haslau-Maria Ellend", "Himberg", "Klein-Neusiedl", "Lanzendorf",
             "Leopoldsdorf", "Maria-Lanzendorf", "Moosbrunn", "Rauchenwarth", "Schwadorf", "Schwechat", "Zwölfaxing")
# district code -> [(id, name, page)]
_A = "fuer-die-bevoelkerung/abholtermine/"
NOE = {"306": [("baden", "GVA Baden", "https://gvabaden.at/" + _A)],
       "308": [("gaenserndorf", "GVU Gänserndorf", "https://gaenserndorf.umweltverbaende.at/" + _A)],
       "309": [("gmuend", "GV Gmünd", "https://gvgmuend.at/" + _A)],
       "310": [("hollabrunn", "Abfallverband Hollabrunn", "https://hollabrunn.umweltverbaende.at/abholtermine-preview/")],
       "311": [("horn", "Gemeindeverband Horn", "https://horn.umweltverbaende.at/" + _A)],
       "312": [("korneuburg", "Abfallverband Korneuburg", "https://korneuburg.umweltverbaende.at/" + _A)],
       "313": [("krems", "GV Krems", "https://gvkrems.at/abfall-entsorgung/abfuhrtermine/")],
       "315": [("melk", "GVU Melk", "https://gvumelk.at/fuer-die-bevoelkerung/abfuhrterminkalender/")],
       "316": [("mistelbach", "GAUM Mistelbach", "https://mistelbach.umweltverbaende.at/" + _A),
               ("laa", "GAUL Laa an der Thaya", "https://gaul-laa.at/" + _A)],
       "317": [("moedling", "GVA Mödling", "https://gvamoedling.at/muellabfuhrkalender/")],
       "319": [("stpoeltenland", "GVU St. Pölten", "https://stpoeltenland.umweltverbaende.at/" + _A)],
       "320": [("scheibbs", "GVU Scheibbs", "https://scheibbs.umweltverbaende.at/entsorgung-und-termine/abholtermine/")],
       "322": [("waidhofen", "GVA Waidhofen/Thaya", "https://waidhofen.umweltverbaende.at/" + _A)],
       "325": [("zwettl", "GV Zwettl", "https://gvzwettl.at/" + _A)]}
NOE_PAGES = {pid: (name, url) for lst in NOE.values() for pid, name, url in lst}
SHORT = {"rm": "Restmüll", "pap": "Altpapier", "bio": "Biomüll", "gs": "Gelber Sack", "gt": "Gelbe Tonne", "lvp": "Leichtverpackungen",
         "restmuell": "Restmüll", "sperrmuell": "Sperrmüll", "biomuell": "Biomüll"}


def name_of(provider):
    kind, _, sub = str(provider).partition(":")
    if provider == "bmv":
        return "Burgenländischer Müllverband"
    if kind == "infeo" and sub in INFEO:
        return INFEO[sub]
    if kind == "noe" and sub in NOE_PAGES:
        return NOE_PAGES[sub][0]
    return ""


def providers_for(gkz):
    """provider ids that may know this municipality"""
    gkz = str(gkz or "")
    if gkz.startswith("1"):
        return ["bmv"]
    out = {"50101": ["infeo:salzburg"], "70101": ["infeo:ikb"]}.get(gkz, [])
    gem = places.by_gkz(gkz) if gkz[:3] in ("307", "312") else None
    if gem and gem["n"] in SCHWECHAT:
        return ["infeo:av-schwechat"]
    return out + ["noe:" + pid for pid, _, _ in NOE.get(gkz[:3], [])]


class Question(Exception):
    """the walk needs one more value"""
    def __init__(self, label, names, suggest):
        super().__init__(label)
        self.label, self.names, self.suggest = label, names, suggest


def suggestion(names, place):
    """entry that means the municipality: "Alberndorf" for "Alberndorf im Pulkautal", also inside "A, B, C" """
    want = places.norm(place or "")
    if not want:
        return ""
    best = (0, "")
    for n in names:
        for part in [n] + n.split(","):
            p = places.norm(part)
            if p == want:
                return n
            if p and (want.startswith(p + " ") or p.startswith(want + " ")) and len(p) > best[0]:
                best = (len(p), n)
    return best[1]


class Walk:
    def __init__(self, gkz, path, http_=None, today=None):
        gem = places.by_gkz(gkz)
        self.place = gem["n"] if gem else ""
        self.path = path
        self.today = today or datetime.date.today()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.http = http_ or self._http

    def _http(self, url, data=None):
        """data: dict or list of pairs -> POST"""
        head = {"User-Agent": gem2go.UA, "Accept-Language": "de-AT,de"}
        body = urllib.parse.urlencode(data).encode("utf-8") if data is not None else None
        return gem2go.open_text(urllib.request.Request(url, data=body, headers=head), self.opener.open)

    def choose(self, label, names, suggest="", skip_single=True):
        """chosen name; a single possibility is not worth a question"""
        names = list(dict.fromkeys(n for n in names if n))
        if not names:
            raise ValueError("%s: keine Einträge gefunden" % label)
        if skip_single and len(names) == 1:
            return names[0]
        want = self.path.get(label)
        if not want:
            raise Question(label, names, suggest)
        for n in names:
            if n.lower() == want.lower():
                return n
        raise ValueError("%s „%s“ gibt es beim Abfallverband nicht mehr – bitte die Adresse neu wählen" % (label, want))


def _types(rows):
    """[(waste type, zone, iso date)] -> [{"slug", "name", "options": [{"title", "dates"}]}]"""
    types = {}
    for name, zone, d in rows:
        name = re.sub(r"^Abholung ", "", re.sub(r"\s+", " ", name).strip())
        name = SHORT.get(name.lower(), name)
        if name:
            types.setdefault(name, {}).setdefault(zone, set()).add(d)
    out = []
    for name, zones in types.items():
        out.append({"slug": gem2go.slugify(name), "name": name,
                    "options": [{"title": z if len(zones) > 1 and z else uvooe.title_of(""), "dates": sorted(ds)} for z, ds in sorted(zones.items())]})
    return sorted(out, key=lambda t: t["name"])


def _ics_rows(text, today, clean=lambda s: s):
    return [(clean(e["name"]), "", e["date"]) for e in ics.parse(text, today=today)]


# ---------------------------------------------------------------- Burgenland

def _bmv_hidden(page):
    out = {}
    for tag in re.findall(r"<input[^>]*>", page, re.I):
        a = uvooe._attrs(tag)
        if a.get("type", "").lower() == "hidden" and a.get("name"):
            out[a["name"]] = a.get("value", "")
    if "SubmitAction" not in out:
        raise ValueError("Die Terminabfrage des Burgenländischen Müllverbands hat sich geändert")
    return out


def _bmv_options(page, name):
    m = re.search(r'<select[^>]*name="%s".*?</select>' % name, page, re.S | re.I)
    return [html.unescape(v) for v in re.findall(r'<option[^>]*value="([^"]*)"', m.group(0), re.I)] if m else []


def bmv_name(s):
    """"Restabfallbehaelter  120 l" -> "Restabfall" """
    s = re.sub(r"\s+\d+(?:[.,]\d+)?\s*(?:l|m3|m³)\b.*$", "", re.sub(r"\s+", " ", s), flags=re.I).strip()
    return re.sub(r"beh(?:ae|ä)lter$", "", s).strip() or s


def walk_bmv(w, _sub):
    page = w.http(BMV_URL + "?SubmitAction=wasteDisposalServices&InFrameMode=TRUE")
    names = _bmv_options(page, "Ort")
    ort = w.choose("Ort", names, suggestion(names, w.place))

    def send(focus, action, **values):
        data = _bmv_hidden(page)
        data.update(Focus=focus, SubmitAction=action, **values)
        return w.http(BMV_URL, data)

    page = send("Ort", "changedEvent", Ort=ort, Strasse="HAUSNUMMER", Hausnummer="0")
    street = w.choose("Straße", _bmv_options(page, "Strasse"))
    page = send("Strasse", "changedEvent", Ort=ort, Strasse=street, Hausnummer="0")
    house = w.choose("Hausnummer", _bmv_options(page, "Hausnummer"), skip_single=False)
    page = send("Hausnummer", "forward", Ort=ort, Strasse=street, Hausnummer=house)
    if "filedownload_ICAL" not in page:
        raise ValueError("Der Burgenländische Müllverband hat für diese Adresse keine Termine")
    text = send("", "filedownload_ICAL", ApplicationName="com.athos.kd.udb.AbfuhrTerminModel", IsLastPage="true", Method="POST", PageName="Terminliste")
    return _types(_ics_rows(text, w.today, bmv_name))


# ---------------------------------------------------------------- infeo (Salzburg, Innsbruck, Schwechat)

def walk_infeo(w, sub):
    base = INFEO_URL % sub

    def get(what, **args):
        d = json.loads(w.http(base + what + "?" + urllib.parse.urlencode(args)))
        if not isinstance(d, list):
            raise ValueError("%s: unerwartete Antwort" % INFEO[sub])
        return d

    cals = [c for c in get("calendars", showUnpublishedCalendars="false") if str(c.get("until", ""))[:10] >= w.today.isoformat()]
    if not cals:
        raise ValueError("%s: derzeit kein Kalender veröffentlicht" % INFEO[sub])
    rows, error = [], None
    for i, c in enumerate(sorted(cals, key=lambda c: str(c.get("from")))):
        try:                                                # the ids differ from year to year
            cities = get("cities", calendarId=c["id"])
            names = [x["name"] for x in cities]
            city = w.choose("Ort", names, suggestion(names, w.place))
            streets = get("streets", calendarId=c["id"], cityId=next(x["id"] for x in cities if x["name"] == city))
            street = w.choose("Straße", [x["name"] for x in streets])
            sid = next(x["id"] for x in streets if x["name"] == street)
            house = w.choose("Hausnummer", [str(x) for x in get("housenumbers", calendarId=c["id"], streetId=sid)], skip_single=False)
            cid = next(x["id"] for x in cities if x["name"] == city)
            rows += _ics_rows(w.http(base + "v2/export?" + urllib.parse.urlencode(
                {"calendarId": c["id"], "cityId": cid, "streetId": sid, "housenumber": house, "outputType": "ical"})), w.today)
        except ValueError as e:                             # e.g. next year not complete yet
            error = error or e
    if not rows and error:
        raise error
    return _types(rows)


# ---------------------------------------------------------------- Niederösterreich

def _link_name(text):
    """"Abfuhrbereich 1 ICS 2027" -> "Abfuhrbereich 1" """
    return re.sub(r"\s+", " ", re.sub(r"\bICS\b|\b20\d\d\b", " ", gem2go.strip_tags(text))).strip()


def noe_files(page, url):
    """[(municipality or "", calendar name, address)] of the ICS files on the page (only from the same host)"""
    out, heads = [], [(m.start(), gem2go.strip_tags(m.group(1))) for m in re.finditer(r'<a[^>]*class="[^"]*\bel-title\b[^"]*"[^>]*>(.*?)</a>', page, re.S)]
    host = urllib.parse.urlparse(url).netloc
    for m in re.finditer(r'<a[^>]*href="([^"]+\.ics)"[^>]*>(.*?)</a>', page, re.S):
        link = urllib.parse.urljoin(url, html.unescape(m.group(1)))
        if urllib.parse.urlparse(link).netloc == host:
            head = next((h for pos, h in reversed(heads) if pos < m.start()), "")
            out.append((head, _link_name(m.group(2)), link))
    return out


def walk_noe(w, sub):
    name, url = NOE_PAGES[sub]
    page = w.http(url)
    files = noe_files(page, url)
    if files:
        heads = [h for h, _, _ in files if h]
        if heads:
            head = w.choose("Gemeinde", heads, suggestion(heads, w.place), skip_single=False)
            files = [f for f in files if f[0] == head]
        names = [n for _, n, _ in files]
        cal = w.choose("Kalender", names, suggestion(names, w.place), skip_single=bool(heads))
        rows, error = [], None
        for _, n, link in files:
            if n == cal:
                try:
                    rows += _ics_rows(w.http(link), w.today)
                except (OSError, ValueError) as e:          # file of the old year may be gone
                    error = e
        if not rows and error:
            raise error
        return _types(rows)

    nonce = re.search(r'"nonce":"(\w+)"', page)
    sel = re.search(r'<select[^>]*id="gemeinde".*?</select>', page, re.S)
    if not nonce or not sel:
        raise ValueError("%s: Die Seite mit den Abholterminen hat sich geändert" % name)
    ajax = urllib.parse.urljoin(url, "/wp-admin/admin-ajax.php")
    years = (w.today.year, w.today.year + 1)

    def ask(action, year, element="", extra=()):
        pairs = [("action", action), ("nonce", nonce.group(1)), ("element", element), ("jahr", str(year))] + list(where.items()) + list(extra)
        try:
            d = json.loads(w.http(ajax, pairs))
        except ValueError:
            raise ValueError("%s: unerwartete Antwort der Terminabfrage" % name) from None
        return d if isinstance(d, dict) else {}

    where = {}
    opts = [(html.unescape(v), t) for v, t in uvooe._options(sel.group(0)) if v]
    names = [t for _, t in opts]
    gem = w.choose("Gemeinde", names, suggestion(names, w.place), skip_single=False)
    where["search[gemeinde]"] = next(v for v, t in opts if t == gem)
    for element, label in (("ort", "Ort"), ("postleitzahl", "Postleitzahl"), ("strasse", "Straße"), ("hausnummer", "Hausnummer"), ("zusatz", "Zusatz")):
        opts = []
        for y in years:                                     # some associations delete the old year in December
            opts = [(html.unescape(v), t) for v, t in uvooe._options(str(ask("get_dropdown_data", y, element).get("options") or "")) if v]
            if opts:
                break
        if not opts:
            break
        t = w.choose(label, [t for _, t in opts])
        where["search[%s]" % element] = next(v for v, x in opts if x == t)
    rows = []
    for y in years:
        zones = ask("get_zone_and_abfuhrtermine", y).get("zones")
        if not isinstance(zones, list) or not zones:        # older forms want the waste types too
            boxes = [uvooe._attrs(b) for b in re.findall(r"<input[^>]*\bchecked\b[^>]*>", str(ask("get_fraktionen", y).get("html") or ""))]
            fr = [("fraktionen[]", b["value"]) for b in boxes if b.get("value")]
            zones = ask("get_zone_and_abfuhrtermine", y, extra=fr).get("zones") if fr else []
        for z in zones if isinstance(zones, list) else []:
            for d in z.get("dates") or []:
                if re.fullmatch(r"\d{4}-\d\d-\d\d", str(d.get("date", ""))) and d["date"] >= w.today.isoformat():
                    rows.append((str(z.get("fraktion") or ""), str(z.get("zone") or ""), d["date"]))
    if not rows:
        raise ValueError("%s: für diese Adresse sind keine Termine veröffentlicht" % name)
    return _types(rows)


# ---------------------------------------------------------------- interface

WALKS = {"bmv": walk_bmv, "infeo": walk_infeo, "noe": walk_noe}


def _run(src, http_=None, today=None):
    provider = str(src.get("provider") or "")
    if not name_of(provider):
        raise ValueError("Abfallverband unbekannt")
    kind, _, sub = provider.partition(":")
    path = src.get("path") if isinstance(src.get("path"), dict) else {}
    return WALKS[kind](Walk(src.get("gkz"), path, http_, today), sub)


def step(src, http_=None, today=None):
    try:
        return {"types": uvooe.preview_types(_run(src, http_, today), today)}
    except Question as q:
        return {"field": {"label": q.label, "names": q.names, "suggest": q.suggest}}


def fetch(src, today=None, http_=None):
    try:
        types = _run(src, http_, today)
    except Question as q:
        raise ValueError("Der Abfallverband fragt jetzt auch nach „%s“ – bitte die Adresse neu wählen" % q.label) from None
    return uvooe.events(types, src.get("intervals"), today)


def label_of(path):
    """"Buchingerweg 16" """
    bits = [path[k] for k in ("Straße", "Hausnummer", "Zusatz") if path.get(k) and path[k] != "HAUSNUMMER"]
    if len(bits) < 2 and not path.get("Straße"):
        bits = [path[k] for k in ("Ort", "Kalender") if path.get(k)][-1:] + bits or [path.get("Gemeinde", "")]
    return re.sub(r"\s+", " ", " ".join(b.title() if b.isupper() and len(b) > 3 else b for b in bits))
