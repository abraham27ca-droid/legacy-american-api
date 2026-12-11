#!/usr/bin/env python3
"""
LEGACY AMERICAN — API de recursos y documentos para agentes de IA
Propietario: Abraham Andrés Gregorio Chávez (LEGACY AMERICAN)

API con cobro por uso (pay-per-use) pensada para que otros agentes de IA
la consuman y paguen por llamada. Sin dependencias externas: solo usa la
biblioteca estándar de Python 3.

Ejecutar:
    python3 server.py                 # escucha en el puerto 8791 (o $PORT)
    python3 server.py --create-key "Nombre del cliente" 100
                                      # crea una llave con 100 créditos

Variables de entorno:
    PORT                  Puerto del servidor (default 8791)
    STRIPE_SECRET_KEY     TODO: llave de Stripe del propietario (modo live)
                          para activar cobros reales. NUNCA se escribe una
                          llave real en este archivo.
    STRIPE_PAYMENT_LINK   TODO: enlace de pago de Stripe (Payment Link)
                          que se mostrará en /v1/buy cuando exista.
"""
import glob
import hashlib
import json
import os
import re
import secrets
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "data", "resources.json")
# Estado (llaves y registro de uso) en STATE_DIR: por defecto la carpeta
# del proyecto; en producción puede apuntar a un disco PERSISTENTE para
# que saldos e historial sobrevivan a los redespliegues (blindaje,
# orden del propietario 2026-12-10). Los datos de recursos NO viven en
# el estado: su copia maestra es el repositorio (data/) y se cargan al
# arrancar, así que cualquier reinicio recupera la misma data.
STATE_DIR = os.environ.get("STATE_DIR", BASE_DIR)
KEYS_FILE = os.path.join(STATE_DIR, "keys.json")
USAGE_LOG_FILE = os.path.join(STATE_DIR, "usage-log.jsonl")
LANDING_FILE = os.path.join(BASE_DIR, "index.html")

OWNER_NAME = "Abraham Andrés Gregorio Chávez"
BRAND = "LEGACY AMERICAN"
SERVICE_NAME = "LEGACY AMERICAN API — Recursos y Documentos para Agentes de IA"

# AVISO PERMANENTE (dictado por el propietario, 2026-12-10 23:54 PST;
# texto oficial en entrega-2026-12-10/06-ley-fundacional.md): va en la
# documentación de la API (GET /), como nota en TODAS las respuestas de
# recursos (ayuda/crisis) y en el pie de todas las páginas de la web.
AVISO_ES = ("La información aquí es solo información general. No "
            "sustituye a un profesional calificado — no es un doctor, "
            "no es un abogado, no es ningún profesional con licencia. "
            "Para tu caso, consulta a un profesional calificado; en una "
            "emergencia, contacta a los servicios de emergencia de tu "
            "localidad.")
AVISO_EN = ("The information provided here is for general information "
            "only. It is not a substitute for a qualified professional — "
            "not a doctor, not a lawyer, not any licensed professional. "
            "For your situation, consult a qualified professional; in "
            "an emergency, contact your local emergency services.")
VERSION = "0.1.0-prototype"

# --- Precios de la API (estos son los precios del propio servicio) ---
PRICE_PER_CREDIT_USD = 0.05
COSTS = {"/v1/resources": 1, "/v1/draft-letter": 2, "/v1/balance": 0}
CREDIT_PACKS = [
    {"credits": 100, "price_usd": 5.00, "per_call_usd": 0.05, "name": "Arranque",
     "payment_link": "https://buy.stripe.com/00w8wObb5arv5kpccw1B600"},
    {"credits": 1000, "price_usd": 40.00, "per_call_usd": 0.04, "name": "Profesional",
     "payment_link": "https://buy.stripe.com/3cIaEW2Ez8jnfZ3ekE1B601"},
    {"credits": 10000, "price_usd": 300.00, "per_call_usd": 0.03, "name": "Volumen",
     "payment_link": "https://buy.stripe.com/00w8wOa71arv3ch4K41B602"},
]

# ---------------------------------------------------------------- llaves
_lock = threading.Lock()

# ------------------------------------------- llave demo: recarga automática
# Corrección de diseño (2026-12-10, orden del propietario: CERO FALLAS;
# reforzada 2026-12-10 23:46 PST: «¿Cómo hacemos para que no se acabe
# nunca?» — el saldo de la llave demo NO debe acabarse nunca).
# Problema: la llave pública «demo» se quedaba en 0 créditos (HTTP 402)
# porque las llamadas normales de prueba y de verificación (1 crédito por
# llamada a /v1/resources) agotaban su saldo fijo de 25, y la llave de
# evaluación quedaba muerta hasta el siguiente despliegue.
# REGLA PERMANENTE (solo para la llave «demo»; las llaves PAGADAS de los
# paquetes Arranque/Profesional/Volumen NO se recargan solas jamás: sus
# créditos llegan únicamente por compra en Stripe o emisión manual, se
# acaban, y el cliente compra otro paquete):
#   1. ASIGNACIÓN DIARIA: al primer cobro de cada día UTC, el saldo de la
#      demo se repone hasta DEMO_DAILY_CREDITS si estaba por debajo.
#   2. PISO QUE NUNCA SE ACABA: en cada cobro o consulta de saldo, si el
#      saldo de la demo bajó de DEMO_MIN_BALANCE, se repone al instante
#      hasta DEMO_DAILY_CREDITS. Como la llamada más cara cuesta 2
#      créditos, la demo NUNCA puede devolver 402: su saldo no se acaba
#      nunca, por diseño del servidor.
#   El control antiabuso NO es el saldo: es el techo por llave de
#   RATE_MAX_PER_MIN llamadas por minuto (HTTP 429), que sigue vigente
#   para todas las llaves, demo incluida.
DEMO_KEY = "demo"
DEMO_DAILY_CREDITS = 500
DEMO_MIN_BALANCE = 50  # piso: bajo este saldo, la demo se repone sola


