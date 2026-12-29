"""Austrian municipalities (bundled list) and geocoding.

gemeinden.json: Statistik Austria Gemeindeverzeichnis + Wikidata (tools/build_gemeinden.py).
Geocoding of an address (optional, only for a more exact centre of the radius search):
OpenStreetMap Nominatim, max. 1 request per second, identified by the User-Agent.
"""
import json
import math
import os
import re
import unicodedata
import urllib.parse
import urllib.request

BINDIR = os.path.dirname(os.path.abspath(__file__))
GEM_FILE = os.path.join(BINDIR, "gemeinden.json")
UA = "LoxBerry-Abfallkalender (LoxBerry plugin; https://www.loxberry.de)"
STATES = {"1": "Burgenland", "2": "Kärnten", "3": "Niederösterreich", "4": "Oberösterreich", "5": "Salzburg",
          "6": "Steiermark", "7": "Tirol", "8": "Vorarlberg", "9": "Wien"}
STATUS = {"SR": "Statutarstadt (Magistrat)", "ST": "Stadtgemeinde", "M": "Marktgemeinde", "": "Gemeinde"}
_cache = None


def gemeinden():
    global _cache
    if _cache is None:
        with open(GEM_FILE, encoding="utf-8") as f:
            _cache = json.load(f)["gemeinden"]
    return _cache


def by_gkz(gkz):
    return next((g for g in gemeinden() if g["k"] == str(gkz)), None)


def norm(s):
    s = (s or "").lower().replace("ß", "ss")
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    s = re.sub(r"\bst(?:\.\s*|\s+)", "sankt ", s)       # "St. Pölten" = "Sankt Pölten", but not "Steyr"
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def describe(g):
    if not g:
        return None
    return {"gkz": g["k"], "name": g["n"], "status": STATUS.get(g["s"], g["s"]), "magistrat": g["s"] == "SR",
            "state": STATES.get(g["k"][0], ""), "plz": g["p"], "website": g["w"],
            "lat": g["c"][0] if g.get("c") else None, "lon": g["c"][1] if g.get("c") else None}


def search(q, limit=20):
    """name (also parts, without umlauts/'St.') or postcode -> [describe()]"""
    q = (q or "").strip()
    if not q:
        return []
    if re.fullmatch(r"\d{4}", q):
        hits = [g for g in gemeinden() if q in g["p"]]
        # several municipalities share a postcode: the town it is named after first (4910: Ried, not Aurolzmünster)
        rank = lambda d: 0 if d["magistrat"] else next((i for i, w in enumerate(("Stadt", "Markt"), 1) if w in d["status"]), 3)  # noqa: E731
        found = [describe(g) for g in hits]
        found.sort(key=lambda d: (d["plz"][0] != q, rank(d), d["name"]))
        return found[:limit]
    if re.fullmatch(r"\d{5}", q):
        return [describe(g) for g in gemeinden() if g["k"] == q]
    nq = norm(q)
    scored = []
    for g in gemeinden():
        n = norm(g["n"])
        if n == nq:
            s = 0
        elif n.startswith(nq):
            s = 1
        elif (" " + nq) in (" " + n):
            s = 2
        elif nq in n:
            s = 3
        else:
            continue
        scored.append((s, len(n), g["n"], g))
    scored.sort(key=lambda x: x[:3])
    return [describe(x[3]) for x in scored[:limit]]


def by_website(url):
    """municipality whose website host matches the host of url (migration of old configs)"""
    host = urllib.parse.urlparse(url or "").netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    if not host:
        return None
    for g in gemeinden():
        h = urllib.parse.urlparse(g["w"] or "").netloc.lower()
        h = h[4:] if h.startswith("www.") else h
        if h and h == host:
            return describe(g)
    return None


