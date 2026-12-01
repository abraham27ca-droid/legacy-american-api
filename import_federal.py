#!/usr/bin/env python3
"""
Fase FEDERAL de la LEGACY AMERICAN API — «Dales los mejores recursos».

Fuentes federales oficiales de mayor valor, con prioridad de importación
(sus registros ganan el duplicado frente a OSM por ser más completos):
  1. HRSA — centros de salud FQHC (CSV oficial data.hrsa.gov, sin llave).
  2. SAMHSA — FindTreatment.gov API oficial (por estado, sin llave).
  3. HUD — agencias de asesoría de vivienda, autoridades de vivienda
     pública y desarrollos de vivienda pública (ArcGIS oficial HUD eGIS).
  4. ACF/HHS — centros Head Start (ArcGIS oficial DHHS).
  5. VA — instalaciones de salud para veteranos (VHA vía ArcGIS de IHS/HHS).

Reglas: deduplicación estricta (nombre + dirección, nombre + coordenadas
a 3 decimales, o nombre + ZIP); los 44 curados van primero e intactos;
ningún dato inventado; cada entrada lleva su fuente.

Uso:  python3 import_federal.py [--fetch-only | --merge-only]
"""
import csv
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import import_open_data as iod
import import_national as inat

BASE_DIR = inat.BASE_DIR
DATA_DIR = inat.DATA_DIR
CACHE = os.path.expanduser("~/workspace/api-legacy-american-cache/federal")
os.makedirs(CACHE, exist_ok=True)
log = iod.log
LOG = iod.LOG
UA = {"User-Agent": "LEGACY-AMERICAN-API/0.3 (federal sources import)"}


def fetch_bytes(url, timeout=300, retries=2):
    last = None
    for a in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            log(f"    fetch intento {a + 1} falló: {e!r}")
            time.sleep(5 * (a + 1))
    raise last


