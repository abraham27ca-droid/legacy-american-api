# PARA REVISIÓN DE ANDRÉS — 2. LA SEGURIDAD

**Estado: PARA APROBACIÓN. Nada nuevo se activa en vivo hasta que
Andrés lo revise y apruebe parte por parte (orden del 2026-12-10
21:29 PST).**

## Arquitectura de llaves (definitiva, orden del dueño 21:34 PST)

1. **Una sola llave pública** para todas las personas y usuarios: es
   la única llave que se entrega, y sirve **solo para consultar** la
   API (buscar recursos, ver saldo, comprar paquetes).
2. Esa llave pública **no entra al panel — jamás**: cero capacidades
   de administración. Verificado en el código: ninguna ruta de
   administración acepta la llave de consulta, y no existe ruta
   pública para crear llaves, cambiar saldos ni leer el registro.
3. **La llave maestra (ADMIN_KEY) es solo de Andrés**: es la única que
   abre el panel y todos los controles (saldos, límites, apagado de la
   llave, registro de uso). Solo él la tiene; nadie más. Mathy no la
   conoce, no la ha fijado y no la guarda. **La llave maestra es
   secreta: nunca se comparte, nunca se muestra, nunca queda escrita
   en ningún papel ni mensaje** (en el servidor vive solo como variable
   de entorno que el dueño escribe en Render; no está en el código ni
   en el repositorio).
4. **Cada llave que se vende responde a la llave maestra**: la maestra
   abre todo el control sobre las llaves vendidas — ver su uso (el
   registro anota cada llamada con la etiqueta e identificador corto
   de su llave), poner límites y **cortarla sin reembolso** según la
   cláusula §3 bis de las normas.

## La llave pública (demo)

- Es **una sola llave permanente** (`demo`), pública por diseño: es la
  puerta de prueba para que las IAs y los clientes prueben el servicio.
- Por ser pública, está protegida del lado del servidor:
  - **Su saldo NO SE ACABA NUNCA** (orden expresa del dueño,
    2026-12-10 23:46 PST): se rellena hasta 500 créditos de prueba
    cada día, y si en cualquier momento baja de 50, se repone al
    instante hasta 500. La demo jamás devuelve «sin saldo»
    (corrección del 2026-12-10: las verificaciones cada 5 minutos la
    habían agotado dos veces). El control antiabuso no es el saldo:
    es el techo de 300 llamadas por minuto por llave (HTTP 429).
  - La recarga automática aplica **solo a la llave demo**. Las llaves
    pagadas jamás se recargan solas: solo con el pago del cliente.
  - El dueño puede **apagarla** con el interruptor del panel y ponerle
    topes diarios y por minuto (diseño del panel, archivo 06).

## La llave maestra (ADMIN_KEY)

- Es la llave del panel: protege la lectura del registro de uso
  (`GET /v1/usage`) y, en el diseño del panel, todos los controles.
- La fija **solo Andrés** en el panel de Render. Mathy no la conoce,
  no la ha fijado, no la guarda en ningún archivo ni memoria.
- Sin la llave maestra fijada, esa ruta responde **503 (apagada)**
  para todos — incluida la llave pública, que jamás la abre.

## El registro de llamadas

- Cada llamada queda registrada en el servidor: fecha y hora, llave,
  ruta, filtros usados y créditos cobrados.
- Solo se puede leer con la ADMIN_KEY del dueño. No es público.
- Sirve para saber **quién usa la API, llamada por llamada** (orden
  del dueño) y para detectar abusos.

## Vigilancia de patrones (regla del dueño, 2026-12-10 21:31 PST)

- El registro de uso se vigila de forma permanente para detectar
  **cambios de patrón** en cada llave: otro servidor u otra dirección
  de origen, otro agente de usuario, saltos geográficos imposibles,
  picos de volumen o horarios incompatibles con el uso histórico del
  comprador.
- Señal de llave **compartida o robada** → la llave **se corta (se
  desactiva) y NO HAY REEMBOLSOS**, por cláusula expresa de los
  términos (§3 bis del borrador de normas, archivo 08).
- Esta vigilancia queda como **trabajo permanente de Mathy**: revisar
  el registro de uso y detectar esos cambios de patrón. (La lectura
  del registro en vivo requiere la ADMIN_KEY que solo Andrés fija;
  sin ella, la vigilancia se apoya en las alertas del propio servidor
  cuando el diseño aprobado entre en vigor.)

## Si alguien intenta abusar

- **Tope natural**: la demo solo tiene créditos de prueba; agotados,
  el servidor responde 402 hasta la siguiente recarga programada
  (máximo 1 por hora). Nadie puede consumir más que la asignación.
- **Las llaves vendidas responden a la llave maestra**: si una llave
  vendida se comparte o cambia de patrón, se corta esa llave sin
  reembolso (§3 bis), sin afectar a la llave pública ni a los demás
  compradores.
- **El interruptor del panel** apaga la llave demo al instante.
- **Sin datos sensibles**: la API solo sirve datos públicos de recursos
  comunitarios verificados; no guarda datos personales de nadie.
- **Deuda técnica declarada** (del archivo 03, §5.5): hoy las llaves se
  guardan en el servidor en un archivo interno; la mejora a guardar
  solo el *hash* de cada llave queda en el diseño que el dueño apruebe.
  La persistencia en el plan gratuito de Render también está
  documentada ahí, con su plan de corrección (disco persistente o
  almacén externo + respaldo diario).

## Pendiente de tu aprobación

1. La demo ya quedó con la regla ordenada por ti el 2026-12-10
   (nunca se acaba: 500 diarios + reposición instantánea al bajar
   de 50). ¿Queda así? Sí / No / Otra cantidad.
2. El guardado con *hash* YA está implementado y probado. La
   persistencia total (disco persistente o almacén externo) es la
   única decisión de costo pendiente. ¿Se implementa? Sí / No.