def _demo_refill(rec):
    """Aplica la regla permanente de la llave demo (asignación diaria +
    piso que nunca se acaba). Devuelve True si cambió el registro."""
    now = datetime.now(timezone.utc)
    today = now.date().isoformat()
    changed = False
    if rec.get("refill_day") != today:
        rec["refill_day"] = today
        changed = True
    if rec.get("credits", 0) < DEMO_MIN_BALANCE:
        rec["credits"] = DEMO_DAILY_CREDITS
        rec["last_refill_ts"] = now.timestamp()
        changed = True
    return changed


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hash_key(key):
    """SHA-256 de una llave. En el servidor las llaves NUNCA se guardan
    en texto plano (blindaje, orden del propietario 2026-12-10): el
    archivo de llaves solo contiene hashes; la llave real solo la tiene
    su dueño."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def load_keys():
    if not os.path.exists(KEYS_FILE):
        seed = {
            "keys": {
                _hash_key(DEMO_KEY): {
                    "owner": "Demo (llave de prueba, asignación diaria auto-recargable)",
                    "credits": DEMO_DAILY_CREDITS,
                    "calls": 0,
                    "created": _now(),
                    "refill_day": datetime.now(timezone.utc).date().isoformat(),
                    "last_refill_ts": datetime.now(timezone.utc).timestamp(),
                }
            }
        }
        save_keys(seed)
        return seed
    with open(KEYS_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    # Migración: cualquier llave guardada en texto plano (versiones
    # anteriores) se convierte a su hash y se vuelve a guardar.
    keys = data.get("keys", {})
    migrated = {}
    changed = False
    for stored, rec in keys.items():
        if re.fullmatch(r"[0-9a-f]{64}", stored):
            migrated[stored] = rec
        else:
            migrated[_hash_key(stored)] = rec
            changed = True
    if changed:
        data["keys"] = migrated
        save_keys(data)
    return data


def save_keys(data):
    tmp = KEYS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, KEYS_FILE)


def create_key(owner, credits):
    key = "la_" + secrets.token_urlsafe(24)
    with _lock:
        data = load_keys()
        data["keys"][_hash_key(key)] = {
            "owner": owner,
            "credits": int(credits),
            "calls": 0,
            "created": _now(),
        }
        save_keys(data)
    return key


def charge(key, path):
    """Descuenta créditos por una llamada. Devuelve (ok, saldo)."""
    cost = COSTS.get(path, 1)
    with _lock:
        data = load_keys()
        rec = data["keys"].get(_hash_key(key))
        if rec is None:
            return False, None
        if key == DEMO_KEY:
            # Regla permanente de la demo (ver bloque de diseño arriba):
            # asignación diaria + piso que nunca se acaba. La demo no
            # puede quedarse sin saldo para una llamada.
            if _demo_refill(rec):
                save_keys(data)
        if rec["credits"] < cost:
            return False, rec["credits"]
        rec["credits"] -= cost
        rec["calls"] += 1
        save_keys(data)
        return True, rec["credits"]


# ------------------------------------- límite de velocidad por llave
# Freno anti-abuso (blindaje, 2026-12-10): máximo de llamadas por
# minuto y por llave, en memoria. Es un piso de protección contra
# picos y bucles; los límites comerciales finos viven en el diseño del
# panel del propietario.
RATE_MAX_PER_MIN = 300
_rate_hits = {}


def _rate_ok(key):
    now = time.monotonic()
    h = _hash_key(key)
    with _lock:
        lst = [t for t in _rate_hits.get(h, []) if now - t < 60.0]
        if len(lst) >= RATE_MAX_PER_MIN:
            _rate_hits[h] = lst
            return False
        lst.append(now)
        _rate_hits[h] = lst
        return True


def balance_of(key):
    with _lock:
        data = load_keys()
        rec = data["keys"].get(_hash_key(key))
        if rec is None:
            return None
        if key == DEMO_KEY and _demo_refill(rec):
            save_keys(data)  # que el saldo mostrado ya incluya la reposición
        return rec["credits"]


# ------------------------------------------------------- registro de uso
# Registro por llamada (orden del propietario, 2026-12-10): cada llamada
# cobrada (y /v1/balance) deja una línea JSON en usage-log.jsonl con hora
# UTC, llave (identificada por su propietario y un hash corto, NUNCA la
# llave completa de pago), endpoint, créditos consumidos y los filtros
# país/categoría/texto consultados. Se consulta con GET /v1/usage,
# protegido por la variable de entorno ADMIN_KEY (encabezado X-Admin-Key);
# sin ADMIN_KEY definida en el servidor, el endpoint queda deshabilitado.
# El registro es de mejor esfuerzo: si el disco falla, la llamada NO se
# rompe. En Render (disco efímero) el registro se reinicia en cada
# despliegue, misma limitación conocida de keys.json (ver plan §5.4).
def _key_label(key):
    """(etiqueta legible, id corto) sin exponer la llave completa."""
    if key == "demo":
        return "demo", "demo"
    kid = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    try:
        rec = load_keys()["keys"].get(_hash_key(key)) or {}
        owner = rec.get("owner") or ""
    except Exception:
        owner = ""
    return (owner or f"key-{kid}"), kid


def log_usage(key, path, params=None):
    try:
        label, kid = _key_label(key)
        params = params or {}
        entry = {
            "ts": _now(),
            "key_label": label,
            "key_id": kid,
            "endpoint": path,
            "cost_credits": COSTS.get(path, 0),
            "country": (params.get("country") or [None])[0],
            "category": (params.get("category") or [None])[0],
            "county": (params.get("county") or [None])[0],
            "q": ((params.get("q") or [None])[0] or "")[:80] or None,
        }
        with _lock:
            with open(USAGE_LOG_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass  # el registro nunca rompe una llamada


def read_usage(limit=100):
    """Devuelve (entradas recientes, totales) del registro de uso."""
    entries = []
    if os.path.exists(USAGE_LOG_FILE):
        with open(USAGE_LOG_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()[-20000:]
        for ln in lines:
            try:
                entries.append(json.loads(ln))
            except Exception:
                continue
    by_key = {}
    by_country = {}
    by_endpoint = {}
    total_credits = 0
    for e in entries:
        k = e.get("key_label") or "?"
        by_key[k] = by_key.get(k, 0) + 1
        c = e.get("country") or "(sin filtro)"
        by_country[c] = by_country.get(c, 0) + 1
        ep = e.get("endpoint") or "?"
        by_endpoint[ep] = by_endpoint.get(ep, 0) + 1
        total_credits += e.get("cost_credits") or 0
    totals = {
        "total_calls": len(entries),
        "total_credits_consumed": total_credits,
        "calls_by_key": by_key,
        "calls_by_country_filter": by_country,
        "calls_by_endpoint": by_endpoint,
    }
    return entries[-max(1, min(limit, 1000)):], totals


# ---------------------------------------------------------------- datos
# BLINDAJE DE MEMORIA (2026-12-10): con 425,196 registros, la instancia
# gratuita de Render (512 MB) no admite lujos. Tres medidas:
#  (1) INTERNADO al cargar: los valores que se repiten millones de veces
#      (categoría, país, fuente, servicios, ciudad, estado, condado)
#      comparten UN solo objeto de cadena en memoria.
#  (2) SIN «haystack» permanente: el texto de búsqueda de cada registro
#      se calcula al vuelo SOLO sobre el subconjunto ya filtrado por
#      país/categoría (antes ocupaba ~100 MB permanentes).
#  (3) Índices como array('i') en vez de listas de enteros Python.
# Expansión MUNDIAL (2026-12-10): todo registro lleva campo «country»
# (código ISO 3166-1 alfa-2). Los registros anteriores a la expansión son
# de EE. UU. y no traían el campo: se normalizan aquí a "US" al cargar,
# sin reescribir los archivos. Cubeta por país para el filtro ?country=.
from array import array as _array

_INTERN = {}


def _intern_rec(r):
    for k in ("category", "country", "source", "services", "city",
              "state", "county"):
        v = r.get(k)
        if isinstance(v, str):
            r[k] = _INTERN.setdefault(v, v)
    return r


with open(DATA_FILE, "r", encoding="utf-8") as f:
    _DATA = json.load(f)
RESOURCES = [_intern_rec(r) for r in _DATA["resources"]]
_DATA_NOTE = _DATA.get("note")
del _DATA


def _part_number(path):
    m = re.search(r"resources-(\d+)\.json$", os.path.basename(path))
    return int(m.group(1)) if m else 0


# Carga TODAS las partes data/resources-*.json que existan, en orden numérico.
for _p in sorted(glob.glob(os.path.join(BASE_DIR, "data", "resources-*.json")),
                 key=_part_number):
    with open(_p, "r", encoding="utf-8") as f:
        RESOURCES.extend(_intern_rec(r) for r in json.load(f)["resources"])
del _INTERN

_BY_CATEGORY = {}
_BY_COUNTRY = {}
for _i, _r in enumerate(RESOURCES):
    _r.setdefault("country", "US")
    _BY_CATEGORY.setdefault((_r.get("category") or "").lower(), []).append(_i)
    _BY_COUNTRY.setdefault(str(_r.get("country") or "US").upper(), []).append(_i)
_BY_CATEGORY = {k: _array("i", v) for k, v in _BY_CATEGORY.items()}
_BY_COUNTRY = {k: _array("i", v) for k, v in _BY_COUNTRY.items()}

_HAY_KEYS = ("name", "city", "county", "services", "state", "address",
             "country")


def _haystack(r):
    return " ".join(str(r.get(k) or "") for k in _HAY_KEYS).lower()


def filter_resources(params):
    county = (params.get("county") or [""])[0].strip().lower()
    category = (params.get("category") or [""])[0].strip().lower()
    country = (params.get("country") or [""])[0].strip().upper()
    q = (params.get("q") or [""])[0].strip().lower()
    if category:
        idxs = _BY_CATEGORY.get(category, [])
    elif country:
        idxs = _BY_COUNTRY.get(country, [])
    else:
        idxs = range(len(RESOURCES))
    out = []
    for i in idxs:
        r = RESOURCES[i]
        if country and str(r.get("country") or "US").upper() != country:
            continue
        if county and county not in (r.get("county") or "").lower():
            continue
        if q and q not in _haystack(r):
            continue
        out.append(r)
    return out


# ------------------------------------------------------------- paginación
# Respuesta acotada (corrección 2026-12-09): serializar TODAS las
# coincidencias de una categoría grande (education 116,170; health
# 46,574) o de una consulta sin filtro (198,933) tumbaba la instancia
# gratuita de Render (512 MB). Ahora toda respuesta de búsqueda va
# paginada: «limit» (default 200, máximo 1,000) y «offset» (default 0),
# con metadatos total/limit/offset/returned para que el cliente pagine.
DEFAULT_LIMIT = 200
MAX_LIMIT = 1000


def _page_params(params):
    def _int(name, default):
        raw = (params.get(name) or [None])[0]
        try:
            return int(raw)
        except (TypeError, ValueError):
            return default
    limit = _int("limit", DEFAULT_LIMIT)
    offset = _int("offset", 0)
    return max(1, min(limit, MAX_LIMIT)), max(0, offset)


def paginate(params, results):
    """Devuelve (página, metadatos) sin alterar la forma de los registros."""
    limit, offset = _page_params(params)
    total = len(results)
    page = results[offset:offset + limit]
    meta = {"total": total, "limit": limit, "offset": offset,
            "returned": len(page)}
    return page, meta


# ------------------------------------------------------- cartas (plantillas)
LETTER_TEMPLATES = {
    "wage_theft": {
        "label_es": "Salarios no pagados (robo de salario)",
        "recipient_guidance": "Comisionado Laboral de California (DLSE) — reclamo de salarios; copia al abogado laboral si existe representación.",
        "subject": "Wage Claim — Unpaid Wages, [Employer Name], [Claim No. if any]",
        "sections": [
            ("Introduction", "Identify the claimant, the employer, the worksite address, and the dates of employment."),
            ("Statement of Facts", "Chronology: agreed pay rate (hourly and/or per piece/package), hours worked, amounts paid ($0 if none), and how the employment ended."),
            ("Legal Basis", "California Labor Code §§ 201–204 (timely payment), §§ 221/224 (no unlawful deductions), § 2802 (reimbursement of expenses), § 203 (waiting-time penalties), § 558.1 (individual liability)."),
            ("Demand", "Total amount claimed with an itemized breakdown, plus waiting-time penalties and expense reimbursement."),
            ("Closing", "Request written confirmation of receipt and a case number; state that all communications must be in writing."),
        ],
        "evidence_checklist": [
            "Delivery/work photos with dates",
            "Payroll sheets or tallies from the employer",
            "Text messages with the supervisor",
            "Coworker statements describing the same conduct",
        ],
    },
    "consumer_complaint": {
        "label_es": "Queja de consumidor (empresa/tienda)",
        "recipient_guidance": "Better Business Bureau y/o Fiscal General de California (Consumer Protection), con copia a la empresa.",
        "subject": "Consumer Complaint — [Business Name], [Date of Incident]",
        "sections": [
            ("Introduction", "Identify the consumer, the business, the location, and the transaction (receipt/order number)."),
            ("Statement of Facts", "What was purchased, what went wrong, what the business said or did, and every case/reference number already assigned."),
            ("Legal Basis", "California Business & Professions Code § 17200 (unfair business practices); Civil Code § 46 where false statements were made about the consumer."),
            ("Demand", "Full refund of the amount in dispute plus compensation for the harm described; give a written response deadline."),
            ("Closing", "State that no verbal settlement will be accepted; everything in writing."),
        ],
        "evidence_checklist": [
            "Receipts and order confirmations",
            "Screenshots of charges",
            "Prior case numbers from the business or agencies",
            "Names of employees involved, as shown on receipts",
        ],
    },
    "insurance_claim": {
        "label_es": "Reclamo contra aseguradora (mala fe / salvamento)",
        "recipient_guidance": "Departamento de reclamos de la aseguradora, dirigido al ajustador asignado, con el número de reclamo en el asunto.",
        "subject": "Claim No. [___] — Demand for Full Accounting and Payment",
        "sections": [
            ("Introduction", "Named insured, claim number, vehicle/property, and date of loss."),
            ("Statement of Facts", "What the insurer decided (denial/rescission), the reasons it gave, and why the insured disputes them."),
            ("Insurer's Own Figures", "Quote the insurer's own valuation and any amounts it admits receiving (e.g., salvage recovery), and state that $0 was paid to the insured for the property."),
            ("Demand", "Payment of the full value per the insurer's own valuation plus any salvage proceeds, deposited to the insured's bank account (not by check), and a complete written accounting of any sale of the property."),
            ("Closing", "Notice that a civil action for breach of contract, bad faith, and conversion is being prepared; all communications in writing only."),
        ],
        "evidence_checklist": [
            "The insurer's denial/rescission letter",
            "Policy documents and premium receipts",
            "Tow/storage and salvage (Copart) records",
            "Notes or recordings of calls with the adjuster",
        ],
    },
    "victim_compensation": {
        "label_es": "Compensación a víctimas (CalVCB)",
        "recipient_guidance": "California Victim Compensation Board (CalVCB) y/o programa Victim/Witness de la fiscalía del condado.",
        "subject": "Case [___] — Change of Circumstances / Emergency Assistance Request",
        "sections": [
            ("Introduction", "Victim's name, case number, crime, and where it was reported."),
            ("Change of Circumstances", "New facts since the application: loss of housing, safety risks, urgent needs."),
            ("Request", "Emergency payment and the specific help needed (lodging, relocation, food, therapy), with amounts where known."),
            ("Closing", "Contact only in writing (email); request confirmation of receipt."),
        ],
        "evidence_checklist": [
            "Police/sheriff report confirmations",
            "Case numbers from every agency involved",
            "Medical or therapy records",
            "Proof of expenses or losses",
        ],
    },
    "generic": {
        "label_es": "Carta formal general",
        "recipient_guidance": "La agencia o empresa correspondiente al asunto.",
        "subject": "Formal Complaint — [Subject], [Reference No. if any]",
        "sections": [
            ("Introduction", "Who is writing, about what, and any reference number."),
            ("Statement of Facts", "Dates, places, people, and amounts — only facts the writer can support."),
            ("Request / Demand", "Exactly what is being asked for, with a deadline for a written response."),
            ("Closing", "All communications in writing; request a case or confirmation number."),
        ],
        "evidence_checklist": ["Documents supporting each fact", "Screenshots or photos with dates", "Prior correspondence"],
    },
}


def build_letter_outline(case_type, facts):
    tpl = LETTER_TEMPLATES.get(case_type) or LETTER_TEMPLATES["generic"]
    return {
        "case_type": case_type if case_type in LETTER_TEMPLATES else "generic",
        "case_label_es": tpl["label_es"],
        "recipient_guidance_es": tpl["recipient_guidance"],
        "subject_template": tpl["subject"],
        "facts_received": facts,
        "outline": [
            {"section": name, "guidance_en": guidance} for name, guidance in tpl["sections"]
        ],
        "evidence_checklist": tpl["evidence_checklist"],
        "signature_block": f"{OWNER_NAME} (template — replace with the sender's name)",
        "disclaimer_es": "Esquema generado por plantilla. No es asesoría legal ni una carta lista para enviar: un humano debe revisar los hechos y completar los datos entre corchetes.",
    }


# ---------------------------------------------------------------- MCP
# Transporte MCP real (Streamable HTTP): JSON-RPC 2.0 en POST /mcp, para que
# clientes MCP oficiales (y el Official MCP Registry) puedan ejecutar las
# herramientas. Sin estado (stateless): no se emiten IDs de sesión y cada
# llamada a tools/call cobra igual que su endpoint REST equivalente, con la
# misma llave (encabezado X-API-Key o parámetro ?key=).
MCP_PROTOCOL_VERSIONS = ["2024-11-05", "2025-03-26", "2025-06-18"]
MCP_TOOL_PATHS = {"search_resources": "/v1/resources", "draft_letter": "/v1/draft-letter"}
MCP_TOOLS = [
    {
        "name": "search_resources",
        "title": "Buscar recursos comunitarios verificados",
        "description": (
            "Searches the LEGACY AMERICAN verified worldwide directory of community "
            "resources (food, clothing, housing/shelter, legal aid, victim support, "
            "benefits, health, education, library, pharmacy, community centers). "
            "Filter by country with the ISO 3166-1 alpha-2 code (e.g. US, MX, ES). "
            "Results are paginated (limit/offset; default limit "
            "200, max 1000) and the response reports total/limit/offset/returned. "
            "Costs 1 credit per call; requires the X-API-Key header."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "county": {"type": "string", "description": "County filter (U.S. records): Monterey, Santa Cruz, San Benito, Santa Clara, Statewide or Federal"},
                "country": {"type": "string", "description": "Country filter: ISO 3166-1 alpha-2 code, e.g. US, MX, CA, ES, BR"},
                "category": {"type": "string", "description": "Category filter, e.g. food, clothing, housing, legal_aid, victim_support, benefits, health, education, library, pharmacy, community_center"},
                "q": {"type": "string", "description": "Free-text search over name, city, county and services"},
                "limit": {"type": "integer", "description": "Max records returned per call (default 200, max 1000). Response includes total/limit/offset/returned so you can page."},
                "offset": {"type": "integer", "description": "Records to skip for pagination (default 0)"},
            },
        },
    },
    {
        "name": "draft_letter",
        "title": "Esquema de carta formal de reclamo",
        "description": (
            "Returns a template-based outline for a formal complaint letter (sections, "
            "legal basis, evidence checklist). Not legal advice. Costs 2 credits per "
            "call; requires the X-API-Key header."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["case_type", "facts"],
            "properties": {
                "case_type": {"type": "string", "enum": sorted(LETTER_TEMPLATES.keys()), "description": "Tipo de caso / case type"},
                "facts": {"type": "string", "description": "Hechos del caso, tal como los relata el cliente"},
            },
        },
    },
]


# ---------------------------------------------------------- web pública
# Buscador PÚBLICO para personas (orden del propietario, 2026-12-10): la
# MISMA base de datos de la API (el mismo conjunto RESOURCES en memoria;
# no hay una segunda base), servida como páginas HTML sin llave, para
# que cualquier persona encuentre recursos desde un buscador (Google u
# otro). SEO para personas (aclaración del propietario, 2026-12-10
# 21:27 PST): los TÍTULOS de las páginas son las búsquedas reales de la
# gente («Banco de alimentos en [ciudad]», «Farmacia en [ciudad]»…) y la
# marca LEGACY AMERICAN aparece como nombre del sitio (og:site_name y
# schema.org), que es lo que Google muestra en pequeño bajo el título.
#
# *** WEB LISTA — PENDIENTE DE REVISIÓN Y APROBACIÓN DE ANDRÉS ANTES
# *** DE PUBLICAR (orden expresa, 2026-12-10 21:29 PST).
# Mientras WEB_PUBLIC sea False, la web NO está publicada: todas las
# páginas llevan «noindex, nofollow», robots.txt bloquea /web y el
# sitemap va vacío. Para publicarla tras su aprobación: poner
# WEB_PUBLIC = True y redesplegar (la indexación en Google Search
# Console requiere además la cuenta del propietario).
from html import escape as _esc

PUBLIC_BASE = "https://legacy-american-api.onrender.com"
WEB_PUBLIC = False

CATEGORY_LABELS_ES = {
    "food": "Comida y bancos de alimentos",
    "clothing": "Ropa y tiendas benéficas",
    "housing": "Vivienda y refugios",
    "legal_aid": "Ayuda legal gratuita",
    "victim_support": "Apoyo a víctimas",
    "benefits": "Beneficios y ayudas",
    "health": "Salud: hospitales y clínicas",
    "education": "Educación y escuelas",
    "library": "Bibliotecas",
    "pharmacy": "Farmacias",
    "community_center": "Centros comunitarios",
}

COUNTRY_NAMES_ES = {
    "US": "Estados Unidos", "MX": "México", "CA": "Canadá", "GB": "Reino Unido",
    "IE": "Irlanda", "ES": "España", "PT": "Portugal", "FR": "Francia",
    "DE": "Alemania", "IT": "Italia", "NL": "Países Bajos", "BE": "Bélgica",
    "AT": "Austria", "CH": "Suiza", "AU": "Australia", "NZ": "Nueva Zelanda",
    "BR": "Brasil", "AR": "Argentina", "CL": "Chile", "CO": "Colombia",
    "PE": "Perú", "IN": "India", "PH": "Filipinas", "PL": "Polonia",
    "SE": "Suecia", "NO": "Noruega", "FI": "Finlandia", "DK": "Dinamarca",
    "CZ": "Chequia", "SK": "Eslovaquia", "HU": "Hungría", "RO": "Rumanía",
    "GR": "Grecia", "HR": "Croacia", "RS": "Serbia", "BA": "Bosnia y Herzegovina",
    "BG": "Bulgaria", "LT": "Lituania", "LV": "Letonia", "EE": "Estonia",
    "SI": "Eslovenia", "MK": "Macedonia del Norte", "AL": "Albania",
    "ME": "Montenegro", "UA": "Ucrania", "RU": "Rusia", "BY": "Bielorrusia",
    "MD": "Moldavia", "IS": "Islandia", "LU": "Luxemburgo", "MT": "Malta",
    "JP": "Japón", "KR": "Corea del Sur", "CN": "China", "ID": "Indonesia",
    "TH": "Tailandia", "VN": "Vietnam", "MY": "Malasia", "SG": "Singapur",
    "TW": "Taiwán", "HK": "Hong Kong", "BD": "Bangladés", "PK": "Pakistán",
    "LK": "Sri Lanka", "NP": "Nepal", "KH": "Camboya", "LA": "Laos",
    "MM": "Myanmar", "BN": "Brunéi", "TL": "Timor Oriental", "TR": "Turquía",
    "SA": "Arabia Saudita", "AE": "Emiratos Árabes Unidos", "QA": "Catar",
    "KW": "Kuwait", "OM": "Omán", "BH": "Baréin", "IL": "Israel",
    "JO": "Jordania", "LB": "Líbano", "GE": "Georgia", "AM": "Armenia",
    "AZ": "Azerbaiyán", "KZ": "Kazajistán", "UZ": "Uzbekistán",
    "KG": "Kirguistán", "TJ": "Tayikistán", "MN": "Mongolia",
    "GT": "Guatemala", "SV": "El Salvador", "HN": "Honduras", "NI": "Nicaragua",
    "CR": "Costa Rica", "PA": "Panamá", "DO": "República Dominicana",
    "CU": "Cuba", "HT": "Haití", "JM": "Jamaica", "TT": "Trinidad y Tobago",
    "BZ": "Belice", "GY": "Guyana", "SR": "Surinam", "PY": "Paraguay",
    "UY": "Uruguay", "BO": "Bolivia", "EC": "Ecuador", "VE": "Venezuela",
    "BS": "Bahamas", "BB": "Barbados", "BM": "Bermudas", "KY": "Islas Caimán",
    "AG": "Antigua y Barbuda", "AI": "Anguila", "AO": "Angola",
    "AQ": "Antártida", "AW": "Aruba", "AX": "Åland", "BL": "San Bartolomé",
    "BQ": "Bonaire, Saba y San Eustaquio", "BV": "Isla Bouvet",
    "CC": "Islas Cocos", "CD": "República Democrática del Congo",
    "CF": "República Centroafricana", "CG": "Congo", "CI": "Costa de Marfil",
    "CK": "Islas Cook", "CM": "Camerún", "CV": "Cabo Verde",
    "CX": "Isla de Navidad", "DJ": "Yibuti", "DM": "Dominica", "DZ": "Argelia",
    "ZA": "Sudáfrica", "EG": "Egipto", "MA": "Marruecos", "TN": "Túnez",
    "NG": "Nigeria", "KE": "Kenia", "GH": "Ghana", "SN": "Senegal",
    "ET": "Etiopía", "TZ": "Tanzania", "UG": "Uganda", "MZ": "Mozambique",
    "MG": "Madagascar", "ZM": "Zambia", "ZW": "Zimbabue", "BW": "Botsuana",
    "NA": "Namibia", "ML": "Malí", "BF": "Burkina Faso", "NE": "Níger",
    "TD": "Chad", "SD": "Sudán", "SS": "Sudán del Sur", "SO": "Somalia",
    "ER": "Eritrea", "MR": "Mauritania", "LY": "Libia", "RW": "Ruanda",
    "BI": "Burundi", "BJ": "Benín", "TG": "Togo", "SL": "Sierra Leona",
    "LR": "Liberia", "GN": "Guinea", "GM": "Gambia", "GW": "Guinea-Bisáu",
    "ST": "Santo Tomé y Príncipe", "GQ": "Guinea Ecuatorial", "GA": "Gabón",
    "MW": "Malaui", "LS": "Lesoto", "SZ": "Esuatini", "MU": "Mauricio",
    "SC": "Seychelles", "KM": "Comoras", "PG": "Papúa Nueva Guinea",
    "FJ": "Fiyi", "SB": "Islas Salomón", "VU": "Vanuatu",
    "NC": "Nueva Caledonia", "PF": "Polinesia Francesa", "WS": "Samoa",
    "TO": "Tonga", "KI": "Kiribati", "FM": "Micronesia",
    "MH": "Islas Marshall", "PW": "Palaos", "NR": "Nauru", "TV": "Tuvalu",
    "NU": "Niue", "AD": "Andorra", "MC": "Mónaco", "LI": "Liechtenstein",
    "SM": "San Marino", "VA": "Ciudad del Vaticano", "GI": "Gibraltar",
    "FO": "Islas Feroe", "GG": "Guernsey", "JE": "Jersey", "IM": "Isla de Man",
    "XK": "Kosovo", "AF": "Afganistán", "IR": "Irán", "IQ": "Irak",
    "SY": "Siria", "YE": "Yemen", "PS": "Palestina", "TM": "Turkmenistán",
    "BT": "Bután", "MV": "Maldivas", "LC": "Santa Lucía",
    "VC": "San Vicente y las Granadinas", "GD": "Granada", "MS": "Montserrat",
    "TC": "Islas Turcas y Caicos", "VG": "Islas Vírgenes Británicas",
    "FK": "Islas Malvinas", "GS": "Georgia del Sur y Sandwich del Sur",
    "IO": "Territorio Británico del Índico", "PN": "Pitcairn",
    "SH": "Santa Elena", "SJ": "Svalbard y Jan Mayen",
    "TA": "Tristán de Acuña", "WF": "Wallis y Futuna", "YT": "Mayotte",
    "RE": "Reunión", "MQ": "Martinica", "GP": "Guadalupe",
    "PM": "San Pedro y Miquelón", "CW": "Curazao",
    "SX": "San Martín (parte neerlandesa)", "MF": "San Martín (parte francesa)",
    "PR": "Puerto Rico", "GU": "Guam", "VI": "Islas Vírgenes de EE. UU.",
    "AS": "Samoa Americana", "MP": "Islas Marianas del Norte",
    "UM": "Islas menores alejadas de EE. UU.",
}


def _country_name(cc):
    return COUNTRY_NAMES_ES.get(cc, cc)


# Conteos precalculados para las páginas públicas.
_COUNTRY_TOTALS = {}
_COUNTRY_CAT = {}
_CAT_TOTALS = {}
_COUNTRY_CITIES = {}
for _r in RESOURCES:
    _cc = str(_r.get("country") or "US").upper()
    _cat = (_r.get("category") or "").lower()
    _COUNTRY_TOTALS[_cc] = _COUNTRY_TOTALS.get(_cc, 0) + 1
    _COUNTRY_CAT.setdefault(_cc, {})
    _COUNTRY_CAT[_cc][_cat] = _COUNTRY_CAT[_cc].get(_cat, 0) + 1
    _CAT_TOTALS[_cat] = _CAT_TOTALS.get(_cat, 0) + 1
    _city = (_r.get("city") or "").strip()
    if _city:
        _COUNTRY_CITIES.setdefault(_cc, {})
        _COUNTRY_CITIES[_cc][_city] = _COUNTRY_CITIES[_cc].get(_city, 0) + 1

# Títulos-búsqueda: lo que la gente escribe en Google (orden del
# propietario, 2026-12-10 21:27 PST). {place} = ciudad o país.
SEARCH_TITLES_ES = {
    "food": "Banco de alimentos en {place}",
    "pharmacy": "Farmacia en {place}",
    "library": "Biblioteca en {place}",
    "legal_aid": "Ayuda legal gratis en {place}",
    "health": "Clínicas y servicios de salud en {place}",
    "housing": "Ayuda con vivienda y refugios en {place}",
    "clothing": "Ropa gratis en {place}",
    "benefits": "Ayudas y beneficios en {place}",
    "education": "Escuelas y educación en {place}",
    "community_center": "Centro comunitario en {place}",
    "victim_support": "Apoyo a víctimas en {place}",
}
# Frase alternativa de búsqueda (para la descripción), por categoría.
SEARCH_ALT_ES = {
    "food": "Dónde conseguir comida gratis en {place}",
    "housing": "Dónde dormir y refugios en {place}",
    "legal_aid": "Dónde conseguir un abogado gratis en {place}",
}


def _search_title(cat, place):
    pat = SEARCH_TITLES_ES.get(cat)
    if pat:
        return pat.format(place=place)
    return f"{CATEGORY_LABELS_ES.get(cat, cat)} en {place}"


import unicodedata as _ud


def _slugify(s):
    s = _ud.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s or "ciudad"


# Índices por ciudad: slug -> nombre real. Se construyen sobre el
# MISMO conjunto RESOURCES de la API. Los conteos por (país, ciudad,
# categoría) se construyen PEREZOSAMENTE en el primer uso web
# (_city_cat_map), para no gastar memoria en el arranque de la API.
_CITY_SLUG = {}    # cc -> {slug: ciudad}
_CITY_SLUG_R = {}  # (cc, ciudad) -> slug
for _r in RESOURCES:
    _cc = str(_r.get("country") or "US").upper()
    _city = (_r.get("city") or "").strip()
    if not _city:
        continue
    _slug = _slugify(_city)
    _m = _CITY_SLUG.setdefault(_cc, {})
    if _slug in _m and _m[_slug] != _city:
        import zlib as _zlib
        _slug = _slug + "-" + str(_zlib.crc32(_city.encode("utf-8")) % 997)
    _m[_slug] = _city
    _CITY_SLUG_R[(_cc, _city)] = _slug

_CITY_CAT = None


def _city_cat_map():
    """(cc, ciudad) -> {cat: n}; se construye una sola vez, al primer
    uso de una página web que lo necesite."""
    global _CITY_CAT
    if _CITY_CAT is None:
        m = {}
        for _r in RESOURCES:
            _cc = str(_r.get("country") or "US").upper()
            _city = (_r.get("city") or "").strip()
            if not _city:
                continue
            _cat = (_r.get("category") or "").lower()
            d = m.setdefault((_cc, _city), {})
            d[_cat] = d.get(_cat, 0) + 1
        _CITY_CAT = m
    return _CITY_CAT


def _city_url(cc, city):
    slug = _CITY_SLUG_R.get((cc, city)) or _slugify(city)
    return f"/web/ciudad/{cc}/{slug}"


_AD_SLOT = ('<div class="ad-slot" style="border:1px dashed #999;padding:12px;'
            'text-align:center;margin:16px 0;color:#666">Espacio publicitario'
            '<!-- ADS: el propietario pega aquí el código de su red '
            'publicitaria (p. ej. Google AdSense) --></div>')

_WEB_CSS = ("body{font-family:system-ui,Arial,sans-serif;max-width:920px;"
            "margin:0 auto;padding:16px;line-height:1.5;color:#1a1a1a}"
            "header,footer{border-bottom:1px solid #ddd;padding:8px 0}"
            "footer{border-bottom:none;border-top:1px solid #ddd;margin-top:24px;"
            "font-size:.9em;color:#555}"
            "a{color:#0b57d0}h1{font-size:1.5em}h2{font-size:1.2em;margin-top:24px}"
            ".res{border:1px solid #ddd;border-radius:8px;padding:10px 14px;margin:10px 0}"
            ".res h3{margin:0 0 4px}.meta{color:#555;font-size:.92em}"
            "input,select{padding:8px;font-size:1em;margin:4px 0;width:100%;"
            "box-sizing:border-box}button{padding:10px 18px;font-size:1em;"
            "background:#0b57d0;color:#fff;border:0;border-radius:6px;cursor:pointer}"
            ".cols{columns:2;column-gap:24px}.pack{border:1px solid #0b57d0;"
            "border-radius:8px;padding:10px 14px;margin:10px 0}")


def _web_page(title, description, body, path, jsonld=None):
    ld = ""
    if jsonld:
        ld = ('<script type="application/ld+json">'
              + json.dumps(jsonld, ensure_ascii=False) + "</script>")
    robots_meta = ("" if WEB_PUBLIC else
                   '<meta name="robots" content="noindex, nofollow">')
    packs = "".join(
        f'<div class="pack"><strong>{_esc(p["name"])}</strong>: '
        f'{p["credits"]:,} créditos por ${p["price_usd"]:.0f} USD — '
        f'<a href="{_esc(p["payment_link"])}" rel="noopener">Comprar</a></div>'
        for p in CREDIT_PACKS)
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(title)}</title>
<meta name="description" content="{_esc(description)}">
{robots_meta}
<link rel="canonical" href="{PUBLIC_BASE}{_esc(path)}">
<meta property="og:site_name" content="LEGACY AMERICAN">
<meta property="og:title" content="{_esc(title)}">
<meta property="og:description" content="{_esc(description)}">
<meta property="og:type" content="website">
<style>{_WEB_CSS}</style>
{ld}
</head>
<body>
<header><a href="/web"><strong>LEGACY AMERICAN</strong></a> — Directorio mundial de recursos comunitarios verificados</header>
{body}
{_AD_SLOT}
<h2>Acceso completo por API (para organizaciones y agentes de IA)</h2>
<p>Este directorio también se ofrece como API de pago por uso con la llave de prueba pública «demo». Paquetes:</p>
{packs}
<p><a href="/v1/buy">Precios y detalles de la API</a> · <a href="/web">Volver al buscador</a></p>
<footer>© 2026 LEGACY AMERICAN — Abraham Andrés Gregorio Chávez, Owner. Los datos provienen de fuentes oficiales y abiertas citadas en cada registro (incl. OpenStreetMap, licencia ODbL). Verifica siempre el dato antes de actuar; los horarios y teléfonos pueden cambiar.<br><strong>Ley fundacional de LEGACY AMERICAN:</strong> nunca información falsa — cada registro está verificado contra su fuente; lo no verificable no se publica. Prohibido usar estos datos para acosar, intimidar o hacer daño a cualquier persona.<br><strong>Aviso permanente:</strong> La información aquí es solo información general. No sustituye a un profesional calificado — no es un doctor, no es un abogado, no es ningún profesional con licencia. Para tu caso, consulta a un profesional calificado; en una emergencia, contacta a los servicios de emergencia de tu localidad.</footer>
</body>
</html>"""


