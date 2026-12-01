# MCP — Transporte JSON-RPC 2.0 (POST /mcp)

**Fecha:** 2026-11-30 (America/Los_Angeles)
**Servidor:** `server.py` — LEGACY AMERICAN API, propietario Abraham Andrés Gregorio Chávez
**Estado:** implementado y probado localmente. Cero dependencias (solo biblioteca estándar de Python).

## Qué se implementó

Además de la descripción informativa que ya devolvía `GET /mcp`, el servidor ahora
habla el protocolo MCP real (Streamable HTTP) en **`POST /mcp`**, con JSON-RPC 2.0:

| Método | Comportamiento |
|---|---|
| `initialize` | Negocia `protocolVersion` (soporta `2024-11-05`, `2025-03-26`, `2025-06-18`; si el cliente pide otra, responde la más reciente soportada). Devuelve `capabilities.tools.listChanged=false` y `serverInfo`: `name` = `legacy-american-api`, `version`, `owner` = Abraham Andrés Gregorio Chávez, `brand` = LEGACY AMERICAN. |
| `notifications/initialized` (y cualquier `notifications/*`) | Se acepta sin respuesta: HTTP **202**, cuerpo vacío. |
| `ping` | Responde `result: {}`. |
| `tools/list` | Devuelve las dos herramientas con su `inputSchema` (ver salidas abajo). |
| `tools/call` | Ejecuta la herramienta reutilizando la lógica REST existente (ver abajo). |
| Método desconocido | Error JSON-RPC **-32601** (Method not found). |
| JSON inválido | Error JSON-RPC **-32700** (Parse error). |
| Lote (array JSON-RPC, clientes antiguos) | Procesa cada mensaje y devuelve solo las respuestas (las notificaciones se omiten). |

### Herramientas expuestas (mapeadas a la lógica existente, sin duplicarla)

| Herramienta MCP | Lógica reutilizada | Costo |
|---|---|---|
| `search_resources` (args: `county`, `category`, `q`) | `filter_resources()` — los mismos filtros de `GET /v1/resources` | 1 crédito |
| `draft_letter` (args: `case_type`, `facts`) | `build_letter_outline()` — la misma de `POST /v1/draft-letter` | 2 créditos |

La respuesta de `tools/call` trae el resultado en dos formas: `content[0].text`
(JSON serializado, lo que leen todos los clientes MCP) y `structuredContent`
(el mismo objeto, para clientes recientes). Si a la herramienta le falta un
argumento de ejecución (p. ej. `facts`), responde `result` con `isError: true`.

### Cobro por llamada (metering) en MCP

- La llave se acepta igual que en REST: encabezado **`X-API-Key`** (o `?key=`).
- El descuento usa la misma función `charge()` y la misma tabla de costos
  (`COSTS`), mapeando cada herramienta a su ruta REST equivalente.
- Errores de cobro/autenticación = error JSON-RPC **-32000** con `data.how_to_buy = "/v1/buy"`:
  - sin llave → `"Falta la llave API (encabezado X-API-Key)."`
  - llave inválida → `"Llave API no válida."`
  - saldo insuficiente → `"Créditos insuficientes."` con `data.credits_remaining`.

### Diseño

- **Sin estado (stateless):** no se emiten IDs de sesión (`Mcp-Session-Id`);
  cada petición es independiente, como permite la especificación Streamable HTTP.
- **Endpoints REST intactos:** no se modificó ninguna ruta existente
  (`GET /`, `/landing`, `/mcp` GET, `/v1/buy`, `/v1/balance`, `/v1/resources`,
  `POST /v1/draft-letter`); la regresión REST se verificó en las pruebas 12 y 13.

## Pruebas (2026-11-30)

- Copia aislada del proyecto en `/tmp/mcp-test` con su propio `keys.json`
  (la llave `demo` se siembra con 25 créditos), puerto **8799**.
  No se tocaron los servidores de 8791/8792 ni el `keys.json` real.
- Cliente de prueba: script Python con `urllib` enviando JSON-RPC 2.0 real.
- Secuencia de saldos verificada: demo 25 → `search_resources` −1 → **24** →
  `draft_letter` −2 → **22** → REST `GET /v1/resources` −1 → **21**.
- Resultado: **las 13 pruebas pasaron** (handshake, notificación 202, ping,
  tools/list, ambas tools/call, decrementos, errores sin llave / llave inválida /
  créditos insuficientes / método desconocido, y regresión REST).

### Salida exacta de las pruebas

