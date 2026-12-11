#!/usr/bin/env python3
"""
LEGACY AMERICAN — Re-verificación DIARIA automática contra la fuente
(OpenStreetMap vía Overpass API, ODbL). Orden del propietario 2026-12-10:
los recursos se re-chequean a diario y, si el contenido cambia en la
fuente (nombre, teléfono, dirección, horario) o el recurso deja de
existir, la base se actualiza sola — cero fallas por datos vencidos.

Cómo funciona:
  1. Carga todas las partes data/resources-*.json e indexa los registros
     de origen OSM (id «osm-<cc>-<tipo><id>») por su ID de elemento.
  2. Selecciona la cohorte del día con PRIORIDAD DE AYUDA (orden del
     propietario, 2026-12-10 23:51 PST: la información de ayuda es la
     capa más importante y va primero): los registros de AYUDA
     (salud, comida, vivienda, ayuda legal, apoyo a víctimas,
     farmacias, beneficios, centros comunitarios y ropa) se dividen
     en 3 grupos por hash del id — barrido completo de ayuda cada
     3 días — y se procesan PRIMERO en la corrida; el resto de
     categorías se divide en 21 grupos (barrido cada 21 días).
     Con --full se verifican TODOS en una sola corrida, ayuda primero.
     Los números de crisis/emergencia solo permanecen si siguen
     verificables contra su fuente oficial; lo que no se puede
     verificar sale (Ley Fundacional, cláusula primera).
  3. Por cada lote de 400 IDs del mismo tipo (node/way/relation) pide el
     estado actual a Overpass («out tags center») y lo normaliza con la
     MISMA función de la importación (import_international.normalize).
  4. Diferencias:
     - CAMBIO: el registro normalizado difiere del guardado en nombre,
       categoría, teléfono, sitio web, dirección, ciudad o servicios
       (los servicios incluyen el horario cuando la fuente lo trae) →
       se actualiza el registro en su archivo de parte.
     - BAJA: el elemento ya no viene en la respuesta o ya no es
       clasificable/con nombre. Para no borrar por un fallo transitorio,
       la baja solo se aplica si el elemento falta en DOS corridas de
       días distintos (estado en reverify_state.json).
  5. Escribe las partes tocadas y un reporte JSON en
     reverify_reports/<fecha>.json (checked/changed/deleted/errors).
  6. Con --push, sube las partes cambiadas a GitHub con el mecanismo de
     siempre (push_group.sh), lo que dispara el redespliegue en Render.

Uso:
    python3 reverify_daily.py              # cohorte del día, solo reporte
    python3 reverify_daily.py --apply      # aplica cambios en data/
    python3 reverify_daily.py --apply --push
    python3 reverify_daily.py --full --apply --push

Programación durable: trabajo cron diario «reverify-api-diaria»
(03:30 America/Los_Angeles) que ejecuta este script con --apply --push.
"""
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_international import normalize  # noqa: E402

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
STATE_FILE = os.path.join(BASE_DIR, "reverify_state.json")
REPORT_DIR = os.path.join(BASE_DIR, "reverify_reports")
ENDPOINTS = ["https://overpass-api.de/api/interpreter",
             "https://overpass.nchc.org.tw/api/interpreter"]
UA = {"User-Agent": "LegacyAmericanAPI-Reverify/1.0 (owner-authorized)"}
BATCH = 400
COMPARE_FIELDS = ("name", "category", "phone", "website", "address",
                  "city", "services", "state", "county")
TYPE_NAMES = {"n": "node", "w": "way", "r": "relation"}
ID_RE = re.compile(r"^osm-([a-z]{2})-([nwr])(\d+)$")


def fetch_ids(type_name, ids, endpoint):
    q = (f"[out:json][timeout:180];\n{type_name}(id:"
         + ",".join(str(i) for i in ids) + ");\nout tags center;")
    try:
        proc = subprocess.run(
            ["curl", "-s", "--max-time", "240", "-A", UA["User-Agent"],
             "--data-urlencode", "data@-", endpoint],
            input=q.encode("utf-8"), capture_output=True, timeout=280)
        if proc.returncode != 0:
            return None
        data = json.loads(proc.stdout.decode("utf-8"))
        if not isinstance(data, dict) or "elements" not in data:
            return None
        return data["elements"]
    except Exception:
        return None


def load_parts():
    parts = {}
    for p in sorted(glob.glob(os.path.join(DATA_DIR, "resources*.json"))):
        with open(p, encoding="utf-8") as f:
            parts[p] = json.load(f)["resources"]
    return parts


# Categorías de AYUDA: la capa prioritaria del dataset (orden del
# propietario, 2026-12-10 23:51 PST).
HELP_CATEGORIES = {"health", "food", "housing", "legal_aid",
                   "victim_support", "pharmacy", "benefits",
                   "community_center", "clothing"}
HELP_CYCLE_DAYS = 3    # barrido completo de ayuda cada 3 días
REST_CYCLE_DAYS = 21   # el resto, cada 21 días


