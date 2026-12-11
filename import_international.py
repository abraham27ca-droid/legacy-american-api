#!/usr/bin/env python3
"""
LEGACY AMERICAN — Importación INTERNACIONAL (expansión mundial 2026-12-10)
Propietario: Abraham Andrés Gregorio Chávez (LEGACY AMERICAN)

Orden del propietario (2026-12-10): UNA sola API mundial, misma llave demo,
solo datos REALES de fuentes abiertas oficiales/verificables, nada inventado.

Fuente de esta importación: OpenStreetMap vía Overpass API (datos abiertos,
licencia ODbL) — la misma fuente abierta ya usada para parte del directorio
de EE. UU. Solo se importan elementos CON NOMBRE en la fuente. El teléfono
solo se incluye si la fuente lo trae (phone / contact:phone); si no, el
registro va SIN teléfono. Ningún dato se inventa ni se completa a mano.

Categorías (las mismas de la API):
  pharmacy         <- amenity=pharmacy
  health           <- amenity=hospital|clinic|doctors
  library          <- amenity=library
  community_center <- amenity=community_centre
  education        <- amenity=school
  food             <- social_facility=food_bank|soup_kitchen, amenity=food_bank
  clothing         <- shop=charity
  housing          <- social_facility=shelter

Uso:
    python3 import_international.py            # descarga (con caché) y genera
    python3 import_international.py --build    # solo genera desde la caché

Salida: data/resources-55.json, resources-56.json, ... (partes nuevas) y
import_summary_international.json. Reanudable: cada país descargado queda en
intl_cache/<CC>.json y no se vuelve a pedir.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
CACHE_DIR = os.path.join(BASE_DIR, "intl_cache")
SOURCE = "OpenStreetMap (Overpass API)"
FIRST_PART = 55
PER_PART = 1800

ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
UA = {"User-Agent": "LegacyAmericanAPI-Import/1.0 (owner-authorized data import)"}

# México primero (prioridad del propietario); luego cobertura amplia.
COUNTRIES = ["MX", "CA", "GB", "IE", "ES", "PT", "FR", "DE", "IT", "NL",
             "BE", "AT", "CH", "AU", "NZ", "BR", "AR", "CL", "CO", "PE",
             "IN", "PH"]

CAPS_DEFAULT = {"pharmacy": 500, "health": 500, "library": 350,
                "community_center": 350, "education": 600, "food": 250,
                "foodbank_amenity": 100, "clothing": 200, "housing": 120}
CAPS_MX = {"pharmacy": 1200, "health": 900, "library": 450,
           "community_center": 450, "education": 1200, "food": 250,
           "foodbank_amenity": 100, "clothing": 200, "housing": 150}

SERVICES = {
    "pharmacy": "Farmacia registrada en OpenStreetMap (datos abiertos).",
    "library": "Biblioteca registrada en OpenStreetMap (datos abiertos).",
    "community_center": "Centro comunitario registrado en OpenStreetMap (datos abiertos).",
    "education": "Escuela registrada en OpenStreetMap (datos abiertos).",
    "food": "Banco de alimentos / comedor social registrado en OpenStreetMap (datos abiertos).",
    "clothing": "Tienda benéfica (ropa y artículos de segunda mano) registrada en OpenStreetMap (datos abiertos).",
    "housing": "Refugio / albergue registrado en OpenStreetMap (datos abiertos).",
}
HEALTH_SERVICES = {
    "hospital": "Hospital registrado en OpenStreetMap (datos abiertos).",
    "clinic": "Clínica registrada en OpenStreetMap (datos abiertos).",
    "doctors": "Consultorio médico registrado en OpenStreetMap (datos abiertos).",
}


def build_query(cc, caps):
    return f"""[out:json][timeout:280];
