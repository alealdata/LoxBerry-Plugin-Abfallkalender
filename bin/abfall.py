#!/usr/bin/env python3
"""Abfallkalender for LoxBerry - command line used by cron and the web UI.

  abfall.py cron                 every 5 min: reload dates when stale, compute values, publish MQTT/UDP
  abfall.py refresh              reload dates, opening hours and facilities now
  abfall.py search --q=Q         municipalities by name or postcode
  abfall.py detect --gkz=K       sources for the pickup dates on the municipality's website
  abfall.py addresses --url=U    address list of a GEM2GO "Müllabfrage" page
  abfall.py zw-addresses --base=B --gkz=K [--parent=P]   streets/house numbers at zerowaste.io
  abfall.py uv-addresses --gkz=K [--street=ID] / uv-calendar --json=S   OÖ Umweltverbände: streets/house numbers, rhythms of an address
  abfall.py vb-step --json=S            other waste associations: next question (place, street ...) or the waste types
  abfall.py set-place --gkz=K    choose the municipality (centre = municipality centre)
  abfall.py set-source --json=S  choose the source of the dates
  abfall.py geocode --q=ADDRESS  coordinates of an address (OpenStreetMap Nominatim)
  abfall.py set-center [--loc] --lat --lon --label --mode   centre of the radius search; set-radius --km=N
  abfall.py set-location --json=L / delete-location --id=I   more locations (work, school ...) with own radius
  abfall.py mail-send [--to=A] / mail-settings --json=M / mail-status   calendar by e-mail (LoxBerry mail server)
  abfall.py discover             search ASZ/composting plants in the radius now
  abfall.py mqtt-subs / mqtt-subs-set --json=S / mqtt-template / mqtt-clean   subscriptions in the LoxBerry MQTT gateway
  abfall.py values / mqtt-test / udp-check / udp-test / set-facility / reset-facility
Every command prints one JSON line as the last output line.
"""
import datetime
import json
import logging
import logging.handlers
import os
import re
import sys
import time

sys.dont_write_bytecode = True
BINDIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BINDIR)
import gem2go  # noqa: E402
import facilities  # noqa: E402
import udp  # noqa: E402
import places  # noqa: E402
import providers  # noqa: E402
import sites  # noqa: E402
import ics  # noqa: E402
import mailer  # noqa: E402
import gwsync as GW  # noqa: E402
import uvooe  # noqa: E402
import verband  # noqa: E402

try:
    import fcntl  # type: ignore
except ImportError:          # Windows (tests)
    fcntl = None

FOLDER = os.path.basename(BINDIR)
LBHOME = os.environ.get("LBHOMEDIR") or os.path.abspath(os.path.join(BINDIR, "..", "..", ".."))
CFGDIR = os.path.join(LBHOME, "config", "plugins", FOLDER)
DATADIR = os.path.join(LBHOME, "data", "plugins", FOLDER)
LOGDIR = os.path.join(LBHOME, "log", "plugins", FOLDER)
CONFIG = os.path.join(CFGDIR, "abfall.json")
EVENTS = os.path.join(DATADIR, "events.json")       # SD card: written at most every few hours
VALUES = os.path.join(LOGDIR, "values.json")        # RAM disk: rewritten every 5 minutes
PUBLISHED = os.path.join(LOGDIR, "published.json")
UDP_SENT = os.path.join(LOGDIR, "udp_sent.json")
FAC_LIVE = os.path.join(DATADIR, "facilities.json")  # opening hours read from the internet (ASZ + municipalities)
SITES = os.path.join(DATADIR, "sites.json")          # facilities found in the radius (altstoffsammelzentrum.at, OSM)
MAIL_STATE = os.path.join(DATADIR, "mail_state.json")  # what was mailed when (calendar, reminders)
LOGFILE = os.path.join(LOGDIR, "abfall.log")
GENERAL_JSON = os.path.join(LBHOME, "config", "system", "general.json")
SYSDIR = os.path.join(LBHOME, "config", "system")
SYNC_FILE = os.path.join(DATADIR, "mq_sync.json")    # {"1"|"2": last common state with the MQTT gateway V1/V2}

DEFAULTS = {
    "gkz": "", "gemeinde": "",  # municipality (Gemeindekennziffer, name)
    "source": {},              # source of the pickup dates, see providers.py
    "center": {},              # centre of the radius search {"lat", "lon", "label", "mode": gemeinde|address|manual}
    "radius_km": 15,           # ASZ and composting plants within this radius
    "home_name": "Zuhause",    # name of the main location (center)
    "locations": [],           # more locations: [{"id", "name", "lat", "lon", "label", "radius_km"}] (work, school ...)
    "use_osm": True,           # also search OpenStreetMap (whole Austria)
    "refresh_hours": 12,
    "reminder_hour": 18, "reminder_end_hour": 9,
    "hidden": [],
    "mqtt_enabled": True, "topic": "abfall",
    "mq_subs": {},             # subscriptions in the LoxBerry MQTT gateway: {"mode": all|pick, "keys": [...], "extra": [...]}
    "facilities": [],          # user changes to facilities.DEFAULT_FACILITIES (hours, info, enabled, auto, url)
    "udp_enabled": False,      # UDP to a virtual UDP input of the Miniserver
    "udp_ms": "1",             # Miniserver number in LoxBerry or an address
    "udp_port": 0,             # 0 = not chosen yet (the UI suggests a free port)
    "udp_prefix": "",          # optional text before every value ("abfall restabfall_tage=3")
    "mail": {"to": "", "auto": "off", "reminder": False},   # calendar by e-mail: auto off|new|weekly|monthly
    "hours_update": "weekly",  # opening hours from the internet: weekly | monthly
    "view_key": "",            # access key of the public view page (created by the web UI)
    "loglevel": "INFO",
}
RETRY_AFTER_ERROR = 3600     # seconds
REPUBLISH_ALL = 6 * 3600     # retained values again (broker restart without persistence)

LOG = logging.getLogger("abfall")


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def migrate(raw):
    """plugin versions <= 0.3: GEM2GO fields at the top level -> source/gkz/center"""
    changed = False
    if not raw.get("source") and raw.get("page_url") and raw.get("typids") and raw.get("menuonr"):
        label = " ".join(x for x in (raw.get("street"), raw.get("hnr")) if x)
        raw["source"] = {"type": "gem2go", "kind": "muellabfrage", "page_url": raw["page_url"], "menuonr": raw["menuonr"],
                         "typids": raw["typids"], "street_id": raw.get("street_id", ""), "hnr_id": raw.get("hnr_id", ""),
                         "label": label}
        changed = True
    if not raw.get("gkz") and (raw.get("source") or {}).get("page_url"):
        g = places.by_website(raw["source"]["page_url"])
        if g:
            raw["gkz"], raw["gemeinde"] = g["gkz"], g["name"]
            changed = True
    if not raw.get("center") and raw.get("gkz"):
        g = places.describe(places.by_gkz(raw["gkz"]))
        if g and g["lat"] is not None:
            raw["center"] = {"lat": g["lat"], "lon": g["lon"], "label": "Ortsmitte " + g["name"], "mode": "gemeinde"}
            changed = True
    for loc in raw.get("locations") or []:
        # locations of v0.5/v0.6 have no municipality yet: the one at their coordinates
        if isinstance(loc, dict) and not loc.get("gkz") and loc.get("lat") is not None:
            try:
                g = places.nearest_gemeinde(float(loc["lat"]), float(loc["lon"]))
            except (TypeError, ValueError):
                g = None
            if g:
                loc["gkz"], loc["gemeinde"] = g["gkz"], g["name"]
                loc.setdefault("source", {})
                changed = True
    if raw.get("source"):
        # the old fields would bring the old source back after the user chose another municipality
        for k in ("page_url", "menuonr", "typids", "street", "hnr", "street_id", "hnr_id"):
            if k in raw:
                del raw[k]
                changed = True
    return changed


def config():
    raw = read_json(CONFIG, {}) or {}
    if migrate(raw) and os.path.isdir(CFGDIR):
        try:
            write_json(CONFIG, raw)
        except OSError:
            pass
    cfg = dict(DEFAULTS)
    cfg.update(raw)
    return cfg


def save_config(changes):
    raw = read_json(CONFIG, {}) or {}
    raw.update(changes)
    write_json(CONFIG, raw)
    return config()


