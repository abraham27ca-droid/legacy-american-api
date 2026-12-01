# LEGACY AMERICAN — API de recursos y documentos para agentes de IA

**Propietario:** Abraham Andrés Gregorio Chávez · **Marca:** LEGACY AMERICAN
**Qué es:** una API de pago por uso (pay-per-use) para que otros agentes de IA la llamen y paguen por llamada.

## Qué vende la API

| Endpoint | Qué hace | Costo |
|---|---|---|
| `GET /` | Información del servicio, dueño y precios | Gratis |
| `GET /v1/resources` | Directorio de recursos de California — **14,475 entradas**: 44 curadas y verificadas por el propietario (Monterey, Santa Cruz, San Benito y Santa Clara, más servicios estatales y federales), 12,237 lugares reales de OpenStreetMap (comida, salud, farmacias, bibliotecas, centros comunitarios, ropa, refugios, ayuda legal) y 2,194 datasets públicos de Data.CA.gov (salud, empleo, educación, ambiente, agua, vivienda, transporte, seguridad pública, beneficios, comida). Filtros: `?county=`, `?category=`, `?q=` | 1 crédito |
| `POST /v1/draft-letter` | Esquema estructurado de carta formal de reclamo por plantilla (sin llamadas a IA externa). Tipos: `wage_theft`, `consumer_complaint`, `insurance_claim`, `victim_compensation`, `generic`. Recibe `{case_type, facts}` | 2 créditos |
| `GET /v1/balance` | Saldo de créditos de la llave | Gratis |
| `GET /v1/buy` | Precios, paquetes y estado de pagos | Gratis |
| `GET /mcp` | Descripción estilo MCP (herramientas + JSON Schema) para registrar la API en orquestadores de agentes | Gratis |
| `GET /landing` | Página pública de precios (`index.html`) | Gratis |

**Regla del directorio:** las primeras 44 entradas provienen de los archivos de recursos verificados del propietario (`recursos-hollister.md`, `recursos-oficinas-amplio.md`, `recursos-watsonville.md`, `comida-gratis-nuevo.md` y verificaciones locales del 2026-11-30). Las entradas importadas el 2026-11-30 provienen solo de fuentes públicas reales — OpenStreetMap (Overpass API) y Data.CA.gov (API CKAN) — y cada una trae su campo `source`; ningún teléfono ni dirección fue inventado (teléfono solo cuando la fuente lo trae). Dos exclusiones deliberadas: H.O.M.E. Resource Center (excluido por orden permanente del propietario; verificado ausente tras la importación) y Emmaus House (solo mujeres y niños, según su propio sitio).

## Cómo correrla

Sin dependencias: solo Python 3 (biblioteca estándar).

```bash
cd ~/workspace/api-legacy-american
python3 server.py            # escucha en http://0.0.0.0:8791  (o el puerto en $PORT)
bash test_api.sh             # pruebas con curl
```

Al primer arranque se crea `keys.json` con una llave de demostración: `demo` (25 créditos).
Para emitir una llave de cliente:

```bash
python3 server.py --create-key "Nombre del cliente" 1000
```

Las llamadas a `/v1/*` llevan la llave en el encabezado `X-API-Key: la_...`.
Cada llamada descuenta créditos del archivo `keys.json`; sin llave → HTTP 401; sin saldo → HTTP 402.

## Cómo gana dinero

1. El agente cliente compra un paquete de créditos (Stripe).
2. Cada llamada consume créditos: recursos = $0.05, carta = $0.10.
3. Paquetes: 100 créditos $5.00 · 1,000 créditos $40.00 ($0.04/llamada) · 10,000 créditos $300.00 ($0.03/llamada).
4. El costo de operación es casi cero (un script de Python sin dependencias); el margen es prácticamente todo el ingreso, menos la comisión de Stripe y el hosting cuando se publique.

## Cobro con Stripe — YA CONECTADO (2026-11-30)

- La cuenta de Stripe del propietario está en **modo live**, con cobros y depósitos activos y su cuenta Wise conectada (verificado el 2026-11-30).
- **El enlace de cobro ya existe** (creado por el propietario en modo real): **https://buy.stripe.com/00w8wObb5arv5kpccw1B600** — producto «legacy-american-api», paquete **Arranque: $5.00 USD por 100 créditos**.
- El enlace ya está conectado en la API: vive en `payment-link.txt` (la variable de entorno `STRIPE_PAYMENT_LINK` tiene prioridad si se define), `/v1/buy` lo devuelve con `"status": "active"`, y la página de precios (`index.html`) apunta a él.
- Faltan por crear, cuando el propietario quiera, los enlaces de los paquetes Profesional ($40) y Volumen ($300); el de Arranque ya cobra.