area["ISO3166-1"="{cc}"][admin_level=2]->.a;
nwr["amenity"="pharmacy"](area.a); out center {caps['pharmacy']};
nwr["amenity"~"^(hospital|clinic|doctors)$"](area.a); out center {caps['health']};
nwr["amenity"="library"](area.a); out center {caps['library']};
nwr["amenity"="community_centre"](area.a); out center {caps['community_center']};
nwr["amenity"="school"](area.a); out center {caps['education']};
nwr["social_facility"~"^(food_bank|soup_kitchen)$"](area.a); out center {caps['food']};
nwr["amenity"="food_bank"](area.a); out center {caps['foodbank_amenity']};
nwr["shop"="charity"](area.a); out center {caps['clothing']};
nwr["social_facility"="shelter"](area.a); out center {caps['housing']};"""


def fetch_country(cc):
    path = os.path.join(CACHE_DIR, f"{cc}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    caps = CAPS_MX if cc == "MX" else CAPS_DEFAULT
    q = build_query(cc, caps)
    last_err = None
    for attempt in range(6):
        ep = ENDPOINTS[attempt % len(ENDPOINTS)]
        try:
            req = urllib.request.Request(
                ep, data=urllib.parse.urlencode({"data": q}).encode(),
                headers=UA)
            with urllib.request.urlopen(req, timeout=300) as r:
                data = json.loads(r.read().decode("utf-8"))
            os.makedirs(CACHE_DIR, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f)
            return data
        except Exception as e:  # red caída, 429, timeout: reintenta con respaldo
            last_err = e
            print(f"  [{cc}] intento {attempt + 1} falló ({ep}): {e}",
                  flush=True)
            time.sleep(20 * (attempt + 1))
    print(f"  [{cc}] SIN RESPUESTA tras 6 intentos: {last_err}", flush=True)
    return None


def classify(tags):
    sf = tags.get("social_facility")
    am = tags.get("amenity")
    if sf == "shelter":
        return "housing"
    if sf in ("food_bank", "soup_kitchen") or am == "food_bank":
        return "food"
    if am == "pharmacy":
        return "pharmacy"
    if am in ("hospital", "clinic", "doctors"):
        return "health"
    if am == "library":
        return "library"
    if am == "community_centre":
        return "community_center"
    if am == "school":
        return "education"
    if tags.get("shop") == "charity":
        return "clothing"
    return None


def normalize(el, cc):
    tags = el.get("tags") or {}
    name = (tags.get("name") or "").strip()
    if not name:
        return None
    cat = classify(tags)
    if cat is None:
        return None
    lat = el.get("lat")
    lon = el.get("lon")
    if lat is None and isinstance(el.get("center"), dict):
        lat = el["center"].get("lat")
        lon = el["center"].get("lon")
    city = (tags.get("addr:city") or tags.get("addr:town") or
            tags.get("addr:village") or tags.get("addr:municipality") or "")
    street = " ".join(x for x in [tags.get("addr:street", ""),
                                  tags.get("addr:housenumber", "")] if x).strip()
    addr_parts = [p for p in [street, city, tags.get("addr:postcode", "")] if p]
    phone = tags.get("contact:phone") or tags.get("phone")
    website = tags.get("contact:website") or tags.get("website")
    if cat == "health":
        services = HEALTH_SERVICES.get(tags.get("amenity"),
                                       SERVICES["health"] if "health" in SERVICES else
                                       "Instalación de salud registrada en OpenStreetMap (datos abiertos).")
    else:
        services = SERVICES[cat]
    if tags.get("opening_hours"):
        services += f" Horario según la fuente: {tags['opening_hours']}."
    rec = {
        "id": f"osm-{cc.lower()}-{el['type'][0]}{el['id']}",
        "name": name,
        "category": cat,
        "country": cc,
    }
    state = tags.get("addr:state") or tags.get("addr:province")
    if state:
        rec["state"] = state
    county = tags.get("addr:county")
    if county:
        rec["county"] = county
    if city:
        rec["city"] = city
    if addr_parts:
        rec["address"] = ", ".join(addr_parts)
    if phone:
        rec["phone"] = phone
    if website:
        rec["website"] = website
    rec["services"] = services
    rec["source"] = SOURCE
    if lat is not None and lon is not None:
        rec["lat"] = lat
        rec["lon"] = lon
    return rec


def main():
    build_only = "--build" in sys.argv
    all_records = []
    seen_ids = set()
    per_country = {}
    per_category = Counter()
    unclassified = Counter()
    failed = []
    for cc in COUNTRIES:
        if build_only:
            path = os.path.join(CACHE_DIR, f"{cc}.json")
            if not os.path.exists(path):
                print(f"[{cc}] sin caché, omitido", flush=True)
                continue
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        else:
            print(f"[{cc}] descargando de Overpass...", flush=True)
            data = fetch_country(cc)
            if data is None:
                failed.append(cc)
                per_country[cc] = 0
                continue
            time.sleep(5)
        n = 0
        for el in data.get("elements", []):
            rec = normalize(el, cc)
            if rec is None:
                t = el.get("tags") or {}
                if t.get("name"):
                    unclassified[(t.get("amenity"), t.get("shop"),
                                  t.get("social_facility"))] += 1
                continue
            if rec["id"] in seen_ids:
                continue
            seen_ids.add(rec["id"])
            all_records.append(rec)
            per_category[rec["category"]] += 1
            n += 1
        per_country[cc] = n
        print(f"[{cc}] registros útiles: {n} (acumulado {len(all_records)})",
              flush=True)

    # Escribe partes nuevas data/resources-55.json, -56.json, ...
    part = FIRST_PART
    written = []
    for i in range(0, len(all_records), PER_PART):
        chunk = all_records[i:i + PER_PART]
        fname = f"resources-{part}.json"
        with open(os.path.join(DATA_DIR, fname), "w", encoding="utf-8") as f:
            json.dump({"resources": chunk}, f, ensure_ascii=False)
        written.append(fname)
        part += 1

    summary = {
        "source": SOURCE,
        "total_international_records": len(all_records),
        "per_country": per_country,
        "failed_countries": failed,
        "per_category": dict(per_category),
        "parts_written": written,
        "unclassified_named_combos_top": [
            [str(k), v] for k, v in unclassified.most_common(10)],
    }
    with open(os.path.join(BASE_DIR, "import_summary_international.json"),
              "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