def setup_log(cfg):
    os.makedirs(LOGDIR, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(LOGFILE, maxBytes=256 * 1024, backupCount=1, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    LOG.addHandler(h)
    LOG.setLevel(getattr(logging, str(cfg.get("loglevel", "INFO")).upper(), logging.INFO))


def out(obj):
    """always UTF-8, whatever locale PHP/cron start us with"""
    data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
    try:
        sys.stdout.flush()
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
    except AttributeError:
        print(json.dumps(obj))


# ---------------------------------------------------------------- dates

def events_path(lid):
    return EVENTS if lid in ("", None, "zuhause") else os.path.join(DATADIR, "events_%s.json" % lid)


def pickup_places(cfg, all_locations=False):
    """home + locations with an own pickup source: [{"id", "name", "gkz", "gemeinde", "source", "path"}]"""
    out = [{"id": "zuhause", "name": cfg.get("home_name") or "Zuhause", "gkz": cfg.get("gkz") or "", "gemeinde": cfg.get("gemeinde") or "",
            "source": cfg.get("source") or {}, "path": EVENTS}]
    for loc in (cfg.get("locations") or [])[:MAX_LOCATIONS]:
        if isinstance(loc, dict) and loc.get("id") and (all_locations or loc.get("source")):
            out.append({"id": str(loc["id"]), "name": str(loc.get("name") or loc["id"]), "gkz": str(loc.get("gkz") or ""),
                        "gemeinde": str(loc.get("gemeinde") or ""), "source": loc.get("source") or {}, "path": events_path(loc["id"])})
    return out


def place_by_id(cfg, lid):
    return next((p for p in pickup_places(cfg, all_locations=True) if p["id"] == (lid or "zuhause")), None)


def refresh(cfg, reason="manuell", place=None):
    place = place or pickup_places(cfg)[0]
    path, src = place["path"], place["source"]
    data = read_json(path, {}) or {}
    data["last_attempt"] = time.time()
    where = "" if place["id"] == "zuhause" else " [%s]" % place["name"]
    try:
        evs = providers.fetch(src)
        if not evs:
            raise ValueError("Die Quelle lieferte keine kommenden Termine")
    except Exception as e:  # noqa: BLE001
        data["error"] = str(e) or e.__class__.__name__
        write_json(path, data)
        LOG.warning("Termine laden fehlgeschlagen%s (%s): %s", where, reason, data["error"])
        return False, data["error"]
    key = providers.source_key(src)
    # types seen before stay known: Loxone/MQTT get -1 when no further date is published
    types = dict(data.get("types") or {}) if data.get("source_key") == key else {}
    types.update({gem2go.slugify(e["name"]): e["name"] for e in evs})
    data.update({"fetched": time.time(), "error": "", "events": evs, "types": types, "source_key": key})
    write_json(path, data)
    LOG.info("%d Termine geladen%s (%s), bis %s", len(evs), where, reason, evs[-1]["date"])
    return True, len(evs)


def needs_refresh(cfg, data, place=None):
    src = (place or {}).get("source") if place else cfg.get("source")
    if not src:
        return False
    if not data.get("events") or data.get("source_key") != providers.source_key(src):
        stale = True
    else:
        stale = time.time() - float(data.get("fetched") or 0) > max(1, float(cfg.get("refresh_hours") or 12)) * 3600
        # not many dates left -> also reload (new year published)
        today = datetime.date.today().isoformat()
        if len([e for e in data["events"] if e["date"] >= today]) < 3:
            stale = stale or time.time() - float(data.get("fetched") or 0) > 3600
    if stale and data.get("error") and time.time() - float(data.get("last_attempt") or 0) < RETRY_AFTER_ERROR:
        return False
    return stale


HOURS_INTERVALS = {"weekly": 7 * 86400, "monthly": 30 * 86400}
HOURS_RETRY = 6 * 3600      # a page could not be read -> try again after 6 h


def hours_due(cfg, live):
    """seconds until the next opening-hours update (<= 0: due now)"""
    interval = HOURS_INTERVALS.get(cfg.get("hours_update"), HOURS_INTERVALS["weekly"])
    last = float(live.get("_ts") or 0)
    wait = HOURS_RETRY if live.get("_errors") else interval
    return last + wait - time.time()


def refresh_facilities(cfg, only=None, extra_errors=0):
    """Re-read the opening hours from the internet. Errors keep the last known data."""
    live = read_json(FAC_LIVE, {}) or {}
    if not only:                      # a single page does not move the schedule of the others
        live["_ts"] = time.time()
    errors = extra_errors
    for f in facilities.merge(base_facilities(cfg), cfg.get("facilities"), {}):
        if not f.get("auto") or not f.get("url") or f.get("parser") not in ("asz", "gem2go") or (only and f["id"] != only):
            continue
        old = live.get(f["id"]) or {}
        try:
            page = gem2go.http_get(f["url"])
            if f.get("parser") == "gem2go":
                res = facilities.parse_gem2go_facility(page, f.get("section"))
            else:
                res = facilities.parse_asz_page(page)
            if not res:
                raise ValueError("Öffnungszeiten auf der Seite nicht gefunden")
            res["fetched"] = time.time()
            res["error"] = ""
            if old.get("hours") and (old.get("hours"), old.get("extra"), old.get("season")) != (res["hours"], res.get("extra"), res.get("season")):
                LOG.info("Öffnungszeiten %s geändert: %s", f["name"], facilities.hours_to_text(res["hours"]).replace("\n", "; "))
            live[f["id"]] = res
            LOG.debug("%s: %s", f["name"], facilities.hours_to_text(res["hours"]).replace("\n", "; "))
        except Exception as e:  # noqa: BLE001
            errors += 1
            live[f["id"]] = dict(old, error=str(e) or e.__class__.__name__)
            LOG.warning("Öffnungszeiten %s nicht gelesen (%s): %s – bisherige Zeiten bleiben", f["name"], f["url"], e)
    if not only:
        live["_errors"] = errors
    write_json(FAC_LIVE, live)
    return errors


def center(cfg):
    c = cfg.get("center") or {}
    try:
        return float(c["lat"]), float(c["lon"])
    except (KeyError, TypeError, ValueError):
        return None


MAX_LOCATIONS = 8


def centers(cfg):
    """home + further locations: [{"id", "name", "lat", "lon", "radius"}]"""
    out = []
    c = center(cfg)
    if c:
        out.append({"id": "zuhause", "name": cfg.get("home_name") or "Zuhause", "lat": c[0], "lon": c[1],
                    "radius": max(1.0, min(100.0, float(cfg.get("radius_km") or 15)))})
    for loc in (cfg.get("locations") or [])[:MAX_LOCATIONS]:
        try:
            out.append({"id": str(loc["id"]), "name": str(loc.get("name") or loc["id"]), "lat": float(loc["lat"]), "lon": float(loc["lon"]),
                        "radius": max(1.0, min(100.0, float(loc.get("radius_km") or cfg.get("radius_km") or 15)))})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def sites_key(cfg):
    cs = centers(cfg)
    if not cs:
        return ""
    return "|".join("%s:%.4f,%.4f,%s" % (c["id"], c["lat"], c["lon"], c["radius"]) for c in cs) + "|%s" % bool(cfg.get("use_osm"))


def discover_sites(cfg):
    """search ASZ/composting plants in the radius; errors keep the last result"""
    cs = centers(cfg)
    if not cs:
        return ["Kein Mittelpunkt für die Umkreissuche – bitte Gemeinde wählen"]
    items, errors = sites.discover_multi(cs, use_osm=bool(cfg.get("use_osm")))
    old = read_json(SITES, {}) or {}
    if errors and old.get("key") == sites_key(cfg) and len(items) < len(old.get("items") or []):
        # e.g. OpenStreetMap busy: keep what was found before, but take the fresh altstoffsammelzentrum.at data
        fresh = {x["id"]: x for x in items}
        items = [fresh.get(x["id"], x) for x in old["items"]]
    write_json(SITES, {"ts": time.time(), "key": sites_key(cfg), "items": items, "errors": errors})
    LOG.info("Umkreissuche %s: %d Anlagen%s", ", ".join("%s %g km" % (c["name"], c["radius"]) for c in cs), len(items),
             (" – " + "; ".join(errors)) if errors else "")
    return errors


def base_facilities(cfg):
    s = read_json(SITES, {}) or {}
    if s.get("items") is not None and s.get("key") == sites_key(cfg):
        return s["items"]
    cs = centers(cfg)
    if not cs:                        # no place chosen yet
        return []
    out = []
    for f in facilities.DEFAULT_FACILITIES:
        nl = sites.near_list(cs, f["lat"], f["lon"])
        if nl:
            out.append(dict(f, near=nl, km=nl[0]["km"], loc=nl[0]["loc"]))
    return out


def location_values(cfg, facs, now):
    """per location: how many facilities are open now, which ones, next opening"""
    vals, slugs = {}, []
    for c in centers(cfg):
        key = "ort_" + c["id"]
        here = []
        for f in facs:
            if not f.get("enabled", True):
                continue
            n = next((x for x in (f.get("near") or []) if x["loc"] == c["id"]), None)
            if n:
                here.append((n["km"], f, facilities.status(f, now)))
        here.sort(key=lambda x: x[0])
        open_ = [(km, f, s) for km, f, s in here if s["offen"]]
        vals[key + "_anlagen"] = len(here)
        vals[key + "_offen"] = len(open_)
        vals[key + "_asz_offen"] = sum(1 for _, f, _s in open_ if f["kind"] == "asz")
        vals[key + "_kompost_offen"] = sum(1 for _, f, _s in open_ if f["kind"] == "kompost")
        if open_:
            vals[key + "_text"] = "; ".join("%s bis %s (%s km)" % (f["name"], s["bis"], ("%.1f" % km).replace(".", ",")) for km, f, s in open_[:3])
        else:
            nxt = sorted((s["naechste_lox"], f["name"], s["naechste"]) for _, f, s in here if s["naechste_lox"])
            vals[key + "_text"] = ("nichts geöffnet – als Nächstes %s, %s" % (nxt[0][1], nxt[0][2])) if nxt else "nichts geöffnet"
        slugs.append(key)
    return vals, slugs


def facility_list(cfg):
    return facilities.merge(base_facilities(cfg), cfg.get("facilities"), read_json(FAC_LIVE, {}) or {})


def known_types(src, data):
    return data.get("types") or {} if data.get("source_key") == providers.source_key(src) else {}


def outdated(data, now):
    """1 = no successful download for 3 days (or never): the dates may be wrong"""
    return int(now.timestamp() - float(data.get("fetched") or 0) > 3 * 86400)


def current_values(cfg, data, now=None):
    now = now or datetime.datetime.now()
    today = now.date().isoformat()
    evs = [e for e in (data.get("events") or []) if e["date"] >= today]
    vals, slugs = gem2go.compute_values(evs, now, hidden=set(cfg.get("hidden") or []),
                                        reminder_hour=int(cfg.get("reminder_hour", 18)),
                                        reminder_end_hour=int(cfg.get("reminder_end_hour", 9)), known=known_types(cfg.get("source"), data))
    vals["stand"] = datetime.datetime.fromtimestamp(data["fetched"]).strftime("%d.%m.%Y %H:%M") if data.get("fetched") else ""
    vals["fehler"] = data.get("error") or ""
    if cfg.get("source"):
        vals["veraltet"] = outdated(data, now)
    facs = facility_list(cfg)
    vals.update(facilities.values(facs, now))
    lv, lslugs = location_values(cfg, facs, now)
    vals.update(lv)
    vals.update(place_pickup_values(cfg, now))
    slugs = slugs + [f["id"] for f in facs if f.get("enabled", True)] + lslugs
    for p in pickup_places(cfg)[1:]:
        if "ort_" + p["id"] not in slugs:
            slugs.append("ort_" + p["id"])
    return vals, slugs


def place_pickup_values(cfg, now):
    """pickup values of the further locations, the location as SUFFIX: restabfall_tage_ort_arbeit.
    (a prefix ort_arbeit_restabfall_tage would also match the Loxone command recognition "restabfall_tage=\\v")"""
    out = {}
    today = now.date().isoformat()
    for p in pickup_places(cfg)[1:]:
        data = read_json(p["path"], {}) or {}
        evs = [e for e in (data.get("events") or []) if e["date"] >= today]
        v, _ = gem2go.compute_values(evs, now, hidden=set(cfg.get("hidden") or []), reminder_hour=int(cfg.get("reminder_hour", 18)),
                                     reminder_end_hour=int(cfg.get("reminder_end_hour", 9)), known=known_types(p["source"], data))
        v["stand"] = datetime.datetime.fromtimestamp(data["fetched"]).strftime("%d.%m.%Y %H:%M") if data.get("fetched") else ""
        v["fehler"] = data.get("error") or ""
        v["veraltet"] = outdated(data, now)
        for k, x in v.items():
            out["%s_ort_%s" % (k, p["id"])] = x
    return out


PICKUP_FIELDS = ("tage", "datum", "wochentag", "lox", "heute", "morgen", "erinnerung", "danach", "name")
PICKUP_GENERAL = {"naechste_tage", "naechste_datum", "naechste_art", "naechste_text", "heute_text", "morgen_text",
                  "erinnerung_gesamt", "erinnerung_text", "stand", "fehler", "veraltet"}


# ---------------------------------------------------------------- MQTT

def mqtt_details():
    try:
        sys.path.insert(0, os.path.join(LBHOME, "libs", "pythonlib"))
        from loxberry import io as lbio  # type: ignore  # LoxBerry >= 4.0.1
        d = lbio.mqtt_connectiondetails()
        if d and d.get("brokerhost"):
            return {"host": d.get("brokerhost"), "port": int(d.get("brokerport") or 1883),
                    "user": d.get("brokeruser") or None, "password": d.get("brokerpass") or None}
    except Exception:  # noqa: BLE001
        pass
    m = (read_json(GENERAL_JSON, {}) or {}).get("Mqtt") or {}
    return {"host": m.get("Brokerhost") or "localhost", "port": int(m.get("Brokerport") or 1883),
            "user": m.get("Brokeruser") or None, "password": m.get("Brokerpass") or None}


def mqtt_publish(messages):
    """messages: [(topic, payload)] retained. -> (ok, error)"""
    try:
        import paho.mqtt.client as mqtt  # type: ignore
    except ImportError:
        return False, "Python-Modul paho-mqtt fehlt (python3-paho-mqtt)"
    d = mqtt_details()
    try:
        try:
            c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="abfallkalender-%d" % os.getpid())
        except AttributeError:
            c = mqtt.Client(client_id="abfallkalender-%d" % os.getpid())
        if d["user"]:
            c.username_pw_set(d["user"], d["password"])
        c.connect(d["host"], d["port"], 30)
        c.loop_start()
        infos = [c.publish(t, p, qos=1, retain=True) for t, p in messages]
        for i in infos:
            i.wait_for_publish(5)
        c.loop_stop()
        c.disconnect()
        return True, ""
    except Exception as e:  # noqa: BLE001
        return False, "MQTT %s:%s – %s" % (d["host"], d["port"], e)


def topic_for(cfg, key, slugs):
    base = (cfg.get("topic") or "abfall").strip("/")
    m = re.match(r"^(.+)_ort_([a-z0-9_]+)$", key)
    if m and "ort_" + m.group(2) in slugs:
        # pickup value of a further location: abfall/ort_arbeit/restabfall/tage
        rest, sub = m.group(1), "%s/ort_%s" % (base, m.group(2))
        if rest not in PICKUP_GENERAL:
            for f in PICKUP_FIELDS:
                if rest.endswith("_" + f):
                    return "%s/%s/%s" % (sub, rest[:-len(f) - 1], f)
        return "%s/%s" % (sub, rest)
    for s in sorted(slugs, key=len, reverse=True):
        if key.startswith(s + "_"):
            return "%s/%s/%s" % (base, s, key[len(s) + 1:])
    return "%s/%s" % (base, key)


def publish(cfg, vals, slugs, force=False):
    if not cfg.get("mqtt_enabled"):
        return True, "aus"
    last = read_json(PUBLISHED, {}) or {}
    old = {} if force or time.time() - float(last.get("ts") or 0) > REPUBLISH_ALL or last.get("topic") != cfg.get("topic") else (last.get("values") or {})
    topics = {k: topic_for(cfg, k, slugs) for k in vals}
    msgs = [(topics[k], str(v)) for k, v in sorted(vals.items()) if old.get(k) != v]
    # deleted place, hidden waste type, other base topic: an empty retained message removes the old value from the broker
    now = set(topics.values())
    msgs += [(t, "") for t in sorted(set((last.get("topics") or {}).values()) - now)]
    if not msgs:
        return True, "unverändert"
    ok, err = mqtt_publish(msgs)
    if ok:
        write_json(PUBLISHED, {"ts": time.time() if not old else last.get("ts"), "topic": cfg.get("topic"), "values": vals, "topics": topics})
        LOG.debug("MQTT: %d Werte gesendet", len(msgs))
    else:
        LOG.warning(err)
    return ok, err or ("%d gesendet" % len(msgs))


# ---------------------------------------------------------------- MQTT gateway of the LoxBerry (as in the Shelly Manager)

def mqtt_base(cfg):
    return (cfg.get("topic") or "abfall").strip("/")


def mqtt_topics(cfg, vals, slugs, sel=None):
    """{value key: topic}; picked keys without a value right now keep their topic"""
    t = {k: topic_for(cfg, k, slugs) for k in vals}
    for k in (sel or {}).get("keys") or []:
        t.setdefault(k, topic_for(cfg, k, slugs))
    return t


class sync_lock:
    """one process at a time (cron and web interface)"""
    def __enter__(self):
        self.f = None
        try:
            os.makedirs(DATADIR, exist_ok=True)
            self.f = open(os.path.join(DATADIR, "mq_sync.lock"), "w")
            if fcntl:
                fcntl.flock(self.f, fcntl.LOCK_EX)
        except OSError as e:
            LOG.debug("mq_sync.lock: %s", e)
        return self

    def __exit__(self, *_):
        if self.f:
            self.f.close()


def gw_sync(cfg, vals=None, slugs=None, explicit=False):
    """compare the subscriptions with the MQTT gateway -> {"ver", "active", "error", "topics", "wide", "gateway"}"""
    ver = GW.version(read_json(GENERAL_JSON, {}) or {})
    base = mqtt_base(cfg)
    res = {"ver": ver, "active": False, "error": "", "topics": [], "wide": [], "gateway": GW.gateway_info(SYSDIR)}
    sel = GW.selection(cfg.get("mq_subs"))
    if sel is None:                                     # nothing chosen yet: only show what is there
        try:
            _, lst = GW.load(SYSDIR, ver)
            res["topics"] = sorted(a for a in GW.entries(lst, ver) if a == base + "/#" or GW.own(base, a))
        except GW.GatewayError as e:
            res["error"] = str(e)
        return res
    if vals is None:
        vals, slugs = current_values(cfg, read_json(EVENTS, {}) or {})
    topics = mqtt_topics(cfg, vals, slugs, sel)
    with sync_lock():
        mem = read_json(SYNC_FILE, {}) or {}
        try:
            r = GW.run(sel, topics, SYSDIR, ver, base, mem.get(str(ver)), explicit,
                       keep=os.path.join(DATADIR, "gateway_original_v%d.json" % ver))
        except (GW.GatewayError, OSError) as e:
            res["error"] = str(e)
            return res
        if r["subs"] is not None:
            raw = read_json(CONFIG, None)
            if isinstance(raw, dict):
                raw["mq_subs"] = r["subs"]
                write_json(CONFIG, raw)
            cfg["mq_subs"] = r["subs"]
        if r["mem"] != mem.get(str(ver)):
            write_json(SYNC_FILE, dict(mem, **{str(ver): r["mem"]}))
    if r["added"] or r["removed"] or r["subs"] is not None:
        LOG.info("MQTT-Gateway V%d: %d Abonnements eingetragen, %d entfernt%s", ver, len(r["added"]), len(r["removed"]),
                 ", Auswahl vom Gateway übernommen" if r["subs"] is not None else "")
    res.update(active=True, topics=r["topics"], wide=r["wide"])
    return res


def gw_clean():
    """uninstall: our entries out of both gateway versions"""
    mem, n = read_json(SYNC_FILE, {}) or {}, 0
    for ver in (1, 2):
        if mem.get(str(ver)):
            try:
                n += GW.clean(SYSDIR, ver, mem[str(ver)])
            except (GW.GatewayError, OSError) as e:
                LOG.warning("MQTT-Gateway V%d nicht aufgeräumt: %s", ver, e)
    return n


FIELD_LABELS = {"tage": "Tage bis zur Abfuhr", "datum": "Datum", "wochentag": "Wochentag", "lox": "Datum (Loxone-Zeit)",
                "heute": "heute (1/0)", "morgen": "morgen (1/0)", "erinnerung": "Erinnerung (1/0)", "danach": "übernächster Termin",
                "name": "Name"}
GENERAL_LABELS = {"naechste_tage": "Nächste Abfuhr in Tagen", "naechste_datum": "Nächste Abfuhr – Datum", "naechste_art": "Nächste Abfuhr – Art",
                  "naechste_text": "Nächste Abfuhr – Text", "heute_text": "Heute abgeholt", "morgen_text": "Morgen abgeholt",
                  "erinnerung_gesamt": "Erinnerung, irgendeine Art (1/0)", "erinnerung_text": "Erinnerung – Text",
                  "stand": "Termine geladen am", "fehler": "Fehler beim Laden", "veraltet": "Termine älter als 3 Tage (1/0)"}
FAC_LABELS = {"offen": "geöffnet (1/0)", "heute": "heute geöffnet", "naechste": "nächste Öffnung", "naechste_lox": "nächste Öffnung (Loxone-Zeit)",
              "bis": "geöffnet bis", "text": "Zustand", "hinweis": "Hinweis"}
LOC_LABELS = {"anlagen": "Anlagen im Umkreis", "offen": "jetzt geöffnet (Anzahl)", "asz_offen": "ASZ geöffnet (Anzahl)",
              "kompost_offen": "Kompostieranlagen geöffnet (Anzahl)", "text": "Zustand der Anlagen"}


def mqtt_rows(cfg, vals, slugs, topics=None, sel=None, facs=None):
    """every value with topic and what Loxone needs, grouped by place:
    [{"k", "v", "topic", "text", "http", "udp", "grp", "part" (abfuhr|anlagen), "label", "sub"}]"""
    topics = topics or mqtt_topics(cfg, vals, slugs)
    sel = sel if sel is not None else GW.selection(cfg.get("mq_subs"))
    facs = facs if facs is not None else facility_list(cfg)
    fac = {f["id"]: f for f in facs}
    ids = ["zuhause"] + [str(loc["id"]) for loc in (cfg.get("locations") or [])[:MAX_LOCATIONS] if isinstance(loc, dict) and loc.get("id")]
    by_len = sorted(slugs, key=len, reverse=True)
    rows = []
    for k in sorted(set(vals) | set((sel or {}).get("keys") or [])):
        v = vals.get(k)
        grp, part, label = "zuhause", "abfuhr", k
        m = re.match(r"^(.+)_ort_([a-z0-9_]+)$", k)
        if m and "ort_" + m.group(2) in slugs and m.group(2) in ids:
            grp, rest = m.group(2), m.group(1)
        else:
            rest = k
        s = next((x for x in by_len if rest.startswith(x + "_")), None) if grp == "zuhause" else None
        if s and s.startswith("ort_") and s[4:] in ids:          # facilities around a location
            grp, part, label = s[4:], "anlagen", "Alle Anlagen – " + LOC_LABELS.get(rest[len(s) + 1:], rest[len(s) + 1:])
        elif s and s in fac:
            f = fac[s]
            grp, part = (f.get("loc") if f.get("loc") in ids else "zuhause"), "anlagen"
            label = "%s – %s" % (f.get("name") or s, FAC_LABELS.get(rest[len(s) + 1:], rest[len(s) + 1:]))
        elif rest in GENERAL_LABELS:
            label = GENERAL_LABELS[rest]
        else:
            fld = next((f for f in FIELD_LABELS if rest.endswith("_" + f)), None)
            if fld:
                art = rest[:-len(fld) - 1]
                name = vals.get("%s_name%s" % (art, k[len(rest):]))
                label = "%s – %s" % (name or art, FIELD_LABELS[fld])
        t = topics.get(k) or topic_for(cfg, k, slugs)
        text = isinstance(v, str)
        rows.append({"k": k, "v": v, "topic": t, "text": text, "http": re.sub(r"[/%]", "_", t),
                     "udp": "" if text else "MQTT:\\i%s=\\i\\v" % t, "grp": grp, "part": part, "label": label,
                     "sub": bool(sel) and (sel["mode"] == "all" or k in sel["keys"])})
    return rows


def mqtt_groups(cfg):
    out = [{"id": "zuhause", "name": cfg.get("home_name") or "Zuhause"}]
    for loc in (cfg.get("locations") or [])[:MAX_LOCATIONS]:
        if isinstance(loc, dict) and loc.get("id"):
            out.append({"id": str(loc["id"]), "name": str(loc.get("name") or loc["id"])})
    return out


def mqtt_state(cfg, explicit=False):
    """everything the MQTT view of the web UI needs"""
    vals, slugs = current_values(cfg, read_json(EVENTS, {}) or {})
    res = gw_sync(cfg, vals, slugs, explicit)
    sel = GW.selection(cfg.get("mq_subs"))
    d = mqtt_details()
    res.update(ok=True, base=mqtt_base(cfg), enabled=bool(cfg.get("mqtt_enabled")), broker="%s:%s" % (d["host"], d["port"]),
               subs=sel or {}, rows=mqtt_rows(cfg, vals, slugs, sel=sel), groups=mqtt_groups(cfg))
    return res


def xml_attr(s):
    return '"%s"' % str(s).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


def mqtt_template(cfg):
    """virtual UDP input for the values the MQTT gateway sends to the Miniserver (only subscribed numbers)"""
    st = mqtt_state(cfg)
    gwall = st["active"] and (st["base"] + "/#") in st["topics"]
    rows = [r for r in st["rows"] if not r["text"] and r["v"] is not None and (r["sub"] or gwall or (not st["subs"] and r["topic"] in st["topics"]))]
    names = {g["id"]: g["name"] for g in st["groups"]}
    multi = len({r["grp"] for r in rows}) > 1
    lines = ['<?xml version="1.0" encoding="utf-8"?>',
             '<VirtualInUdp Title="Abfallkalender MQTT" Comment="LoxBerry Plugin Abfallkalender über das MQTT-Gateway" Address="" Port="%d">'
             % st["gateway"]["udpport"]]
    for r in rows:
        title = ("%s: %s" % (names.get(r["grp"], r["grp"]), r["label"]) if multi else r["label"])[:60]
        lines.append('\t<VirtualInUdpCmd Title=%s Comment=%s Address="" Check=%s Signed="true" Analog="true" SourceValLow="0" DestValLow="0" '
                     'SourceValHigh="100" DestValHigh="100" DefVal="0" MinVal="-2147483648" MaxVal="2147483647"/>'
                     % (xml_attr(title), xml_attr(r["topic"]), xml_attr(r["udp"])))
    lines += ["</VirtualInUdp>", ""]
    return "\r\n".join(lines), len(rows)


# ---------------------------------------------------------------- main

# ---------------------------------------------------------------- e-mail

MAIL_MAX_AUTO_PER_DAY = 4
MAIL_HOURS = (7, 21)          # automatic calendar mails only during the day


def mail_cfg(cfg):
    m = dict(DEFAULTS["mail"])
    m.update(cfg.get("mail") or {})
    return m


def mail_events(cfg, today=None, place=None):
    """coming pickups of one location (default home), hidden types left out"""
    today = (today or datetime.date.today()).isoformat()
    hidden = set(cfg.get("hidden") or [])
    path = (place or {}).get("path") or EVENTS
    return [e for e in ((read_json(path, {}) or {}).get("events") or [])
            if e["date"] >= today and gem2go.slugify(e["name"]) not in hidden]


def event_key(place, e):
    """home keeps the key format of v0.6 ("date|name"), so an update does not look like new dates"""
    return "%s|%s" % (e["date"], e["name"]) if place["id"] == "zuhause" else "%s|%s|%s" % (place["id"], e["date"], e["name"])


def place_title(place):
    return place["name"] + (" – " + place["gemeinde"] if place.get("gemeinde") and place["gemeinde"] != place["name"] else "")


def place_file(place):
    return "abfallkalender.ics" if place["id"] == "zuhause" else "abfallkalender-%s.ics" % place["id"]


def mail_recipients(cfg, override=None):
    text = override if override is not None else (mail_cfg(cfg).get("to") or mailer.lb_mail(LBHOME)["to"])
    return mailer.parse_recipients(text)


def send_calendar(cfg, to_text=None, reason="manuell", now=None, sender=None):
    """calendar (.ics attachment) + overview -> (ok, info)"""
    now = now or datetime.datetime.now()
    lb = mailer.lb_mail(LBHOME)
    if not lb["active"] and sender is None:
        return False, "Im LoxBerry ist kein Mailserver eingerichtet (Einstellungen → Mailserver)"
    to, bad = mail_recipients(cfg, to_text)
    if bad:
        return False, "Ungültige E-Mail-Adresse: %s" % ", ".join(bad)
    if not to:
        return False, "Kein Empfänger angegeben"
    sections, attachments, keys, total = [], [], set(), 0
    first = None
    for p in pickup_places(cfg):
        evs = mail_events(cfg, now.date(), p)
        if not evs:
            continue
        nxt = {}
        for e in evs:
            nxt.setdefault(e["name"], datetime.date.fromisoformat(e["date"]))
        per_type = sorted(nxt.items(), key=lambda x: (x[1], x[0]))
        if first is None or per_type[0][1] < first[1][1]:      # subject: the very next pickup of all locations
            first = (p, per_type[0])
        sections.append({"title": place_title(p), "file": place_file(p), "next": per_type,
                         "upcoming": [(datetime.date.fromisoformat(e["date"]), e["name"]) for e in evs[:20]]})
        cal = ics.build(evs, calname="Abfallkalender " + place_title(p), alarm_hour=int(cfg.get("reminder_hour", 18)), slug=gem2go.slugify)
        attachments.append((place_file(p), cal, "text/calendar"))
        keys |= {event_key(p, e) for e in evs}
        total += len(evs)
    if not sections:
        return False, "Keine kommenden Termine zum Versenden"
    text, body = mailer.calendar_mail_bodies(sections, gem2go.WEEKDAYS)
    fp, (fname, fdate) = first
    subject = "Abfallkalender – nächste Abfuhr: %s %s%s" % (fname, fdate.strftime("%d.%m."), (" (%s)" % fp["name"]) if len(sections) > 1 else "")
    msg = mailer.build(to, lb["from"] or to[0], subject, text, body, attachments)
    ok, err = (sender or mailer.send)(msg)
    st = read_json(MAIL_STATE, {}) or {}
    if ok:
        st["calendar_ts"] = time.time()
        st["calendar_month"] = now.strftime("%Y-%m")
        st["sent_keys"] = sorted(keys)
        st["last"] = {"ts": time.time(), "to": to, "what": "Kalender", "reason": reason}
        LOG.info("Kalender per E-Mail an %s gesendet (%s, %d Orte, %d Termine)", ", ".join(to), reason, len(sections), total)
    else:
        st["last_error"] = {"ts": time.time(), "error": err}
        LOG.warning("Kalender per E-Mail (%s): %s", reason, err)
    write_json(MAIL_STATE, st)
    return ok, ("an %s gesendet (%d Termine, %d Orte)" % (", ".join(to), total, len(sections))) if ok else err


def send_reminder(cfg, tomorrow, now, sender=None):
    """tomorrow: [(place, [events])] -> one mail, grouped by location"""
    to, _ = mail_recipients(cfg)
    if not to:
        return False, "Kein Empfänger"
    lb = mailer.lb_mail(LBHOME)
    d = datetime.date.fromisoformat(tomorrow[0][1][0]["date"])
    multi = len(tomorrow) > 1 or tomorrow[0][0]["id"] != "zuhause"
    subj = "; ".join(("%s: " % p["name"] if multi else "") + ", ".join(e["name"] for e in evs) for p, evs in tomorrow)
    subject = "Morgen (%s %s): %s" % (gem2go.WEEKDAYS[d.weekday()], d.strftime("%d.%m."), subj)
    blocks = []
    for p, evs in tomorrow:
        blocks.append((place_title(p) + ":\n" if multi else "") + "\n".join("  • " + e["name"] for e in evs))
    text = "Morgen, %s, %s:\n\n%s\n\nBitte am Vorabend bereitstellen.\n\nGesendet vom LoxBerry-Plugin Abfallkalender." % (
        gem2go.WEEKDAYS[d.weekday()], d.strftime("%d.%m.%Y"), "\n\n".join(blocks))
    return (sender or mailer.send)(mailer.build(to, lb["from"] or to[0], subject, text))


def mail_auto(cfg, now=None, sender=None):
    """called every 5 minutes: automatic calendar mails and reminders"""
    m = mail_cfg(cfg)
    if m.get("auto", "off") == "off" and not m.get("reminder"):
        return None
    if sender is None and not mailer.lb_mail(LBHOME)["active"]:
        return None
    now = now or datetime.datetime.now()
    st = read_json(MAIL_STATE, {}) or {}
    day = now.strftime("%Y-%m-%d")
    if st.get("count_day") != day:
        st["count_day"], st["count"] = day, 0
    if int(st.get("count") or 0) >= MAIL_MAX_AUTO_PER_DAY:
        return None
    done = None
    # reminder for tomorrow (once per pickup day)
    if m.get("reminder") and now.hour >= int(cfg.get("reminder_hour", 18)):
        tomorrow = (now.date() + datetime.timedelta(days=1)).isoformat()
        tev = [(p, [e for e in mail_events(cfg, now.date(), p) if e["date"] == tomorrow]) for p in pickup_places(cfg)]
        tev = [(p, evs) for p, evs in tev if evs]
        if tev and tomorrow not in (st.get("reminded") or []):
            ok, err = send_reminder(cfg, tev, now, sender=sender)
            st["reminded"] = ((st.get("reminded") or []) + [tomorrow])[-20:]   # also on error: no retry storm
            st["count"] = int(st.get("count") or 0) + 1
            LOG.info("Erinnerung per E-Mail für %s: %s", tomorrow, "gesendet" if ok else err)
            done = "reminder"
    write_json(MAIL_STATE, st)
    auto = m.get("auto", "off")
    if auto != "off" and MAIL_HOURS[0] <= now.hour < MAIL_HOURS[1]:
        st = read_json(MAIL_STATE, {}) or {}
        last = float(st.get("calendar_ts") or 0)
        keys, evs = set(), []
        for p in pickup_places(cfg):
            pe = mail_events(cfg, now.date(), p)
            evs += pe
            keys |= {event_key(p, e) for e in pe}
        due = False
        if auto == "new":
            due = bool(keys - set(st.get("sent_keys") or []))
        elif auto == "weekly":
            due = time.time() - last >= 7 * 86400 - 3600
        elif auto == "monthly":
            due = st.get("calendar_month") != now.strftime("%Y-%m")
        # after an error: try again in 6 hours at the earliest
        if due and time.time() - float((st.get("last_error") or {}).get("ts") or 0) < 6 * 3600:
            due = False
        if due and evs:
            send_calendar(cfg, reason={"new": "neue Termine", "weekly": "wöchentlich", "monthly": "monatlich"}[auto], now=now, sender=sender)
            st = read_json(MAIL_STATE, {}) or {}
            st["count"] = int(st.get("count") or 0) + 1
            st["count_day"] = day
            write_json(MAIL_STATE, st)
            done = "calendar"
    return done


RESEND_UDP = 3600      # UDP has no delivery guarantee and the Miniserver forgets values on restart


def publish_udp(cfg, vals, force=False):
    if not cfg.get("udp_enabled"):
        return True, "aus"
    port = udp._port(cfg.get("udp_port"))
    host = udp.target_host(LBHOME, cfg.get("udp_ms"))
    if not port or not host:
        return False, "UDP: Miniserver oder Port fehlt"
    target = "%s:%s:%s" % (host, port, cfg.get("udp_prefix") or "")
    last = read_json(UDP_SENT, {}) or {}
    if last.get("target") != target:
        try:
            dup = udp.conflicts(udp.known_ports(LBHOME, FOLDER), port, udp.resolve(host))
            if dup:
                LOG.warning("UDP-Port %s wird bereits verwendet: %s", port, "; ".join("%s: %s" % (k["source"], k["what"]) for k in dup))
        except Exception as e:  # noqa: BLE001
            LOG.debug("Portprüfung: %s", e)
    full = force or last.get("target") != target or time.time() - float(last.get("ts") or 0) > RESEND_UDP
    old = {} if full else (last.get("values") or {})
    grams = [(k, p) for k, p in udp.datagrams(vals, cfg.get("udp_prefix")) if full or old.get(k) != vals.get(k)]
    if not grams:
        return True, "unverändert"
    ok, err = udp.send(host, port, [p for _, p in grams])
    if ok:
        write_json(UDP_SENT, {"ts": time.time() if full else last.get("ts"), "target": target, "values": vals})
        LOG.debug("UDP %s:%s: %d Werte", host, port, len(grams))
    else:
        LOG.warning(err)
    return ok, err or ("%d gesendet" % len(grams))


def udp_check(cfg, port=None, ms=None):
    port = udp._port(port if port is not None else cfg.get("udp_port"))
    ms = cfg.get("udp_ms") if ms is None else ms
    host = udp.target_host(LBHOME, ms)
    ip = udp.resolve(host) if host else ""
    known = udp.known_ports(LBHOME, FOLDER)
    return {"ok": True, "port": port, "host": host, "ip": ip,
            "conflicts": udp.conflicts(known, port, ip) if port else [],
            "loxone_input": [k for k in known if udp.own_input(k) and (not port or k["port"] == port)],
            "suggest": udp.suggest(known), "known": sorted(known, key=lambda k: (k["port"], k["source"])),
            "miniservers": udp.miniservers(LBHOME)}


def clean_intervals(src):
    iv = src.get("intervals")
    return {str(k): str(v)[:80] for k, v in (iv if isinstance(iv, dict) else {}).items() if re.fullmatch(r"[a-z0-9_]{1,30}", str(k)) and v}


def clean_source(src):
    """only known fields, validated (the UI sends what detect() found)"""
    t = src.get("type")
    label = str(src.get("label") or "")[:120]
    if t == "gem2go":
        gem2go.check_url(src.get("page_url"))
        if not (str(src.get("menuonr", "")).isdigit() and gem2go.re.fullmatch(r"\d+(,\d+)*", str(src.get("typids", "")))):
            raise ValueError("GEM2GO: Kalenderkennung fehlt")
        out = {k: str(src.get(k, "")) for k in ("page_url", "menuonr", "typids", "kind", "street_id", "hnr_id")}
        out.update(type="gem2go", label=label)
        return out
    if t == "zerowaste":
        gem2go.check_url(src.get("base"))
        if not str(src.get("address_id", "")).isdigit():
            raise ValueError("zerowaste: Adresse fehlt")
        return {"type": "zerowaste", "base": src["base"].rstrip("/"), "address_id": str(src["address_id"]), "gkz": str(src.get("gkz", "")), "label": label}
    if t == "ooeuv":
        if not uvooe.supported(src.get("gkz")):
            raise ValueError("OÖ Umweltverbände: Gemeinde nicht unterstützt")
        out = {"type": "ooeuv", "gkz": str(src["gkz"])}
        for k in ("street", "house"):
            out[k] = str(src.get(k) or "").strip()[:100]
            if not out[k]:
                raise ValueError("OÖ Umweltverbände: Adresse fehlt")
        for k in ("street_id", "house_id"):
            out[k] = str(src.get(k)) if str(src.get(k, "")).isdigit() else ""
        out["intervals"] = clean_intervals(src)
        out["label"] = label or "%s %s" % (out["street"], out["house"])
        return out
    if t == "verband":
        if str(src.get("provider")) not in verband.providers_for(src.get("gkz")):
            raise ValueError("Abfallverband passt nicht zur Gemeinde")
        path = src.get("path")
        path = {str(k)[:30]: str(v)[:150] for k, v in list((path if isinstance(path, dict) else {}).items())[:8] if v}
        return {"type": "verband", "provider": src["provider"], "provider_name": verband.name_of(src["provider"]), "gkz": str(src["gkz"]),
                "path": path, "intervals": clean_intervals(src), "label": label or verband.label_of(path)}
    if t == "ical":
        url = str(src.get("url", "")).strip()
        if url.lower().startswith("webcal://"):
            url = "https://" + url[9:]
        gem2go.check_url(url)
        return {"type": "ical", "url": url, "label": label or "iCal-Kalender"}
    raise ValueError("Unbekannte Quelle")


def centre_of(g):
    return {"lat": g["lat"], "lon": g["lon"], "label": "Ortsmitte " + g["name"], "mode": "gemeinde"}


def place_changes(cfg, g):
    """config changes for the chosen municipality of the home location; the radius search follows the pickup address"""
    out = {"gkz": g["gkz"], "gemeinde": g["name"]}
    if g["lat"] is not None and (cfg.get("gkz") != g["gkz"] or not center(cfg)):
        out["center"] = centre_of(g)
    return out


def check_point(lat, lon):
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        raise ValueError("Ungültige Koordinaten") from None
    if not (46.3 <= lat <= 49.1 and 9.4 <= lon <= 17.2):
        raise ValueError("Die Koordinaten liegen nicht in Österreich")
    return round(lat, 6), round(lon, 6)


def put_location(cfg, loc):
    """add (no id) or change a further location. The municipality of the pickups also gives the centre of the radius search
    unless coordinates are passed. -> (locations, id, municipality changed); the caller saves"""
    lst = [dict(x) for x in (cfg.get("locations") or []) if isinstance(x, dict)]
    lid = str(loc.get("id") or "")
    cur = next((x for x in lst if x.get("id") == lid), None) if lid else None
    if lid and cur is None:
        raise ValueError("Ort unbekannt")
    name = str(loc.get("name") or (cur or {}).get("name") or "").strip()[:40]
    if not name:
        raise ValueError("Bitte einen Namen angeben (z. B. Arbeit, Schule)")
    try:
        km = max(1, min(100, int(float(loc.get("radius_km") or (cur or {}).get("radius_km") or min(10, float(cfg.get("radius_km") or 10))))))
    except (TypeError, ValueError):
        raise ValueError("Ungültiger Umkreis") from None
    point = check_point(loc.get("lat"), loc.get("lon")) if loc.get("lat") not in (None, "") else None
    g = places.describe(places.by_gkz(loc.get("gkz"))) if loc.get("gkz") else None
    if loc.get("gkz") and not g:
        raise ValueError("Gemeinde unbekannt")
    if not g and point and not (cur or {}).get("gkz"):
        g = places.nearest_gemeinde(*point)
    if cur is None:
        if not g:
            raise ValueError("Bitte einen Ort aus der Liste wählen")
        if len(lst) >= MAX_LOCATIONS:
            raise ValueError("Höchstens %d weitere Orte" % MAX_LOCATIONS)
        base_id = gem2go.slugify(name)[:20] or "ort"
        lid, i = base_id, 2
        while lid == "zuhause" or any(x.get("id") == lid for x in lst):
            lid, i = "%s_%d" % (base_id, i), i + 1
        cur = {"id": lid}
        lst.append(cur)
    cur.update(name=name, radius_km=km)
    changed = bool(g and g["gkz"] != cur.get("gkz"))
    if changed:
        cur.update(gkz=g["gkz"], gemeinde=g["name"], source={})      # another municipality: the old source does not fit
    if point:
        cur.update(lat=point[0], lon=point[1], label=str(loc.get("label") or "")[:200])
    elif g and g["lat"] is not None and (changed or cur.get("lat") is None):
        c = centre_of(g)
        cur.update(lat=c["lat"], lon=c["lon"], label=c["label"])
    if cur.get("lat") is None:
        raise ValueError("Für diese Gemeinde fehlen die Koordinaten")
    return lst, lid, changed


def drop_events(lid):
    try:
        os.remove(events_path(lid))
    except OSError:
        pass


def arg(name, default=None):
    for a in sys.argv[2:]:
        if a.startswith("--%s=" % name):
            return a.split("=", 1)[1]
    return default


DISCOVER_LOCK = os.path.join(LOGDIR, "discover.running")


def discover_running():
    try:
        return time.time() - os.path.getmtime(DISCOVER_LOCK) < 600
    except OSError:
        return False


def run_discovery(cfg):
    """radius search + opening hours pages, guarded by a lock file (cron runs every 5 minutes)"""
    os.makedirs(LOGDIR, exist_ok=True)
    open(DISCOVER_LOCK, "w").close()
    try:
        errs = discover_sites(cfg)
        refresh_facilities(cfg, extra_errors=len(errs))      # search errors -> retry after 6 h as well
        return errs
    finally:
        try:
            os.remove(DISCOVER_LOCK)
        except OSError:
            pass


def discover_background():
    """radius search can take minutes when OpenStreetMap is busy: run it detached, the web UI polls"""
    if discover_running():
        return
    import subprocess
    os.makedirs(LOGDIR, exist_ok=True)
    open(DISCOVER_LOCK, "w").close()
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "discover"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, env=dict(os.environ, LBHOMEDIR=LBHOME))


