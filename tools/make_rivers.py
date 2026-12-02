"""Make tools/rivers.json: rivers, big dams, major roads and a few places around
Irene, from OpenStreetMap.

Usage: python tools/make_rivers.py     (one-off; needs internet. Re-run only to
       refresh the map data, then check the river image before committing.)

Data © OpenStreetMap contributors, ODbL 1.0 (openstreetmap.org/copyright): the
image and the page footer credit it. OSM draws a waterway in the direction it
flows, so the point order in rivers.json is upstream -> downstream.
"""
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))
import radar as R  # noqa: E402

BBOX = "-26.42,27.62,-25.38,28.79"  # the Irene 50 km image, with a margin
DAMS = ["way(4279267)", "way(6247981)", "way(8400999)", "relation(1853839)",
        "relation(7164460)", "relation(10672567)"]  # Roodeplaat, Roodekopjes, Bon Accord,
#                                                   Hartbeespoort, Bronkhorstspruit, Rietvlei
SHORT = {"Krokodilrivier": "Crocodile", "Crocodile River": "Crocodile", "Hennopsrivier": "Hennops",
         "Hennops river": "Hennops", "Pienaarsrivier": "Pienaars", "Pienaars River": "Pienaars",
         "Apiesrivier": "Apies", "Jukskei River": "Jukskei", "Klein Juskskei River": "Klein Jukskei",
         "Soutpanspruit River": "Soutpanspruit", "Tolwane River": "Tolwane", "Sesmyl": "Sesmylspruit",
         "Diepsloot River": "Diepsloot", "Moretele River": "Moretele", "Kaal Spruit": "Kaalspruit",
         "Elandsrivier": "Elands", "Rietvlei Dam": ""}
# major roads drawn too (owner, 2026-12-02: "add major roads ... N14, N1"), by route number
ROADS = ["N1", "N3", "N4", "N12", "N14", "N17", "R21", "M1"]
# places to mark (owner, same day: "PTA, JHB, Centurion, Lanseria, Sunninghill")
PLACES = {"Pretoria": "Pretoria", "Johannesburg": "Johannesburg", "Centurion": "Centurion",
          "Sunninghill": "Sunninghill", "Lanseria International Airport": "Lanseria"}
OUT = os.path.join(os.path.dirname(__file__), "rivers.json")


SERVERS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
           "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]


def overpass(q):
    data = urllib.parse.urlencode({"data": q}).encode()
    for wait in (0, 30, 90):  # Overpass sends 502/429 when busy: try the mirrors, then wait
        time.sleep(wait)
        for url in SERVERS:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": "GP-weather map data (one-off)"})
            try:
                with urllib.request.urlopen(req, timeout=180) as r:
                    return json.load(r)["elements"]
            except (urllib.error.URLError, OSError, ValueError) as e:
                print("%s: %s" % (url.split("/")[2], e))
    raise SystemExit("Overpass unavailable, try later")


def simplify(pts, tol_km=0.05):
    """Douglas-Peucker in km around Irene"""
    if len(pts) < 3:
        return pts
    x, y = R.aeqd_fwd(-25.9, 28.2, [p[0] for p in pts], [p[1] for p in pts])
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        dx, dy = x[b] - x[a], y[b] - y[a]
        n = math.hypot(dx, dy)
        best, bi = 0, None
        for i in range(a + 1, b):
            # a closed ring starts where it ends: there, go by distance from that point
            d = abs(dy * (x[i] - x[a]) - dx * (y[i] - y[a])) / n if n else math.hypot(x[i] - x[a], y[i] - y[a])
            if d > best:
                best, bi = d, i
        if bi is not None and best > tol_km:
            keep[bi] = True
            stack += [(a, bi), (bi, b)]
    return [p for p, k in zip(pts, keep) if k]


def rings(ways):
    """join a multipolygon's outer ways end to end into closed rings"""
    left = [list(w) for w in ways]
    out = []
    while left:
        ring = left.pop(0)
        grown = True
        while ring[0] != ring[-1] and grown:
            grown = False
            for i, w in enumerate(left):
                if w[0] == ring[-1]:
                    ring += w[1:]
                elif w[-1] == ring[-1]:
                    ring += w[::-1][1:]
                else:
                    continue
                left.pop(i)
                grown = True
                break
        out.append(ring)
    return out


def main():
    rivers = []
    for e in overpass('[out:json][timeout:120];way["waterway"="river"](%s);out tags geom;' % BBOX):
        name = e.get("tags", {}).get("name", "")
        name = SHORT.get(name, name)
        pts = [(round(g["lat"], 5), round(g["lon"], 5)) for g in e["geometry"]]
        rivers.append({"n": name, "p": [list(p) for p in simplify(pts)]})
    dams = []
    for e in overpass('[out:json][timeout:120];(%s;);out geom;' % ";".join(DAMS)):
        name = e["tags"]["name"]
        if e["type"] == "way":
            parts = [[(round(g["lat"], 5), round(g["lon"], 5)) for g in e["geometry"]]]
        else:
            parts = rings([[(round(g["lat"], 5), round(g["lon"], 5)) for g in m["geometry"]]
                           for m in e["members"] if m["type"] == "way" and m.get("role") == "outer"])
        for ring in parts:
            dams.append({"n": name, "p": [list(p) for p in simplify(ring, 0.03)]})
    roads = []
    for e in overpass('[out:json][timeout:120];way["highway"~"^(motorway|trunk)$"]["ref"](%s);out tags geom;' % BBOX):
        refs = [r.strip() for r in e["tags"]["ref"].split(";")]
        ref = next((r for r in ROADS if r in refs), None)
        if ref:
            pts = [(round(g["lat"], 5), round(g["lon"], 5)) for g in e["geometry"]]
            roads.append({"n": ref, "p": [list(p) for p in simplify(pts)]})
    places = []
    names = "|".join(PLACES)
    for e in overpass('[out:json][timeout:120];(node["place"]["name"~"^(%s)$"](%s);'
                      'nwr["aeroway"="aerodrome"]["name"~"^(%s)$"](%s););out center tags;' % (names, BBOX, names, BBOX)):
        c = e.get("center", e)
        n = PLACES[e["tags"]["name"]]
        if n not in [p["n"] for p in places]:
            places.append({"n": n, "p": [round(c["lat"], 5), round(c["lon"], 5)]})
    missing = set(PLACES.values()) - {p["n"] for p in places}
    if missing:
        raise SystemExit("not found in OSM: %s" % ", ".join(sorted(missing)))
    with open(OUT, "w") as fh:
        json.dump({"source": "© OpenStreetMap contributors, ODbL 1.0", "rivers": rivers, "dams": dams,
                   "roads": roads, "places": places}, fh, separators=(",", ":"))
    print("%d river ways, %d dam rings, %d road ways, %d places -> %s (%d KB)" % (
        len(rivers), len(dams), len(roads), len(places), OUT, os.path.getsize(OUT) // 1024))


if __name__ == "__main__":
    main()
