"""Builds bin/gemeinden.json: all Austrian municipalities.

  python build_gemeinden.py <gemliste_knz.csv> <wikidata.json> <out.json>

Sources:
- Statistik Austria, Gemeindeverzeichnis (gemliste_knz.csv, CC BY 4.0):
  https://www.statistik.at/verzeichnis/reglisten/gemliste_knz.csv
- Wikidata (CC0): website (P856) and coordinates (P625) per municipality key (P964), SPARQL query in README.
Entry: {"k": gkz, "n": name, "s": status (SR = Statutarstadt/Magistrat, ST = Stadt, M = Markt, "" = Gemeinde),
        "p": [postcodes], "w": website, "c": [lat, lon]}
"""
import csv
import io
import json
import re
import sys

STATES = {"1": "Burgenland", "2": "Kärnten", "3": "Niederösterreich", "4": "Oberösterreich", "5": "Salzburg",
          "6": "Steiermark", "7": "Tirol", "8": "Vorarlberg", "9": "Wien"}


def read_csv(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    lines = text.splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("Gemeindekennziffer;"))
    rows = list(csv.reader(io.StringIO("\n".join(lines[start:])), delimiter=";"))
    out = {}
    for r in rows[1:]:
        if len(r) < 5 or not re.fullmatch(r"\d{5}", r[0].strip()):
            continue
        plz = [r[4].strip()] + [p for p in re.split(r"[\s,]+", r[5].strip() if len(r) > 5 else "") if p]
        plz = [p for p in plz if re.fullmatch(r"\d{4}", p)]
        k = r[0].strip()
        if k in out:                     # Vienna: one row per district, all with the key 90001
            out[k]["p"] = list(dict.fromkeys(out[k]["p"] + plz))
        else:
            out[k] = {"k": k, "n": r[1].strip(), "s": r[3].strip(), "p": list(dict.fromkeys(plz))}
    for g in out.values():
        g["p"].sort()
    return list(out.values())


def read_wikidata(path):
    data = json.load(open(path, encoding="utf-8-sig"))
    best = {}
    for b in data["results"]["bindings"]:
        k = b["gkz"]["value"]
        e = best.setdefault(k, {"w": "", "c": None})
        web = b.get("web", {}).get("value", "")
        if web and (not e["w"] or (web.startswith("https") and not e["w"].startswith("https"))):
            e["w"] = web
        m = re.match(r"Point\(([-\d.]+) ([-\d.]+)\)", b.get("coord", {}).get("value", ""))
        if m and not e["c"]:
            e["c"] = [round(float(m.group(2)), 5), round(float(m.group(1)), 5)]
    return best


def main():
    gem = read_csv(sys.argv[1])
    wd = read_wikidata(sys.argv[2])
    for g in gem:
        x = wd.get(g["k"]) or {}
        g["w"] = x.get("w", "")
        g["c"] = x.get("c")
    gem.sort(key=lambda g: g["k"])
    with open(sys.argv[3], "w", encoding="utf-8") as f:
        json.dump({"source": "Statistik Austria Gemeindeverzeichnis (CC BY 4.0), Wikidata (CC0)", "gemeinden": gem},
                  f, ensure_ascii=False, separators=(",", ":"))
    print("%d Gemeinden, %d mit Website, %d mit Koordinaten, %d Statutarstädte" % (
        len(gem), sum(1 for g in gem if g["w"]), sum(1 for g in gem if g["c"]), sum(1 for g in gem if g["s"] == "SR")))


if __name__ == "__main__":
    main()