```text

===== 1) initialize -> HTTP 200 =====
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "protocolVersion": "2025-03-26",
    "capabilities": {
      "tools": {
        "listChanged": false
      }
    },
    "serverInfo": {
      "name": "legacy-american-api",
      "version": "0.1.0-prototype",
      "owner": "Abraham Andrés Gregorio Chávez",
      "brand": "LEGACY AMERICAN"
    }
  }
}

===== 2) notifications/initialized -> HTTP 202 =====
(sin cuerpo)

===== 3) ping -> HTTP 200 =====
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": {}
}

===== 4) tools/list -> HTTP 200 (nombres) =====
[
  "search_resources",
  "draft_letter"
]
[
  {
    "name": "search_resources",
    "title": "Buscar recursos comunitarios verificados",
    "description": "Searches the LEGACY AMERICAN verified directory of California community resources (food, clothing, housing/shelter, legal aid, victim support, benefits, health). Costs 1 credit per call; requires the X-API-Key header.",
    "inputSchema": {
      "type": "object",
      "properties": {
        "county": {
          "type": "string",
          "description": "County filter: Monterey, Santa Cruz, San Benito, Santa Clara, Statewide or Federal"
        },
        "category": {
          "type": "string",
          "description": "Category filter, e.g. food, clothing, housing, legal_aid, victim_support, benefits, health"
        },
        "q": {
          "type": "string",
          "description": "Free-text search over name, city, county and services"
        }
      }
    }
  },
  {
    "name": "draft_letter",
    "title": "Esquema de carta formal de reclamo",
    "description": "Returns a template-based outline for a formal complaint letter (sections, legal basis, evidence checklist). Not legal advice. Costs 2 credits per call; requires the X-API-Key header.",
    "inputSchema": {
      "type": "object",
      "required": [
        "case_type",
        "facts"
      ],
      "properties": {
        "case_type": {
          "type": "string",
          "enum": [
            "consumer_complaint",
            "generic",
            "insurance_claim",
            "victim_compensation",
            "wage_theft"
          ],
          "description": "Tipo de caso / case type"
        },
        "facts": {
          "type": "string",
          "description": "Hechos del caso, tal como los relata el cliente"
        }
      }
    }
  }
]

===== 5) GET /v1/balance (demo) -> HTTP 200 =====
{
  "credits_remaining": 25
}

===== 6) tools/call search_resources -> HTTP 200 =====
{
  "isError": false,
  "count": 4,
  "credits_remaining": 24,
  "nombres": [
    "Community FoodBank of San Benito",
    "My Father's Place",
    "The Salvation Army — Hollister Corps",
    "Fishes & Loaves"
  ]
}

===== 7) tools/call draft_letter -> HTTP 200 =====
{
  "isError": false,
  "case_type": "wage_theft",
  "secciones": [
    "Introduction",
    "Statement of Facts",
    "Legal Basis",
    "Demand",
    "Closing"
  ],
  "credits_remaining": 22
}

===== 8) tools/call SIN llave -> HTTP 200 =====
{
  "jsonrpc": "2.0",
  "id": 6,
  "error": {
    "code": -32000,
    "message": "Falta la llave API (encabezado X-API-Key).",
    "data": {
      "how_to_buy": "/v1/buy"
    }
  }
}

===== 9) tools/call llave inválida -> HTTP 200 =====
{
  "jsonrpc": "2.0",
  "id": 7,
  "error": {
    "code": -32000,
    "message": "Llave API no válida.",
    "data": {
      "how_to_buy": "/v1/buy"
    }
  }
}

===== 10) tools/call créditos insuficientes -> HTTP 200 =====
{
  "jsonrpc": "2.0",
  "id": 8,
  "error": {
    "code": -32000,
    "message": "Créditos insuficientes.",
    "data": {
      "credits_remaining": 1,
      "how_to_buy": "/v1/buy"
    }
  }
}

===== 11) método desconocido -> HTTP 200 =====
{
  "jsonrpc": "2.0",
  "id": 9,
  "error": {
    "code": -32601,
    "message": "Method not found: resources/list"
  }
}

===== 12) GET / -> HTTP 200 =====
{
  "service": "LEGACY AMERICAN API — Recursos y Documentos para Agentes de IA",
  "owner": "Abraham Andrés Gregorio Chávez",
  "version": "0.1.0-prototype"
}

===== 13) GET /v1/resources?county=Monterey -> HTTP 200 =====
{
  "count": 16,
  "credits_remaining": 21
}

TODAS LAS PRUEBAS MCP + REST PASARON
```

## Qué le falta a un cliente MCP / al registro

1. **URL pública HTTPS del endpoint**: los clientes y el Official MCP Registry
   necesitan la dirección pública del despliegue (p. ej. `https://<dominio>/mcp`).
   El transporte ya está listo; falta apuntar el `server.json` del despliegue a
   esa URL cuando el hosting esté en vivo.
2. **Llave API propia**: cada cliente debe enviar su llave en el encabezado
   `X-API-Key` (la llave `demo` con 25 créditos sirve para evaluación; las
   llaves de clientes se emiten con `python3 server.py --create-key "Nombre" N`).
3. **Sin sesión**: el servidor es stateless; los clientes no deben esperar
   encabezado `Mcp-Session-Id` tras el `initialize`.
4. **Transporte solo JSON (sin SSE)**: las respuestas se devuelven como JSON
   directo (permitido por la especificación cuando no hay streaming del
   servidor); no se ofrece el canal SSE opcional de `GET /mcp` (esa ruta sigue
   devolviendo la descripción informativa del servicio).
