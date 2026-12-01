#!/usr/bin/env python3
"""
Expansión NACIONAL de la LEGACY AMERICAN API — recursos ÚNICOS que se venden.

Orden del propietario (2026-11-30): «De recursos únicos que en verdad se
vendan». Reglas de esta corrida:
  - ÚNICOS: deduplicación estricta por nombre + dirección (o coordenadas);
    también por id de OSM. Nada de relleno repetido.
  - VENDIBLES: solo lugares reales de las categorías que una IA que atiende
    personas pagaría por consultar (comida, vivienda/refugios, salud,
    farmacias, ayuda legal, apoyo a víctimas, empleo, bibliotecas, centros
    comunitarios, ropa/beneficencia), con teléfono/dirección/horarios cuando
    la fuente los trae.
  - Se DESCARTAN las fichas de datasets (Data.CA.gov/Data.gov): no son
    recursos consultables (sin teléfono, dirección ni ubicación).
  - Los 44 curados del propietario van primero e intactos.
  - Cada entrada lleva su fuente; ningún dato inventado.
"""
import glob
import json
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import import_open_data as iod  # fetch, is_banned, OSM_SERVICES, log

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
CACHE_DIR = os.path.expanduser("~/workspace/api-legacy-american-cache/osm_us")
os.makedirs(CACHE_DIR, exist_ok=True)
LOG = iod.LOG
log = iod.log

CURATED_SOURCES = {
    "recursos-hollister.md", "recursos-watsonville.md",
    "recursos-oficinas-amplio.md", "comida-gratis-nuevo.md",
    "Búsqueda local verificada, 2026-11-30",
    "Verificación del propietario, 2026-11-30",
    "Respuesta directa del centro al propietario, 2026-11-30",
}
PART_LIMIT = 1_950_000  # bytes por parte (~2 MB)

STATES = ["AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA",
          "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA",
          "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY",
          "NC", "ND", "OH", "OK", "OR", "PA", "PR", "RI", "SC", "SD", "TN",
          "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY"]
FIPS_STATE = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO",
    "09": "CT", "10": "DE", "11": "DC", "12": "FL", "13": "GA", "15": "HI",
    "16": "ID", "17": "IL", "18": "IN", "19": "IA", "20": "KS", "21": "KY",
    "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN",
    "28": "MS", "29": "MO", "30": "MT", "31": "NE", "32": "NV", "33": "NH",
    "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND", "39": "OH",
    "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD",
    "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA",
    "54": "WV", "55": "WI", "56": "WY", "72": "PR",
}

# (clave_caché, categoría, selectores) en orden de prioridad comercial.
QUERIES = [
    ("food", "food", [
        'nwr["amenity"="food_bank"]',
        'nwr["social_facility"="food_bank"]',
        'nwr["amenity"="soup_kitchen"]',
        'nwr["social_facility"="soup_kitchen"]',
        'nwr["amenity"="place_of_worship"]["food_bank"="yes"]',
    ]),
    ("housing", "housing", [
        'nwr["social_facility"~"shelter"]',
        'nwr["amenity"="shelter"]',
    ]),
    ("health_hospital", "health", [
        'nwr["amenity"="hospital"]',
        'nwr["healthcare"="hospital"]',
    ]),
    ("health_clinic", "health", [
        'nwr["amenity"~"^(clinic|doctors|dentist)$"]',
        'nwr["healthcare"~"^(clinic|centre|doctor|dentist)$"]',
    ]),
    ("pharmacy", "pharmacy", [
        'nwr["amenity"="pharmacy"]',
    ]),
    ("legal_aid", "legal_aid", [
        'nwr["office"="lawyer"]["name"~"legal aid",i]',
        'nwr["legal_aid"="yes"]',
    ]),
    ("victim_support", "victim_support", [
        'nwr["social_facility"~"victim|abuse"]',
    ]),
    ("employment", "employment", [
        'nwr["office"="employment_agency"]',
        'nwr["amenity"="job_centre"]',
    ]),
    ("library", "library", [
        'nwr["amenity"="library"]',
    ]),
    ("community_center", "community_center", [
        'nwr["amenity"="community_centre"]',
        'nwr["amenity"="social_centre"]',
        'nwr["amenity"="social_facility"]',
    ]),
    ("clothing", "clothing", [
        'nwr["shop"="charity"]',
    ]),
]
OSM_SERVICES = dict(iod.OSM_SERVICES)
OSM_SERVICES["employment"] = "Empleo: agencia o centro de empleo registrado en OpenStreetMap."


