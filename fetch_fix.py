#!/usr/bin/env python3
"""
LEGACY AMERICAN — Corrección de ceros falsos (2026-12-10).

24 territorios salieron con 0 elementos porque su área de Overpass NO
es admin_level=2 (p. ej. Hong Kong: con [admin_level=2] da 0 farmacias
y sin ese filtro da 266). Esta pasada repite la descarga de esos
países con el área por ISO3166-1 SIN filtro de admin_level, con la
misma división en partes y los mismos topes, y sobrescribe su caché.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import import_world2 as iw  # noqa: E402
import fetch_world2 as fw  # noqa: E402

ZEROS = ["AQ", "AW", "AX", "BL", "BQ", "BV", "CC", "CW", "CX", "GP",
         "GS", "HK", "MF", "MQ", "NC", "PF", "PM", "PS", "RE", "SJ",
         "SX", "TA", "WF", "YT"]


def split_query_nolevel(cc, caps):
    head = f'[out:json][timeout:170];\narea["ISO3166-1"="{cc}"]->.a;\n'
    parts = []
    for tpl in fw.CHUNKS:
        body = tpl.format(p=caps["pharmacy"], h=caps["health"],
                          l=caps["library"], c=caps["community_center"],
                          e=caps["education"], f=caps["food"],
                          fb=caps["foodbank_amenity"], cl=caps["clothing"],
                          ho=caps["housing"])
        parts.append(head + body)
    return parts


def fetch_nolevel(cc, endpoints):
    merged = {}
    for part_q in split_query_nolevel(cc, iw.CAPS):
        data = None
        for ep in endpoints:
            for attempt in range(2):
                data = fw.curl_query(ep, part_q)
                if data is not None:
                    break
                print(f"  [{cc}] parte falló (intento {attempt + 1}) en {ep}",
                      flush=True)
                time.sleep(8 * (attempt + 1))
            if data is not None:
                break
        if data is None:
            return None
        for el in data.get("elements", []):
            merged[(el.get("type"), el.get("id"))] = el
    return {"elements": list(merged.values())}


def main():
    targets = sys.argv[1:] or ZEROS
    endpoints = list(fw.ENDPOINTS)
    for cc in targets:
        data = fetch_nolevel(cc, endpoints)
        if data is None:
            print(f"[{cc}] SIN RESPUESTA (se queda el caché anterior)",
                  flush=True)
            continue
        path = os.path.join(iw.CACHE2, f"{cc}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        print(f"[{cc}] ok: {len(data['elements'])} elementos (sin filtro "
              f"de nivel)", flush=True)
        time.sleep(3)
    print("CORRECCIÓN TERMINADA", flush=True)


if __name__ == "__main__":
    main()