def main():
    apply_changes = "--apply" in sys.argv
    do_push = "--push" in sys.argv
    full = "--full" in sys.argv
    today = date.today().isoformat()
    yday = datetime.now(timezone.utc).timetuple().tm_yday

    parts = load_parts()
    index = {}  # id -> (part_path, record)
    for path, records in parts.items():
        for rec in records:
            if isinstance(rec.get("id"), str) and ID_RE.match(rec["id"]):
                index[rec["id"]] = (path, rec)

    def _bucket(rid):
        h = int(hashlib.sha1(rid.encode()).hexdigest(), 16)
        cat = (index[rid][1].get("category") or "").lower()
        if cat in HELP_CATEGORIES:
            return 0 if h % HELP_CYCLE_DAYS == yday % HELP_CYCLE_DAYS else None
        return 1 if h % REST_CYCLE_DAYS == yday % REST_CYCLE_DAYS else None

    if full:
        targets = sorted(index.keys(),
                         key=lambda rid: 0 if (index[rid][1].get("category")
                                               or "").lower()
                         in HELP_CATEGORIES else 1)
    else:
        picked = []
        for rid in index:
            b = _bucket(rid)
            if b is not None:
                picked.append((b, rid))
        picked.sort()
        targets = [rid for _, rid in picked]

    by_type = {}
    for rid in targets:
        m = ID_RE.match(rid)
        by_type.setdefault(m.group(2), []).append((rid, int(m.group(3)), m.group(1)))

    state = {}
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, encoding="utf-8") as f:
            state = json.load(f)
    missing = state.get("missing", {})

    checked = changed = deleted = unchanged = errors = 0
    changed_parts = set()
    deletions = []  # (part_path, record_id)
    updates = []    # (record, new_record)

    for tletter, items in sorted(by_type.items()):
        tname = TYPE_NAMES[tletter]
        for i in range(0, len(items), BATCH):
            batch = items[i:i + BATCH]
            elements = None
            for ep in ENDPOINTS:
                elements = fetch_ids(tname, [b[1] for b in batch], ep)
                if elements is not None:
                    break
                time.sleep(5)
            if elements is None:
                errors += len(batch)
                print(f"[{tname}] lote {i // BATCH}: SIN RESPUESTA", flush=True)
                continue
            now_by_id = {}
            for el in elements:
                cc = None
                # el país se toma del id buscado equivalente
                now_by_id[el["id"]] = el
            for rid, osm_id, cc in batch:
                checked += 1
                path, rec = index[rid]
                el = now_by_id.get(osm_id)
                new_rec = normalize(el, cc.upper()) if el is not None else None
                if new_rec is None:
                    # Posible baja: exige dos corridas en días distintos.
                    prev = missing.get(rid)
                    if prev and prev != today:
                        deletions.append((path, rid))
                        deleted += 1
                        missing.pop(rid, None)
                    else:
                        missing[rid] = today
                    continue
                missing.pop(rid, None)
                if any((rec.get(f) or None) != (new_rec.get(f) or None)
                       for f in COMPARE_FIELDS):
                    updates.append((rec, new_rec))
                    changed_parts.add(path)
                    changed += 1
                else:
                    unchanged += 1
            print(f"[{tname}] lote {i // BATCH}: ok "
                  f"({min(i + BATCH, len(items))}/{len(items)})", flush=True)
            time.sleep(2)

    if apply_changes:
        for rec, new_rec in updates:
            rec.clear()
            rec.update(new_rec)
        del_by_part = {}
        for path, rid in deletions:
            del_by_part.setdefault(path, set()).add(rid)
        for path, rids in del_by_part.items():
            parts[path] = [r for r in parts[path] if r.get("id") not in rids]
            changed_parts.add(path)
        for path in changed_parts:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"resources": parts[path]}, f, ensure_ascii=False)
        state["missing"] = missing
        state["last_run"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=1)

    report = {
        "date": today,
        "mode": "full" if full else "prioridad-ayuda",
        "applied": apply_changes,
        "osm_records_total": len(index),
        "checked": checked,
        "changed": changed,
        "deleted": deleted,
        "unchanged": unchanged,
        "errors": errors,
        "changed_parts": sorted(os.path.basename(p) for p in changed_parts),
    }
    os.makedirs(REPORT_DIR, exist_ok=True)
    rpath = os.path.join(REPORT_DIR, f"{today}.json")
    with open(rpath, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)

    if do_push and apply_changes and changed_parts:
        manifest = os.path.join(BASE_DIR, "reverify_manifest.txt")
        rel_paths = [os.path.relpath(p, BASE_DIR) for p in sorted(changed_parts)]
        with open(manifest, "w", encoding="utf-8") as f:
            f.write("\n".join("data/" + os.path.basename(p) if False else p
                              for p in rel_paths) + "\n")
        msg = (f"Re-verificación diaria {today}: {changed} actualizados, "
               f"{deleted} bajas")
        out = subprocess.run(
            ["bash", os.path.join(BASE_DIR, "..", "api-legacy-american-cache",
                                  "push_group.sh"),
             manifest, msg, ",".join(rel_paths)],
            capture_output=True, text=True)
        print(out.stdout[-500:])
        if out.returncode != 0:
            print("ERROR al empujar:", out.stderr[-500:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