def update_all(cfg, force_fetch=False, force_publish=False, reason="cron", force_hours=False, background=False):
    data = read_json(EVENTS, {}) or {}
    fetched = None
    if force_fetch or needs_refresh(cfg, data):
        fetched = refresh(cfg, reason)
        data = read_json(EVENTS, {}) or {}
    for p in pickup_places(cfg)[1:]:                      # further locations with their own pickup source
        if force_fetch or needs_refresh(cfg, read_json(p["path"], {}) or {}, place=p):
            refresh(cfg, reason, place=p)
    s = read_json(SITES, {}) or {}
    due = hours_due(cfg, read_json(FAC_LIVE, {}) or {}) <= 0
    if force_hours or due or (center(cfg) and s.get("key") != sites_key(cfg)):
        if background:
            discover_background()                           # web UI: do not block the page
        elif not discover_running():
            run_discovery(cfg)
    vals, slugs = current_values(cfg, data)
    facs = [dict(f, status=facilities.status(f, datetime.datetime.now()), hours_text=facilities.hours_to_text(f.get("hours")))
            for f in facility_list(cfg)]
    live = read_json(FAC_LIVE, {}) or {}
    s = read_json(SITES, {}) or {}
    plist = []
    for p in pickup_places(cfg, all_locations=True):
        d = read_json(p["path"], {}) or {} if p["source"] else {}
        plist.append({"id": p["id"], "name": p["name"], "gkz": p["gkz"], "gemeinde": p["gemeinde"],
                      "source": {k: p["source"].get(k, "") for k in ("type", "label", "provider_name")} if p["source"] else {},
                      "suffix": "" if p["id"] == "zuhause" else "_ort_" + p["id"],
                      "events_file": os.path.basename(p["path"]), "error": d.get("error") or "", "fetched": d.get("fetched")})
    write_json(VALUES, {"ts": time.time(), "slugs": slugs, "values": vals, "topics": mqtt_topics(cfg, vals, slugs),
                        "facilities": facs, "places": plist,
                        "hours_last": live.get("_ts"), "hours_next": time.time() + max(0, hours_due(cfg, live)),
                        "search": {"running": discover_running(), "ts": s.get("ts"), "errors": s.get("errors") or [],
                                   "current": s.get("key") == sites_key(cfg)}})
    mq = publish(cfg, vals, slugs, force=force_publish)
    if GW.selection(cfg.get("mq_subs")):
        try:
            r = gw_sync(cfg, vals, slugs)            # new places/types -> new subscriptions, changes made in the gateway -> selection
            if r["error"]:
                LOG.debug("MQTT-Gateway: %s", r["error"])
        except Exception as e:  # noqa: BLE001
            LOG.warning("MQTT-Gateway: %s", e)
    publish_udp(cfg, vals, force=force_publish)
    if reason == "cron":
        try:
            mail_auto(cfg)
        except Exception as e:  # noqa: BLE001
            LOG.warning("E-Mail: %s", e)
    return fetched, vals, mq


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "cron"
    cfg = config()
    setup_log(cfg)
    if cmd == "cron":
        update_all(cfg)
        out({"ok": True})
    elif cmd == "refresh":
        fetched, vals, mq = update_all(cfg, force_fetch=True, force_publish=True, reason="manuell", force_hours=True, background=True)
        ok, info = fetched
        out({"ok": ok, "error": "" if ok else info, "count": info if ok else 0, "mqtt": {"ok": mq[0], "info": mq[1]},
             "hours_errors": (read_json(FAC_LIVE, {}) or {}).get("_errors", 0), "values": vals})
    elif cmd == "refresh-hours":
        update_all(cfg, force_hours=True, reason="manuell", background=True)
        out({"ok": True, "background": True})          # results appear on the page when the search has finished
    elif cmd == "addresses":
        try:
            res = gem2go.load_addresses(arg("url") or (cfg.get("source") or {}).get("page_url", ""))
            out(dict(res, ok=True))
        except Exception as e:  # noqa: BLE001
            out({"ok": False, "error": str(e) or e.__class__.__name__})
    elif cmd == "search":
        out({"ok": True, "results": places.search(arg("q", ""))})
    elif cmd == "detect":
        p = place_by_id(cfg, arg("loc")) if arg("loc") else None
        g = places.describe(places.by_gkz(arg("gkz") or (p or {}).get("gkz") or cfg.get("gkz")))
        if not g:
            out({"ok": False, "error": "Gemeinde unbekannt"})
            return 1
        res = providers.detect(g)
        LOG.info("Quellensuche %s: %d Treffer, %d iCal, %d Seiten", g["name"], len(res["candidates"]), len(res["ical"]), len(res["pages"]))
        out(dict(res, ok=True, gemeinde=g))
    elif cmd == "probe-url":
        try:
            out(dict(providers.probe_url(arg("url", "")), ok=True))
        except Exception as e:  # noqa: BLE001
            out({"ok": False, "error": str(e) or e.__class__.__name__})
    elif cmd in ("uv-addresses", "uv-calendar"):
        try:
            if cmd == "uv-addresses":
                s = uvooe.Session()
                out({"ok": True, "items": s.houses(arg("street")) if arg("street") else s.streets(arg("gkz", ""))})
            else:
                out({"ok": True, "types": uvooe.preview(clean_source(dict(json.loads(arg("json", "") or "{}"), type="ooeuv")))})
        except Exception as e:  # noqa: BLE001
            out({"ok": False, "error": str(e) or e.__class__.__name__})
    elif cmd == "vb-step":
        try:
            out(dict(verband.step(clean_source(dict(json.loads(arg("json", "") or "{}"), type="verband"))), ok=True))
        except Exception as e:  # noqa: BLE001
            out({"ok": False, "error": str(e) or e.__class__.__name__})
    elif cmd == "zw-addresses":
        try:
            out({"ok": True, "items": providers.zerowaste_addresses(arg("base", ""), arg("gkz", ""), arg("parent"))})
        except Exception as e:  # noqa: BLE001
            out({"ok": False, "error": str(e) or e.__class__.__name__})
    elif cmd == "set-place":
        g = places.describe(places.by_gkz(arg("gkz", "")))
        if not g:
            out({"ok": False, "error": "Gemeinde unbekannt"})
            return 1
        changes = place_changes(cfg, g)
        if cfg.get("gkz") != g["gkz"]:
            changes["source"] = {}                    # the old source belongs to another municipality
        cfg = save_config(changes)
        update_all(cfg, reason="Gemeinde gewählt", background=True)
        out({"ok": True, "gemeinde": g})
    elif cmd == "set-source":
        try:
            src = json.loads(arg("json", "") or "{}")
            src = clean_source(src)
        except (ValueError, TypeError) as e:
            out({"ok": False, "error": str(e) or "Ungültige Quelle"})
            return 1
        try:
            evs = providers.fetch(src)               # test before saving
        except Exception as e:  # noqa: BLE001
            out({"ok": False, "error": "Termine konnten nicht gelesen werden: %s" % (str(e) or e.__class__.__name__)})
            return 1
        if not evs:
            out({"ok": False, "error": "Die Quelle liefert keine kommenden Termine"})
            return 1
        new = arg("new") == "1"
        lid = "" if new else arg("loc", "zuhause") or "zuhause"
        if lid == "zuhause":
            g = places.describe(places.by_gkz(arg("gkz"))) if arg("gkz") else None      # address panel: place and source in one step
            cfg = save_config(dict(place_changes(cfg, g) if g and g["gkz"] != cfg.get("gkz") else {}, source=src))
            fetched, vals, _ = update_all(cfg, force_fetch=True, force_publish=True, reason="Quelle gewählt", background=True)
            ok, err = bool(fetched and fetched[0]), "" if fetched and fetched[0] else (fetched or ("", ""))[1]
        else:
            try:
                lst, lid, changed = put_location(cfg, {"id": lid, "name": arg("name"), "gkz": arg("gkz")})
            except ValueError as e:
                out({"ok": False, "error": str(e)})
                return 1
            if changed:
                drop_events(lid)
            next(x for x in lst if x["id"] == lid)["source"] = src
            cfg = save_config({"locations": lst})
            p = place_by_id(cfg, lid)
            ok, info = refresh(cfg, "Quelle gewählt", place=p)
            err = "" if ok else info
            update_all(cfg, force_publish=True, reason="Quelle gewählt", background=True)
        out({"ok": ok, "loc": lid, "count": len(evs), "types": sorted({e["name"] for e in evs}), "error": err})
    elif cmd == "geocode":
        try:
            out({"ok": True, "results": places.geocode_places(arg("q", ""))})
        except Exception as e:  # noqa: BLE001
            out({"ok": False, "error": "Adresssuche (OpenStreetMap) fehlgeschlagen: %s" % e})
    elif cmd == "set-center":
        mode, lid = arg("mode", "manual"), arg("loc", "zuhause") or "zuhause"
        p = place_by_id(cfg, lid)
        if not p:
            out({"ok": False, "error": "Ort unbekannt"})
            return 1
        try:
            if mode == "gemeinde":
                g = places.describe(places.by_gkz(p["gkz"]))
                if not g or g["lat"] is None:
                    raise ValueError("Keine Gemeinde gewählt")
                c = centre_of(g)
            else:
                lat, lon = check_point(arg("lat"), arg("lon"))
                c = {"lat": lat, "lon": lon, "label": (arg("label", "") or "")[:200], "mode": "address" if mode == "address" else "manual"}
            if lid == "zuhause":
                changes = {"center": c}
            else:
                changes = {"locations": put_location(cfg, {"id": lid, "lat": c["lat"], "lon": c["lon"], "label": c["label"]})[0]}
        except ValueError as e:
            out({"ok": False, "error": str(e)})
            return 1
        cfg = save_config(changes)
        update_all(cfg, reason="Mittelpunkt", background=True)
        out({"ok": True, "center": c, "count": len(facility_list(cfg))})
    elif cmd == "mail-send":
        ok, info = send_calendar(cfg, arg("to"), reason="manuell")
        out({"ok": ok, "error": "" if ok else info, "info": info})
    elif cmd == "mail-settings":
        try:
            m = json.loads(arg("json", "") or "{}")
        except ValueError:
            m = {}
        to_text = str(m.get("to") or "")
        good, bad = mailer.parse_recipients(to_text)
        if bad:
            out({"ok": False, "error": "Ungültige E-Mail-Adresse: %s" % ", ".join(bad)})
            return 1
        auto = m.get("auto") if m.get("auto") in ("off", "new", "weekly", "monthly") else "off"
        new = {"to": ", ".join(good), "auto": auto, "reminder": bool(m.get("reminder"))}
        if (auto != "off" or new["reminder"]) and not good and not mailer.lb_mail(LBHOME)["to"]:
            out({"ok": False, "error": "Bitte einen Empfänger angeben"})
            return 1
        save_config({"mail": new})
        out({"ok": True, "mail": new})
    elif cmd == "mail-status":
        lb = mailer.lb_mail(LBHOME)
        st = read_json(MAIL_STATE, {}) or {}
        out({"ok": True, "lb_active": lb["active"], "lb_to": lb["to"], "lb_from": lb["from"], "binary": mailer.sendmail_binary() or "",
             "mail": mail_cfg(cfg), "last": st.get("last"), "last_error": st.get("last_error")})
    elif cmd == "set-location":
        try:
            loc = json.loads(arg("json", "") or "{}")
            lid = loc.get("id")
            if lid == "zuhause":
                name = str(loc.get("name") or "").strip()[:40]
                if not name:
                    raise ValueError("Bitte einen Namen angeben")
                changes = {"home_name": name, "radius_km": max(1, min(100, int(float(loc.get("radius_km") or cfg.get("radius_km") or 15))))}
            else:
                lst, lid, changed = put_location(cfg, loc)
                if changed:
                    drop_events(lid)
                changes = {"locations": lst}
        except (ValueError, TypeError) as e:
            out({"ok": False, "error": str(e) or "Ungültiger Ort"})
            return 1
        cfg = save_config(changes)
        update_all(cfg, reason="Ort", background=True)
        out({"ok": True, "id": lid})
    elif cmd == "delete-location":
        lid = arg("id", "")
        lst = [x for x in (cfg.get("locations") or []) if isinstance(x, dict) and x.get("id") != lid]
        if len(lst) == len(cfg.get("locations") or []):
            out({"ok": False, "error": "Ort unbekannt"})
            return 1
        cfg = save_config({"locations": lst})
        drop_events(lid)
        update_all(cfg, reason="Ort gelöscht", background=True)
        out({"ok": True})
    elif cmd == "set-radius":
        try:
            km = max(1, min(100, int(float(arg("km", "15")))))
        except ValueError:
            km = 15
        cfg = save_config({"radius_km": km, "use_osm": arg("osm", "1") == "1"})
        update_all(cfg, reason="Radius", background=True)
        s = read_json(SITES, {}) or {}
        out({"ok": True, "count": len(facility_list(cfg)), "errors": s.get("errors") or []})
    elif cmd == "discover":
        errs = run_discovery(cfg)
        update_all(cfg, reason="Umkreissuche")
        out({"ok": not errs, "error": "; ".join(errs), "count": len(facility_list(cfg))})
    elif cmd == "values":
        vals, slugs = current_values(cfg, read_json(EVENTS, {}) or {})
        out({"ok": True, "slugs": slugs, "values": vals})
    elif cmd in ("set-facility", "reset-facility"):
        fid = arg("id", "")
        if fid not in [f["id"] for f in facility_list(cfg)]:
            out({"ok": False, "error": "Unbekannte Einrichtung"})
            return 1
        lst = [f for f in (cfg.get("facilities") or []) if isinstance(f, dict) and f.get("id") != fid]
        if cmd == "set-facility":
            entry = {"id": fid, "enabled": arg("enabled", "1") == "1", "auto": arg("auto", "0") == "1",
                     "info": (arg("info", "") or "")[:500]}
            url = (arg("url", "") or "").strip()
            if url:
                try:
                    gem2go.check_url(url)
                except ValueError as e:
                    out({"ok": False, "error": str(e)})
                    return 1
                entry["url"] = url
                cur = next((x for x in facility_list(cfg) if x["id"] == fid), {})
                if url != cur.get("url") or cur.get("parser") not in ("asz", "gem2go", "asz_list"):
                    # own page: altstoffsammelzentrum.at detail page or a GEM2GO "Einrichtung" page of a municipality
                    entry["parser"] = "asz" if "altstoffsammelzentrum.at" in url else "gem2go"
            text = arg("hours")
            if text is not None and not entry["auto"]:
                hours = facilities.parse_hours_text(text)
                if text.strip() and not hours:
                    out({"ok": False, "error": "Öffnungszeiten nicht erkannt – Format z. B. „Mo-Fr: 08:00-12:00, 13:00-17:30“"})
                    return 1
                entry["hours"] = hours
            lst.append(entry)
        raw = read_json(CONFIG, {}) or {}
        raw["facilities"] = lst
        write_json(CONFIG, raw)
        cfg = config()
        f = next(x for x in facility_list(cfg) if x["id"] == fid)
        if f.get("auto") and f.get("parser") in ("asz", "gem2go"):
            refresh_facilities(cfg, only=fid)        # read the (maybe new) page right away
        update_all(cfg, reason="Einstellungen")
        f = next(x for x in facility_list(cfg) if x["id"] == fid)
        out({"ok": not f.get("error"), "error": f.get("error") or ""})
    elif cmd == "udp-check":
        out(udp_check(cfg, arg("port"), arg("ms")))
    elif cmd == "udp-test":
        vals, _ = current_values(cfg, read_json(EVENTS, {}) or {})
        ok, info = publish_udp(dict(cfg, udp_enabled=True), vals, force=True)
        chk = udp_check(cfg)
        out({"ok": ok, "error": "" if ok else info, "info": info, "target": "%s:%s" % (chk["ip"] or chk["host"], chk["port"]),
             "conflicts": chk["conflicts"]})
    elif cmd == "mqtt-test":
        base = (cfg.get("topic") or "abfall").strip("/")
        ok, err = mqtt_publish([(base + "/test", datetime.datetime.now().strftime("%d.%m.%Y %H:%M:%S"))])
        d = mqtt_details()
        out({"ok": ok, "error": err, "broker": "%s:%s" % (d["host"], d["port"])})
    elif cmd == "mqtt-subs":
        out(mqtt_state(cfg, explicit=False))
    elif cmd == "mqtt-subs-set":
        try:
            s = json.loads(arg("json", "") or "{}")
        except ValueError:
            s = None
        sel = GW.selection(s if isinstance(s, dict) else None)
        if sel is None:
            out({"ok": False, "error": "Ungültige Auswahl"})
            return 1
        if sel["mode"] == "pick" and not sel["keys"] and not sel["extra"]:
            out({"ok": False, "error": "Bitte mindestens einen Wert anhaken"})
            return 1
        if "extra" not in s:                              # topics added in the gateway by hand stay
            sel["extra"] = (GW.selection(cfg.get("mq_subs")) or {}).get("extra") or []
        cfg = save_config({"mq_subs": sel})
        res = mqtt_state(cfg, explicit=True)
        if not res["error"]:
            LOG.info("MQTT-Abonnements: %s", "alle Werte" if sel["mode"] == "all" else "%d Werte" % len(sel["keys"]))
        out(res)
    elif cmd == "mqtt-template":
        xml, n = mqtt_template(cfg)
        out({"ok": n > 0, "error": "" if n else "Keine abonnierten Zahlenwerte – zuerst unter MQTT abonnieren", "xml": xml, "count": n})
    elif cmd == "mqtt-clean":
        out({"ok": True, "removed": gw_clean()})
    else:
        out({"ok": False, "error": "Unbekannter Befehl: %s" % cmd})
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
