# -*- coding: utf-8 -*-
"""Subscriptions of the plugin <-> list of the MQTT gateway of the LoxBerry, in both directions (as in the Shelly Manager).

Gateway V1: config/system/mqttgateway.json  {"subscriptions": [{"id": topic, "toMS": []}]}, wildcards allowed
Gateway V2: config/system/subscriptions.json {"Subscriptions": [{"Id", "Toms", "Noncached", "resetaftersend", "Jsonexpand", "Json"}]},
            exact topics only (no wildcards) -> every value is entered on its own
Sources: sbin/mqttgateway.pl, sbin/mqtt_gateway.py and ajax-mqtt.php of the LoxBerry.

Selection in the plugin config: "mq_subs": {"mode": "all" | "pick", "keys": [value keys], "extra": [own topics without a value]}.
Three-way merge with the state of the last run ("base"): what was added on one side since then is added on the other,
what was removed on one side is removed on the other. Foreign entries and all other gateway settings stay as they are.
"""
import json
import os
import re
import shutil

BAD = re.compile(r"[#+|\s\x00-\x1f]")


class GatewayError(ValueError):
    pass


def _map(x):
    return x if isinstance(x, dict) else {}                     # PHP writes an empty list for {}


def version(general):
    v = _map(_map(general).get("Mqtt")).get("Gatewayversion")
    return 2 if str(v) == "2" else 1


def path_of(sysdir, ver):
    return os.path.realpath(os.path.join(sysdir, "subscriptions.json" if ver == 2 else "mqttgateway.json"))


def load(sysdir, ver):
    """-> (whole file, list of the entries); GatewayError when it cannot be used"""
    p = path_of(sysdir, ver)
    if ver == 2 and not os.path.exists(p) and os.path.isdir(os.path.dirname(p)):
        return {"Subscriptions": []}, []
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise GatewayError("Die Einstellungen des MQTT-Gateways sind nicht lesbar: %s" % e)
    key = "Subscriptions" if ver == 2 else "subscriptions"
    if not isinstance(data, dict) or not isinstance(data.get(key, []), list):
        raise GatewayError("Die Einstellungen des MQTT-Gateways haben ein unbekanntes Format")
    return data, data.get(key) or []


def entries(lst, ver):
    out = set()
    for e in lst:
        e = {"id": e} if isinstance(e, str) else _map(e)
        t = str(e.get("Id" if ver == 2 else "id") or "").strip()
        if not t:
            continue
        if ver == 2 and e.get("Jsonexpand"):
            out.update("%s|%s" % (t, _map(j).get("Id")) for j in e.get("Json") or [] if _map(j).get("Id"))
        else:
            out.add(t)
    return out


def change(lst, ver, add, remove):
    """new list: same order and settings, only the given plain topics added/removed"""
    out = []
    for e in lst:
        d = {"id": e} if isinstance(e, str) else _map(e)
        t = str(d.get("Id" if ver == 2 else "id") or "").strip()
        if t in remove and not (ver == 2 and d.get("Jsonexpand")):
            continue
        out.append(e)
    for t in sorted(add):
        if ver == 1:
            out.append({"id": t, "toMS": []})
        else:
            out.append({"Id": t, "Toms": [], "Noncached": False, "resetaftersend": False, "Jsonexpand": False, "Json": []})
    return out


def save(sysdir, ver, data, lst, keep=""):
    p = path_of(sysdir, ver)
    data = dict(data)
    data["Subscriptions" if ver == 2 else "subscriptions"] = lst
    st = os.stat(p) if os.path.exists(p) else None
    if st and keep and not os.path.exists(keep):
        try:
            shutil.copyfile(p, keep)                    # original before the first change
        except OSError:
            pass
    tmp = "%s.abfallkalender.tmp" % p
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=3)
    if st:
        os.chmod(tmp, st.st_mode & 0o777)
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            os.chown(tmp, st.st_uid, st.st_gid)
    os.replace(tmp, p)


# ---------------------------------------------------------------- what the plugin wants
def selection(raw):
    """normalized mq_subs; None = nothing chosen yet (the gateway is left alone)"""
    s = _map(raw)
    if s.get("mode") not in ("all", "pick"):
        return None
    keys = sorted({str(k) for k in s.get("keys") or [] if isinstance(k, str) and re.fullmatch(r"[a-z0-9_]{1,80}", k)})
    extra = sorted({str(t) for t in s.get("extra") or [] if isinstance(t, str) and t and len(t) < 300 and not BAD.search(t)})
    return {"mode": s["mode"], "keys": keys, "extra": extra}


def own(base, topic):
    """a plain topic of the plugin"""
    return topic.startswith(base + "/") and not BAD.search(topic) and len(topic) < 300


