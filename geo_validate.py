#!/usr/bin/env python3
"""
LEGACY AMERICAN — Validación geográfica de país (orden de Andrés,
2026-12-10 21:24 PST): «Asegúrate de poner en cada área lo que es de
cada país exactamente, no quiero errores.»

Cada registro se confirma SOLO si sus coordenadas caen dentro del
territorio real del país que declara:
- Polígono de referencia: Natural Earth 10m admin_0 (geo/), con
  ISO_A2 o ISO_A2_EH; si un territorio no existe en Natural Earth,
  se usa la geometría de su propia relación fronteriza de OSM
  (descargada una vez y cacheada en geo/osm_boundary_<CC>.geojson).
- Tolerancia de 0.03° (~3 km) sobre el borde, por la generalización
  del polígono y puntos costeros legítimos.
- Lo que no se puede confirmar NO se asigna a ojo: va a cuarentena
  con el motivo (país real según el polígono que sí lo contiene, o
  «ningún territorio» con la distancia al país declarado).

Requiere shapely (venv del proyecto).
"""
import json
import math
import os
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
GEO_DIR = os.path.join(BASE_DIR, "geo")
NE_PATH = os.path.join(GEO_DIR, "ne_10m_admin_0_countries.geojson")
BUFFER_DEG = 0.03  # ≈3 km de tolerancia en el borde

from shapely.geometry import Point, shape, LineString, MultiPolygon  # noqa: E402
from shapely.ops import polygonize, unary_union  # noqa: E402
from shapely.strtree import STRtree  # noqa: E402

_polygons = None      # cc -> geometry (sin buffer)
_buffered = None      # cc -> geometry con buffer
_tree = None          # STRtree de todos los polígonos
_tree_codes = None    # códigos en el orden del árbol


def _load_ne():
    global _polygons
    if _polygons is not None:
        return _polygons
    _polygons = {}
    with open(NE_PATH, encoding="utf-8") as f:
        data = json.load(f)
    for feat in data["features"]:
        props = feat["properties"]
        geom = shape(feat["geometry"])
        for key in ("ISO_A2", "ISO_A2_EH"):
            cc = props.get(key)
            if cc and cc != "-99":
                if cc in _polygons:
                    _polygons[cc] = _polygons[cc].union(geom)
                else:
                    _polygons[cc] = geom
    return _polygons


def _fetch_osm_boundary(cc):
    """Geometría de la relación fronteriza OSM del país (respaldo)."""
    cache = os.path.join(GEO_DIR, f"osm_boundary_{cc}.geojson")
    if os.path.exists(cache):
        with open(cache, encoding="utf-8") as f:
            return shape(json.load(f))
    queries = [
        f'relation["boundary"="administrative"]["ISO3166-1="{cc}"]',
        f'relation["boundary"="administrative"]["ISO3166-2="{cc}"]',
    ]
    for q in queries:
        full = f"[out:json][timeout:120];{q};out geom;"
        for endpoint in ("https://overpass-api.de/api/interpreter",
                         "https://overpass.nchc.org.tw/api/interpreter"):
            try:
                out = subprocess.run(
                    ["curl", "-s", "--max-time", "130", "-A",
                     "LegacyAmericanAPI-GeoValidate/1.0",
                     "--data-urlencode", "data@-", endpoint],
                    input=full, capture_output=True, text=True, timeout=140)
                data = json.loads(out.stdout)
            except Exception:
                continue
            lines = []
            for el in data.get("elements", []):
                for m in el.get("members", []):
                    if m.get("type") == "way" and m.get("geometry"):
                        coords = [(p["lon"], p["lat"]) for p in m["geometry"]]
                        if len(coords) >= 2:
                            lines.append(LineString(coords))
            if not lines:
                continue
            polys = list(polygonize(unary_union(lines)))
            if not polys:
                continue
            geom = unary_union(polys)
            if isinstance(geom, MultiPolygon) or geom.geom_type == "Polygon":
                with open(cache, "w", encoding="utf-8") as f:
                    json.dump(geom.__geo_interface__, f)
                return geom
    return None


def get_polygon(cc):
    """Polígono de referencia del país y su fuente ('NE' u 'OSM')."""
    polys = _load_ne()
    if cc in polys:
        return polys[cc], "Natural Earth 10m"
    geom = _fetch_osm_boundary(cc)
    if geom is not None:
        _polygons[cc] = geom
        return geom, "relación fronteriza OSM"
    return None, None


def _build_tree():
    global _tree, _tree_codes, _buffered
    if _tree is not None:
        return
    polys = _load_ne()
    _buffered = {}
    geoms, codes = [], []
    for cc, geom in polys.items():
        buf = geom.buffer(BUFFER_DEG)
        _buffered[cc] = buf
        geoms.append(buf)
        codes.append(cc)
    _tree = STRtree(geoms)
    _tree_codes = codes


def _dist_km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = (0.5 - math.cos((lat2 - lat1) * p) / 2
         + math.cos(lat1 * p) * math.cos(lat2 * p)
         * (1 - math.cos((lon2 - lon1) * p)) / 2)
    return 12742 * math.asin(math.sqrt(a))


def validate_record(cc, lat, lon):
    """(True, '') si el punto se confirma dentro del país declarado.
    (False, motivo) en caso contrario."""
    _build_tree()
    geom, _src = get_polygon(cc)
    if geom is None:
        return False, "sin polígono de referencia para confirmar"
    buf = _buffered.get(cc)
    if buf is None:
        buf = geom.buffer(BUFFER_DEG)
        _buffered[cc] = buf
    pt = Point(lon, lat)
    if buf.contains(pt):
        return True, ""
    # ¿cae dentro de otro país?
    hits = _tree.query(pt)
    for idx in hits:
        other = _tree_codes[int(idx)]
        if other != cc and _buffered[other].contains(pt):
            return False, f"las coordenadas caen en {other}"
    # distancia aproximada al país declarado (al centroide del polígono
    # más cercano del país): se usa la distancia shapely en grados
    d_deg = geom.distance(pt)
    d_km = d_deg * 111.32
    return False, (f"fuera de todo territorio confirmado; a "
                   f"~{d_km:.0f} km del país declarado")


def validate_country(cc, records):
    """Devuelve (confirmados, cuarentena, fuente_polígono).
    cuarentena: lista de dicts {record, motivo}."""
    geom, src = get_polygon(cc)
    if geom is None:
        return [], [{"record": r, "motivo": "sin polígono de referencia "
                     "para confirmar"} for r in records], None
    ok, bad = [], []
    for r in records:
        good, why = validate_record(cc, r["lat"], r["lon"])
        if good:
            ok.append(r)
        else:
            bad.append({"record": r, "motivo": why})
    return ok, bad, src


if __name__ == "__main__":
    # Prueba rápida: python3 geo_validate.py <CC> <lat> <lon>
    cc, lat, lon = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
    print(validate_record(cc, lat, lon))
