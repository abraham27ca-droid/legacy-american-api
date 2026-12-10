#!/usr/bin/env python3
"""
EXPANSIÓN 2026-12-09 de la LEGACY AMERICAN API — orden del propietario:
«métele todos los datos que existan, pero verificados: que sean ciertos».

Prioridad fijada por el propietario (17:13 PST): NO volumen bruto, sino
cobertura de lo que la gente busca — bibliotecas públicas en todo el país,
escuelas públicas, salud indígena (IHS) y escuelas indígenas (BIE) — solo
desde archivos oficiales del gobierno de EE. UU.:

  1. IMLS — Public Libraries Survey FY2022, archivo oficial de salidas
     (outlets) de imls.gov: bibliotecas centrales y sucursales con
     dirección, teléfono y coordenadas. Categoría: library.
     URL: https://imls.gov/sites/default/files/2024-06/pls_fy2022_csv.zip
  2. NCES — Common Core of Data 2024-25, directorio oficial de escuelas
     públicas (ccd_sch_029): nombre, dirección física, teléfono, sitio web.
     Solo escuelas abiertas (Open/New/Reopened/Added). Categoría: education.
     URL: https://nces.ed.gov/ccd/Data/zip/ccd_sch_029_2425_w_1a_073025.zip
  3. IHS (HHS) — instalaciones de salud del Indian Health Service, ArcGIS
     oficial de HHS/IHS (mismo org que ya alimenta la capa VA). Categoría:
     health.
  4. BIE (DOI) — escuelas del Bureau of Indian Education, ArcGIS oficial
     del mismo org HHS/IHS. Categoría: education.

Reglas: deduplicación estricta del proyecto (nombre + dirección, o
nombre + coordenadas a 3 decimales) contra TODO lo existente y dentro
del lote; ningún dato inventado; cada entrada lleva su fuente; los
registros existentes no se tocan: lo nuevo se anexa en partes nuevas
data/resources-24.json en adelante (~1.95 MB por parte, como las demás).

Uso:  python3 import_expansion.py
"""
import csv
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import import_open_data as iod
import import_national as inat
import import_federal as ifed

BASE_DIR = inat.BASE_DIR
DATA_DIR = inat.DATA_DIR
EXP = os.path.expanduser("~/workspace/api-legacy-american-cache/expansion")
log = iod.log
LOG = iod.LOG
hid = ifed.hid
keys_of = ifed.keys_of
clean_web = ifed.clean_web

SRC_IMLS = "IMLS — Institute of Museum and Library Services (Public Libraries Survey)"
SRC_NCES = "NCES — National Center for Education Statistics (Common Core of Data)"
SRC_IHS = "Indian Health Service — U.S. Department of Health and Human Services"
SRC_BIE = "Bureau of Indian Education — U.S. Department of the Interior"

PART_MAX = 1_950_000  # bytes por parte, como las partes existentes


def title(s):
    return re.sub(r"\s+", " ", (s or "").strip()).title()


def fmt_phone_digits(p):
    d = re.sub(r"\D", "", str(p or ""))
    if len(d) == 11 and d.startswith("1"):
        d = d[1:]
    if len(d) == 10:
        return f"{d[:3]}-{d[3:6]}-{d[6:]}"
    return None


def load_existing():
    files = [os.path.join(DATA_DIR, "resources.json")] + sorted(
        glob.glob(os.path.join(DATA_DIR, "resources-*.json")),
        key=lambda p: int(re.search(r"-(\d+)\.json$", p).group(1)))
    out = []
    for p in files:
        out.extend(json.load(open(p, encoding="utf-8"))["resources"])
    return out, files


# ------------------------------------------------------------------- IMLS
def import_imls():
    path = os.path.join(EXP, "pls", "PLS_FY2022 PUD_CSV",
                        "pls_fy22_outlet_pud22i.csv")
    out = []
    with open(path, encoding="cp1252", newline="") as f:  # el PUD viene en cp1252
        for row in csv.DictReader(f):
            if (row.get("C_OUT_TY") or "").strip() not in ("CE", "BR"):
                continue  # solo bibliotecas centrales y sucursales fijas
            name = (row.get("LIBNAME") or "").strip()
            addr = (row.get("ADDRESS") or "").strip()
            city = (row.get("CITY") or "").strip()
            st = (row.get("STABR") or "").strip()
            zipc = (row.get("ZIP") or "").strip()
            if not name or not addr or addr == "00" or len(zipc) < 5 \
                    or iod.is_banned(name):
                continue
            e = {
                "id": hid("imls", row.get("LIBID"), name, addr),
                "name": name,
                "category": "library",
                "county": title(row.get("CNTY")),
                "city": title(city),
                "state": st,
                "address": ", ".join(p for p in [
                    title(addr), f"{title(city)}, {st}" if city else "",
                    zipc] if p),
                "services": ("Biblioteca pública (IMLS Public Libraries "
                             "Survey): préstamo de libros y materiales, "
                             "acceso público a internet y computadoras, "
                             "programas y recursos comunitarios."),
                "source": SRC_IMLS,
            }
            ph = fmt_phone_digits(row.get("PHONE"))
            if ph:
                e["phone"] = ph
            try:
                lat = float(row.get("LATITUDE") or "")
                lon = float(row.get("LONGITUD") or "")
                if -90 <= lat <= 90 and -180 <= lon <= 180 and lat != 0:
                    e["lat"], e["lon"] = lat, lon
            except ValueError:
                pass
            out.append(e)
    log(f"IMLS: {len(out)}")
    return out


