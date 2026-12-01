#!/usr/bin/env python3
"""
Importador de datos abiertos para el directorio LEGACY AMERICAN.

Amplía data/resources.json con entradas REALES de fuentes públicas:
  - OpenStreetMap (Overpass API): lugares de California.
  - Data.CA.gov (CKAN package_search): datasets del gobierno de California.
  - Data.gov vía proxy CKAN de GSA (api.gsa.gov): intento ligero; si falla, se anota.

Reglas: ninguna dirección/teléfono inventado; cada entrada lleva "source";
se conserva intactas las entradas curadas existentes (van primero);
se excluye permanentemente "H.O.M.E. Resource Center".
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "data", "resources.json")
UA = {"User-Agent": "LEGACY-AMERICAN-API/0.2 (open-data catalog expansion)"}
BANNED_SUBSTRINGS = ["h.o.m.e. resource", "home resource center"]

LOG = []


def log(msg):
    print(msg, flush=True)
    LOG.append(msg)


def is_banned(name):
    n = (name or "").lower()
    return any(b in n for b in BANNED_SUBSTRINGS)


def fetch(url, data=None, timeout=240, retries=2):
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            log(f"    fetch intento {attempt + 1} falló: {e!r}")
            time.sleep(5 * (attempt + 1))
    raise last


# ------------------------------------------------------------------ geo
def load_county_polygons():
    """Fronteras de condados de CA (click_that_hood / datos del Censo de EE. UU.)."""
    url = ("https://raw.githubusercontent.com/codeforamerica/click_that_hood/"
           "master/public/data/california-counties.geojson")
    try:
        raw = fetch(url, timeout=60, retries=1)
        gj = json.loads(raw)
    except Exception as e:  # noqa: BLE001
        log(f"Condados: no se pudo descargar el GeoJSON ({e!r}); county='California'.")
        return []
    polys = []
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
                polys.append((name, rings[0]))  # anillo exterior
    log(f"Condados: {len(polys)} polígonos cargados.")
    return polys


def point_in_ring(lon, lat, ring):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / (yj - yi) + xi
        ):
            inside = not inside
        j = i
    return inside


def county_for(lat, lon, polys):
    for name, ring in polys:
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        if min(xs) <= lon <= max(xs) and min(ys) <= lat <= max(ys):
            if point_in_ring(lon, lat, ring):
                return name
    return "California"


# ------------------------------------------------------------------ OSM
OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.osm.ch/api/interpreter",
]

OSM_QUERIES = [
    ("food", [
        'nwr["amenity"="food_bank"]',
        'nwr["social_facility"="food_bank"]',
        'nwr["amenity"="soup_kitchen"]',
        'nwr["social_facility"="soup_kitchen"]',
        'nwr["amenity"="place_of_worship"]["food_bank"="yes"]',
    ]),
    ("housing", [
        'nwr["social_facility"~"shelter"]',
        'nwr["amenity"="shelter"]',
    ]),
    ("health", [
        'nwr["amenity"~"^(hospital|clinic|doctors|dentist)$"]',
        'nwr["healthcare"~"^(hospital|clinic|centre|doctor|dentist)$"]',
    ]),
    ("pharmacy", [
        'nwr["amenity"="pharmacy"]',
    ]),
    ("library", [
        'nwr["amenity"="library"]',
    ]),
    ("community_center", [
        'nwr["amenity"="community_centre"]',
        'nwr["amenity"="social_centre"]',
        'nwr["amenity"="social_facility"]',
    ]),
    ("clothing", [
        'nwr["shop"="charity"]',
    ]),
    ("legal_aid", [
        'nwr["office"="lawyer"]["name"~"legal aid",i]',
        'nwr["legal_aid"="yes"]',
    ]),
    ("victim_support", [
        'nwr["social_facility"~"victim|abuse"]',
    ]),
]

OSM_SERVICES = {
    "food": "Banco o distribución de comida registrado en OpenStreetMap.",
    "housing": "Refugio o alojamiento de emergencia registrado en OpenStreetMap.",
    "health": "Clínica, hospital o servicio de salud registrado en OpenStreetMap.",
    "pharmacy": "Farmacia registrada en OpenStreetMap.",
    "library": "Biblioteca pública registrada en OpenStreetMap.",
    "community_center": "Centro comunitario o instalación social registrada en OpenStreetMap.",
    "clothing": "Tienda de beneficencia (ropa y artículos de segunda mano) registrada en OpenStreetMap.",
    "legal_aid": "Ayuda legal registrada en OpenStreetMap.",
    "victim_support": "Apoyo a víctimas registrado en OpenStreetMap.",
}


def overpass(query_body):
    q = f'[out:json][timeout:240];area["ISO3166-2"="US-CA"]->.ca;({query_body});out center tags;'
    data = urllib.parse.urlencode({"data": q}).encode()
    last = None
    for ep in OVERPASS_ENDPOINTS:
        try:
            raw = fetch(ep, data=data, timeout=300, retries=1)
            return json.loads(raw)
        except Exception as e:  # noqa: BLE001
            last = e
            log(f"    Overpass endpoint {ep} falló: {e!r}")
    raise last


def osm_address(tags):
    street = " ".join(
        p for p in [tags.get("addr:housenumber"), tags.get("addr:street")] if p
    ).strip()
    city = tags.get("addr:city") or tags.get("addr:town") or tags.get("addr:village")
    parts = []
    if street:
        parts.append(street)
    if city:
        parts.append(city + ", CA")
    if tags.get("addr:postcode"):
        parts.append(tags["addr:postcode"])
    return ", ".join(parts) if street else None


def import_osm(polys, seen_keys, seen_osm):
    out = []
    per_cat = {}
    for category, selectors in OSM_QUERIES:
        body = "".join(f"{s}(area.ca);" for s in selectors)
        log(f"OSM categoría {category}: consultando Overpass…")
        try:
            res = overpass(body)
        except Exception as e:  # noqa: BLE001
            log(f"OSM categoría {category}: FALLÓ ({e!r}); se omite.")
            per_cat[category] = 0
            continue
        elements = res.get("elements", [])
        added = 0
        for el in elements:
            tags = el.get("tags") or {}
            name = (tags.get("name") or "").strip()
            if not name or is_banned(name):
                continue
            osm_key = (el.get("type"), el.get("id"))
            if osm_key in seen_osm:
                continue
            lat = el.get("lat")
            lon = el.get("lon")
            if lat is None and el.get("center"):
                lat = el["center"].get("lat")
                lon = el["center"].get("lon")
            address = osm_address(tags)
            if address is None and lat is None:
                continue
            city = (tags.get("addr:city") or tags.get("addr:town")
                    or tags.get("addr:village") or tags.get("addr:hamlet") or None)
            county = county_for(lat, lon, polys) if lat is not None else "California"
            dedupe_key = (name.lower(), (city or "").lower())
            if dedupe_key in seen_keys:
                continue
            seen_osm.add(osm_key)
            seen_keys.add(dedupe_key)
            services = OSM_SERVICES[category]
            if tags.get("opening_hours"):
                services += f" Horario según OSM: {tags['opening_hours']}."
            entry = {
                "id": f"osm-{el.get('type')}-{el.get('id')}",
                "name": name,
                "category": category,
                "county": county,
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
            out.append(entry)
            added += 1
        per_cat[category] = added
        log(f"OSM categoría {category}: {added} entradas nuevas (elementos: {len(elements)}).")
    return out, per_cat


# ------------------------------------------------------------------ CKAN datasets
TOPICS = [
    ("health", "health"),
    ("housing", "housing"),
    ("food", "food"),
    ("employment", "employment"),
    ("education", "education"),
    ("transportation", "transportation"),
    ("environment", "environment"),
    ("public_safety", "public safety"),
    ("benefits", "benefits"),
    ("water", "water"),
]
TOPIC_CAP = 400


def ckan_search(base, q, rows, start):
    params = urllib.parse.urlencode({"q": q, "rows": rows, "start": start})
    raw = fetch(f"{base}?{params}", timeout=120, retries=1)
    return json.loads(raw)


def import_dataca(seen_keys):
    base = "https://publish.data.ca.gov/api/3/action/package_search"
    out = []
    per_topic = {}
    for topic, q in TOPICS:
        added = 0
        start = 0
        try:
            while added < TOPIC_CAP:
                res = ckan_search(base, q, 200, start)
                result = res.get("result") or {}
                results = result.get("results") or []
                if not results:
                    break
                for pkg in results:
                    if added >= TOPIC_CAP:
                        break
                    title = (pkg.get("title") or "").strip()
                    slug = (pkg.get("name") or "").strip()
                    if not title or not slug or is_banned(title):
                        continue
                    dedupe_key = (title.lower(), "")
                    if dedupe_key in seen_keys:
                        continue
                    seen_keys.add(dedupe_key)
                    org = ((pkg.get("organization") or {}).get("title") or "").strip()
                    notes = re.sub(r"\s+", " ", (pkg.get("notes") or "")).strip()
                    services = f"Dataset público del gobierno de California (tema: {topic})."
                    if org:
                        services += f" Organización: {org}."
                    if notes:
                        services += " " + notes[:280]
                    out.append({
                        "id": f"dca-{slug}",
                        "name": title,
                        "category": "dataset",
                        "topic": topic,
                        "county": "Statewide",
                        "city": None,
                        "address": None,
                        "phone": None,
                        "services": services,
                        "source": "Data.CA.gov",
                        "website": f"https://data.ca.gov/dataset/{slug}",
                    })
                    added += 1
                start += len(results)
                if start >= (result.get("count") or 0):
                    break
        except Exception as e:  # noqa: BLE001
            log(f"Data.CA.gov tema {topic}: FALLÓ ({e!r}); se detiene ese tema.")
        per_topic[topic] = added
        log(f"Data.CA.gov tema {topic}: {added} datasets nuevos.")
    return out, per_topic


def import_datagov(seen_keys):
    """Intento ligero contra el proxy CKAN de Data.gov (api.gsa.gov, DEMO_KEY)."""
    base = "https://api.gsa.gov/technology/datagov/v3/action/package_search"
    out = []
    try:
        params = urllib.parse.urlencode(
            {"api_key": "DEMO_KEY", "q": "health", "rows": 100, "start": 0})
        raw = fetch(f"{base}?{params}", timeout=60, retries=0)
        res = json.loads(raw)
        results = (res.get("result") or {}).get("results") or []
    except Exception as e:  # noqa: BLE001
        log(f"Data.gov (proxy GSA): FALLÓ ({e!r}); se omite esta fuente.")
        return out, 0
    added = 0
    for pkg in results:
        title = (pkg.get("title") or "").strip()
        slug = (pkg.get("name") or "").strip()
        if not title or not slug or is_banned(title):
            continue
        dedupe_key = (title.lower(), "")
        if dedupe_key in seen_keys:
            continue
        seen_keys.add(dedupe_key)
        org = ((pkg.get("organization") or {}).get("title") or "").strip()
        notes = re.sub(r"\s+", " ", (pkg.get("notes") or "")).strip()
        services = "Dataset público del gobierno federal de EE. UU. (tema: health)."
        if org:
            services += f" Organización: {org}."
        if notes:
            services += " " + notes[:280]
        out.append({
            "id": f"dgov-{slug}",
            "name": title,
            "category": "dataset",
            "topic": "health",
            "county": "Federal",
            "city": None,
            "address": None,
            "phone": None,
            "services": services,
            "source": "Data.gov",
            "website": f"https://catalog.data.gov/dataset/{slug}",
        })
        added += 1
    log(f"Data.gov (proxy GSA): {added} datasets nuevos.")
    return out, added


# ------------------------------------------------------------------ main
def main():
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    original = data["resources"]
    before = len(original)
    log(f"Entradas curadas existentes: {before}")

    seen_keys = set()
    for r in original:
        seen_keys.add(((r.get("name") or "").lower(), (r.get("city") or "").lower()))

    polys = load_county_polygons()
    seen_osm = set()
    osm_entries, osm_per_cat = import_osm(polys, seen_keys, seen_osm)
    dca_entries, dca_per_topic = import_dataca(seen_keys)
    dgov_entries, dgov_n = import_datagov(seen_keys)

    imported = osm_entries + dca_entries + dgov_entries
    banned = [e for e in imported if is_banned(e["name"])]
    if banned:
        log(f"ADVERTENCIA: {len(banned)} entradas prohibidas detectadas; se eliminan.")
        imported = [e for e in imported if not is_banned(e["name"])]

    data["resources"] = original + imported
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DATA_FILE)

    total = len(data["resources"])
    log(f"TOTAL FINAL: {total} (antes {before}, importadas {len(imported)})")
    summary = {
        "before": before,
        "after": total,
        "osm_per_category": osm_per_cat,
        "dataca_per_topic": dca_per_topic,
        "datagov": dgov_n,
        "log": LOG,
    }
    with open(os.path.join(BASE_DIR, "import_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(main())
