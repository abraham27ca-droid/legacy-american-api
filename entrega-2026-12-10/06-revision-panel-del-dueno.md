# PARA REVISIÓN DE ANDRÉS — 1. EL PANEL DEL DUEÑO

**Estado: DISEÑO PARA APROBACIÓN. El panel visual NO está publicado ni
activado. Nada entra en vivo hasta que Andrés lo revise y apruebe
parte por parte (orden del 2026-12-10 21:29 PST).**

Lo único que ya existe en el servidor (desde antes de esta orden) es la
ruta técnica `GET /v1/usage`, protegida por la **LLAVE MAESTRA**
(ADMIN_KEY): sin esa clave responde 503 (apagada). La llave maestra la
fija **solo Andrés** en el panel de Render; Mathy no la conoce, no la
ha fijado y no la guarda.

**Arquitectura definitiva de llaves (orden del dueño, 2026-12-10
21:34 PST):**
1. **Una sola llave pública** para todas las personas y usuarios: es
   la única llave que se entrega, y sirve **solo para consultar** la
   API.
2. Esa llave pública **no entra al panel — jamás**: cero capacidades
   de administración.
3. **La llave maestra es solo de Andrés**: es la única que abre el
   panel y todos los controles (saldos, límites, apagado, registro de
   uso). Solo él la tiene; nadie más. **Es secreta: nunca se comparte,
   nunca se muestra, nunca queda escrita en ningún papel ni mensaje.**
4. **Cada llave que se vende responde a la llave maestra**: desde el
   panel, la maestra abre TODO el control sobre las llaves vendidas —
   ver su uso llamada por llamada, ponerles límites y **cortarlas sin
   reembolso** cuando aplique la cláusula de compartición o cambio de
   patrón (§3 bis de las normas).

Verificado en el código: la llave pública no abre ninguna ruta de
administración (el registro de uso exige el encabezado X-Admin-Key con
la llave maestra del entorno, no la llave de consulta), y no existe
ninguna ruta pública para crear llaves ni cambiar saldos.

## Qué muestra el panel (diseño)

| Sección | Qué muestra |
|---|---|
| **Saldo** | Créditos actuales de la llave demo y de cada llave pagada; créditos consumidos hoy / en el mes |
| **Uso** | Registro de llamadas una por una: fecha y hora, llave usada, ruta consultada, filtros (país, ciudad, categoría), créditos cobrados |
| **Recargas** | Historial de recargas automáticas de la demo y de compras de paquetes, con fecha y monto |
| **Datos** | Total de recursos, número de países, última re-verificación diaria y cambios aplicados |
| **Seguridad** | Estado del interruptor de la llave, límites vigentes, IPs con más consumo, accesos al propio panel |

## Qué controla el dueño desde el panel (diseño)

- **Recargar** la llave demo o una llave pagada, con la cantidad que él decida.
- **Poner límites**: tope de créditos por día y tope de llamadas por minuto.
- **Apagar la llave** (interruptor general) y volverla a encender, al instante.
- **Actualizar y agregar datos** (nuevos recursos, correcciones) sin cambiar la llave.
- **Ver quién usa la API**, llamada por llamada.

## Lo que el panel NO hace

- No cambia la llave demo: es **una sola y permanente**.
- No crea llaves por organización: el dueño ordenó una sola llave demo;
  las llaves pagadas se emiten al comprar un paquete.
- No envía correos masivos (ruta cancelada por el dueño el 2026-12-10).
- No publica nada (web, directorios) sin la aprobación del dueño.

## La contraseña del panel

**La pone solo Andrés** (en el panel de Render, como variable secreta).
Mathy nunca la ve, nunca la recibe y nunca la guarda — ni en archivos,
ni en memoria, ni en mensajes. Diseño completo en el archivo
`04-panel-y-contrasena.md` de esta misma carpeta.

## Pendiente de tu aprobación

1. ¿Se construye el panel visual con estas secciones? Sí / No / Cambios.
2. ¿La ruta `/v1/usage` se queda como está (apagada sin tu ADMIN_KEY)?