# ------------------------------------------------------------------- NCES
KEEP_STATUS = {"Open", "New", "Reopened", "Added"}


def import_nces():
    path = os.path.join(EXP, "nces", "ccd_sch_029_2425_w_1a_073025.csv")
    out = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if (row.get("SY_STATUS_TEXT") or "").strip() not in KEEP_STATUS:
                continue
            name = (row.get("SCH_NAME") or "").strip()
            street = (row.get("LSTREET1") or "").strip() or \
                (row.get("MSTREET1") or "").strip()
            extra = (row.get("LSTREET2") or "").strip()
            city = (row.get("LCITY") or "").strip() or \
                (row.get("MCITY") or "").strip()
            st = (row.get("LSTATE") or "").strip() or \
                (row.get("MSTATE") or "").strip()
            zipc = (row.get("LZIP") or "").strip() or \
                (row.get("MZIP") or "").strip()
            if not name or not street or iod.is_banned(name):
                continue
            if extra:
                street = f"{street}, {extra}"
            gslo = (row.get("GSLO") or "").strip()
            gshi = (row.get("GSHI") or "").strip()
            level = (row.get("LEVEL") or "").strip()
            lea = (row.get("LEA_NAME") or "").strip()
            services = ("Escuela pública (NCES Common Core of Data "
                        "2024-25): educación pública gratuita")
            if level:
                services += f", nivel {level.lower()}"
            if gslo and gshi:
                services += f", grados {gslo} a {gshi}"
            services += "."
            if lea:
                services += f" Distrito escolar: {lea}."
            e = {
                "id": hid("nces", row.get("NCESSCH"), name, street),
                "name": name,
                "category": "education",
                "county": "",
                "city": city or None,
                "state": st or None,
                "address": ", ".join(p for p in [
                    street, f"{city}, {st}" if city else "", zipc] if p),
                "services": services,
                "source": SRC_NCES,
            }
            ph = (row.get("PHONE") or "").strip()
            if ph:
                e["phone"] = ph
            web = clean_web(row.get("WEBSITE") or "")
            if web:
                e["website"] = web
            out.append(e)
    log(f"NCES: {len(out)}")
    return out


# -------------------------------------------------------------------- IHS
def import_ihs():
    url = ("https://services2.arcgis.com/VFLAJVozK0rtzQmT/arcgis/rest/"
           "services/IHS_Health_Facilities_3_view/FeatureServer/0")
    out = []
    for f in ifed.arcgis_all(url, "ihs_facilities.json",
                             order_by="OBJECTID_1"):
        a = f["attributes"]
        name = (a.get("FACILITY_NAME") or "").strip()
        addr = (a.get("PHYSICAL_STREET") or "").strip()
        city = (a.get("CITY") or "").strip()
        st = (a.get("STATE") or "").strip()
        zipc = str(a.get("ZIP") or "").strip()
        if not name or not addr or iod.is_banned(name):
            continue
        services = (a.get("SERVICES") or "").strip()
        if "no direct services" in services.lower():
            continue  # oficinas administrativas sin atención al público
        if not services:
            services = ("Instalación de salud del Indian Health Service "
                        "(HHS): atención médica para comunidades indígenas "
                        "y nativas de Alaska.")
        hours = (a.get("HOURS") or "").strip()
        if hours:
            services += f" Horario: {hours}."
        e = {
            "id": hid("ihs", a.get("ASUFAC"), name, addr),
            "name": name, "category": "health",
            "county": title(a.get("COUNTY")),
            "city": city or None, "state": st or None,
            "address": ", ".join(p for p in [
                addr, f"{city}, {st}" if city else "", zipc] if p),
            "services": services,
            "source": SRC_IHS,
        }
        ph = (a.get("PHONE") or "").strip()
        if ph:
            e["phone"] = ph
        web = clean_web(a.get("WEBSITE_URL") or "")
        if web:
            e["website"] = web
        if a.get("LATITUDE") is not None and a.get("LONGITUDE") is not None:
            e["lat"], e["lon"] = a["LATITUDE"], a["LONGITUDE"]
        out.append(e)
    log(f"IHS: {len(out)}")
    return out


