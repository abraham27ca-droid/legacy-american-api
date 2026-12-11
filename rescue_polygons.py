#!/usr/bin/env python3
"""
LEGACY AMERICAN — Rescate de polígonos de referencia (2026-12-10).

Ocho territorios quedaron sin polígono en Natural Earth y su relación
ISO3166-1 no devolvió geometría útil: BQ CC CX SJ YT RE MQ GP. Se
busca su geometría por ISO3166-2 (departamentos franceses y Svalbard)
o por nombre, se construye el polígono y se guarda en
geo/osm_boundary_<CC>.geojson para que geo_validate lo use. Después se
re-validan SOLO los registros de esos países que quedaron en
cuarentena: los confirmados se agregan como partes nuevas y se
actualizan el resumen y el reporte de integridad.
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shapely.geometry import LineString, shape  # noqa: E402
from shapely.ops import polygonize, unary_union  # noqa: E402
import import_world2 as iw  # noqa: E402

GEO_DIR = os.path.join(iw.BASE_DIR, "geo")
ENDPOINTS = ["https://overpass-api.de/api/interpreter",
             "https://overpass.nchc.org.tw/api/interpreter"]
QUERIES = {
    "GP": 'relation["boundary"="administrative"]["ISO3166-2"="FR-971"]',
    "MQ": 'relation["boundary"="administrative"]["ISO3166-2"="FR-972"]',
    "RE": 'relation["boundary"="administrative"]["ISO3166-2"="FR-974"]',
    "YT": 'relation["boundary"="administrative"]["ISO3166-2"="FR-976"]',
    "SJ": 'relation["boundary"="administrative"]["ISO3166-2"="NO-21"]',
    "BQ": 'relation["boundary"="administrative"]["ISO3166-1"="BQ"]',
    "CC": 'relation["boundary"="administrative"]["ISO3166-1"="CC"]',
    "CX": 'relation["boundary"="administrative"]["ISO3166-1"="CX"]',
}


def fetch_geom(q):
    full = f"[out:json][timeout:120];{q};out geom;"
    for ep in ENDPOINTS:
        for _ in range(2):
            try:
                out = subprocess.run(
                    ["curl", "-s", "--max-time", "130", "-A",
                     "LegacyAmericanAPI-GeoValidate/1.0",
                     "--data-urlencode", "data@-", ep],
                    input=full, capture_output=True, text=True, timeout=140)
                data = json.loads(out.stdout)
            except Exception:
                time.sleep(5)
                continue
            lines = []
            for el in data.get("elements", []):
                for m in el.get("members", []):
                    if m.get("type") == "way" and m.get("geometry"):
                        coords = [(p["lon"], p["lat"]) for p in m["geometry"]]
                        if len(coords) >= 2:
                            lines.append(LineString(coords))
            if lines:
                polys = list(polygonize(unary_union(lines)))
                if polys:
                    return unary_union(polys)
            time.sleep(5)
    return None


def main():
    got = {}
    for cc, q in QUERIES.items():
        cache = os.path.join(GEO_DIR, f"osm_boundary_{cc}.geojson")
        if os.path.exists(cache):
            got[cc] = "ya cacheado"
            continue
        geom = fetch_geom(q)
        if geom is None:
            print(f"[{cc}] SIN GEOMETRÍA", flush=True)
            continue
        with open(cache, "w", encoding="utf-8") as f:
            json.dump(geom.__geo_interface__, f)
        got[cc] = geom.geom_type
        print(f"[{cc}] polígono guardado ({geom.geom_type})", flush=True)
    print("Rescate de polígonos:", got, flush=True)

    if not got:
        return
    # Re-validar la cuarentena de esos países.
    from geo_validate import validate_country
    qpath = os.path.join(iw.BASE_DIR, "cuarentena-mundial.json")
    with open(qpath, encoding="utf-8") as f:
        quarantine = json.load(f)
    summary = json.load(open(os.path.join(
        iw.BASE_DIR, "import_summary_world_final.json"), encoding="utf-8"))
    integrity = json.load(open(os.path.join(
        iw.BASE_DIR, "integridad-paises.json"), encoding="utf-8"))
    rescued, keep_q = [], []
    by_cc = {}
    for item in quarantine:
        cc = item["pais_declarado"]
        if cc in QUERIES:
            by_cc.setdefault(cc, []).append(item)
        else:
            keep_q.append(item)
    for cc, items in by_cc.items():
        recs = [it["record"] for it in items]
        ok, bad, src = validate_country(cc, recs)
        rescued.extend(ok)
        keep_q.extend({"pais_declarado": cc, "motivo": b["motivo"],
                       "record": b["record"]} for b in bad)
        pc = summary["per_country"][cc]
        pc["records"] += len(ok)
        pc["cuarentena"] -= len(ok)
        integrity[cc]["fuente_poligono"] = src
        integrity[cc]["confirmados"] += len(ok)
        integrity[cc]["cuarentena"] -= len(ok)
        print(f"[{cc}] rescatados {len(ok)} de {len(recs)} "
              f"(polígono: {src})", flush=True)
    if rescued:
        part = iw.next_free_part()
        written = []
        for i in range(0, len(rescued), 1800):
            fname = f"resources-{part}.json"
            with open(os.path.join(iw.DATA_DIR, fname), "w",
                      encoding="utf-8") as f:
                json.dump({"resources": rescued[i:i + 1800]}, f,
                          ensure_ascii=False)
            written.append(fname)
            part += 1
        summary["total_records"] += len(rescued)
        summary["total_cuarentena"] -= len(rescued)
        summary["parts_written"].extend(written)
        print("Partes nuevas:", written, flush=True)
    with open(qpath, "w", encoding="utf-8") as f:
        json.dump(keep_q, f, ensure_ascii=False)
    with open(os.path.join(iw.BASE_DIR, "import_summary_world_final.json"),
              "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    with open(os.path.join(iw.BASE_DIR, "integridad-paises.json"), "w",
              encoding="utf-8") as f:
        json.dump(integrity, f, ensure_ascii=False, indent=2)
    print(f"Total tras rescate: {summary['total_records']} registros, "
          f"{summary['total_cuarentena']} en cuarentena", flush=True)


if __name__ == "__main__":
    main()
