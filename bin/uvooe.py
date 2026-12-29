"""OÖ Umweltverbände (ooe-umweltverbaende.at): pickup dates per address for all districts of Upper Austria.

The public form "Wann wird mein Abfall abgeholt" works with a cookie session:
  1. GET the form page: district list, hidden fields and the three AJAX addresses (city, street, house number)
  2. POST district -> cities, city -> streets, street -> house numbers (JSON [{"uid", "title"}])
  3. POST the chosen location -> "redirect:<page of the district>"
  4. GET that page: rows row1-<n> (waste type), row2-<n> (date) and one select per waste type with its rhythms
Linz and Steyr are redirected to their own companies (no dates there). The numeric ids are looked up again
with every fetch, only names are stored: they may change when the website imports new data.
"""
import datetime
import html
import http.cookiejar
import json
import re
import urllib.parse
import urllib.request

import gem2go
import places

FORM_URL = "https://www.ooe-umweltverbaende.at/allgemein/module/wann_wird_mein_abfall_abgeholt.html"
HOST = "ooe-umweltverbaende.at"
PRE = "tx_ecxumweltprofis_pi2"
# first three digits of the municipality code -> district as named in the form
DISTRICTS = {"401": "Linz", "402": "Steyr", "403": "Wels", "404": "Braunau am Inn", "405": "Eferding", "406": "Freistadt", "407": "Gmunden",
             "408": "Grieskirchen", "409": "Kirchdorf an der Krems", "410": "Linz-Land", "411": "Perg", "412": "Ried im Innkreis",
             "413": "Rohrbach", "414": "Schärding", "415": "Steyr-Land", "416": "Urfahr-Umgebung", "417": "Vöcklabruck", "418": "Wels-Land"}
EXTERNAL = {"401": "Linz: Die Abfuhrtermine veröffentlicht die LINZ AG selbst, nicht die OÖ Umweltverbände. Falls es dort einen Kalender-Link (iCal) gibt, bitte unten eintragen.",
            "402": "Steyr: Die Abfuhrtermine veröffentlichen die Stadtbetriebe Steyr selbst, nicht die OÖ Umweltverbände. Falls es dort einen Kalender-Link (iCal) gibt, bitte unten eintragen."}
NONE = "none"                       # rhythm "do not show this type"


def supported(gkz):
    gkz = str(gkz or "")
    return gkz[:3] in DISTRICTS and gkz[:3] not in EXTERNAL


def allowed(url):
    p = urllib.parse.urlparse(url)
    host = (p.hostname or "").lower()
    return p.scheme == "https" and (host == HOST or host.endswith("." + HOST))


class Session:
    """one cookie session; `http(url, data)` can be replaced in tests"""
    def __init__(self, http=None):
        self.http = http or self._http
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http_cookies()))
        self.form = None

    def _http(self, url, data=None):
        head = {"User-Agent": gem2go.UA, "Accept-Language": "de-AT,de"}
        body = None
        if data is not None:
            body = urllib.parse.urlencode(data).encode("utf-8")
            head.update({"X-Requested-With": "XMLHttpRequest", "Referer": FORM_URL})
        return gem2go.open_text(urllib.request.Request(url, data=body, headers=head), self.opener.open)

    def open_form(self):
        if self.form is None:
            self.form = parse_form(self.http(FORM_URL))
        return self.form

    def _list(self, kind, field, value):
        body = self.http(self.open_form()[kind], {"%s[%s]" % (PRE, field): value})
        try:
            items = json.loads(body)
        except ValueError:
            items = None
        if not isinstance(items, list):
            raise ValueError("OÖ Umweltverbände: unerwartete Antwort der Adresssuche")
        return [{"id": str(x["uid"]), "name": re.sub(r"\s+", " ", str(x["title"])).strip()} for x in items
                if isinstance(x, dict) and x.get("uid") and str(x.get("title") or "").strip()]

    def city(self, gkz):
        """-> (district id, city id)"""
        if not supported(gkz):
            raise ValueError(EXTERNAL.get(str(gkz)[:3]) or "Die OÖ Umweltverbände gibt es nur für Oberösterreich")
        gem = places.by_gkz(gkz)
        if not gem:
            raise ValueError("Gemeinde unbekannt")
        name = DISTRICTS[str(gkz)[:3]]
        did = next((i for i, n in self.open_form()["districts"] if n == name), None)
        if not did:
            raise ValueError("OÖ Umweltverbände: Bezirk %s nicht gefunden" % name)
        hit = [c for c in self._list("city", "district", did) if places.norm(c["name"]) == places.norm(gem["n"])]
        if not hit:
            raise ValueError("OÖ Umweltverbände: %s ist dort nicht eingetragen" % gem["n"])
        return did, hit[0]["id"]

    def streets(self, gkz):
        return self._list("street", "city", self.city(gkz)[1])

    def houses(self, street_id):
        return self._list("house", "street", str(int(street_id)))

    def calendar(self, src):
        """page with all dates of the address"""
        did, cid = self.city(src.get("gkz"))
        st = pick(self._list("street", "city", cid), src.get("street"), src.get("street_id"), "Straße")
        hn = pick(self.houses(st["id"]), src.get("house"), src.get("house_id"), "Hausnummer")
        form = self.open_form()
        data = dict(form["hidden"])
        for k, v in (("district", did), ("city", cid), ("street", st["id"]), ("houseNumber", hn["id"])):
            data["%s[location][%s]" % (PRE, k)] = v
        ans = self.http(form["action"], data).strip()
        url = urllib.parse.urljoin(FORM_URL, ans[9:].strip()) if ans.lower().startswith("redirect:") else FORM_URL
        if not allowed(url):
            raise ValueError("Die OÖ Umweltverbände verweisen für diese Adresse auf eine andere Seite: %s" % url[:150])
        return self.http(url)