# -------------------------------------------------------------------- BIE
def import_bie():
    url = ("https://services2.arcgis.com/VFLAJVozK0rtzQmT/arcgis/rest/"
           "services/BIE_Schools/FeatureServer/2")
    out = []
    for f in ifed.arcgis_all(url, "bie_schools.json"):
        a = f["attributes"]
        name = (a.get("BIE_SCH_NAME") or "").strip()
        addr = (a.get("STREET") or "").strip()
        city = (a.get("CITY") or "").strip()
        st = (a.get("STATE") or "").strip()
        zipc = str(a.get("ZIP") or "").strip()
        if not name or not addr or iod.is_banned(name):
            continue
        grades = (a.get("GRADES") or "").strip()
        tribe = (a.get("TRIBE") or "").strip()
        services = ("Escuela del Bureau of Indian Education (DOI): "
                    "educación para estudiantes indígenas")
        if grades:
            services += f", grados {grades}"
        services += "."
        if tribe:
            services += f" Comunidad: {tribe}."
        e = {
            "id": hid("bie", name, addr),
            "name": name, "category": "education",
            "county": "",
            "city": city or None, "state": st or None,
            "address": ", ".join(p for p in [
                addr, f"{city}, {st}" if city else "", zipc] if p),
            "services": services,
            "source": SRC_BIE,
        }
        ph = (a.get("PHONE") or "").strip()
        if ph:
            e["phone"] = ph
        web = clean_web(a.get("WEBSITE") or "")
        if web:
            e["website"] = web
        if a.get("LAT") is not None and a.get("LONG") is not None:
            e["lat"], e["lon"] = a["LAT"], a["LONG"]
        out.append(e)
    log(f"BIE: {len(out)}")
    return out


# ------------------------------------------------------------------- main
def main():
    existing, files = load_existing()
    before = len(existing)
    seen = set()
    for r in existing:
        seen |= keys_of(r)
    log(f"Existentes: {before} en {len(files)} partes.")

    stats = {}
    new_records = []
    for label, fn in [("IHS", import_ihs), ("BIE", import_bie),
                      ("IMLS", import_imls), ("NCES", import_nces)]:
        fetched = fn()
        kept, dups = [], 0
        for r in fetched:
            ks = keys_of(r)
            if ks & seen:
                dups += 1
                continue
            seen |= ks
            kept.append(r)
        stats[label] = {"fetched": len(fetched), "kept": len(kept),
                        "dups_dropped": dups}
        new_records.extend(kept)
        log(f"{label}: traídos {len(fetched)}, nuevos {len(kept)}, "
            f"duplicados fuera {dups}.")

    # Escribir partes nuevas sin tocar las existentes.
    last_num = max(int(re.search(r"-(\d+)\.json$", p).group(1))
                   for p in files if re.search(r"-(\d+)\.json$", p))
    parts_written = []
    chunk, chunk_bytes = [], 2
    num = last_num
    for r in new_records:
        b = len(json.dumps(r, ensure_ascii=False).encode("utf-8")) + 1
        if chunk and chunk_bytes + b > PART_MAX:
            num += 1
            path = os.path.join(DATA_DIR, f"resources-{num}.json")
            json.dump({"resources": chunk}, open(path, "w", encoding="utf-8"),
                      ensure_ascii=False)
            parts_written.append((os.path.basename(path), len(chunk),
                                  os.path.getsize(path)))
            chunk, chunk_bytes = [], 2
        chunk.append(r)
        chunk_bytes += b
    if chunk:
        num += 1
        path = os.path.join(DATA_DIR, f"resources-{num}.json")
        json.dump({"resources": chunk}, open(path, "w", encoding="utf-8"),
                  ensure_ascii=False)
        parts_written.append((os.path.basename(path), len(chunk),
                              os.path.getsize(path)))

    after = before + len(new_records)
    summary = {
        "before": before,
        "added": len(new_records),
        "after": after,
        "by_source_import": stats,
        "parts_written": parts_written,
    }
    json.dump(summary, open(os.path.join(BASE_DIR,
                                         "import_summary_expansion.json"),
                            "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    log(f"TOTAL: {before} -> {after} (+{len(new_records)})")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