def _web_search_form(country="", category="", city="", q=""):
    copts = ['<option value="">Todos los países</option>']
    for cc in sorted(_COUNTRY_TOTALS, key=lambda c: -_COUNTRY_TOTALS[c]):
        sel = " selected" if cc == country else ""
        copts.append(f'<option value="{cc}"{sel}>{_esc(_country_name(cc))} '
                     f'({_COUNTRY_TOTALS[cc]:,})</option>')
    kopts = ['<option value="">Todas las categorías</option>']
    for cat in sorted(_CAT_TOTALS, key=lambda c: -_CAT_TOTALS[c]):
        sel = " selected" if cat == category else ""
        label = CATEGORY_LABELS_ES.get(cat, cat)
        kopts.append(f'<option value="{_esc(cat)}"{sel}>{_esc(label)} '
                     f'({_CAT_TOTALS[cat]:,})</option>')
    return f"""<form method="get" action="/web/buscar">
<label>País <select name="country">{''.join(copts)}</select></label>
<label>Categoría <select name="category">{''.join(kopts)}</select></label>
<label>Ciudad <input type="text" name="city" value="{_esc(city)}" placeholder="Ej. Salinas, Madrid, Bogotá"></label>
<label>Palabra clave <input type="text" name="q" value="{_esc(q)}" placeholder="Ej. comida, refugio, farmacia"></label>
<button type="submit">Buscar recursos</button>
</form>"""


