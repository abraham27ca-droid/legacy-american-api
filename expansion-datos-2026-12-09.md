# LEGACY AMERICAN API — Expansión de datos verificados, 2026-12-09

Orden del propietario (2026-12-09, 17:13 PST): «Métele todos los datos que
existan, pero verificados — que sean ciertos», con la precisión de la misma
hora: **la prioridad no es el volumen bruto, sino la cobertura de lo que la
gente busca** (comida, vivienda, ayuda legal, salud, beneficios, veteranos,
crisis, empleo, cuidado infantil, adultos mayores, discapacidad), y que la
API responda **rápido y específico**. Todo registro nuevo viene de un
archivo oficial del gobierno de EE. UU.; ningún dato inventado, ningún
directorio raspado de terceros.

**Resultado: 82,097 → 198,933 recursos verificados (+116,836).**
Con teléfono: 94.8% (antes 87.5%). Con dirección: 98.0% (antes 95%).
**Nada de esto está desplegado todavía**: el trabajo quedó local, listo
para revisión y despliegue (ver «Pendiente de despliegue» al final).

---

## Fuentes agregadas (todas oficiales)

| Fuente | Archivo oficial | Traídos | Nuevos | Duplicados fuera |
|---|---|---:|---:|---:|
| **NCES — National Center for Education Statistics (Common Core of Data 2024-25)** | https://nces.ed.gov/ccd/Data/zip/ccd_sch_029_2425_w_1a_073025.zip | 100,189 | **99,846** | 343 |
| **IMLS — Institute of Museum and Library Services (Public Libraries Survey FY2022)** | https://imls.gov/sites/default/files/2024-06/pls_fy2022_csv.zip | 16,883 | **16,716** | 167 |
| **Bureau of Indian Education — U.S. Department of the Interior** | ArcGIS oficial HHS/IHS: `services2.arcgis.com/VFLAJVozK0rtzQmT/.../BIE_Schools` | 185 | **185** | 0 |
| **Indian Health Service — U.S. Department of Health and Human Services** | ArcGIS oficial HHS/IHS: `.../IHS_Health_Facilities_3_view` | 96 | **89** | 4 (+3 oficinas administrativas sin atención al público, retiradas) |

Reglas aplicadas, las mismas del proyecto: deduplicación estricta
(nombre + dirección, o nombre + coordenadas a 3 decimales) contra todo lo
existente y dentro del lote; cada registro lleva su `source`; los 44
curados y las 23 partes originales **no se tocaron** — lo nuevo se anexó
en las partes `data/resources-24.json` a `data/resources-54.json`
(~1.95 MB por parte, mismo formato). Script:
`import_expansion.py`; resumen máquina: `import_summary_expansion.json`;
cachés crudos en `~/workspace/api-legacy-american-cache/expansion/` y en la
caché federal (ArcGIS).

Filtros de calidad por fuente: NCES solo escuelas con estado
Open/New/Reopened/Added (fuera 1,068 cerradas, 501 inactivas, 372 futuras);
IMLS solo bibliotecas centrales y sucursales fijas con dirección válida
(fuera bookmobiles y direcciones suprimidas); IHS fuera oficinas
administrativas cuyo propio texto dice «no direct services».

## Totales por categoría de uso real (antes → después)

| Categoría | Antes | Después | Δ |
|---|---:|---:|---:|
| education (escuelas públicas NCES + BIE; ya había Head Start) | 16,139 | **116,170** | +100,031 |
| library (bibliotecas públicas de todo el país, IMLS) | 1,528 | **18,244** | +16,716 |
| health (se suma Indian Health Service) | 46,485 | **46,577** | +92 |
| housing | 14,000 | 14,000 | — |
| community_center | 2,752 | 2,752 | — |
| pharmacy | 754 | 754 | — |
| clothing | 229 | 229 | — |
| food | 184 | 184 | — |
| legal_aid | 12 | 12 | — |
| benefits | 7 | 7 | — |
| victim_support | 7 | 7 | — |
| **TOTAL** | **82,097** | **198,933** | **+116,836** |

El salto grande es deliberado y útil: las escuelas públicas y las
bibliotecas públicas son dos de los recursos comunitarios más buscados
por familias (inscripciones, útiles, internet gratis, programas
infantiles), y hasta hoy la API solo cubría bibliotecas de California
(vía OpenStreetMap) y ninguna escuela K-12.

## Huecos que quedan — y por qué (sin inventar nada)

Las categorías débiles que el propietario nombró siguen débiles porque
**no existe un archivo oficial descargable y limpio** para ellas, o la
fuente bloqueó la descarga desde esta red. Se documenta, no se rellena:

- **benefits — Oficinas del Seguro Social (SSA):** el archivo oficial
  existe y es público (CSV `FO-Address-Open-Close-Times.csv`, dataset
  US-GOV-SSA-1733 en data.gov, ~1,200 oficinas), pero ssa.gov (Akamai)
  devuelve «Access Denied» a las descargas directas desde esta red.
  Ruta lista para cuando se quiera: descargarlo desde el navegador del
  propietario y se importa en minutos con el mismo patrón.