def hid(prefix, *parts):
    h = hashlib.sha1("|".join(str(p or "") for p in parts)
                     .encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{h}"


def keys_of(r):
    """Claves de deduplicación estricta por nombre + ubicación."""
    n = inat.norm(r.get("name"))
    ks = set()
    if r.get("address"):
        ks.add(("addr", n, inat.norm(r["address"])))
    if r.get("lat") is not None and r.get("lon") is not None:
        ks.add(("geo", n, f"{r['lat']:.3f},{r['lon']:.3f}"))
    # NOTA: sin clave nombre+ciudad — sitios distintos de una misma
    # organización en la misma ciudad son recursos distintos y vendibles.
    # La regla del dueño es nombre+dirección o nombre+ubicación (coords).
    return ks


def clean_phone(p):
    p = str(p or "").strip()
    return p or None


def clean_web(w):
    w = (w or "").strip()
    if not w:
        return None
    if not re.match(r"^https?://", w, re.I):
        w = "https://" + w
    return w


# --------------------------------------------------------------------- HRSA
def import_hrsa():
    path = os.path.join(CACHE, "hrsa_sites.csv")
    if not os.path.exists(path):
        raw = fetch_bytes(
            "https://data.hrsa.gov/DataDownload/DD_Files/"
            "Health_Center_Service_Delivery_and_LookAlike_Sites.csv")
        open(path, "wb").write(raw)
    out = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            status = (row.get("Site Status Description") or "").strip()
            if status and status.lower() != "active":
                continue
            name = (row.get("Site Name") or "").strip()
            addr = (row.get("Site Address") or "").strip()
            city = (row.get("Site City") or "").strip()
            st = (row.get("Site State Abbreviation") or "").strip()
            zipc = (row.get("Site Postal Code") or "").strip()
            if not name or not addr or iod.is_banned(name):
                continue
            try:
                lon = float(row.get("Geocoding Artifact Address Primary X Coordinate") or "")
                lat = float(row.get("Geocoding Artifact Address Primary Y Coordinate") or "")
            except ValueError:
                lat = lon = None
            address = ", ".join(p for p in [addr, f"{city}, {st}" if city else "", zipc] if p)
            services = ("Centro de salud comunitario federal (FQHC) apoyado por "
                        "HRSA: atención primaria y preventiva accesible, con "
                        "tarifas según ingresos.")
            hours = (row.get("Operating Hours per Week") or "").strip()
            if hours and hours not in ("0", "0.0"):
                services += f" Opera {hours} horas por semana según HRSA."
            e = {
                "id": hid("hrsa", row.get("Health Center Location Identification Number"), name, addr),
                "name": name,
                "category": "health",
                "county": (row.get("Complete County Name") or "").strip() or None,
                "city": city or None,
                "state": st or None,
                "address": address,
                "phone": clean_phone(row.get("Site Telephone Number")),
                "services": services,
                "source": "HRSA — U.S. Health Resources & Services Administration",
            }
            w = clean_web(row.get("Site Web Address"))
            if w:
                e["website"] = w
            if lat is not None:
                e["lat"], e["lon"] = lat, lon
            out.append(e)
    log(f"HRSA: {len(out)} centros activos.")
    return out


# ------------------------------------------------------------------- SAMHSA
SAMHSA_STATES = {  # abbr: (state_id guía oficial, lat, lon de la capital)
    "ME": (1, 44.310, -69.779), "MI": (2, 42.732, -84.555),
    "MA": (3, 42.360, -71.058), "MT": (4, 46.589, -112.039),
    "NY": (5, 42.652, -73.756), "NC": (6, 35.779, -78.638),
    "OH": (7, 39.961, -82.998), "PA": (8, 40.273, -76.883),
    "RI": (9, 41.824, -71.412), "TN": (10, 36.162, -86.781),
    "TX": (11, 30.267, -97.743), "NV": (12, 39.163, -119.767),
    "NJ": (13, 40.220, -74.759), "UT": (14, 40.760, -111.891),
    "WA": (15, 47.037, -122.900), "WI": (16, 43.073, -89.401),
    "MD": (18, 38.978, -76.492), "AL": (19, 32.377, -86.300),
    "AK": (20, 58.301, -134.420), "AZ": (21, 33.448, -112.074),
    "AR": (22, 34.746, -92.289), "CA": (23, 38.581, -121.494),
    "CO": (24, 39.739, -104.990), "CT": (25, 41.764, -72.682),
    "DE": (26, 39.158, -75.524), "DC": (27, 38.907, -77.016),
    "FL": (28, 30.438, -84.281), "GA": (29, 33.749, -84.388),
    "HI": (30, 21.309, -157.858), "ID": (31, 43.615, -116.202),
    "IL": (32, 39.781, -89.650), "IN": (33, 39.768, -86.158),
    "IA": (34, 41.591, -93.620), "KS": (35, 39.047, -95.675),
    "KY": (36, 38.200, -84.873), "LA": (37, 30.451, -91.147),
    "MN": (38, 44.953, -93.090), "MS": (39, 32.298, -90.184),
    "MO": (40, 38.576, -92.173), "NE": (41, 40.813, -96.702),
    "NH": (42, 43.208, -71.537), "NM": (43, 35.687, -105.937),
    "ND": (44, 46.808, -100.783), "OK": (45, 35.467, -97.516),
    "OR": (46, 44.942, -123.035), "SC": (47, 34.000, -81.034),
    "SD": (48, 44.368, -100.350), "VT": (49, 44.260, -72.575),
    "VA": (50, 37.540, -77.436), "WV": (51, 38.349, -81.632),
    "WY": (52, 41.139, -104.820),
}


def samhsa_query(params):
    url = ("https://findtreatment.gov/locator/exportsAsJson/v2?"
           + urllib.parse.urlencode(params))
    raw = fetch_bytes(url, timeout=180, retries=2)
    return json.loads(raw)


def import_samhsa():
    cache_f = os.path.join(CACHE, "samhsa_rows.json")
    if os.path.exists(cache_f):
        rows = json.load(open(cache_f))
        log(f"SAMHSA: {len(rows)} filas (caché).")
    else:
        rows = []
        for abbr, (sid, lat, lon) in SAMHSA_STATES.items():
            page = 1
            while True:
                d = samhsa_query({
                    "sAddr": f'"{lat},{lon}"', "limitType": 0,
                    "limitValue": sid, "pageSize": 2000, "page": page,
                })
                rows.extend(d.get("rows") or [])
                if page >= (d.get("totalPages") or 1):
                    break
                page += 1
            log(f"SAMHSA {abbr}: acumulado {len(rows)}")
            time.sleep(1)
        # Puerto Rico: búsqueda por distancia (no está en la tabla de estados)
        page = 1
        while True:
            d = samhsa_query({
                "sAddr": '"18.4655,-66.1057"', "limitType": 2,
                "limitValue": 200000, "pageSize": 2000, "page": page,
            })
            pr = [r for r in (d.get("rows") or []) if r.get("state") == "PR"]
            rows.extend(pr)
            if page >= (d.get("totalPages") or 1):
                break
            page += 1
        json.dump(rows, open(cache_f, "w"))
        log(f"SAMHSA: {len(rows)} filas totales.")
    out = []
    for r in rows:
        name = (r.get("name1") or "").strip()
        if not name or iod.is_banned(name):
            continue
        if (r.get("name2") or "").strip():
            name = f"{name} — {r['name2'].strip()}"
        street = (r.get("street1") or "").strip()
        if (r.get("street2") or "").strip():
            street = f"{street}, {r['street2'].strip()}"
        city = (r.get("city") or "").strip()
        st = (r.get("state") or "").strip()
        zipc = (r.get("zip") or "").strip()
        if not street:
            continue
        address = ", ".join(p for p in [street, f"{city}, {st}" if city else "", zipc] if p)
        care, setting = "", ""
        for s in r.get("services") or []:
            if s.get("f1") == "Type of Care":
                care = (s.get("f3") or "").strip()
            elif s.get("f1", "").startswith("Service Setting"):
                setting = (s.get("f3") or "").strip()
        services = ("Tratamiento de salud conductual registrado en "
                    "FindTreatment.gov (SAMHSA): salud mental y tratamiento "
                    "de uso de sustancias.")
        if care:
            services += f" Tipo de atención: {care}."
        if setting:
            services += f" Modalidad: {setting[:200]}."
        e = {
            "id": hid("samhsa", name, street, zipc),
            "name": name,
            "category": "health",
            "county": None,
            "city": city or None,
            "state": st or None,
            "address": address,
            "phone": clean_phone(r.get("phone")) or clean_phone(r.get("intake1")),
            "services": services,
            "source": "SAMHSA — FindTreatment.gov",
        }
        w = clean_web(r.get("website"))
        if w:
            e["website"] = w
        try:
            e["lat"] = float(r.get("latitude"))
            e["lon"] = float(r.get("longitude"))
        except (TypeError, ValueError):
            pass
        out.append(e)
    log(f"SAMHSA: {len(out)} instalaciones.")
    return out


# ------------------------------------------------------------------ ArcGIS
def arcgis_all(url, cache_name, order_by="OBJECTID"):
    cache_f = os.path.join(CACHE, cache_name)
    if os.path.exists(cache_f):
        feats = json.load(open(cache_f))
        log(f"ArcGIS {cache_name}: {len(feats)} (caché).")
        return feats
    feats, offset = [], 0
    while True:
        params = urllib.parse.urlencode({
            "where": "1=1", "outFields": "*", "returnGeometry": "true",
            "f": "json", "resultOffset": offset, "resultRecordCount": 2000,
            "orderByFields": order_by,
        })
        d = json.loads(fetch_bytes(f"{url}/query?{params}", timeout=180))
        if d.get("error"):
            raise RuntimeError(f"ArcGIS error en {url}: {d['error']}")
        feats.extend(d.get("features") or [])
        if not d.get("exceededTransferLimit"):
            break
        offset += 2000
    json.dump(feats, open(cache_f, "w"))
    log(f"ArcGIS {cache_name}: {len(feats)} registros.")
    return feats


def feat_xy(f):
    g = f.get("geometry") or {}
    return g.get("y"), g.get("x")


HUD = "https://services.arcgis.com/VTyQ9soqVukalItT/arcgis/rest/services"


def import_hud():
    out = []
    # Agencias de asesoría de vivienda
    for f in arcgis_all(f"{HUD}/Housing_Counseling_Agencies_UAUC/FeatureServer/0", "hud_hca.json"):
        a = f["attributes"]
        name = (a.get("AGC_NAME") or "").strip()
        addr = (a.get("AGC_ADDRESS") or "").strip()
        if not name or not addr or iod.is_banned(name):
            continue
        city = (a.get("AGC_CITY") or "").strip()
        st = (a.get("AGC_STATE") or "").strip()
        zipc = (a.get("AGC_ZIP_CODE") or "").strip()
        services = ("Agencia de asesoría de vivienda aprobada por HUD: "
                    "asesoría gratuita sobre alquiler, compra de vivienda, "
                    "prevención de desalojo y de ejecución hipotecaria.")
        desc = (a.get("COUNSEL_SRV_DESC") or "").strip()
        if desc:
            services += f" Servicios: {desc[:200]}."
        e = {
            "id": hid("hud-hca", a.get("AGC_HCS_ID"), name, addr),
            "name": name, "category": "housing",
            "county": (a.get("CURCNTY_NM") or "").strip() or None,
            "city": city or None, "state": st or None,
            "address": ", ".join(p for p in [addr, f"{city}, {st}" if city else "", zipc] if p),
            "phone": clean_phone(a.get("AGC_PHONE_NBR")),
            "services": services,
            "source": "HUD — U.S. Department of Housing and Urban Development",
        }
        w = clean_web(a.get("AGC_WEB_SITE"))
        if w:
            e["website"] = w
        if a.get("LAT") is not None:
            e["lat"], e["lon"] = a["LAT"], a["LON"]
        out.append(e)
    # Autoridades de vivienda pública
    for f in arcgis_all(f"{HUD}/Public_Housing_Authorities/FeatureServer/0", "hud_pha.json"):
        a = f["attributes"]
        name = (a.get("FORMAL_PARTICIPANT_NAME") or "").strip()
        addr = (a.get("STD_ADDR") or "").strip()
        if not name or not addr or iod.is_banned(name):
            continue
        city = (a.get("STD_CITY") or "").strip()
        st = (a.get("STD_ST") or "").strip()
        zipc = (a.get("STD_ZIP5") or "").strip()
        e = {
            "id": hid("hud-pha", a.get("PARTICIPANT_CODE"), name, addr),
            "name": name, "category": "housing",
            "county": (a.get("CURCNTY_NM") or "").strip() or None,
            "city": city or None, "state": st or None,
            "address": ", ".join(p for p in [addr, f"{city}, {st}" if city else "", zipc] if p),
            "phone": clean_phone(a.get("HA_PHN_NUM")),
            "services": ("Autoridad de vivienda pública (HUD): administra "
                         "vivienda pública y vales de elección de vivienda "
                         "(Sección 8) en su área."),
            "source": "HUD — U.S. Department of Housing and Urban Development",
        }
        if a.get("LAT") is not None:
            e["lat"], e["lon"] = a["LAT"], a["LON"]
        out.append(e)
    # Desarrollos de vivienda pública
    for f in arcgis_all(f"{HUD}/Public_Housing_Developments/FeatureServer/0", "hud_phd.json"):
        a = f["attributes"]
        name = (a.get("PROJECT_NAME") or "").strip()
        addr = (a.get("STD_ADDR") or "").strip()
        if not name or not addr or iod.is_banned(name):
            continue
        city = (a.get("STD_CITY") or "").strip()
        st = (a.get("STD_ST") or "").strip()
        zipc = (a.get("STD_ZIP5") or "").strip()
        auth = (a.get("FORMAL_PARTICIPANT_NAME") or "").strip()
        services = "Desarrollo de vivienda pública (HUD): vivienda de alquiler para familias de bajos ingresos."
        if auth:
            services += f" Administrado por {auth}."
        e = {
            "id": hid("hud-phd", a.get("PARTICIPANT_CODE"), a.get("DEVELOPMENT_CODE"), name, addr),
            "name": name, "category": "housing",
            "county": (a.get("CURCNTY_NM") or "").strip() or None,
            "city": city or None, "state": st or None,
            "address": ", ".join(p for p in [addr, f"{city}, {st}" if city else "", zipc] if p),
            "phone": clean_phone(a.get("HA_PHN_NUM")),
            "services": services,
            "source": "HUD — U.S. Department of Housing and Urban Development",
        }
        if a.get("LAT") is not None:
            e["lat"], e["lon"] = a["LAT"], a["LON"]
        out.append(e)
    log(f"HUD total: {len(out)}")
    return out


def import_headstart():
    url = ("https://services2.arcgis.com/ZQ4jTQn6k7VPXEwO/arcgis/rest/"
           "services/ACF_Head_Start_Locations/FeatureServer/0")
    out = []
    for f in arcgis_all(url, "headstart.json"):
        a = f["attributes"]
        if (a.get("status") or "").strip().lower() not in ("", "open", "not reported"):
            continue
        name = (a.get("service_location_name") or "").strip()
        addr = (a.get("address_line_one") or "").strip()
        if (a.get("address_line_two") or "").strip():
            addr = f"{addr}, {a['address_line_two'].strip()}"
        city = (a.get("city") or "").strip()
        st = (a.get("state") or "").strip()
        zipc = str(a.get("zip") or "").strip()
        if not name or not addr or iod.is_banned(name):
            continue
        services = ("Centro Head Start (ACF/HHS): educación temprana, "
                    "cuidado infantil y apoyo familiar gratuitos para niños "
                    "de 0 a 5 años de familias de bajos ingresos.")
        pt = a.get("program_type")
        if isinstance(pt, str) and pt.strip():
            services += f" Tipo de programa: {pt.strip()}."
        e = {
            "id": hid("hs", a.get("grant_Number"), name, addr),
            "name": name, "category": "education",
            "county": (a.get("county") or "").strip() or None,
            "city": city or None, "state": st or None,
            "address": ", ".join(p for p in [addr, f"{city}, {st}" if city else "", zipc] if p),
            "phone": clean_phone(a.get("service_location_phone_number"))
                     or clean_phone(a.get("registration_phone_number")),
            "services": services,
            "source": "ACF Head Start — U.S. Department of Health and Human Services",
        }
        try:
            e["lat"] = float(a.get("latitude"))
            e["lon"] = float(a.get("longitude"))
        except (TypeError, ValueError):
            pass
        out.append(e)
    log(f"Head Start: {len(out)}")
    return out


def import_va():
    url = ("https://services2.arcgis.com/VFLAJVozK0rtzQmT/arcgis/rest/"
           "services/Veterans_Health_Administration_Medical_Facilities/FeatureServer/0")
    out = []
    for f in arcgis_all(url, "va.json", order_by="OBJECTID_12"):
        a = f["attributes"]
        name = (a.get("STA_NAME") or "").strip()
        addr = (a.get("S_ADD1") or "").strip()
        if (a.get("S_ADD2") or "").strip():
            addr = f"{addr}, {a['S_ADD2'].strip()}"
        city = (a.get("S_CITY") or "").strip()
        st = (a.get("S_STATE") or "").strip()
        zipc = (a.get("S_ZIP") or "").strip()
        if not name or not addr or iod.is_banned(name):
            continue
        e = {
            "id": hid("va", a.get("STA_NO"), name, addr),
            "name": name, "category": "health",
            "county": (a.get("CNAME") or "").strip() or None,
            "city": city or None, "state": st or None,
            "address": ", ".join(p for p in [addr, f"{city}, {st}" if city else "", zipc] if p),
            "phone": None,
            "services": ("Instalación de salud del Departamento de Asuntos de "
                         "Veteranos (VA): atención médica para veteranos."),
            "source": "U.S. Department of Veterans Affairs (VHA)",
        }
        if a.get("LAT") is not None:
            e["lat"], e["lon"] = a["LAT"], a["LON"]
        out.append(e)
    log(f"VA: {len(out)}")
    return out


# --------------------------------------------------------------------- main
def fetch_all():
    cache_f = os.path.join(CACHE, "federal_entries.json")
    if os.path.exists(cache_f):
        data = json.load(open(cache_f))
        log(f"Federales (caché): {len(data)}")
        return data
    out = []
    for fn in (import_hrsa, import_samhsa, import_hud, import_headstart, import_va):
        try:
            out.extend(fn())
        except Exception as e:  # noqa: BLE001
            log(f"{fn.__name__} FALLÓ: {e!r}; se omite esa fuente.")
    json.dump(out, open(cache_f, "w"))
    log(f"Federales total: {len(out)}")
    return out


def merge(federal):
    import glob as g
    paths = [os.path.join(DATA_DIR, "resources.json")] + sorted(
        g.glob(os.path.join(DATA_DIR, "resources-*.json")),
        key=lambda p: int(re.search(r"-(\d+)\.json$", p).group(1)))
    meta, existing = None, []
    for p in paths:
        d = json.load(open(p, encoding="utf-8"))
        if meta is None:
            meta = {k: v for k, v in d.items() if k != "resources"}
        existing.extend(d["resources"])
    log(f"Existentes al fusionar: {len(existing)}")

    curated = [r for r in existing if r.get("source") in inat.CURATED_SOURCES]
    rest = [r for r in existing if r.get("source") not in inat.CURATED_SOURCES]
    seen = set()
    for r in curated:
        seen |= keys_of(r)
    fed_kept, fed_dups = [], 0
    for r in federal:
        ks = keys_of(r)
        if ks & seen:
            fed_dups += 1
            continue
        seen |= ks
        fed_kept.append(r)
    rest_kept, displaced = [], 0
    for r in rest:
        ks = keys_of(r)
        if ks & seen:
            displaced += 1
            continue
        seen |= ks
        rest_kept.append(r)
    final = curated + fed_kept + rest_kept
    log(f"Curados {len(curated)} + federales {len(fed_kept)} "
        f"(dup {fed_dups}) + resto {len(rest_kept)} "
        f"(desplazados {displaced}) = {len(final)}")

    for p in g.glob(os.path.join(DATA_DIR, "resources*.json")):
        os.remove(p)
    parts, cur, cur_size = [], [], 0
    for r in final:
        s = len(json.dumps(r, ensure_ascii=False,
                           separators=(",", ":")).encode("utf-8")) + 1
        if cur and cur_size + s > inat.PART_LIMIT:
            parts.append(cur)
            cur, cur_size = [], 0
        cur.append(r)
        cur_size += s
    if cur:
        parts.append(cur)
    for i, part in enumerate(parts):
        if i == 0:
            payload = dict(meta or {})
            payload["resources"] = part
            fname = "resources.json"
        else:
            payload = {"resources": part}
            fname = f"resources-{i + 1}.json"
        with open(os.path.join(DATA_DIR, fname), "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))
    from collections import Counter
    summary = {
        "existing_before_merge": len(existing),
        "curated_first": len(curated),
        "federal_fetched": len(federal),
        "federal_kept": len(fed_kept),
        "federal_dups_dropped": fed_dups,
        "existing_displaced_by_federal_or_dup": displaced,
        "final_total": len(final),
        "parts": len(parts),
        "by_source": dict(Counter(r.get("source") for r in final)),
        "by_category": dict(Counter(r.get("category") for r in final)),
        "log": LOG,
    }
    with open(os.path.join(BASE_DIR, "import_summary_federal.json"), "w",
              encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in summary.items() if k != "log"},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    fed = fetch_all()
    if "--fetch-only" not in sys.argv:
        merge(fed)