def wanted(sel, topics, ver, base):
    """topics: {value key: topic} of all current values (and of picked keys without a value right now)"""
    if sel["mode"] == "all":
        return {base + "/#"} if ver == 1 else {t for t in topics.values() if own(base, t)}
    return {topics[k] for k in sel["keys"] if k in topics and own(base, topics[k])} | {t for t in sel["extra"] if own(base, t)}


def merge(want, gw, base):
    return (want & gw) | (want - base) | (gw - base)


def adopt(sel, new, want, topics, ver, base):
    """-> selection after changes made in the gateway"""
    back = {t: k for k, t in topics.items()}
    wild = base + "/#"
    if ver == 1 and wild in new:
        return dict(sel, mode="all")
    keys = sorted({back[t] for t in new if t in back})
    extra = sorted(t for t in new if t not in back and own(base, t))
    if sel["mode"] == "all" and not (want - new):
        return dict(sel, extra=extra)                    # everything is still there, only more
    return {"mode": "pick", "keys": keys, "extra": extra}


def run(sel, topics, sysdir, ver, base, mem, explicit=False, keep=""):
    """one comparison. mem = what was remembered for this gateway version.
    -> {"topics", "mem", "subs" (changed selection or None), "added", "removed", "wide"}"""
    data, lst = load(sysdir, ver)
    allgw = entries(lst, ver)
    mem = _map(mem)
    first = "base" not in mem
    last, foreign, ignored = set(mem.get("base") or []), set(mem.get("foreign") or []), set(mem.get("ignored") or [])
    want = wanted(sel, topics, ver, base)
    wild = base + "/#"
    if first:
        foreign |= want & allgw                          # was entered by hand before: never removed by us
    if explicit:
        ignored = set()
        if wild in allgw and wild not in want:
            last.add(wild)                               # "Abonnieren" pressed: the selection counts, the wildcard goes
    elif first and wild in allgw and wild not in want:
        ignored.add(wild)                                # entered by hand before the plugin managed the list
    ignored &= allgw

    def ours(a):
        if a in last or a in want:
            return True
        if a == wild:
            return ver == 1
        return own(base, a)
    gw = {a for a in allgw if ours(a) and a not in ignored}
    new = merge(want, gw, last)
    subs = None
    if new != want:
        subs = adopt(sel, new, want, topics, ver, base)
        want2 = wanted(subs, topics, ver, base)
        new = {a for a in want2 if a in new or a == wild}
    if ver == 1 and wild in new:
        new = {wild}                                     # covers every single topic of the plugin
    add, remove = new - allgw, (gw - new) - foreign
    if add or remove:
        save(sysdir, ver, data, change(lst, ver, add, remove), keep)
    rest = (allgw | add) - remove
    wide = sorted(a for a in rest - new if a == "#" or (a.endswith("/#") and (base + "/").startswith(a[:-1])))
    return {"topics": sorted(new), "subs": subs, "added": sorted(add), "removed": sorted(remove), "wide": wide,
            "mem": {"base": sorted(new), "foreign": sorted(foreign & rest), "ignored": sorted(ignored)}}


def clean(sysdir, ver, mem):
    """uninstall: take our entries out of the gateway again -> number removed"""
    mem = _map(mem)
    mine = set(mem.get("base") or []) - set(mem.get("foreign") or [])
    data, lst = load(sysdir, ver)
    hit = mine & entries(lst, ver)
    if hit:
        save(sysdir, ver, data, change(lst, ver, (), hit))
    return len(hit)


# ---------------------------------------------------------------- how the gateway sends to the Miniserver
def gateway_info(sysdir):
    """-> {"use": udp|http|both|"", "udpport": port to the Miniserver, "udpin": UDP-In of the gateway, "ver"}"""
    def rd(name):
        try:
            with open(os.path.join(sysdir, name), encoding="utf-8") as f:
                return _map(json.load(f))
        except (OSError, ValueError):
            return {}
    gen = rd("general.json")
    main = {str(k).lower(): v for k, v in _map(rd("mqttgateway.json").get("Main")).items()}
    mq = {str(k).lower(): v for k, v in _map(gen.get("Mqtt")).items()}
    both = dict(mq, **main)

    def on(*names):
        return any(str(both.get(n, "")).lower() in ("1", "true", "on", "yes", "enabled") for n in names)
    udp, http = on("use_udp", "useudp"), on("use_http", "usehttp")

    def port(*names, default):
        for n in names:
            p = str(both.get(n) or "").strip()
            if p.isdigit() and 0 < int(p) < 65536:
                return int(p)
        return default
    return {"use": "both" if udp and http else "udp" if udp else "http" if http else "",
            "udpport": port("udpport", default=11883), "udpin": port("udpinport", default=11884), "ver": version(gen)}
