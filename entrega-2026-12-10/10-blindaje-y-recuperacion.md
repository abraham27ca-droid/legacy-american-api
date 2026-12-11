# LEGACY AMERICAN — Blindaje y recuperación

*Orden del propietario, 2026-12-10 21:33 PST: el sistema debe quedar
blindado y no caerse. Estado: aplicado en el código y probado en local
el 2026-12-10. Lo que depende de una decisión de pago del dueño queda
marcado como tal.*

## 1. Durabilidad — que ningún despliegue borre nada

| Capa | Cómo protege |
|---|---|
| **Datos (los 425,196 registros)** | La copia maestra vive en el repositorio de GitHub (archivos `data/`). El servidor los carga al arrancar; cualquier reinicio o redespliegue vuelve a cargar EXACTAMENTE los mismos datos. Perder el servidor no pierde un solo registro. |
| **Llaves y saldos** | Viven en `keys.json`, fuera de los archivos de datos. El código ya soporta la variable `STATE_DIR`: si apunta a un disco persistente, llaves, saldos y registro de uso quedan en ese disco y sobreviven a los redespliegues. |
| **Registro de uso** | Cada llamada se anota en `usage-log.jsonl` (también bajo `STATE_DIR` si se define). |
| **La llave demo** | Aunque el estado se perdiera por completo, la llave pública `demo` se siembra sola al arrancar y su saldo NO SE ACABA NUNCA (500/día + reposición instantánea al bajar de 50, orden del dueño 2026-12-10 23:46 PST): el servicio NUNCA queda sin su llave pública. |

**Punto honesto — decisión del dueño pendiente:** en el plan gratuito
de Render el disco es efímero: hoy, un redespliegue reinicia saldos de
llaves VENDIDAS y el registro de uso (los datos y la llave demo no se
afectan). Para que saldos e historial sobrevivan a todo hace falta UNA
de estas dos cosas, que cuestan dinero o una cuenta del dueño:
(a) disco persistente de Render (plan de pago), fijando `STATE_DIR` en
ese disco; o (b) una base externa gratuita que el dueño autorice.
**Nada se compró ni se contrató: queda para su decisión.**

## 2. Recuperación sola — si el servidor cae, se levanta solo

- **Health check de plataforma:** `render.yaml` declara
  `healthCheckPath: /health`. Render vigila esa ruta; si el servicio no
  responde, la plataforma lo reinicia automáticamente.
- **`/health` no cobra ni pide llave:** responde estado, total de
  recursos y países cargados; un reinicio sano se verifica en segundos.
- **Arranque determinista:** al levantarse, el servidor carga los datos
  del repositorio, migra las llaves a hash si hiciera falta, siembra la
  demo si no existe y sigue cobrando con normalidad.
- **Procedimiento de restauración PROBADO en local (2026-12-10):**
  se creó una llave pagada de prueba (50 créditos), se hizo una llamada
  (49), se apagó el servidor por completo y se volvió a encender:
  **el saldo de 49 créditos estaba intacto, la llave demo respondió y
  el total cargado fue 425,196 recursos en 227 países.**
- **Memoria blindada:** con el dataset mundial completo, el servidor
  ocupa **~350 MB** de los 512 MB del plan gratuito (medido en local),
  gracias al internado de cadenas, índices compactos y la eliminación
  del texto de búsqueda permanente. Margen de seguridad: ~160 MB.

## 3. Seguridad dura

- **Llaves nunca en texto plano:** el servidor guarda SOLO el hash
  SHA-256 de cada llave (verificado en local: la llave de prueba no
  aparece en claro en `keys.json`; solo su hash). Si alguien leyera el
  archivo, no obtendría ninguna llave usable.
- **Llave maestra (ADMIN_KEY):** solo del dueño, vive como variable de
  entorno que ÉL escribe en Render; no está en el código ni en el
  repositorio; sin ella, `/v1/usage` responde 503 a todo el mundo.
- **Límites por llave:** saldo de créditos (sin saldo → 402) y techo de
  300 llamadas por minuto por llave (→ 429), contra ráfagas y abuso.
- **Registro de cada llamada:** hora, llave (etiqueta + id corto),
  endpoint, filtros, costo, IP y user-agent — la base de la vigilancia
  de patrones (corte sin reembolso, §3 bis de las normas).
- **La llave pública no administra nada:** no existe ninguna ruta HTTP
  que cree llaves o toque saldos; las llaves se emiten solo desde la
  línea de comandos del servidor.

## 4. Respaldo automático

- **Datos:** respaldados por diseño — la copia maestra es el
  repositorio de GitHub; cada cambio de datos entra como commit.
- **Re-verificación diaria (03:30 PT, trabajo programado
  `reverify-api-diaria`):** el script `reverify_daily.py` contrasta los
  registros contra OpenStreetMap por ID de elemento, aplica cambios y
  bajas confirmadas y sube las partes corregidas al repositorio — el
  respaldo queda actualizado cada día.
- **Estado (llaves/saldos/uso):** su respaldo completo y automático
  depende del punto honesto de la sección 1 (disco persistente o base
  externa, decisión del dueño).
