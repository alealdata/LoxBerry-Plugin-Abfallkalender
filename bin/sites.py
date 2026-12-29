"""Finds ASZ and composting plants within a radius and builds the facility list.

Sources (merged, the first one wins for a location):
1. altstoffsammelzentrum.at (all ~160 ASZ in Upper Austria): one page with name, coordinates,
   address, opening hours and notices of every ASZ
2. built-in catalog (facilities.DEFAULT_FACILITIES with coordinates: pages that the plugin can read)
3. OpenStreetMap (whole Austria): ASZ/Recyclinghöfe/Mistplätze and composting plants with opening_hours
Entries closer than MERGE_KM to each other are the same facility.
"""
import html
import re

import facilities
import gem2go
import osm
import places

ASZ_OOE_URL = "https://www.altstoffsammelzentrum.at/wo_wann_was.html"
ASZ_DETAIL = "https://www.altstoffsammelzentrum.at/wo_wann_was/asz/show/Asz/%s.html"
MERGE_KM = 0.5
LEGACY_IDS = {"region_ried": "asz_ried", "eberschwang": "asz_eberschwang"}   # ids of plugin versions <= 0.3


def parse_asz_ooe(page):
    """-> [{"name", "lat", "lon", "address", "hours", "notice", "closed", "url", "slug"}]"""
    coords = {}
    m = re.search(r"var\s+markers\s*=\s*\[(.*?)\];", page, re.S)
    for name, lat, lon in re.findall(r"\[\s*'((?:[^'\\]|\\.)*)'\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*\]", m.group(1) if m else ""):
        coords[html.unescape(name.replace("\\'", "'"))] = (float(lat), float(lon))
    out = []
    for block in page.split('class="info_content"')[1:]:
        nm = re.search(r'class="hl-infolink"><p>(.*?)</p>', block, re.S)
        if not nm:
            continue
        name = gem2go.strip_tags(nm.group(1))
        slug = re.search(r"show/Asz/([a-z0-9_\-]+)\.html", block)
        txt = re.search(r'class="txt-infolinks"><p>(.*?)<strong>', block, re.S)
        addr = ", ".join(x for x in (gem2go.strip_tags(p) for p in re.split(r"<br\s*/?>", txt.group(1) if txt else "")) if x)
        res = facilities.parse_asz_page(block) or {"hours": {}, "notice": "", "closed": []}
        if name not in coords:
            continue
        lat, lon = coords[name]
        out.append({"name": name, "lat": lat, "lon": lon, "address": addr, "hours": res["hours"], "notice": res["notice"],
                    "closed": res["closed"], "slug": slug.group(1) if slug else "",
                    "url": ASZ_DETAIL % slug.group(1) if slug else ASZ_OOE_URL})
    return out


def make_id(kind, name, taken):
    base = gem2go.slugify(re.sub(r"(?i)\b(asz|altstoffsammelzentrum|recyclinghof|mistplatz|kompostieranlage|kompostierungsanlage|"
                                 r"kompostplatz|kompost)\b", " ", name)) or "anlage"
    base = ("asz_" if kind == "asz" else "kompost_") + base
    base = base[:40].rstrip("_")
    i, fid = 2, base
    while fid in taken:
        fid = "%s_%d" % (base, i)
        i += 1
    taken.add(fid)
    return fid


def near_list(centers, lat, lon):
    """[{"loc", "name", "km"}] of the centers whose radius contains the point, nearest first"""
    out = []
    for c in centers:
        d = places.distance_km(c["lat"], c["lon"], lat, lon)
        if d <= c["radius"]:
            out.append({"loc": c["id"], "name": c["name"], "km": round(d, 1)})
    out.sort(key=lambda x: x["km"])
    return out


def discover(lat, lon, radius_km, getter=None, opener=None, use_osm=True):
    """single centre (home) -> (facility list, errors)"""
    return discover_multi([{"id": "zuhause", "name": "Zuhause", "lat": lat, "lon": lon, "radius": radius_km}],
                          getter=getter, opener=opener, use_osm=use_osm)