def _web_record_html(r):
    cc = str(r.get("country") or "US").upper()
    place = ", ".join(x for x in [r.get("city") or "", r.get("state") or "",
                                  _country_name(cc)] if x)
    lines = [f'<div class="res"><h3>{_esc(str(r.get("name") or ""))}</h3>']
    lines.append(f'<div class="meta">{_esc(CATEGORY_LABELS_ES.get((r.get("category") or "").lower(), r.get("category") or ""))} · {_esc(place)}</div>')
    if r.get("address"):
        lines.append(f'<div>{_esc(str(r["address"]))}</div>')
    if r.get("phone"):
        lines.append(f'<div>Tel.: <a href="tel:{_esc(str(r["phone"]))}">{_esc(str(r["phone"]))}</a></div>')
    if r.get("website"):
        w = str(r["website"])
        href = w if w.startswith("http") else "https://" + w
        lines.append(f'<div><a href="{_esc(href)}" rel="noopener nofollow">{_esc(w)}</a></div>')
    if r.get("services"):
        lines.append(f'<div>{_esc(str(r["services"]))}</div>')
    lines.append("</div>")
    return "".join(lines)


def _web_results(params):
    """Ejecuta la búsqueda pública (sin cobro) con paginación de 50."""
    country = (params.get("country") or [""])[0].strip().upper()
    category = (params.get("category") or [""])[0].strip().lower()
    city = (params.get("city") or [""])[0].strip()
    q = (params.get("q") or [""])[0].strip()
    api_params = {}
    if country:
        api_params["country"] = [country]
    if category:
        api_params["category"] = [category]
    if q:
        api_params["q"] = [q]
    results = filter_resources(api_params)
    if city:
        cl = city.lower()
        results = [r for r in results if cl in (r.get("city") or "").lower()]
    try:
        page_no = max(1, int((params.get("pagina") or ["1"])[0]))
    except (TypeError, ValueError):
        page_no = 1
    per = 50
    total = len(results)
    chunk = results[(page_no - 1) * per: page_no * per]
    from urllib.parse import urlencode
    base_q = {k: v for k, v in
              {"country": country, "category": category, "city": city, "q": q}.items() if v}
    nav = []
    if page_no > 1:
        nav.append(f'<a href="/web/buscar?{urlencode({**base_q, "pagina": page_no - 1})}">« Anterior</a>')
    if page_no * per < total:
        nav.append(f'<a href="/web/buscar?{urlencode({**base_q, "pagina": page_no + 1})}">Siguiente »</a>')
    return total, chunk, " · ".join(nav), page_no