def distance_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def geocode(query, timeout=20, opener=None):
    """address in Austria -> [{"lat", "lon", "label", "gkz"?}] (OpenStreetMap Nominatim)"""
    q = (query or "").strip()
    if not q:
        return []
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": q, "countrycodes": "at", "format": "jsonv2", "addressdetails": 1, "limit": 5})
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "de"})
    raw = (opener or urllib.request.urlopen)(req, timeout=timeout).read()
    out = []
    for r in json.loads(raw.decode("utf-8")):
        a = r.get("address") or {}
        out.append({"lat": round(float(r["lat"]), 6), "lon": round(float(r["lon"]), 6), "label": r.get("display_name", ""),
                    "postcode": a.get("postcode", ""), "road": a.get("road") or a.get("pedestrian") or a.get("square") or a.get("hamlet") or "",
                    "house_number": a.get("house_number", ""), "type": r.get("addresstype") or r.get("type") or ""})
    return out


def gemeinde_for_point(lat, lon, postcode=""):
    """municipality of a point: among the municipalities with this postcode the nearest one, otherwise the nearest at all.
    (OpenStreetMap's address hierarchy is sometimes wrong, e.g. 'Aspach, Helpfau-Uttendorf' for 5252 Aspach)"""
    cands = [g for g in gemeinden() if postcode and postcode in g["p"] and g.get("c")]
    if cands:
        best = min(cands, key=lambda g: distance_km(lat, lon, g["c"][0], g["c"][1]))
        if distance_km(lat, lon, best["c"][0], best["c"][1]) < 25:
            return describe(best)
    return nearest_gemeinde(lat, lon)


def geocode_places(query, opener=None):
    """address search for the UI: clean labels, results with the typed postcode first, municipality centres as fallback.
    -> [{"lat", "lon", "label", "gkz", "gemeinde", "match": "address"|"street"|"place"|"centre", "warn"}]"""
    q = (query or "").strip()
    m = re.search(r"\b(\d{4})\b", q)
    plz = m.group(1) if m else ""
    out = []
    for r in geocode(q, opener=opener):
        g = gemeinde_for_point(r["lat"], r["lon"], r["postcode"] or plz)
        street = " ".join(x for x in (r["road"], r["house_number"]) if x)
        town = " ".join(x for x in (r["postcode"] or (plz if g and plz in g["plz"] else ""), g["name"] if g else "") if x)
        label = ", ".join(x for x in (street, town) if x) or r["label"].split(",")[0]
        match = "address" if r["house_number"] else ("street" if r["road"] else "place")
        warn = ""
        if plz and r["postcode"] and r["postcode"] != plz:
            warn = "andere Postleitzahl (%s)" % r["postcode"]
        elif match != "address" and re.search(r"\d+\s*[a-z]?\s*$", re.sub(r"\b\d{4}\b", "", q)):
            warn = "Hausnummer nicht gefunden"
        out.append({"lat": r["lat"], "lon": r["lon"], "label": label, "gkz": g["gkz"] if g else "", "gemeinde": g["name"] if g else "",
                    "match": match, "warn": warn, "osm_label": r["label"]})
    out.sort(key=lambda x: (bool(x["warn"]), {"address": 0, "street": 1, "place": 2}.get(x["match"], 3)))
    # municipalities of the typed postcode: centre as a choice (no internet needed)
    if plz:
        for g in search(plz)[:4]:
            if g["lat"] is not None:
                out.append({"lat": g["lat"], "lon": g["lon"], "label": "%s %s (Ortsmitte)" % (plz, g["name"]), "gkz": g["gkz"],
                            "gemeinde": g["name"], "match": "centre", "warn": "", "osm_label": ""})
    seen, res = set(), []
    for x in out:
        k = (round(x["lat"], 4), round(x["lon"], 4))
        if k not in seen:
            seen.add(k)
            res.append(x)
    return res


def nearest_gemeinde(lat, lon):
    best = None
    for g in gemeinden():
        if g.get("c"):
            d = distance_km(lat, lon, g["c"][0], g["c"][1])
            if best is None or d < best[0]:
                best = (d, g)
    return describe(best[1]) if best else None