def discover_multi(centers, getter=None, opener=None, use_osm=True):
    """several centres (home, work, school ...), each with its own radius.
    Every facility appears once; "near" lists the centres it belongs to, "km"/"loc" the nearest one."""
    errors, items, taken = [], [], set()
    centers = [c for c in centers if c.get("lat") is not None and c.get("lon") is not None]

    def put(f, lat, lon):
        nl = near_list(centers, lat, lon)
        if not nl:
            return False
        f.update(near=nl, km=nl[0]["km"], loc=nl[0]["loc"])
        items.append(f)
        return True

    # 1. Upper Austria: altstoffsammelzentrum.at (one request for all centres)
    try:
        for a in parse_asz_ooe((getter or gem2go.http_get)(ASZ_OOE_URL)):
            if not near_list(centers, a["lat"], a["lon"]):
                continue
            fid = LEGACY_IDS.get(a["slug"]) or make_id("asz", a["name"], taken)
            taken.add(fid)
            put({"id": fid, "kind": "asz", "name": "ASZ " + a["name"] if not a["name"].lower().startswith("asz") else a["name"],
                 # parser asz_list: hours come with every search, no extra request per detail page
                 "address": a["address"], "phone": "", "url": a["url"], "parser": "asz_list", "lat": a["lat"], "lon": a["lon"],
                 "hours": a["hours"], "live": {"hours": a["hours"], "notice": a["notice"], "closed": a["closed"]},
                 "source": "altstoffsammelzentrum.at", "info": ""}, a["lat"], a["lon"])
    except Exception as e:  # noqa: BLE001
        errors.append("altstoffsammelzentrum.at: %s" % e)
    # 2. catalog (pages the plugin can read; ids of older versions)
    for c in facilities.DEFAULT_FACILITIES:
        if c.get("lat") is None or not near_list(centers, c["lat"], c["lon"]):
            continue
        same = next((x for x in items if x["id"] == c["id"] or places.distance_km(x["lat"], x["lon"], c["lat"], c["lon"]) < MERGE_KM), None)
        if same:
            for k in ("phone", "info"):
                if c.get(k) and not same.get(k):
                    same[k] = c[k]
            continue
        taken.add(c["id"])
        put(dict(c, source="Plugin"), c["lat"], c["lon"])
    # 3. OpenStreetMap: one query per centre (busy servers: an error keeps the other centres)
    if use_osm:
        for cen in centers:
            try:
                found = osm.elements_to_facilities(osm.overpass(osm.query(cen["lat"], cen["lon"], int(cen["radius"] * 1000)), opener=opener))
            except Exception as e:  # noqa: BLE001
                errors.append(("%s: %s" % (cen["name"], e)) if len(centers) > 1 else str(e))
                continue
            for o in found:
                same = next((x for x in items if places.distance_km(x["lat"], x["lon"], o["lat"], o["lon"]) < MERGE_KM), None)
                if same:
                    for k in ("phone", "address"):
                        if o.get(k) and not same.get(k):
                            same[k] = o[k]
                    same.setdefault("osm", o["osm"])
                    continue
                parsed = osm.parse_opening_hours(o["opening_hours"])
                url = o["url"]
                parser = "asz" if "altstoffsammelzentrum.at/wo_wann_was/asz/show" in url else ""
                f = {"id": make_id(o["kind"], o["name"], taken), "kind": o["kind"], "name": o["name"], "address": o["address"],
                     "phone": o["phone"], "url": url, "parser": parser, "lat": o["lat"], "lon": o["lon"],
                     "hours": parsed[0] if parsed else {}, "osm": o["osm"], "source": "OpenStreetMap",
                     "info": "" if parsed or not o["opening_hours"] else "Öffnungszeiten laut OpenStreetMap: " + o["opening_hours"]}
                if parsed and parsed[1]:
                    f["season"] = parsed[1]
                    f["offseason"] = "außerhalb der Saison geschlossen"
                if not put(f, o["lat"], o["lon"]):
                    taken.discard(f["id"])
    order = {c["id"]: i for i, c in enumerate(centers)}
    items.sort(key=lambda x: (order.get(x.get("loc"), 99), x["kind"] != "asz", x.get("km", 0)))
    return items, errors