def http_cookies():
    return http.cookiejar.CookieJar()


def pick(items, name, old_id, what):
    """entry by name; the stored id only decides between equal names"""
    def key(s):
        return re.sub(r"\s+", " ", str(s or "")).strip().lower()
    hit = [x for x in items if key(x["name"]) == key(name)]
    if not hit:
        raise ValueError("OÖ Umweltverbände: %s „%s“ gibt es dort nicht mehr – bitte die Quelle neu wählen" % (what, name))
    return next((x for x in hit if x["id"] == str(old_id or "")), hit[0])


def parse_form(page):
    out = {}
    for k, var in (("city", "ajaxCityUrl"), ("street", "ajaxStreetUrl"), ("house", "ajaxHouseNumberUrl")):
        m = re.search(r"\b%s\s*=\s*(['\"])(.*?)\1" % var, page)
        out[k] = urllib.parse.urljoin(FORM_URL, html.unescape(m.group(2))) if m else ""
    m = re.search(r'<form[^>]*id="choose-location-form"[^>]*>', page)
    act = re.search(r'action="([^"]*)"', m.group(0)) if m else None
    out["action"] = urllib.parse.urljoin(FORM_URL, html.unescape(act.group(1))) if act else ""
    if not all(out[k] and allowed(out[k]) for k in ("city", "street", "house", "action")):
        raise ValueError("Das Adressformular der OÖ Umweltverbände hat sich geändert")
    body = page[m.end():].split("</form>")[0]
    out["hidden"] = {}
    for tag in re.findall(r"<input[^>]*>", body):
        a = _attrs(tag)
        if a.get("type") == "hidden" and a.get("name"):
            out["hidden"][a["name"]] = a.get("value", "")
    sel = re.search(r'<select[^>]*id="district-selector"[^>]*>(.*?)</select>', body, re.S)
    out["districts"] = _options(sel.group(1)) if sel else []
    return out


def _attrs(tag):
    return {k.lower(): html.unescape(v) for k, v in re.findall(r'([\w:-]+)\s*=\s*"([^"]*)"', tag)}


def _options(text):
    return [(v, gem2go.strip_tags(t)) for v, t in re.findall(r'<option[^>]*value="([^"]*)"[^>]*>(.*?)</option>', text, re.S)]


def title_of(t):
    """the source has some meaningless names for "as in the calendar" """
    t = re.sub(r"\s+", " ", t or "").strip()
    return "laut Kalender" if t.lower() in ("", "standard", "zum angegebenen datum", "zum angegebenem datum") else t


def is_bring(title):
    """"Bringsammlung Bauhof": nothing is picked up at the house"""
    return "bringsammlung" in title.lower() or "bringsystem" in title.lower()


