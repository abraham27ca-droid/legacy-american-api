#!/usr/bin/env bash
# Pruebas rápidas de la API LEGACY AMERICAN.
# Uso:  bash test_api.sh [puerto]     (default 8791; la llave demo se crea sola)
set -u
PORT="${1:-8791}"
BASE="http://127.0.0.1:${PORT}"
KEY="demo"

echo "== GET / =="
curl -s "${BASE}/" | head -c 600; echo; echo
echo "== GET /v1/balance (llave demo) =="
curl -s "${BASE}/v1/balance" -H "X-API-Key: ${KEY}"; echo; echo
echo "== GET /v1/resources?county=San Benito&category=food =="
curl -s "${BASE}/v1/resources?county=San%20Benito&category=food" -H "X-API-Key: ${KEY}"; echo; echo
echo "== POST /v1/draft-letter (wage_theft) =="
curl -s -X POST "${BASE}/v1/draft-letter" -H "X-API-Key: ${KEY}" \
  -H "Content-Type: application/json" \
  -d '{"case_type":"wage_theft","facts":"Trabajé del 2 al 11 de noviembre de 2026; $19/hora más $1.40 por paquete; no me pagaron nada."}'
echo; echo
echo "== GET /v1/buy =="
curl -s "${BASE}/v1/buy"; echo; echo
echo "== GET /v1/resources SIN llave (debe dar 401) =="
curl -s -o /dev/null -w "HTTP %{http_code}\n" "${BASE}/v1/resources"
echo "== GET /v1/balance final (el medidor descontó 1 + 2 créditos) =="
curl -s "${BASE}/v1/balance" -H "X-API-Key: ${KEY}"; echo