def norm(s):
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def strict_key(name, address, lat, lon, city, state):
    n = norm(name)
    if address:
        return (n, norm(address))
    if lat is not None and lon is not None:
        return (n, f"{lat:.4f},{lon:.4f}")
    return (n, norm(city), norm(state))


# ------------------------------------------------------------- condados EE. UU.
def load_us_counties():
    url = ("https://raw.githubusercontent.com/plotly/datasets/master/"
           "geojson-counties-fips.json")
    cache = os.path.join(CACHE_DIR, "us-counties.geojson")
    if os.path.exists(cache):
        raw = open(cache, "rb").read()
    else:
        raw = iod.fetch(url, timeout=120, retries=2)
        open(cache, "wb").write(raw)
    gj = json.loads(raw)
    cells = {}
    for feat in gj.get("features", []):
        props = feat.get("properties") or {}
        name = props.get("NAME")
        geoid = props.get("GEO_ID", "")
        fips = geoid[-5:-3] if len(geoid) >= 5 else ""
        state = FIPS_STATE.get(fips)
        geom = feat.get("geometry") or {}
        polys = []
        if geom.get("type") == "Polygon":
            polys = [geom["coordinates"]]
        elif geom.get("type") == "MultiPolygon":
            polys = geom["coordinates"]
        for rings in polys:
            if not rings:
                continue
            ring = rings[0]
            xs = [p[0] for p in ring]
            ys = [p[1] for p in ring]
            rec = (name, state, ring, min(xs), max(xs), min(ys), max(ys))
            for cx in range(int(min(xs) // 2), int(max(xs) // 2) + 1):
                for cy in range(int(min(ys) // 2), int(max(ys) // 2) + 1):
                    cells.setdefault((cx, cy), []).append(rec)
    log(f"Condados EE. UU.: celdas={len(cells)}")
    return cells


def county_state_for(lat, lon, cells):
    cands = cells.get((int(lon // 2), int(lat // 2)), [])
    for name, state, ring, x0, x1, y0, y1 in cands:
        if x0 <= lon <= x1 and y0 <= lat <= y1:
            if iod.point_in_ring(lon, lat, ring):
                return name, state
    return None, None


# ------------------------------------------------------------------ Overpass
def get_elements(cache_key, selectors):
    cache = os.path.join(CACHE_DIR, cache_key + ".json")
    if os.path.exists(cache):
        els = json.load(open(cache))
        log(f"OSM {cache_key}: {len(els)} elementos (caché).")
        return els
    log(f"OSM {cache_key}: consultando Overpass (EE. UU.)…")
    els = overpass_us_area(selectors, cache_key)
    json.dump(els, open(cache, "w"))
    log(f"OSM {cache_key}: {len(els)} elementos.")
    return els


def overpass_us_area(selectors, cache_key="misc"):
    body = "".join(f"{s}(area.us);" for s in selectors)
    q = ('[out:json][timeout:240];area["ISO3166-1"="US"]->.us;'
         f"({body});out center tags;")
    data = urllib.parse.urlencode({"data": q}).encode()
    last = None
    for ep in iod.OVERPASS_ENDPOINTS:
        try:
            raw = iod.fetch(ep, data=data, timeout=280, retries=0)
            els = json.loads(raw).get("elements", [])
            if els:
                return els
            # Un 200 vacío para todo EE. UU. es sospechoso (p. ej. la
            # instancia suiza no resuelve el área US): probar el siguiente.
            log(f"    Overpass {ep}: 0 elementos (sospechoso); siguiente…")
        except Exception as e:  # noqa: BLE001
            last = e
            log(f"    Overpass {ep} falló: {e!r}")
    # Fallback: estado por estado, con caché por estado (reanudable).
    log("    Fallback: consulta por estados…")
    sdir = os.path.join(CACHE_DIR, cache_key + "_states")
    os.makedirs(sdir, exist_ok=True)
    out = []
    for st in STATES:
        scache = os.path.join(sdir, st + ".json")
        if os.path.exists(scache):
            out.extend(json.load(open(scache)))
            continue
        body = "".join(f"{s}(area.a);" for s in selectors)
        q = (f'[out:json][timeout:180];area["ISO3166-2"="US-{st}"]->.a;'
             f"({body});out center tags;")
        data = urllib.parse.urlencode({"data": q}).encode()
        done = False
        saw_empty = False
        for ep in iod.OVERPASS_ENDPOINTS:
            try:
                raw = iod.fetch(ep, data=data, timeout=210, retries=0)
                els = json.loads(raw).get("elements", [])
                if not els:
                    saw_empty = True
                    continue  # vacío sospechoso: probar otro endpoint
                json.dump(els, open(scache, "w"))
                out.extend(els)
                done = True
                break
            except Exception as e:  # noqa: BLE001
                last = e
        if not done and saw_empty:
            # Todos los endpoints que respondieron dijeron 0: se acepta
            # como vacío genuino del estado para esta categoría.
            json.dump([], open(scache, "w"))
            done = True
            log(f"    Estado {st}: 0 elementos (confirmado).")
        if not done:
            log(f"    Estado {st} FALLÓ: {last!r}")
        time.sleep(1)
    return out


def build_entry(el, category, cells):
    tags = el.get("tags") or {}
    name = (tags.get("name") or "").strip()
    if not name or iod.is_banned(name):
        return None
    lat = el.get("lat")
    lon = el.get("lon")
    if lat is None and el.get("center"):
        lat = el["center"].get("lat")
        lon = el["center"].get("lon")
    street = " ".join(p for p in [tags.get("addr:housenumber"),
                                  tags.get("addr:street")] if p).strip()
    city = (tags.get("addr:city") or tags.get("addr:town")
            or tags.get("addr:village") or tags.get("addr:hamlet") or None)
    state = tags.get("addr:state") or None
    if state and len(state) > 2:
        state = None  # nombre largo inconsistente; se resuelve por condado
    county = None
    if lat is not None:
        county, st2 = county_state_for(lat, lon, cells)
        if state is None:
            state = st2
    parts = []
    if street:
        parts.append(street)
    if city:
        parts.append(city + (f", {state}" if state else ""))
    if tags.get("addr:postcode"):
        parts.append(tags["addr:postcode"])
    address = ", ".join(parts) if street else None
    if address is None and lat is None:
        return None  # sin dirección ni ubicación: no vendible
    services = OSM_SERVICES[category]
    if tags.get("opening_hours"):
        services += f" Horario según OSM: {tags['opening_hours']}."
    entry = {
        "id": f"osm-{el.get('type')}-{el.get('id')}",
        "name": name,
        "category": category,
        "county": county or (f"{state}" if state else "United States"),
        "city": city,
        "state": state,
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
    return entry


# ---------------------------------------------------------------------- main
def main():
    # ---- base existente
    paths = [os.path.join(DATA_DIR, "resources.json")] + sorted(
        glob.glob(os.path.join(DATA_DIR, "resources-*.json")),
        key=lambda p: int(re.search(r"-(\d+)\.json$", p).group(1)))
    meta = None
    existing = []
    for p in paths:
        d = json.load(open(p, encoding="utf-8"))
        if meta is None:
            meta = {k: v for k, v in d.items() if k != "resources"}
        existing.extend(d["resources"])
    log(f"Entradas existentes: {len(existing)}")

    curated, kept, dropped_datasets, dropped_dups = [], [], 0, 0
    seen_keys = set()
    seen_ids = set()
    for r in existing:
        if r.get("source") in CURATED_SOURCES:
            curated.append(r)
            seen_keys.add(strict_key(r.get("name"), r.get("address"),
                                     r.get("lat"), r.get("lon"),
                                     r.get("city"), r.get("state")))
            continue
        if r.get("category") == "dataset":
            dropped_datasets += 1
            continue
        k = strict_key(r.get("name"), r.get("address"), r.get("lat"),
                       r.get("lon"), r.get("city"), r.get("state"))
        if k in seen_keys or (r.get("id") and r["id"] in seen_ids):
            dropped_dups += 1
            continue
        seen_keys.add(k)
        if r.get("id"):
            seen_ids.add(r["id"])
        kept.append(r)
    log(f"Curados: {len(curated)} | OSM previos conservados: {len(kept)} | "
        f"datasets descartados: {dropped_datasets} | duplicados fuera: {dropped_dups}")

    cells = load_us_counties()

    new_entries = []
    per_cat = {}
    for cache_key, category, selectors in QUERIES:
        els = get_elements(cache_key, selectors)
        added = 0
        for el in els:
            oid = f"osm-{el.get('type')}-{el.get('id')}"
            if oid in seen_ids:
                continue
            entry = build_entry(el, category, cells)
            if entry is None:
                continue
            k = strict_key(entry["name"], entry["address"], entry.get("lat"),
                           entry.get("lon"), entry["city"], entry.get("state"))
            if k in seen_keys:
                continue
        # registrar id aunque el estricto lo descarte en otra categoría
            seen_ids.add(oid)
            seen_keys.add(k)
            new_entries.append(entry)
            added += 1
        per_cat[category] = per_cat.get(category, 0) + added
        log(f"OSM {cache_key} ({category}): {added} únicos nuevos.")

    final = curated + kept + new_entries
    log(f"TOTAL FINAL: {len(final)}")

    # ---- reconstruir partes ~2 MB minificadas
    for p in glob.glob(os.path.join(DATA_DIR, "resources*.json")):
        os.remove(p)
    meta = dict(meta or {})
    meta["dataset"] = ("Directorio verificado de recursos comunitarios — "
                       "Estados Unidos: curados del propietario y lugares "
                       "reales de OpenStreetMap (únicos, con ubicación).")
    parts, cur, cur_size = [], [], 0
    for r in final:
        s = len(json.dumps(r, ensure_ascii=False,
                           separators=(",", ":")).encode("utf-8")) + 1
        if cur and cur_size + s > PART_LIMIT:
            parts.append(cur)
            cur, cur_size = [], 0
        cur.append(r)
        cur_size += s
    if cur:
        parts.append(cur)
    for i, part in enumerate(parts):
        if i == 0:
            payload = dict(meta)
            payload["resources"] = part
            fname = "resources.json"
        else:
            payload = {"resources": part}
            fname = f"resources-{i + 1}.json"
        with open(os.path.join(DATA_DIR, fname), "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        log(f"Parte {fname}: {len(part)} entradas, "
            f"{os.path.getsize(os.path.join(DATA_DIR, fname))} bytes.")

    from collections import Counter
    summary = {
        "before": len(existing),
        "curated_first": len(curated),
        "existing_osm_kept": len(kept),
        "datasets_dropped": dropped_datasets,
        "existing_dups_dropped": dropped_dups,
        "new_per_category": per_cat,
        "new_total": len(new_entries),
        "final_total": len(final),
        "parts": len(parts),
        "by_source": dict(Counter(r.get("source") for r in final)),
        "by_category": dict(Counter(r.get("category") for r in final)),
        "log": LOG,
    }
    with open(os.path.join(BASE_DIR, "import_summary_national.json"), "w",
              encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in summary.items() if k != "log"},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(main())