def parse_calendar(page):
    """-> [{"slug", "name", "options": [{"title", "dates": [iso]}]}], sorted by name; ValueError with the message of the page"""
    rows = {1: {}, 2: {}}
    for tag in re.findall(r"<div[^>]*\bid=\"row[12]-\d+\"[^>]*>", page):
        a = _attrs(tag)
        col, n = re.fullmatch(r"row(\d)-(\d+)", a["id"]).groups()
        rows[int(col)][int(n)] = a
    if not rows[2]:
        for t in re.findall(r'<div[^>]*class="[^"]*\balert\b[^"]*"[^>]*>(.*?)</div>', page, re.S):
            t = gem2go.strip_tags(t)
            if t and "konnte nicht gespeichert" not in t:
                raise ValueError("Die OÖ Umweltverbände melden: %s" % t[:200])
        raise ValueError("Die OÖ Umweltverbände haben für diese Adresse keine Abfuhrtermine")
    selects = {m.group(1): _options(m.group(2)) for m in re.finditer(r'<select[^>]*id="type-selector-(t\d+)"[^>]*>(.*?)</select>', page, re.S)}
    types = {}
    for n, a2 in rows[2].items():
        a1 = rows[1].get(n) or {}
        name = re.sub(r"\s+", " ", a1.get("data-value", "")).strip()
        try:
            d = datetime.datetime.strptime(a2.get("data-value", "").strip(), "%d.%m.%Y").date().isoformat()
        except ValueError:
            continue
        if not name:
            continue
        cls = a1.get("class", "")
        tid = re.search(r"\bwaste-type-(t\d+)\b", cls)
        iv = re.search(r"\binterval-type-(o\d+)\b", cls)
        t = types.setdefault(gem2go.slugify(name), {"name": name, "tid": "", "rows": []})
        t["tid"] = t["tid"] or (tid.group(1) if tid else "")
        t["rows"].append((iv.group(1) if iv else "", d))
    out = []
    for slug, t in types.items():
        opts = selects.get(t["tid"])
        real = [(v, x) for v, x in opts or [] if v.startswith("o")]
        if real:
            options = [{"title": title_of(x), "dates": sorted({d for i, d in t["rows"] if i in (v, "")})} for v, x in real]
        elif opts and all(v != "-1" for v, _ in opts):
            continue                                        # only "Niemals"
        else:
            options = [{"title": title_of(""), "dates": sorted({d for _, d in t["rows"]})}]
        seen = {}
        for o in options:                                   # two rhythms with the same name stay distinguishable
            seen[o["title"]] = seen.get(o["title"], 0) + 1
            if seen[o["title"]] > 1:
                o["title"] += " (%d)" % seen[o["title"]]
        out.append({"slug": slug, "name": t["name"], "options": options})
    return sorted(out, key=lambda x: x["name"])


def default_choice(t):
    return next((o["title"] for o in t["options"] if not is_bring(o["title"])), NONE)


def events(types, intervals=None, today=None):
    """dates of the chosen rhythms"""
    today = (today or datetime.date.today()).isoformat()
    out = []
    for t in types:
        want = (intervals or {}).get(t["slug"]) or default_choice(t)
        if want == NONE:
            continue
        opt = next((o for o in t["options"] if o["title"] == want), None)
        if opt is None:
            if len(t["options"]) > 1:                        # never guess: a wrong rhythm would show wrong dates
                raise ValueError("%s: Die Auswahl „%s“ gibt es nicht mehr – bitte die Adresse neu wählen" % (t["name"], want))
            opt = t["options"][0]
        out += [{"date": d, "name": t["name"], "code": ""} for d in opt["dates"] if d >= today]
    return sorted(out, key=lambda e: (e["date"], e["name"]))


def fetch(src, today=None, http=None):
    return events(parse_calendar(Session(http).calendar(src)), src.get("intervals"), today)


def preview(src, today=None, http=None):
    return preview_types(parse_calendar(Session(http).calendar(src)), today)


def preview_types(types, today=None):
    """waste types of an address with their rhythms for the UI: next date and number of dates per rhythm"""
    today = (today or datetime.date.today()).isoformat()
    out = []
    for t in types:
        opts = []
        for o in t["options"]:
            d = [x for x in o["dates"] if x >= today]
            opts.append({"title": o["title"], "next": d[0] if d else "", "count": len(d)})
        out.append({"slug": t["slug"], "name": t["name"], "options": opts, "default": default_choice(t)})
    return out