- **employment — American Job Centers (DOL/CareerOneStop):** el archivo
  oficial existe (XLSX `XLS_AJC_Data_ACC.xlsx`, ~2,400 centros,
  CareerOneStop es la plataforma oficial del Departamento de Trabajo),
  pero el sitio bloquea la descarga automática desde esta red. Misma
  ruta pendiente que SSA.
- **food — Farmers Markets (USDA AMS):** el directorio oficial vive en
  el Local Food Portal, que exige registro y llave de API para la
  descarga; la única copia ArcGIS sin llave es un servicio de
  *entrenamiento* de Esri cuya licencia prohíbe uso comercial — no
  usable para esta API. No se importó.
- **legal_aid:** la Legal Services Corporation no publica un archivo
  masivo oficial de sus ~800 oficinas (su buscador remite a LawHelp.org,
  que no es fuente gubernamental). No se importó nada de terceros.
- **victim_support / crisis:** no hay un registro federal público
  descargable de centros de crisis por condado; SAMHSA (ya importado)
  cubre salud mental y adicciones, que es la parte oficial disponible.
- **veterans:** las instalaciones de salud VA ya estaban (1,685). Los
  Vet Centers (~300) no vienen en esa capa oficial y no se localizó un
  archivo oficial separado en esta corrida.

## Velocidad y precisión de búsqueda (medido, no estimado)

**Diseño actual del servidor:** carga todo en memoria y, hasta hoy,
`filter_resources` hacía un **barrido lineal** reconstruyendo el texto de
búsqueda de cada registro en cada consulta. Medido con 82,097 registros:
texto libre 160–315 ms por consulta. Con 198,933 registros esa misma
lógica tarda **519–565 ms** por consulta de texto libre.

**Índice ligero aplicado a `server.py`** (compatible con las
convenciones del proyecto, sin dependencias nuevas): al cargar, se
precalculan (a) cubetas de índices por categoría y (b) el texto de
búsqueda de cada registro, que ahora incluye **estado y dirección** —
así buscar por código ZIP o por estado devuelve coincidencias precisas.
Medido en proceso, con los 198,933 registros ya cargados:

| Consulta | Lógica anterior | Con índice | Resultados |
|---|---:|---:|---:|
| `q=food bank` | 564.5 ms | **76.3 ms** | 37 = 37 |
| `q=` sin coincidencias | 519.1 ms | **75.5 ms** | 0 = 0 |
| `category=health&q=clinic` | 212.1 ms | **19.0 ms** | 5,616 (9 más: ahora también casa por dirección/estado, p. ej. «Clinic» en el nombre de la calle) |
| `county=monterey` | 38.4 ms | 40.6 ms | 249 = 249 |

Vía HTTP contra el servidor local: `q=93901` → 42 resultados en 75 ms
(todos de Salinas, CA 93901); `county=monterey` → 249 en 56 ms;
`q=texas` → 885 en 102 ms.

**Límite que queda (decisión del propietario):** la API devuelve TODAS
las coincidencias sin paginación. Pedir `category=education` serializa
116,170 registros y tarda ~3.4 s por el tamaño de la respuesta, no por la
búsqueda. Recomendación: agregar un parámetro opcional `limit`
(p. ej. 200 por defecto) en `/v1/resources` y en la herramienta MCP —
las consultas reales de agentes casi nunca necesitan más, y la respuesta
pasaría a ser instantánea también en categorías gigantes. No se aplicó
porque cambia el contrato de respuesta y eso lo decide el propietario.

## Verificación hecha

- Conteo independiente recargando las 54 partes: **198,933** registros.
- **0 IDs duplicados** en todo el directorio; **0 registros** sin las
  claves obligatorias (`id`, `name`, `category`, `county`, `address`,
  `source`).
- Servidor corrido en local (puerto 8799): raíz, balance, búsqueda por
  condado/categoría, búsqueda por ZIP y borrador de carta responden;
  `bash test_api.sh 8799` pasa completo (incl. 401 sin llave y el medidor
  de créditos descontando 1 + 2).
- Ejemplos reales servidos: bibliotecas IMLS con condado y teléfono;
  escuelas NCES con distrito y grados; clínicas IHS con horario.

## Pendiente de despliegue (NO hecho en esta corrida, por instrucción)

1. Actualizar los conteos públicos: `README.md`, `index.html` (landing)
   y `server.json` dicen todavía «82,097».
2. Subir a GitHub (`abraham27ca-droid/legacy-american-api`): datos
   nuevos (`resources-24..54.json`), `import_expansion.py`,
   `import_summary_expansion.json`, `server.py` con el índice y este
   informe.
3. Desplegar en Render y verificar en vivo el total 198,933 y los
   tiempos de respuesta.
4. Si el propietario aprueba el `limit`, aplicarlo antes de desplegar.
5. Cuando haya acceso de navegador: descargar SSA y American Job
   Centers (arriba) e importarlos con el mismo patrón (+~3,600
   registros de benefits/employment).