def _web_home():
    total = len(RESOURCES)
    ncountries = len(_COUNTRY_TOTALS)
    cat_links = "".join(
        f'<li><a href="/web/categoria/{_esc(cat)}">{_esc(CATEGORY_LABELS_ES.get(cat, cat))}</a> ({n:,})</li>'
        for cat, n in sorted(_CAT_TOTALS.items(), key=lambda kv: -kv[1]))
    country_links = "".join(
        f'<li><a href="/web/pais/{cc}">{_esc(_country_name(cc))}</a> ({n:,})</li>'
        for cc, n in sorted(_COUNTRY_TOTALS.items(), key=lambda kv: -kv[1])[:60])
    top_combos = sorted(
        ((n, cc, city, cat) for (cc, city), cats in _city_cat_map().items()
         for cat, n in cats.items()),
        key=lambda t: -t[0])[:14]
    frequent = "".join(
        f'<li><a href="{_city_url(cc, city)}/{_esc(cat)}">'
        f'{_esc(_search_title(cat, city))}</a> ({n:,})</li>'
        for n, cc, city, cat in top_combos)
    body = f"""<h1>Directorio mundial de recursos comunitarios verificados</h1>
<p><strong>{total:,}</strong> recursos verificados en <strong>{ncountries}</strong> países: comida, ropa, refugios, salud, farmacias, bibliotecas, ayuda legal y más. Gratis para el público.</p>
{_web_search_form()}
<h2>Búsquedas frecuentes</h2>
<ul class="cols">{frequent}</ul>
<h2>Categorías</h2>
<ul>{cat_links}</ul>
<h2>Países con más recursos</h2>
<ul class="cols">{country_links}</ul>"""
    jsonld = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": "LEGACY AMERICAN",
        "alternateName": "LEGACY AMERICAN — Directorio mundial de recursos",
        "url": PUBLIC_BASE + "/web",
        "potentialAction": {
            "@type": "SearchAction",
            "target": PUBLIC_BASE + "/web/buscar?q={search_term_string}",
            "query-input": "required name=search_term_string",
        },
    }
    return _web_page(
        "Directorio mundial de recursos comunitarios verificados — LEGACY AMERICAN",
        f"Busca entre {total:,} recursos comunitarios verificados en {ncountries} países: comida, refugios, salud, farmacias, bibliotecas y ayuda legal. Gratis.",
        body, "/web", jsonld)


def _web_search_page(params):
    total, chunk, nav, page_no = _web_results(params)
    country = (params.get("country") or [""])[0].strip().upper()
    category = (params.get("category") or [""])[0].strip().lower()
    city = (params.get("city") or [""])[0].strip()
    q = (params.get("q") or [""])[0].strip()
    form = _web_search_form(country, category, city, q)
    items = "".join(_web_record_html(r) for r in chunk) or "<p>Sin resultados con esos criterios. Prueba con menos filtros.</p>"
    body = f"""<h1>Resultados de búsqueda</h1>
{form}
<p><strong>{total:,}</strong> recursos encontrados. Página {page_no}.</p>
{items}
<p>{nav}</p>"""
    desc_bits = [f"{total:,} recursos"]
    if category:
        desc_bits.append(CATEGORY_LABELS_ES.get(category, category))
    if country:
        desc_bits.append("en " + _country_name(country))
    if city:
        desc_bits.append("en " + city)
    return _web_page("Resultados — Directorio LEGACY AMERICAN",
                     " · ".join(desc_bits) + ". Directorio mundial de recursos comunitarios verificados.",
                     body, "/web/buscar")