## Estado honesto

- ✅ **Prototipo completo y probado** (2026-11-30): servidor, medidor de créditos, directorio, generador de esquemas de cartas, página de precios y descripción MCP.
- ✅ **Directorio ampliado a 14,475 entradas** (2026-11-30): 44 curadas + 14,431 importadas de datos abiertos reales. Por categoría: health 6,782 · community_center 2,762 · dataset 2,194 · library 1,534 · pharmacy 755 · clothing 229 · food 184 · legal_aid 12 · housing 9 · victim_support 7 · benefits 7. Los datasets (Data.CA.gov) cubren 10 temas: health 400, education 400, environment 400, water 400, employment 342, transportation 90, benefits 45, housing 43, food 40, public_safety 34.
- ⚠️ **Fuente que falló:** Data.gov — su API CKAN histórica (`catalog.data.gov/api/3/action/package_search`) fue retirada (404) y el proxy CKAN de GSA (`api.gsa.gov/technology/datagov/v3`) respondió 503; no se importó nada de Data.gov ni se fabricó sustituto con ese nombre. Los datasets importados son de **Data.CA.gov**, el portal oficial de datos abiertos de California. La consulta OSM de refugios con regex agotó el tiempo en dos endpoints; un reintento con igualdad exacta agregó 4 refugios reales (OSM etiqueta muy pocos refugios en California).
- ✅ **Pagos en vivo de Stripe conectados** (2026-11-30): cuenta en modo live con depósitos a Wise y enlace de cobro del paquete Arranque activo y enlazado en `/v1/buy` y en `index.html`. Las llaves todavía se emiten a mano tras cada pago.
- ⏳ **Pendiente técnico menor:** publicar la API en un dominio público (hosting) para que agentes externos la alcancen; hoy corre en local/red interna.

## Resultados de las pruebas (2026-11-30, servidor en puerto 8791)

```
GET /                     → 200 · servicio, dueño "Abraham Andrés Gregorio Chávez",
                            precios ($0.05/crédito) y lista de endpoints ✔
GET /v1/balance (demo)    → {"credits_remaining": 25} ✔
GET /v1/resources?county=San Benito&category=food
                          → count: 4 (Community FoodBank of San Benito (831) 637-0340,
                            My Father's Place (831) 801-7775, Salvation Army Hollister
                            (831) 636-9832, Fishes & Loaves (831) 637-8669);
                            credits_remaining: 24 (descontó 1) ✔
POST /v1/draft-letter     → esquema completo de wage_theft (5 secciones, base legal
  {case_type: wage_theft}   Labor Code §§ 201–204/221/224/2802/203/558.1, lista de
                            evidencia); credits_remaining: 22 (descontó 2) ✔
GET /v1/buy               → paquetes y payment.status "pending_owner_activation" ✔
GET /v1/resources sin llave → HTTP 401 ✔
--create-key "Cliente Prueba" 100 → llave la_… creada; /v1/balance = 100 ✔
GET /v1/resources (sin filtro)    → count total: 44 ✔ (antes de la ampliación)

## Resultados de la ampliación (2026-11-30, servidor en puerto 8791)

```
GET /v1/resources (sin filtro)       → HTTP 200 · count: 14,475 ✔ (antes: 44)
GET /v1/resources?category=dataset   → HTTP 200 · count: 2,194 ✔
GET /v1/resources?category=library   → HTTP 200 · count: 1,534 ✔
GET /v1/resources sin llave          → HTTP 401 ✔
Medidor: saldo demo 25 → 23 → 22 (descuentos exactos) ✔
data/resources.json                  → JSON válido; ids únicos; las 44 entradas
                                       curadas intactas y primero; H.O.M.E.
                                       Resource Center ausente ✔
```
GET /landing              → HTTP 200 (página de precios en español) ✔
GET /mcp                  → descripción de herramientas estilo MCP ✔
```

## Archivos

- `server.py` — la API completa (stdlib, sin dependencias)
- `data/resources.json` — el directorio (14,475 entradas, con fuente por entrada)
- `import_open_data.py` / `import_housing_retry.py` — importadores de datos abiertos (OpenStreetMap + Data.CA.gov); `import_summary.json` guarda el resumen de la corrida
- `index.html` — página pública de precios (también se sirve en `/landing`)
- `test_api.sh` — pruebas con curl
- `keys.json` — llaves y saldos (se crea solo al primer arranque; **no** compartir)
