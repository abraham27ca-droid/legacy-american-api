# LEGACY AMERICAN API

**Pay-per-use API for AI agents: a verified U.S. community-resources directory — 198,933 resources — and formal complaint-letter outlines, over REST and MCP.**

- 🌐 **Live server:** https://legacy-american-api.onrender.com
- 🔌 **MCP endpoint (Streamable HTTP):** `https://legacy-american-api.onrender.com/mcp`
- 📋 **Pricing page:** https://legacy-american-api.onrender.com/landing
- 🏷️ **Registry name:** `io.github.abraham27ca-droid/legacy-american-api` (see `server.json`)
- 👤 **Owner:** Abraham Andrés Gregorio Chávez · **Brand:** LEGACY AMERICAN

AI agents burn time and tokens hunting for trustworthy, real-world service data. This API sells them the answer directly: real food banks, clinics, treatment facilities, housing programs, legal aid, shelters and benefits offices — plus structured outlines for formal complaint letters — metered per call, in credits.

---

## Try it free

Use the public demo key **`demo`** (25 credits) as the `X-API-Key` header and run a real query right now:

```bash
curl "https://legacy-american-api.onrender.com/v1/resources?q=food+bank" -H "X-API-Key: demo"
```

Or call `search_resources` over MCP with the same key. When the demo credits run out, grab a credit pack in [Pricing](#pricing) below.

## Connect in 30 seconds (MCP)

The server speaks real MCP (Streamable HTTP, JSON-RPC 2.0) — no local install, no dependencies. Paste this into any MCP client config (Claude Desktop, Cursor, Cline, VS Code, …):

```json
{
  "mcpServers": {
    "legacy-american-api": {
      "url": "https://legacy-american-api.onrender.com/mcp",
      "headers": {
        "X-API-Key": "YOUR_API_KEY"
      }
    }
  }
}
```

### MCP tools

| Tool | What it does | Cost |
|---|---|---|
| `search_resources` | Search the verified directory. Args: `county` (Monterey, Santa Cruz, San Benito, Santa Clara, Statewide, Federal), `category` (`food`, `clothing`, `housing`, `legal_aid`, `victim_support`, `benefits`, `health`, `education`, `pharmacy`, `library`, `community_center`), `q` (free text) | 1 credit |
| `draft_letter` | Structured outline of a formal complaint letter. Args: `case_type` (`wage_theft`, `consumer_complaint`, `insurance_claim`, `victim_compensation`, `generic`), `facts` | 2 credits |

## REST API

Base URL: `https://legacy-american-api.onrender.com` — send your key as `X-API-Key: la_...` (or `?key=`).

| Endpoint | What it does | Cost |
|---|---|---|
| `GET /` | Service info, owner, pricing | Free |
| `GET /v1/resources?county=&category=&q=` | The verified directory (see below) | 1 credit |
| `POST /v1/draft-letter` | Letter outline by template — body: `{case_type, facts}` | 2 credits |
| `GET /v1/balance` | Your key's credit balance | Free |
| `GET /v1/buy` | Packs, prices and payment status | Free |
| `GET /mcp` | Human-readable MCP description (tools + JSON Schema) | Free |
| `POST /mcp` | MCP JSON-RPC 2.0 endpoint (Streamable HTTP) | per tool |
| `GET /landing` | Public pricing page | Free |

No key → HTTP 401 · Out of credits → HTTP 402 · MCP billing errors return JSON-RPC `-32000` with `how_to_buy: /v1/buy`.

## Live example

A real query against the live server — repeat it yourself with the free `demo` key (25 credits):

```http
GET /v1/resources?q=food bank
X-API-Key: demo
```

That call returns **37 results**. The first one:

```text
Eastmont Community Center - Food Bank
Category: food
Address:  701 Hoefner Avenue, Los Angeles, CA 90022
Phone:    +1-323-726-7998
Hours:    Mo-Fr 09:00-11:00
Source:   OpenStreetMap
```

Real places, real phone numbers, real hours — that is what 1 credit buys.

## The directory: 198,933 verified resources

Every entry carries its `source`. Nothing is fabricated: phone numbers and addresses appear only when the source provides them. **94.8% of entries carry a phone number; 98% carry a street address.**

| Source | Entries | What it is |
|---|---:|---|
| NCES — National Center for Education Statistics (Common Core of Data 2024-25) | **99,846** | Public schools across the U.S. |
| SAMHSA — FindTreatment.gov | **20,326** | Substance-use and mental-health treatment facilities across the U.S. |
| HRSA — U.S. Health Resources & Services Administration | **17,743** | Federally funded health centers |
| IMLS — Institute of Museum and Library Services (Public Libraries Survey FY2022) | **16,716** | Public libraries across the U.S. |
| ACF Head Start — U.S. Department of Health and Human Services | **16,139** | Head Start and early-childhood program locations |
| HUD — U.S. Department of Housing and Urban Development | **13,991** | Housing counseling agencies and HUD housing programs |
| OpenStreetMap (Overpass API) | **12,169** | Real mapped places across California: food banks, clinics, pharmacies, libraries, community centers, clothing, shelters, legal aid |
| U.S. Department of Veterans Affairs (VHA) | **1,685** | VA health facilities |
| Bureau of Indian Education — U.S. Department of the Interior | **185** | BIE schools |
| Indian Health Service — U.S. Department of Health and Human Services | **89** | IHS health facilities |
| Hand-verified by the owner | **44** | Curated services in Monterey, Santa Cruz, San Benito and Santa Clara counties, plus state and federal programs — verified against the owner's local resource files and on-the-ground checks (2026-11-30) |
| **Total** | **198,933** | |

By category: education 116,170 · health 46,574 · library 18,244 · housing 14,000 · community_center 2,752 · pharmacy 754 · clothing 229 · food 184 · legal_aid 12 · benefits 7 · victim_support 7.

## Pricing

**1 credit = $0.05 USD.** A resource search costs $0.05; a letter outline costs $0.10.

| Pack | Credits | Price | Effective per search | Buy |
|---|---:|---:|---:|---|
| **Starter (Arranque)** | 100 | **$5.00** | $0.05 | **[Buy with Stripe →](https://buy.stripe.com/00w8wObb5arv5kpccw1B600)** |
| Professional (Profesional) | 1,000 | $40.00 | $0.04 | **[Buy with Stripe →](https://buy.stripe.com/3cIaEW2Ez8jnfZ3ekE1B601)** |
| Volume (Volumen) | 10,000 | $300.00 | $0.03 | **[Buy with Stripe →](https://buy.stripe.com/00w8wOa71arv3ch4K41B602)** |

### Get an API key

1. Buy a credit pack (Stripe link above).
2. Your API key (`la_...`) is issued for the purchased amount.
3. Call the API with the `X-API-Key` header — each call deducts credits automatically. Check your balance anytime at `GET /v1/balance`.

Payments run on the owner's live Stripe account (charges and payouts enabled).

---

## 📸 Also from LEGACY AMERICAN: California — Coast & Valleys, 2027 Collection

The same eye behind this API also shoots the land it serves. **California: Coast & Valleys — 2027 Collection** is a digital bundle of original photography by Abraham Andrés Gregorio Chávez: an estuary at sunset, golden hills with grazing cattle, a green valley after the rain, a sky on fire — shot on California's Central Coast and in its inland valleys. No stock photos, no AI: real light, real land.

**The bundle (instant download, US$24 launch price):**

- **2027 wall calendar** — print-ready PDF, 14 pages, US Letter landscape (11×8.5 in): cover, all 12 months each with its own photograph and a clean Sunday-first month grid, plus a credits page.
- **9 printable wall-art files** — high-quality JPGs with a spec sheet, sized for 5×7 in and 8×10 in photo paper, including one panoramic piece.
- **License:** personal use — print for your home or office, and gift prints. Resale and commercial use of the files are not included.

**[Buy the collection with Stripe →](https://buy.stripe.com/5kQ3cu92X8jn6otccw1B603)**

## Run it yourself

Zero dependencies — Python 3 standard library only.

```bash
python3 server.py            # listens on $PORT (default 8791)
bash test_api.sh             # curl smoke tests
python3 server.py --create-key "Client name" 1000   # issue a client key
```

On first run, `keys.json` is created with a demo key (`demo`, 25 credits). The directory loads from `data/resources.json` + `data/resources-2.json` … `data/resources-54.json` (198,933 entries total).

## Files

- `server.py` — the complete API (REST + MCP transport, credit metering)
- `data/resources*.json` — the directory, 198,933 entries, source on every entry
- `server.json` — official MCP Registry metadata for this server
- `index.html` — public pricing page (also served at `/landing`)
- `import_open_data.py` / `import_housing_retry.py` — the open-data importers (OpenStreetMap + Data.CA.gov)
- `MCP-TRANSPORTE.md` — MCP transport design and test log (13/13 protocol tests passed, 2026-11-30)
- `test_api.sh` — smoke tests

---

**LEGACY AMERICAN** — built and owned by Abraham Andrés Gregorio Chávez. Data sources: SAMHSA, HRSA, ACF Head Start, HUD, U.S. Department of Veterans Affairs, and OpenStreetMap contributors (ODbL). Directory refreshed weekly.