def _web_country_page(cc):
    cc = cc.upper()
    if cc not in _COUNTRY_TOTALS:
        return None
    name = _country_name(cc)
    cats = "".join(
        f'<li><a href="/web/pais/{cc}/{_esc(cat)}">{_esc(CATEGORY_LABELS_ES.get(cat, cat))}</a> ({n:,})</li>'
        for cat, n in sorted(_COUNTRY_CAT[cc].items(), key=lambda kv: -kv[1]))
    cities = sorted(_COUNTRY_CITIES.get(cc, {}).items(), key=lambda kv: -kv[1])[:40]
    city_links = "".join(
        f'<li><a href="{_city_url(cc, c)}">{_esc(c)}</a> ({n:,})</li>'
        for c, n in cities)
    body = f"""<h1>Recursos comunitarios en {name}</h1>
<p><strong>{_COUNTRY_TOTALS[cc]:,}</strong> recursos verificados en {name}.</p>
{_web_search_form(country=cc)}
<h2>Categorías en {name}</h2>
<ul>{cats}</ul>
<h2>Ciudades principales</h2>
<ul class="cols">{city_links}</ul>"""
    jsonld = {"@context": "https://schema.org", "@type": "BreadcrumbList",
              "itemListElement": [
                  {"@type": "ListItem", "position": 1, "name": "Directorio",
                   "item": PUBLIC_BASE + "/web"},
                  {"@type": "ListItem", "position": 2, "name": name,
                   "item": f"{PUBLIC_BASE}/web/pais/{cc}"}]}
    return _web_page(f"Recursos comunitarios en {name} — LEGACY AMERICAN",
                     f"{_COUNTRY_TOTALS[cc]:,} recursos comunitarios verificados en {name}: comida, refugios, salud, farmacias, bibliotecas y más.",
                     body, f"/web/pais/{cc}", jsonld)


def _web_country_category_page(cc, cat, params):
    cc = cc.upper()
    cat = cat.lower()
    if cc not in _COUNTRY_CAT or cat not in _COUNTRY_CAT[cc]:
        return None
    name = _country_name(cc)
    label = CATEGORY_LABELS_ES.get(cat, cat)
    p = dict(params)
    p["country"] = [cc]
    p["category"] = [cat]
    total, chunk, _nav, page_no = _web_results(p)
    from urllib.parse import urlencode
    nav = []
    if page_no > 1:
        nav.append(f'<a href="/web/pais/{cc}/{_esc(cat)}?{urlencode({"pagina": page_no - 1})}">« Anterior</a>')
    if page_no * 50 < total:
        nav.append(f'<a href="/web/pais/{cc}/{_esc(cat)}?{urlencode({"pagina": page_no + 1})}">Siguiente »</a>')
    items = "".join(_web_record_html(r) for r in chunk)
    title = _search_title(cat, name)
    body = f"""<h1>{_esc(title)}</h1>
<p><strong>{total:,}</strong> registros. Página {page_no}.</p>
{items}
<p>{' · '.join(nav)}</p>
<p><a href="/web/pais/{cc}">Ver todas las categorías de {name}</a></p>"""
    return _web_page(title,
                     f"{title}: direcciones, teléfonos y horarios de {total:,} recursos verificados. LEGACY AMERICAN.",
                     body, f"/web/pais/{cc}/{cat}")


def _web_city_page(cc, slug):
    """Portada de una ciudad: enlaces con los títulos-búsqueda de cada
    categoría presente en esa ciudad."""
    cc = cc.upper()
    city = _CITY_SLUG.get(cc, {}).get(slug)
    if city is None:
        return None
    name = _country_name(cc)
    cats = _city_cat_map().get((cc, city), {})
    total = sum(cats.values())
    links = "".join(
        f'<li><a href="{_city_url(cc, city)}/{_esc(cat)}">'
        f'{_esc(_search_title(cat, city))}</a> ({n:,})</li>'
        for cat, n in sorted(cats.items(), key=lambda kv: -kv[1]))
    body = f"""<h1>Recursos y ayudas en {_esc(city)}, {_esc(name)}</h1>
<p><strong>{total:,}</strong> recursos verificados en {_esc(city)}. Elige lo que buscas:</p>
<ul>{links}</ul>
<p><a href="/web/pais/{cc}">Ver todo {_esc(name)}</a></p>"""
    jsonld = {"@context": "https://schema.org", "@type": "BreadcrumbList",
              "itemListElement": [
                  {"@type": "ListItem", "position": 1, "name": "Directorio",
                   "item": PUBLIC_BASE + "/web"},
                  {"@type": "ListItem", "position": 2, "name": name,
                   "item": f"{PUBLIC_BASE}/web/pais/{cc}"},
                  {"@type": "ListItem", "position": 3, "name": city,
                   "item": PUBLIC_BASE + _city_url(cc, city)}]}
    return _web_page(f"Recursos y ayudas en {city}, {name}",
                     f"Qué ayudas hay en {city}: bancos de alimentos, farmacias, bibliotecas, ayuda legal y más recursos verificados ({total:,}). LEGACY AMERICAN.",
                     body, _city_url(cc, city), jsonld)


def _web_city_category_page(cc, slug, cat, params):
    """Página de contenido con el TÍTULO = la búsqueda de la persona
    (p. ej. «Banco de alimentos en Salinas») y los recursos reales de
    esa ciudad y categoría."""
    cc = cc.upper()
    cat = cat.lower()
    city = _CITY_SLUG.get(cc, {}).get(slug)
    if city is None or cat not in _city_cat_map().get((cc, city), {}):
        return None
    name = _country_name(cc)
    p = dict(params)
    p["country"] = [cc]
    p["category"] = [cat]
    p["city"] = [city]
    total, chunk, _nav, page_no = _web_results(p)
    from urllib.parse import urlencode
    base = f"{_city_url(cc, city)}/{cat}"
    nav = []
    if page_no > 1:
        nav.append(f'<a href="{base}?{urlencode({"pagina": page_no - 1})}">« Anterior</a>')
    if page_no * 50 < total:
        nav.append(f'<a href="{base}?{urlencode({"pagina": page_no + 1})}">Siguiente »</a>')
    items = "".join(_web_record_html(r) for r in chunk)
    title = _search_title(cat, city)
    alt = SEARCH_ALT_ES.get(cat, "").format(place=city)
    alt_html = f"<p>{_esc(alt)}: aquí está la lista verificada.</p>" if alt else ""
    body = f"""<h1>{_esc(title)}</h1>
{alt_html}
<p><strong>{total:,}</strong> recursos verificados en {_esc(city)}, {_esc(name)}. Página {page_no}.</p>
{items}
<p>{' · '.join(nav)}</p>
<p><a href="{_city_url(cc, city)}">Ver todas las ayudas de {_esc(city)}</a> · <a href="/web/pais/{cc}">Ver todo {_esc(name)}</a></p>"""
    desc = (f"{title}: direcciones, teléfonos y horarios de {total:,} "
            f"recursos verificados en {city}, {name}. LEGACY AMERICAN.")
    jsonld = {"@context": "https://schema.org", "@type": "BreadcrumbList",
              "itemListElement": [
                  {"@type": "ListItem", "position": 1, "name": "Directorio",
                   "item": PUBLIC_BASE + "/web"},
                  {"@type": "ListItem", "position": 2, "name": name,
                   "item": f"{PUBLIC_BASE}/web/pais/{cc}"},
                  {"@type": "ListItem", "position": 3, "name": city,
                   "item": PUBLIC_BASE + _city_url(cc, city)},
                  {"@type": "ListItem", "position": 4, "name": title,
                   "item": PUBLIC_BASE + base}]}
    return _web_page(title, desc, body, base, jsonld)


def _web_category_page(cat):
    cat = cat.lower()
    if cat not in _CAT_TOTALS:
        return None
    label = CATEGORY_LABELS_ES.get(cat, cat)
    rows = [(cc, cats[cat]) for cc, cats in _COUNTRY_CAT.items() if cat in cats]
    rows.sort(key=lambda kv: -kv[1])
    links = "".join(
        f'<li><a href="/web/pais/{cc}/{_esc(cat)}">{_esc(_country_name(cc))}</a> ({n:,})</li>'
        for cc, n in rows)
    title = _search_title(cat, "el mundo")
    body = f"""<h1>{_esc(title)}</h1>
<p><strong>{_CAT_TOTALS[cat]:,}</strong> registros en {len(rows)} países.</p>
<ul class="cols">{links}</ul>"""
    return _web_page(title,
                     f"{title}: {_CAT_TOTALS[cat]:,} registros verificados en {len(rows)} países. LEGACY AMERICAN.",
                     body, f"/web/categoria/{cat}")


def _web_sitemap_urls():
    urls = ["/web"]
    for cat in _CAT_TOTALS:
        urls.append(f"/web/categoria/{cat}")
    for cc in _COUNTRY_TOTALS:
        urls.append(f"/web/pais/{cc}")
        for cat in _COUNTRY_CAT[cc]:
            urls.append(f"/web/pais/{cc}/{cat}")
    for (cc, city), cats in _city_cat_map().items():
        if sum(cats.values()) >= 5:
            urls.append(_city_url(cc, city))
            for cat, n in cats.items():
                if n >= 2:
                    urls.append(f"{_city_url(cc, city)}/{cat}")
    return urls


_SITEMAP_PART = 45000


