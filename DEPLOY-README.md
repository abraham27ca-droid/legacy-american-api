# LEGACY AMERICAN API — Paquete de despliegue (deployment)

Propietario: **Abraham Andrés Gregorio Chávez** · Marca: **LEGACY AMERICAN**
Repositorio previsto: `abraham27ca-droid/legacy-american-api` en GitHub
(**todavía no creado**: la app de GitHub conectada a Muse no tiene permiso de
crear repositorios — devolvió 403 «Resource not accessible by integration» el
2026-11-30 — y no tiene ningún repositorio accesible; la selección de
repositorios quedó pendiente desde el 2026-11-28).

## Estado (2026-11-30)

- La API funciona y está probada en local (`python3 server.py`, puerto `$PORT`, default 8791).
- **Todavía NO tiene URL pública.** Desde la máquina de trabajo no se pudo abrir un túnel
  público: la red de esa máquina pasa por un proxy de salida que bloquea los túneles
  (Cloudflare Tunnel, SSH, bore, localtunnel y tunnelmole fallaron todos por esa causa).
- Por eso este paquete deja todo listo para publicar con **una sola acción del propietario**:
  conectar el repositorio a una plataforma gratuita (Render, Fly.io o DigitalOcean).

## Paso 0 — Crear el repositorio (una sola vez, 1 minuto)

Elegir UNA de estas dos:
- Crear el repo público `legacy-american-api` en https://github.com/new (cuenta
  `abraham27ca-droid`) y avisar a Mathy: ella sube todos los archivos del paquete
  en una sola operación con el conector de GitHub ya conectado.
- O completar la instalación de la app de GitHub de Muse seleccionando
  repositorios: https://github.com/apps/meta-muse-ai/installations/new

## La única acción que falta (elegir UNA plataforma)

### Opción A — Render (gratis, la más simple)
1. Entrar a https://dashboard.render.com y registrarse/iniciar sesión **con GitHub**
   (la cuenta `abraham27ca-droid`).
2. **New + → Web Service → Build and deploy from a Git repository →**
   seleccionar `legacy-american-api`.
3. Render lee `render.yaml` solo (runtime Python, `python3 server.py`, plan free).
   Confirmar con **Create Web Service**.
4. (Opcional, para cobrar) En **Environment**, agregar `STRIPE_PAYMENT_LINK` con el
   enlace de pago de Stripe cuando exista.
5. La URL pública queda como `https://legacy-american-api.onrender.com`.
   Nota honesta: el plan free de Render duerme tras ~15 min sin uso y despierta en
   ~1 min en la primera llamada.

### Opción B — Fly.io (gratis con tarjeta para verificar cuenta)
1. Instalar `flyctl` y registrarse: https://fly.io/docs/hands-on/install-flyctl/
2. En la carpeta del proyecto: `fly launch --copy-config --no-deploy` y luego `fly deploy`.
   El archivo `fly.toml` ya trae la configuración (región `sjc`, puerto 8791, HTTPS).

### Opción C — DigitalOcean App Platform
1. Entrar a https://cloud.digitalocean.com/apps → **Create App** → GitHub →
   `abraham27ca-droid/legacy-american-api`.
2. DigitalOcean detecta el `Dockerfile` incluido. Elegir el plan básico/free si aparece,
   región San Francisco (SFO), y **Create Resources**.
3. (El propietario ya tiene datos de una cuenta de DigitalOcean en su nota de iCloud
   «HERRAMIENTAS NECESARIAS EN EL IPHONE»; esa nota no está en esta máquina, por eso
   esta ruta necesita su inicio de sesión.)

### Opción D — Cloudflare (alternativa)
Conectar la cuenta de Cloudflare en Muse (el conector aparece `not_connected`) y
crear un túnel con nombre (named tunnel) o un Worker; el túnel rápido sin cuenta no
funciona desde la máquina de trabajo por el proxy de salida.

## Después de publicar (importante)

1. **Anotar la URL pública** y reemplazar en `server.json` el valor
   `https://REPLACE-WITH-PUBLIC-URL/mcp` por la URL real.
2. **Actualizar los datos** (cuando el directorio crezca): reemplazar
   `data/resources.json` por la versión nueva y reiniciar/re-desplegar el servicio.
   El servidor carga los datos al arrancar; no hay que tocar código.
   En GitHub: subir el archivo nuevo al repo y la plataforma re-despliega sola.
3. **Persistencia de llaves y créditos:** `keys.json` se crea en el disco local del
   servicio. En plataformas con disco efímero (Render/Fly sin volumen) los saldos se
   reinician en cada despliegue. Para producción: montar un volumen persistente para
   `keys.json` o mover las llaves a una base externa. La llave `demo` (25 créditos)
   se siembra sola al arrancar si no existe `keys.json`.

## Directorios de agentes (descubrimiento)

Orden correcto: **primero la URL pública, después los listados.**

1. **Official MCP Registry** — https://registry.modelcontextprotocol.io
   - Se publica con la CLI `mcp-publisher` y el archivo `server.json` (ya preparado).
   - Comandos: `mcp-publisher login github` (inicia sesión con la cuenta GitHub del
     propietario — **este paso solo lo puede hacer él**) y `mcp-publisher publish`.
   - El nombre ya reservado en el manifiesto: `io.github.abraham27ca-droid/legacy-american-api`.
   - ⚠️ Nota técnica honesta: hoy `GET /mcp` devuelve una *descripción* estilo MCP en
     JSON, no el protocolo MCP completo (JSON-RPC `initialize` / `tools/list` /
     `tools/call`). Antes de publicar en el registro conviene agregar ese transporte
     a `server.py`; si no, los clientes MCP no podrán ejecutar las herramientas
     aunque el listado exista.
2. **Glama** — https://glama.ai/mcp
   - Ingesta automáticamente el Official MCP Registry y también indexa repos de
     GitHub. Ruta manual: iniciar sesión con GitHub en glama.ai y agregar el repo
     (paso del propietario, requiere su login).
3. **PulseMCP** — https://www.pulsemcp.com/submit
   - **Envíos pausados** desde el 2026-09-03, sin fecha de reapertura. PulseMCP
     indica que indexará automáticamente lo publicado en el Official MCP Registry.
4. **Smithery** — https://smithery.ai
   - Publicar requiere iniciar sesión con GitHub y conectar el repositorio
     (paso del propietario). Para servidores remotos pide la URL pública en vivo.
5. **mcp.so** — https://mcp.so/submit
   - El formulario pide la URL del repositorio y una cuenta en el sitio; en las
     revisiones de noviembre de 2026 la vía gratuita no era visible y solo se
     ofrecía el envío pagado de **$39** (publicación inmediata). Vía alterna sin
     costo: comentar el repo en el issue de admisión del mantenedor,
     https://github.com/chatmcp/mcpso/issues/1 (usa la identidad GitHub del
     propietario; hacerlo cuando la URL pública ya exista).

## Variables de entorno

| Variable | Para qué |
|---|---|
| `PORT` | Puerto del servidor (las plataformas lo asignan; local: 8791) |
| `STRIPE_PAYMENT_LINK` | Enlace de pago de Stripe; aparece en `GET /v1/buy` y activa el estado de pagos |
| `STRIPE_SECRET_KEY` | (Futuro) llave de Stripe si se automatiza la emisión de llaves tras el pago |
