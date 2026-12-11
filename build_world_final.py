#!/usr/bin/env python3
"""
LEGACY AMERICAN — Construcción FINAL mundial con validación de país
(2026-12-10). Orden de Andrés: cada registro lleva el país que le
corresponde DE VERDAD; lo no confirmable va a cuarentena, nunca a ojo.

- Fuentes: intl_cache2 (211 países, import_world2) + intl_cache
  (AT, IN, PH pendientes de la primera importación).
- Normalización: import_international.normalize (la misma de siempre).
- Validación: geo_validate — coordenadas dentro del territorio real
  del país declarado (Natural Earth 10m o relación fronteriza OSM).
- Salida: partes nuevas en data/ desde la primera libre, cuarentena en
  cuarentena-mundial.json, resumen en import_summary_world_final.json
  y reporte de integridad en integridad-paises.json (por país: fuente
  del polígono, total, confirmados, en cuarentena y motivos).
"""
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# geo_validate necesita shapely: se ejecuta con el venv del proyecto.
import import_international as ii  # noqa: E402
import import_world2 as iw  # noqa: E402
from geo_validate import validate_country  # noqa: E402

BASE_DIR = iw.BASE_DIR
COUNTRIES = iw.REMAINING + ["AT", "IN", "PH"]


def load_elements(cc):
    for cache in (iw.CACHE2, iw.CACHE1):
        path = os.path.join(cache, f"{cc}.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return json.load(f).get("elements", [])
    return None


def main():
    all_records, quarantine = [], []
    seen = set()
    per_country, integrity = {}, {}
    per_category = Counter()
    for cc in COUNTRIES:
        elements = load_elements(cc)
        if elements is None:
            per_country[cc] = {"records": 0, "sin_descarga": True}
            integrity[cc] = {"fuente_poligono": None, "total": 0,
                             "confirmados": 0, "cuarentena": 0,
                             "motivos": {}, "sin_descarga": True}
            print(f"[{cc}] SIN DESCARGA", flush=True)
            continue
        recs = []
        for el in elements:
            rec = ii.normalize(el, cc)
            if rec is None or rec["id"] in seen:
                continue
            seen.add(rec["id"])
            recs.append(rec)
        if not recs:
            per_country[cc] = {"records": 0, "cuarentena": 0}
            integrity[cc] = {"fuente_poligono": None, "total": 0,
                             "confirmados": 0, "cuarentena": 0,
                             "motivos": {},
                             "nota": "sin elementos en la fuente abierta"}
            print(f"[{cc}] 0 elementos en la fuente", flush=True)
            continue
        ok, bad, src = validate_country(cc, recs)
        for r in ok:
            all_records.append(r)
            per_category[r["category"]] += 1
        for b in bad:
            quarantine.append({"pais_declarado": cc,
                               "motivo": b["motivo"],
                               "record": b["record"]})
        motivos = Counter(b["motivo"].split(";")[0] for b in bad)
        per_country[cc] = {"records": len(ok), "cuarentena": len(bad)}
        integrity[cc] = {"fuente_poligono": src, "total": len(recs),
                         "confirmados": len(ok), "cuarentena": len(bad),
                         "motivos": dict(motivos)}
        print(f"[{cc}] {len(ok)} confirmados, {len(bad)} en cuarentena "
              f"(polígono: {src})", flush=True)
    part = iw.next_free_part()
    written = []
    for i in range(0, len(all_records), 1800):
        fname = f"resources-{part}.json"
        with open(os.path.join(iw.DATA_DIR, fname), "w",
                  encoding="utf-8") as f:
            json.dump({"resources": all_records[i:i + 1800]}, f,
                      ensure_ascii=False)
        written.append(fname)
        part += 1
    with open(os.path.join(BASE_DIR, "cuarentena-mundial.json"), "w",
              encoding="utf-8") as f:
        json.dump(quarantine, f, ensure_ascii=False)
    summary = {
        "source": "OpenStreetMap (Overpass API)",
        "validacion_pais": "Coordenadas dentro del territorio real del "
                           "país declarado (Natural Earth 10m / relación "
                           "fronteriza OSM, tolerancia ~3 km).",
        "total_records": len(all_records),
        "total_cuarentena": len(quarantine),
        "per_country": per_country,
        "per_category": dict(per_category),
        "parts_written": written,
    }
    with open(os.path.join(BASE_DIR, "import_summary_world_final.json"),
              "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    with open(os.path.join(BASE_DIR, "integridad-paises.json"), "w",
              encoding="utf-8") as f:
        json.dump(integrity, f, ensure_ascii=False, indent=2)
    print(json.dumps({"total_records": len(all_records),
                      "total_cuarentena": len(quarantine),
                      "parts_written": written}, ensure_ascii=False))


if __name__ == "__main__":
    main()