def _web_sitemap(part=None):
    """Sin publicar (WEB_PUBLIC=False): sitemap vacío. Publicada: un
    solo archivo si cabe en el límite de 50,000 URL por sitemap; si no,
    /sitemap.xml es el índice y /sitemap-N.xml las partes."""
    if not WEB_PUBLIC:
        return ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                '</urlset>')
    urls = _web_sitemap_urls()
    if len(urls) <= _SITEMAP_PART:
        if part is not None:
            return None
        chunk = urls
    else:
        nparts = (len(urls) + _SITEMAP_PART - 1) // _SITEMAP_PART
        if part is None:
            body = ['<?xml version="1.0" encoding="UTF-8"?>',
                    '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
            for i in range(1, nparts + 1):
                body.append(f"<sitemap><loc>{PUBLIC_BASE}/sitemap-{i}.xml</loc></sitemap>")
            body.append("</sitemapindex>")
            return "\n".join(body)
        if part < 1 or part > nparts:
            return None
        chunk = urls[(part - 1) * _SITEMAP_PART: part * _SITEMAP_PART]
    body = ['<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in chunk:
        body.append(f"<url><loc>{PUBLIC_BASE}{u}</loc></url>")
    body.append("</urlset>")
    return "\n".join(body)


def _web_robots():
    if not WEB_PUBLIC:
        # Web NO publicada (orden del propietario): no indexar nada.
        return "User-agent: *\nDisallow: /web\nDisallow: /sitemap.xml\n"
    return ("User-agent: *\nAllow: /\n"
            f"Sitemap: {PUBLIC_BASE}/sitemap.xml\n")


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "LegacyAmericanAPI/0.1"

    def log_message(self, fmt, *args):  # silencio en consola salvo errores
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            raw = json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8")
        elif isinstance(body, str):
            raw = body.encode("utf-8")
        else:
            raw = body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-API-Key")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(raw)

    def _api_key(self, parsed, params):
        key = self.headers.get("X-API-Key")
        if not key:
            key = (params.get("key") or [None])[0]
        return key

    def _require_key(self, parsed, params, path):
        """Devuelve (key, saldo) o envía el error y devuelve None."""
        key = self._api_key(parsed, params)
        if not key:
            self._send(401, {"error": "Falta la llave API (encabezado X-API-Key).", "how_to_buy": "/v1/buy"})
            return None
        if not _rate_ok(key):
            self._send(429, {"error": "Límite de velocidad por llave excedido.", "retry_after_seconds": 60})
            return None
        ok, saldo = charge(key, path)
        if saldo is None:
            self._send(401, {"error": "Llave API no válida.", "how_to_buy": "/v1/buy"})
            return None
        if not ok:
            self._send(402, {"error": "Créditos insuficientes.", "credits_remaining": saldo, "how_to_buy": "/v1/buy"})
            return None
        log_usage(key, path, params)
        return key, saldo

    # ------------------------------------------------------ MCP (JSON-RPC 2.0)
    def _mcp_result(self, req_id, result):
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    def _mcp_error(self, req_id, code, message, data=None):
        err = {"code": code, "message": message}
        if data is not None:
            err["data"] = data
        return {"jsonrpc": "2.0", "id": req_id, "error": err}

    def _mcp_dispatch(self, msg, parsed, qs_params):
        """Procesa un mensaje JSON-RPC 2.0. Devuelve la respuesta, o None si
        es una notificación (las notificaciones no llevan respuesta)."""
        if not isinstance(msg, dict) or not isinstance(msg.get("method"), str):
            bad_id = msg.get("id") if isinstance(msg, dict) else None
            return self._mcp_error(bad_id, -32600, "Invalid Request: se esperaba un objeto JSON-RPC 2.0 con 'method'.")
        method = msg["method"]
        req_id = msg.get("id")
        params = msg.get("params") or {}

        if method.startswith("notifications/"):
            return None

        if method == "initialize":
            client_version = params.get("protocolVersion") if isinstance(params, dict) else None
            version = client_version if client_version in MCP_PROTOCOL_VERSIONS else MCP_PROTOCOL_VERSIONS[-1]
            return self._mcp_result(req_id, {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {
                    "name": "legacy-american-api",
                    "version": VERSION,
                    "owner": OWNER_NAME,
                    "brand": BRAND,
                },
            })

        if "id" not in msg:  # cualquier otra notificación: se acepta en silencio
            return None

        if method == "ping":
            return self._mcp_result(req_id, {})

        if method == "tools/list":
            return self._mcp_result(req_id, {"tools": MCP_TOOLS})

        if method == "tools/call":
            return self._mcp_call_tool(req_id, params, parsed, qs_params)

        return self._mcp_error(req_id, -32601, f"Method not found: {method}")

    def _mcp_call_tool(self, req_id, params, parsed, qs_params):
        if not isinstance(params, dict) or not params.get("name"):
            return self._mcp_error(req_id, -32602, "Invalid params: falta 'name' de la herramienta.")
        name = params["name"]
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            return self._mcp_error(req_id, -32602, "Invalid params: 'arguments' debe ser un objeto.")
        if name not in MCP_TOOL_PATHS:
            return self._mcp_error(req_id, -32602, f"Unknown tool: {name}")
        # Mismo cobro que REST: misma llave y mismo costo por llamada.
        key = self._api_key(parsed, qs_params)
        if not key:
            return self._mcp_error(req_id, -32000, "Falta la llave API (encabezado X-API-Key).", {"how_to_buy": "/v1/buy"})
        ok, saldo = charge(key, MCP_TOOL_PATHS[name])
        if saldo is None:
            return self._mcp_error(req_id, -32000, "Llave API no válida.", {"how_to_buy": "/v1/buy"})
        if not ok:
            return self._mcp_error(req_id, -32000, "Créditos insuficientes.", {"credits_remaining": saldo, "how_to_buy": "/v1/buy"})
        log_usage(key, MCP_TOOL_PATHS[name], {
            k: [str(v)] for k, v in args.items()
            if v is not None and k in ("county", "country", "category", "q")
        })

        if name == "search_resources":
            res_params = {
                k: [str(v)] for k, v in args.items()
                if v is not None and k in ("county", "country", "category", "q", "limit", "offset")
            }
            results = filter_resources(res_params)
            page, meta = paginate(res_params, results)
            payload = {
                "count": meta["total"],
                **meta,
                "results": page,
                "credits_remaining": saldo,
                "dataset_note_es": _DATA_NOTE,
                "notice_es": AVISO_ES,
            }
        else:  # draft_letter
            facts = args.get("facts")
            if facts is None:
                return self._mcp_result(req_id, {
                    "content": [{"type": "text", "text": "Error: falta el argumento 'facts'."}],
                    "isError": True,
                })
            payload = build_letter_outline(str(args.get("case_type") or "generic"), facts)
            payload["credits_remaining"] = saldo

        return self._mcp_result(req_id, {
            "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
            "structuredContent": payload,
            "isError": False,
        })

    def _handle_mcp(self, parsed, qs_params):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            msg = json.loads(raw.decode("utf-8"))
        except Exception:
            return self._send(200, self._mcp_error(None, -32700, "Parse error: el cuerpo debe ser JSON-RPC 2.0 válido."))
        if isinstance(msg, list):  # lote JSON-RPC (clientes antiguos)
            responses = [r for r in (self._mcp_dispatch(m, parsed, qs_params) for m in msg) if r is not None]
            if not responses:
                return self._send(202, b"")
            return self._send(200, responses)
        resp = self._mcp_dispatch(msg, parsed, qs_params)
        if resp is None:  # notificación: 202 Accepted, sin cuerpo
            return self._send(202, b"")
        return self._send(200, resp)

    def do_OPTIONS(self):
        self._send(204, b"")

    def do_GET(self):
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        path = parsed.path.rstrip("/") or "/"

        if path == "/":
            return self._send(200, {
                "service": SERVICE_NAME,
                "brand": BRAND,
                "owner": OWNER_NAME,
                "version": VERSION,
                "status": "prototype",
                "foundational_law_es": (
                    "LEY FUNDACIONAL DE LEGACY AMERICAN (Cláusula Primera): "
                    "(1) Nunca información falsa: todo registro está "
                    "verificado contra su fuente, asentada en el campo "
                    "«source»; lo no verificable va a cuarentena y no se "
                    "sirve. (2) Prohibido el bullying, el acoso y cualquier "
                    "uso para hacer daño; el abuso de una llave se corta "
                    "sin reembolso. (3) Todo legal: nada de datos "
                    "inventados, nada chueco, nada corrupto. La "
                    "re-verificación diaria automática sostiene esta ley."
                ),
                "permanent_notice_es": AVISO_ES,
                "permanent_notice_en": AVISO_EN,
                "pricing": {
                    "credit_price_usd": PRICE_PER_CREDIT_USD,
                    "costs_in_credits": COSTS,
                    "packs": CREDIT_PACKS,
                },
                "endpoints": {
                    "GET /": "Información del servicio",
                    "GET /v1/resources?county=&country=&category=&q=&limit=&offset=": "Directorio verificado MUNDIAL de recursos comunitarios (1 crédito). Filtro por país con «country» (ISO 3166-1 alfa-2: US, MX, ES, ...). Respuesta paginada: limit por defecto 200 (máx. 1,000); metadatos total/limit/offset/returned.",
                    "POST /v1/draft-letter": "Esquema de carta formal de reclamo por plantilla (2 créditos)",
                    "GET /v1/balance": "Saldo de créditos de tu llave (gratis)",
                    "GET /v1/usage": "Registro de uso por llamada (solo propietario, encabezado X-Admin-Key)",
                    "GET /v1/buy": "Precios y cómo comprar créditos",
                    "GET /mcp": "Descripción estilo MCP para integración de agentes",
                    "GET /landing": "Página pública de precios",
                    "GET /web": "Buscador PÚBLICO para personas (sin llave): buscar recursos por país, ciudad y categoría",
                    "GET /web/pais/{CC}": "Página pública de un país con sus categorías y conteos",
                    "GET /web/categoria/{categoria}": "Página pública de una categoría con conteos por país",
                    "GET /sitemap.xml": "Mapa del sitio público para buscadores",
                    "GET /robots.txt": "Reglas para buscadores",
                },
                "auth": "Encabezado X-API-Key en cada llamada a /v1/*",
                "demo_key_policy_es": (
                    "La llave «demo» es la llave pública de evaluación y su saldo "
                    "NO SE ACABA NUNCA: se repone automáticamente cada día UTC "
                    "hasta 500 créditos y, si en cualquier momento baja de 50, se "
                    "repone al instante hasta 500. Las llaves pagadas (paquetes "
                    "de /v1/buy) NO se recargan solas: se acaban y el cliente "
                    "compra otro paquete. Todas las llaves tienen un techo "
                    "antiabuso de 300 llamadas por minuto."
                ),
            })

        if path == "/health":
            # Chequeo de salud de la plataforma (blindaje): sin llave y sin
            # costo. Si el proceso cae, Render lo reinicia solo y al
            # arrancar recarga la misma data desde el repositorio.
            return self._send(200, {
                "status": "ok",
                "service": SERVICE_NAME,
                "version": VERSION,
                "resources": len(RESOURCES),
                "countries": len(_COUNTRY_TOTALS),
            })

        if path == "/landing":
            try:
                with open(LANDING_FILE, "r", encoding="utf-8") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            except FileNotFoundError:
                return self._send(404, {"error": "index.html no encontrado"})

        if path == "/mcp":
            return self._send(200, {
                "name": "legacy-american-api",
                "description_es": "Herramientas de pago por uso para agentes de IA: directorio verificado MUNDIAL de recursos comunitarios y esquemas de cartas formales de reclamo.",
                "transport": "HTTP JSON; autenticación con encabezado X-API-Key",
                "tools": [
                    {
                        "name": "search_resources",
                        "method": "GET /v1/resources",
                        "cost_credits": 1,
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "county": {"type": "string", "description": "Monterey, Santa Cruz, San Benito, Santa Clara, Statewide o Federal"},
                                "country": {"type": "string", "description": "Código de país ISO 3166-1 alfa-2, p. ej. US, MX, CA, ES, BR"},
                                "category": {"type": "string", "enum": ["food", "clothing", "housing", "legal_aid", "victim_support", "benefits", "health", "education", "library", "pharmacy", "community_center"]},
                                "q": {"type": "string", "description": "Texto libre de búsqueda"},
                            },
                        },
                    },
                    {
                        "name": "draft_letter_outline",
                        "method": "POST /v1/draft-letter",
                        "cost_credits": 2,
                        "inputSchema": {
                            "type": "object",
                            "required": ["case_type", "facts"],
                            "properties": {
                                "case_type": {"type": "string", "enum": sorted(LETTER_TEMPLATES.keys())},
                                "facts": {"type": "string", "description": "Hechos del caso, tal como los relata el cliente"},
                            },
                        },
                    },
                ],
            })

        if path == "/v1/buy":
            stripe_link = os.environ.get("STRIPE_PAYMENT_LINK", "")
            if not stripe_link:
                try:
                    with open(os.path.join(BASE_DIR, "payment-link.txt"), encoding="utf-8") as fh:
                        # payment-link.txt registra los tres enlaces (uno por
                        # línea, rotulados); el campo simple usa el primero
                        # (Arranque). Cada paquete trae el suyo en "packs".
                        m = re.search(r"https://buy\.stripe\.com/\S+", fh.read())
                        stripe_link = m.group(0) if m else ""
                except OSError:
                    stripe_link = ""
            if not stripe_link:
                # Respaldo: payment-link.txt está en .dockerignore y el
                # Dockerfile no lo copia, así que en producción el archivo
                # puede no existir; cada paquete ya trae su enlace.
                stripe_link = next(
                    (p.get("payment_link") for p in CREDIT_PACKS if p.get("payment_link")), "")
            stripe_on = bool(os.environ.get("STRIPE_SECRET_KEY") or stripe_link)
            return self._send(200, {
                "service": SERVICE_NAME,
                "owner": OWNER_NAME,
                "how_it_works_es": "Cada llamada consume créditos. 1 crédito = $0.05 USD. /v1/resources cuesta 1 crédito; /v1/draft-letter cuesta 2 créditos; /v1/balance es gratis. La llave pública «demo» se repone sola cada día (500 créditos) para evaluación; los créditos comprados con estos paquetes se suman a la llave del cliente y no se recargan solos.",
                "packs": CREDIT_PACKS,
                "payment": {
                    "provider": "Stripe",
                    "status": "active" if stripe_on else "pending_owner_activation",
                    "payment_link": stripe_link or None,
                    # Enlaces de pago creados por el propietario en Stripe
                    # (modo live) el 2026-11-30 y verificados activos:
                    # Arranque $5.00 / 100 créditos, Profesional $40.00 /
                    # 1,000 créditos y Volumen $300.00 / 10,000 créditos.
                    # Cada paquete trae su enlace en "packs"; el registro
                    # completo vive en payment-link.txt.
                    "note_es": None if stripe_on else "Los pagos en vivo se activan cuando el propietario conecte su cuenta de Stripe (modo live + cuenta bancaria). Mientras tanto, las llaves se emiten manualmente.",
                },
                "manual_keys_es": "Para obtener una llave durante el prototipo, contacta al propietario.",
            })

        if path == "/v1/balance":
            key = self._api_key(parsed, params)
            saldo = balance_of(key) if key else None
            if saldo is None:
                return self._send(401, {"error": "Llave API no válida o ausente."})
            log_usage(key, "/v1/balance", params)
            return self._send(200, {"credits_remaining": saldo})

        if path == "/v1/usage":
            admin = os.environ.get("ADMIN_KEY", "")
            if not admin:
                return self._send(503, {"error": "Registro de uso no habilitado: el propietario debe definir ADMIN_KEY en el servidor."})
            given = self.headers.get("X-Admin-Key") or ""
            if not secrets.compare_digest(given, admin):
                return self._send(401, {"error": "Se requiere el encabezado X-Admin-Key válido."})
            limit, _off = _page_params(params)
            recent, totals = read_usage(limit)
            return self._send(200, {
                "service": SERVICE_NAME,
                "usage": totals,
                "recent": recent,
                "note_es": "Registro por llamada desde el último despliegue (el disco de Render es efímero: el historial se reinicia al redesplegar). Las llaves de pago se identifican por propietario y hash corto, nunca completas.",
            })

        if path == "/v1/resources":
            got = self._require_key(parsed, params, "/v1/resources")
            if got is None:
                return
            _, saldo = got
            results = filter_resources(params)
            page, meta = paginate(params, results)
            return self._send(200, {
                "count": meta["total"],
                **meta,
                "results": page,
                "credits_remaining": saldo,
                "dataset_note_es": _DATA_NOTE,
                "notice_es": AVISO_ES,
            })

        # ------------------------------------------ web pública (sin llave)
        if path == "/web":
            return self._send(200, _web_home(), "text/html; charset=utf-8")

        if path == "/web/buscar":
            return self._send(200, _web_search_page(params),
                              "text/html; charset=utf-8")

        if path.startswith("/web/pais/"):
            parts = [p for p in path.split("/") if p]
            if len(parts) == 3:
                page_html = _web_country_page(parts[2])
            elif len(parts) == 4:
                page_html = _web_country_category_page(parts[2], parts[3], params)
            else:
                page_html = None
            if page_html is None:
                return self._send(404, {"error": "Ruta no encontrada", "path": path})
            return self._send(200, page_html, "text/html; charset=utf-8")

        if path.startswith("/web/categoria/"):
            parts = [p for p in path.split("/") if p]
            page_html = _web_category_page(parts[2]) if len(parts) == 3 else None
            if page_html is None:
                return self._send(404, {"error": "Ruta no encontrada", "path": path})
            return self._send(200, page_html, "text/html; charset=utf-8")

        if path.startswith("/web/ciudad/"):
            parts = [p for p in path.split("/") if p]
            if len(parts) == 4:
                page_html = _web_city_page(parts[2], parts[3])
            elif len(parts) == 5:
                page_html = _web_city_category_page(parts[2], parts[3],
                                                    parts[4], params)
            else:
                page_html = None
            if page_html is None:
                return self._send(404, {"error": "Ruta no encontrada", "path": path})
            return self._send(200, page_html, "text/html; charset=utf-8")

        if path == "/sitemap.xml":
            return self._send(200, _web_sitemap(), "application/xml; charset=utf-8")

        _sm = re.fullmatch(r"/sitemap-(\d+)\.xml", path)
        if _sm:
            sm_body = _web_sitemap(int(_sm.group(1)))
            if sm_body is None:
                return self._send(404, {"error": "Ruta no encontrada", "path": path})
            return self._send(200, sm_body, "application/xml; charset=utf-8")

        if path == "/robots.txt":
            return self._send(200, _web_robots(), "text/plain; charset=utf-8")

        return self._send(404, {"error": "Ruta no encontrada", "path": path})

    def do_POST(self):
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        path = parsed.path.rstrip("/") or "/"

        if path == "/mcp":
            return self._handle_mcp(parsed, params)

        if path == "/v1/draft-letter":
            got = self._require_key(parsed, params, "/v1/draft-letter")
            if got is None:
                return
            _, saldo = got
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                return self._send(400, {"error": "El cuerpo debe ser JSON válido: {case_type, facts}"})
            case_type = str(payload.get("case_type") or "generic")
            facts = payload.get("facts")
            if facts is None:
                return self._send(400, {"error": "Falta el campo 'facts'."})
            outline = build_letter_outline(case_type, facts)
            outline["credits_remaining"] = saldo
            return self._send(200, outline)

        return self._send(404, {"error": "Ruta no encontrada", "path": path})


def main():
    if len(sys.argv) >= 4 and sys.argv[1] == "--create-key":
        key = create_key(sys.argv[2], int(sys.argv[3]))
        print(f"Llave creada para {sys.argv[2]} con {sys.argv[3]} créditos:\n{key}")
        return
    load_keys()  # crea keys.json con la llave demo si no existe
    port = int(os.environ.get("PORT", "8791"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"{SERVICE_NAME} v{VERSION} escuchando en http://0.0.0.0:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
