#!/usr/bin/env python3
"""Reintento ligero de la categoría housing (refugios) contra Overpass.

La consulta original con regex social_facility~"shelter" agotó el tiempo en
ambos endpoints. Aquí se usan igualdades exactas y un espejo adicional.
Solo agrega entradas nuevas a data/resources.json; no toca las existentes.
"""
import json
import os
import sys
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "data", "resources.json")
UA = {"User-Agent": "LEGACY-AMERICAN-API/0.2 (open-data catalog expansion)"}
ENDPOINTS = [
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.nchc.org.tw/api/interpreter",
]
SELECTORS = [
    'nwr["social_facility"="shelter"]',
    'nwr["social_facility"="homeless_shelter"]',
    'nwr["amenity"="homeless_shelter"]',
]


def fetch(url, data, timeout=280):
    req = urllib.request.Request(url, data=data, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def main():
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    resources = data["resources"]
    seen_keys = {((r.get("name") or "").lower(), (r.get("city") or "").lower())
                 for r in resources}
    seen_ids = {r.get("id") for r in resources}

    body = "".join(f"{s}(area.ca);" for s in SELECTORS)
    q = f'[out:json][timeout:240];area["ISO3166-2"="US-CA"]->.ca;({body});out center tags;'
    payload = urllib.parse.urlencode({"data": q}).encode()

    res = None
    last = None
    for ep in ENDPOINTS:
        try:
            print(f"Probando {ep} …", flush=True)
            res = json.loads(fetch(ep, payload))
            print(f"OK: {ep}", flush=True)
            break
        except Exception as e:  # noqa: BLE001
            last = e
            print(f"Falló {ep}: {e!r}", flush=True)
    if res is None:
        print(f"HOUSING RETRY FAILED: {last!r}")
        return 1

    # Polígonos de condados (misma fuente que el importador principal)
    polys = []
    try:
        raw = fetch("https://raw.githubusercontent.com/codeforamerica/click_that_hood/"
                    "master/public/data/california-counties.geojson", None, timeout=60)
        gj = json.loads(raw)
        for feat in gj.get("features", []):
            name = (feat.get("properties") or {}).get("name")
            geom = feat.get("geometry") or {}
            rings_list = []
            if geom.get("type") == "Polygon":
                rings_list = [geom["coordinates"]]
            elif geom.get("type") == "MultiPolygon":
                rings_list = geom["coordinates"]
            for rings in rings_list:
                if rings:
                    polys.append((name, rings[0]))
    except Exception as e:  # noqa: BLE001
        print(f"Sin polígonos de condado ({e!r}); county='California'.")

    def in_ring(lon, lat, ring):
        inside = False
        j = len(ring) - 1
        for i in range(len(ring)):
            xi, yi = ring[i][0], ring[i][1]
            xj, yj = ring[j][0], ring[j][1]
            if ((yi > lat) != (yj > lat)) and (lon < (xj - xi) * (lat - yi) / (yj - yi) + xi):
                inside = not inside
            j = i
        return inside

    def county_for(lat, lon):
        for name, ring in polys:
            xs = [p[0] for p in ring]
            ys = [p[1] for p in ring]
            if min(xs) <= lon <= max(xs) and min(ys) <= lat <= max(ys) and in_ring(lon, lat, ring):
                return name
        return "California"

    added = 0
    for el in res.get("elements", []):
        tags = el.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name:
            continue
        low = name.lower()
        if "h.o.m.e. resource" in low or "home resource center" in low:
            continue
        eid = f"osm-{el.get('type')}-{el.get('id')}"
        if eid in seen_ids:
            continue
        lat = el.get("lat")
        lon = el.get("lon")
        if lat is None and el.get("center"):
            lat = el["center"].get("lat")
            lon = el["center"].get("lon")
        street = " ".join(p for p in [tags.get("addr:housenumber"),
                                      tags.get("addr:street")] if p).strip()
        city = (tags.get("addr:city") or tags.get("addr:town")
                or tags.get("addr:village") or tags.get("addr:hamlet") or None)
        address = None
        if street:
            parts = [street]
            if city:
                parts.append(city + ", CA")
            if tags.get("addr:postcode"):
                parts.append(tags["addr:postcode"])
            address = ", ".join(parts)
        if address is None and lat is None:
            continue
        key = (name.lower(), (city or "").lower())
        if key in seen_keys:
            continue
        seen_keys.add(key)
        seen_ids.add(eid)
        services = "Refugio o alojamiento de emergencia registrado en OpenStreetMap."
        if tags.get("opening_hours"):
            services += f" Horario según OSM: {tags['opening_hours']}."
        entry = {
            "id": eid,
            "name": name,
            "category": "housing",
            "county": county_for(lat, lon) if lat is not None else "California",
            "city": city,
            "address": address,
            "phone": tags.get("phone") or tags.get("contact:phone") or None,
            "services": services,
            "source": "OpenStreetMap",
        }
        if tags.get("website") or tags.get("contact:website"):
            entry["website"] = tags.get("website") or tags.get("contact:website")
        if lat is not None:
            entry["lat"] = lat
            entry["lon"] = lon
        resources.append(entry)
        added += 1

    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DATA_FILE)
    print(f"HOUSING ADDED: {added}; TOTAL NOW: {len(resources)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
