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
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "data", "resources.json")
KEYS_FILE = os.path.join(BASE_DIR, "keys.json")
USAGE_LOG_FILE = os.path.join(BASE_DIR, "usage-log.jsonl")
LANDING_FILE = os.path.join(BASE_DIR, "index.html")

OWNER_NAME = "Abraham Andrés Gregorio Chávez"
BRAND = "LEGACY AMERICAN"
SERVICE_NAME = "LEGACY AMERICAN API — Recursos y Documentos para Agentes de IA"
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


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_keys():
    if not os.path.exists(KEYS_FILE):
        seed = {
            "keys": {
                "demo": {
                    "owner": "Demo (llave de prueba, 25 créditos)",
                    "credits": 25,
                    "calls": 0,
                    "created": _now(),
                }
            }
        }
        save_keys(seed)
        return seed
    with open(KEYS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_keys(data):
    tmp = KEYS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, KEYS_FILE)


def create_key(owner, credits):
    key = "la_" + secrets.token_urlsafe(24)
    with _lock:
        data = load_keys()
        data["keys"][key] = {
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
        rec = data["keys"].get(key)
        if rec is None:
            return False, None
        if rec["credits"] < cost:
            return False, rec["credits"]
        rec["credits"] -= cost
        rec["calls"] += 1
        save_keys(data)
        return True, rec["credits"]


def balance_of(key):
    with _lock:
        data = load_keys()
        rec = data["keys"].get(key)
        return None if rec is None else rec["credits"]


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
        rec = load_keys()["keys"].get(key) or {}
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
with open(DATA_FILE, "r", encoding="utf-8") as f:
    _DATA = json.load(f)
RESOURCES = list(_DATA["resources"])


def _part_number(path):
    m = re.search(r"resources-(\d+)\.json$", os.path.basename(path))
    return int(m.group(1)) if m else 0


# Carga TODAS las partes data/resources-*.json que existan, en orden numérico.
for _p in sorted(glob.glob(os.path.join(BASE_DIR, "data", "resources-*.json")),
                 key=_part_number):
    with open(_p, "r", encoding="utf-8") as f:
        RESOURCES.extend(json.load(f)["resources"])

# Índice ligero en memoria (expansión 2026-12-09, 198,933 registros):
# cubetas por categoría y texto de búsqueda («haystack») precalculado por
# registro. Antes, cada consulta de texto libre recorría TODOS los
# registros reconstruyendo su texto de búsqueda en cada llamada
# (~160-315 ms por consulta con 82 mil registros). El haystack incluye
# además estado y dirección, para que buscar por ZIP o por estado
# devuelva coincidencias precisas al instante.
# Expansión MUNDIAL (2026-12-10): todo registro lleva campo «country»
# (código ISO 3166-1 alfa-2). Los registros anteriores a la expansión son
# de EE. UU. y no traían el campo: se normalizan aquí a "US" al cargar,
# sin reescribir los archivos. Cubeta por país para el filtro ?country=.
_BY_CATEGORY = {}
_BY_COUNTRY = {}
_HAY = []
for _i, _r in enumerate(RESOURCES):
    _r.setdefault("country", "US")
    _BY_CATEGORY.setdefault((_r.get("category") or "").lower(), []).append(_i)
    _BY_COUNTRY.setdefault(str(_r.get("country") or "US").upper(), []).append(_i)
    _HAY.append(" ".join(
        str(_r.get(k) or "") for k in
        ("name", "city", "county", "services", "state", "address", "country")).lower())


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
        if q and q not in _HAY[i]:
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
                "dataset_note_es": _DATA["note"],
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
                },
                "auth": "Encabezado X-API-Key en cada llamada a /v1/*",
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
                "how_it_works_es": "Cada llamada consume créditos. 1 crédito = $0.05 USD. /v1/resources cuesta 1 crédito; /v1/draft-letter cuesta 2 créditos; /v1/balance es gratis.",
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
                "dataset_note_es": _DATA["note"],
            })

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
