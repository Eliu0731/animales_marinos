# -*- coding: utf-8 -*-
"""
Animales marinos que pasan por República Dominicana: mapa animado de estelas (ballena jorobada y tortugas marinas).

Flujo:
  1. descargar_gbif(): cuántos avistamientos hay de la especie, y de cetáceos y tortugas marinas en conjunto, por lugar
     y semana del año (mapas de densidad de GBIF, sin clave).
  2. ballenas_reconocidas(): ballenas identificadas por su cola en RD y también en el Atlántico norte (Happywhale, GBIF).
     tortugas_rastreadas(): trayectos de tortugas con rastreador por satélite (OBIS-SEAMAP, GBIF).
  3. densidades_semanales() y trayectorias(): reparto semana a semana; los animales van SOLO por el mar y rodean la tierra.
  4. render_video(): fondo con la profundidad del mar, estelas, individuos reales en blanco, reloj, tarjeta y gráfico.

Las alturas de los picos se leen del DEM Copernicus GLO-90; GeoNames no se usa.
Créditos del mapa: "@elisaurysuárez".
"""
import io, math, os, random, re, subprocess, time, zipfile, datetime as dt
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage, sparse
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree
import cv2
from pyproj import Transformer

VERSION = "2026-12-23a"

# nombre en pantalla -> datos. El color es el del animal cuando es vivo; si no, un color vivo alterno.
# `marco`: zona del mapa (lon, lat, lon, lat); sin él se encuadra según los avistamientos.
ESPECIES = {
    "Ballena jorobada": dict(
        cientifico="Megaptera novaeangliae", ingles="Humpback Whale", color="#35D6FF",
        color_nota="alterno (el animal es negro y blanco)", individuos="fotos",
        frase="Viene a RD de enero a marzo a parir y aparearse, y vuelve al norte a comer"),
    "Tortuga carey": dict(
        cientifico="Eretmochelys imbricata", ingles="Hawksbill Turtle", color="#FFB02E",
        color_nota="ámbar del caparazón", individuos="satelite", marco=(-88, 9, -59, 29),
        frase="Vive en arrecifes del Caribe; en RD anida sobre todo en la isla Saona"),
    "Tortuga verde": dict(
        cientifico="Chelonia mydas", ingles="Green Turtle", color="#4BE38A",
        color_nota="verde, por su nombre (el caparazón es pardo oliva)", individuos="satelite", marco=(-88, 9, -59, 31),
        frase="Come pastos marinos; en RD ya quedan muy pocos nidos"),
    "Caguama": dict(
        cientifico="Caretta caretta", ingles="Loggerhead Turtle", color="#FF7A3C",
        color_nota="pardo rojizo del caparazón", individuos="satelite", marco=(-95, 9, -12, 46),
        frase="Cruza el Atlántico; hoy es muy rara en RD"),
    "Tinglar": dict(
        cientifico="Dermochelys coriacea", ingles="Leatherback Turtle", color="#B98CFF",
        color_nota="alterno (el animal es negro)", individuos="satelite", marco=(-95, 9, -12, 50),
        frase="En RD anida sobre todo en playas de Jaragua; viaja por todo el Atlántico"),
}
ESFUERZO = {"cetáceos": 733, "tortugas marinas": 9413, "tinglar": 5464}    # claves de GBIF: Cetacea, Cheloniidae, Dermochelyidae
COLOR_OTRA = "#35D6FF"
COLOR_REAL = np.array([1.0, 1.0, 1.0], np.float32)

def color_rgb(hexa):
    hexa = hexa.lstrip("#")
    return np.array([int(hexa[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255.0


MESES = ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"]
INICIALES = ["E", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]

# Capas de referencia (solo nombres y posiciones; las alturas de los picos se leen del DEM)
CIUDADES = [
    ("Santo Domingo", 18.486, -69.931), ("Santiago", 19.451, -70.697),
    ("Puerto Príncipe", 18.594, -72.307), ("San Juan", 18.466, -66.106),
    ("La Habana", 23.113, -82.366), ("Kingston", 17.997, -76.793),
    ("Nasáu", 25.048, -77.355), ("Miami", 25.762, -80.192),
    ("Atlanta", 33.749, -84.388), ("Washington", 38.907, -77.037),
    ("Nueva York", 40.713, -74.006), ("Boston", 42.360, -71.059),
    ("Montreal", 45.502, -73.567), ("Quebec", 46.813, -71.208),
    ("Toronto", 43.653, -79.383), ("Halifax", 44.649, -63.575),
    ("Chicago", 41.878, -87.630), ("Nueva Orleans", 29.951, -90.072),
    ("Houston", 29.760, -95.370), ("Mérida", 20.967, -89.592),
    ("Ciudad de México", 19.433, -99.133), ("Ciudad de Guatemala", 14.634, -90.507),
    ("Panamá", 8.983, -79.517), ("Caracas", 10.481, -66.904),
    ("Bogotá", 4.711, -74.072), ("San José", 9.928, -84.091),
    ("St. John's", 47.561, -52.713), ("Winnipeg", 49.895, -97.138),
]
PICOS = [
    ("Pico Duarte", 19.0228, -70.9981), ("Pic la Selle", 18.3600, -71.9800),
    ("Pico Turquino", 19.9897, -76.8364), ("Blue Mountain Peak", 18.0460, -76.5790),
    ("Cerro de Punta", 18.1722, -66.5917), ("Mount Washington", 44.2706, -71.3033),
    ("Mont Jacques-Cartier", 48.9875, -65.9478), ("Mount Mitchell", 35.7650, -82.2652),
    ("Mount Marcy", 44.1128, -73.9237), ("Pico de Orizaba", 19.0300, -97.2700),
]
MONTANAS = [
    ("Cordillera Central", 19.00, -70.75), ("Sierra de Bahoruco", 18.15, -71.45),
    ("Sierra Maestra", 20.00, -76.60), ("Montañas Azules", 18.08, -76.60),
    ("Apalaches", 37.50, -80.50), ("Montañas Blancas", 44.25, -71.45),
    ("Adirondacks", 44.10, -74.20), ("Montes Chic-Chocs", 48.95, -66.30),
    ("Sierra Madre Oriental", 23.50, -99.80),
]
MARES = [("OCÉANO ATLÁNTICO", 36.0, -48.0), ("MAR CARIBE", 15.0, -74.5), ("GOLFO DE MÉXICO", 25.0, -90.5),
         ("MAR DEL LABRADOR", 57.0, -52.0), ("MAR DE NORUEGA", 67.0, 2.0)]
LUGARES = [("Banco de la Plata", 20.55, -69.65), ("Bahía de Samaná", 19.12, -69.35), ("Banco de la Navidad", 20.0, -68.85)]
# zonas de alimentación de la jorobada: nombre, dónde va la etiqueta y condición (lat, lon)
ZONAS_NORTE = [
    ("Golfo de Maine y N. Escocia", 41.6, -62.5, lambda la, lo: 40 < la <= 45.7 and lo < -59.5),
    ("Golfo de San Lorenzo", 48.6, -62.0, lambda la, lo: 45.7 < la <= 51 and lo < -59.5),
    ("Terranova y Labrador", 45.5, -36.0, lambda la, lo: (51 < la <= 58 and lo < -30) or (42 < la <= 51 and -59.5 <= lo < -30)),
    ("Groenlandia", 62.5, -47.0, lambda la, lo: la > 58 and -75 < lo <= -30),
    ("Islandia", 63.0, -19.0, lambda la, lo: la > 58 and -30 < lo <= -7),
    ("Noruega y Barents", 69.0, 14.0, lambda la, lo: la > 50 and lo > -7),
]


_SESION = None


def _get(url, params, tries=7, timeout=90):
    """GET con reintentos y espera creciente (2, 4, 8, 16, 30 s...)."""
    import requests
    global _SESION
    if _SESION is None:
        _SESION = requests.Session()
        _SESION.headers["User-Agent"] = "animales-marinos-colab/1.1"
        ad = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=8)
        _SESION.mount("https://", ad)
    ultimo = ""
    for k in range(tries):
        try:
            r = _SESION.get(url, params=params, timeout=timeout)
            if r.status_code == 200:
                return r.json()
            ultimo = "HTTP %d" % r.status_code
            if r.status_code in (400, 404):
                break
        except Exception as e:
            ultimo = type(e).__name__
        time.sleep(min(30, 2 ** (k + 1)) * (0.75 + 0.5 * random.random()))
    raise RuntimeError("El servidor no respondió: %s (%s)" % (url, ultimo))


def taxon_key(cientifico):
    j = _get("https://api.gbif.org/v1/species/match", {"name": cientifico, "strict": "true"})
    if "usageKey" not in j:
        raise ValueError("GBIF no encontró la especie: " + cientifico)
    return j.get("acceptedUsageKey", j["usageKey"])


def _varint(b, i):
    r = k = 0
    while True:
        x = b[i]; i += 1
        r |= (x & 127) << k; k += 7
        if x < 128:
            return r, i


def _campos(b):
    """Campos (número, valor) de un mensaje protobuf."""
    i = 0
    while i < len(b):
        t, i = _varint(b, i)
        n, w = t >> 3, t & 7
        if w == 0:
            v, i = _varint(b, i)
        elif w == 2:
            l, i = _varint(b, i); v = b[i:i + l]; i += l
        elif w in (1, 5):
            l = 8 if w == 1 else 4; v = b[i:i + l]; i += l
        else:
            raise ValueError("tesela no válida")
        yield n, v


def _celdas_mvt(b):
    """[(x, y, total)] de una tesela de densidad de GBIF (centro de cada cuadrito, de 0 a 1 en la tesela)."""
    def empaquetados(v):
        out, i = [], 0
        while i < len(v):
            x, i = _varint(v, i); out.append(x)
        return out
    zz = lambda n: (n >> 1) ^ -(n & 1)
    sal = []
    for n, capa in _campos(b):
        if n != 3:
            continue
        claves, valores, feats, ext = [], [], [], 4096
        for m, v in _campos(capa):
            if m == 2: feats.append(v)
            elif m == 3: claves.append(bytes(v).decode())
            elif m == 4: valores.append(next((zz(x) if q == 6 else x for q, x in _campos(v) if q in (4, 5, 6)), None))
            elif m == 5: ext = v
        for f in feats:
            c = dict(_campos(f))
            tg = empaquetados(c.get(2, b"")); g = empaquetados(c.get(4, b""))
            total = next((valores[tg[k + 1]] for k in range(0, len(tg), 2) if claves[tg[k]] == "total"), None)
            if not total or len(g) < 3:
                continue
            xs, ys, x, y, i = [], [], 0, 0, 0
            while i < len(g):
                op, rep = g[i] & 7, g[i] >> 3; i += 1
                if op == 7:
                    continue
                for _ in range(rep):
                    x += zz(g[i]); y += zz(g[i + 1]); i += 2; xs.append(x); ys.append(y)
            px, py = (min(xs) + max(xs)) / 2.0 / ext, (min(ys) + max(ys)) / 2.0 / ext
            if 0 <= px < 1 and 0 <= py < 1:       # los de fuera son el margen de la tesela vecina
                sal.append((px, py, total))
    return sal


def _teselas_semana(params, k, z=1):
    """Registros por cuadrito (~0,18 grados) en la semana k (0-51) de 180° O a 90° E: filas (lat, lon, semana, n)."""
    import requests
    d1, d2 = 7 * k + 1, (7 * k + 7 if k < 51 else 366)
    G = 180.0 / 2 ** z
    filas = []
    for x in range(2 ** z + 1):                   # de 180° O a 90° E
        for y in range(2 ** z):
            ultimo = ""
            for intento in range(6):
                try:
                    r = requests.get("https://api.gbif.org/v2/map/occurrence/adhoc/%d/%d/%d.mvt" % (z, x, y), timeout=120,
                                     params=dict(params, srs="EPSG:4326", bin="square", squareSize=8,
                                                 startDayOfYear="%d,%d" % (d1, d2), endDayOfYear="%d,%d" % (d1, d2)))
                    vacia = r.status_code == 400 and "missing the expected layer" in r.text    # así dice GBIF «sin registros»
                    if r.status_code in (200, 204) or vacia:
                        break
                    ultimo = "HTTP %d" % r.status_code
                except requests.RequestException as e:
                    ultimo = type(e).__name__
                time.sleep(min(30, 2 ** (intento + 1)) * (0.75 + 0.5 * random.random()))
            else:
                raise RuntimeError(ultimo)
            if r.status_code == 200 and r.content:
                filas += [(90 - (y + b) * G, -180 + (x + a) * G, k, n) for a, b, n in _celdas_mvt(r.content)]
    return np.array(filas, np.float64).reshape(-1, 4)


def _descargar_semanas(params, ruta, progreso, texto, hilos=6):
    """Las 52 semanas de una consulta. Se guarda en `ruta` solo si está completa."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    if ruta and os.path.exists(ruta):
        return np.load(ruta)["a"]
    hechas, pend = {}, list(range(52))
    for ronda in range(2):
        falla = []
        with ThreadPoolExecutor(hilos) as ex:
            fut = {ex.submit(_teselas_semana, params, k): k for k in pend}
            for f in as_completed(fut):
                try:
                    hechas[fut[f]] = f.result()
                except Exception as e:
                    falla.append(fut[f]); motivo = e
                if progreso:
                    progreso(len(hechas) / 52.0, "GBIF, %s: %d de 52 semanas" % (texto, len(hechas)))
        pend = falla
        if not pend:
            break
    if pend:
        raise RuntimeError("GBIF no entregó %d de 52 semanas (%s): %s. No se guarda nada incompleto; vuelve a intentarlo."
                           % (len(pend), texto, motivo))
    a = np.concatenate([hechas[k] for k in range(52)])
    if ruta:
        np.savez_compressed(ruta, a=a)
    return a


def descargar_gbif(cientifico, anio_ini=1980, anio_fin=2025, progreso=None, carpeta=None):
    """Avistamientos (no rastreadores) de la especie y de cetáceos y tortugas marinas juntos, por lugar y semana.
    Los rastreadores se dejan fuera: un solo animal puede dar miles de posiciones."""
    prog = progreso or (lambda f, t: None)
    key = taxon_key(cientifico)
    comun = {"hasGeospatialIssue": "false", "occurrenceStatus": "PRESENT", "basisOfRecord": "HUMAN_OBSERVATION",
             "year": "%d,%d" % (anio_ini, anio_fin)}
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    ruta = lambda n: os.path.join(carpeta, "%s_%d_%d.npz" % (n, anio_ini, anio_fin)) if carpeta else None
    a = _descargar_semanas(dict(comun, taxonKey=key), ruta("semanas_" + cientifico.replace(" ", "_")),
                           lambda f, t: prog(0.4 * f, t), cientifico)
    e = _descargar_semanas(dict(comun, taxonKey=list(ESFUERZO.values())), ruta("esfuerzo_mar"),
                           lambda f, t: prog(0.4 + 0.6 * f, t), "cetáceos y tortugas (dónde se observa)")
    d = lambda q: {"lat": q[:, 0], "lon": q[:, 1], "sem": q[:, 2].astype(int), "n": q[:, 3]}
    out = dict(d(a), esfuerzo=d(e), taxonKey=key, cientifico=cientifico, anios=(anio_ini, anio_fin),
               consultado=dt.date.today().isoformat())
    ok = (out["lon"] > -100) & (out["lon"] < 40) & (out["lat"] > 3) & (out["lat"] < 82)      # Atlántico norte
    for k in ("lat", "lon", "sem", "n"):
        out[k] = out[k][ok]
    return out


def registros_rd(taxon, anio_ini, anio_fin):
    """Avistamientos en RD y sus aguas por mes (conteo sin corregir). None si GBIF no responde."""
    try:
        j = _get("https://api.gbif.org/v1/occurrence/search",
                 {"taxonKey": taxon, "country": "DO", "year": "%d,%d" % (anio_ini, anio_fin), "limit": 0, "facet": "month",
                  "occurrenceStatus": "PRESENT", "basisOfRecord": "HUMAN_OBSERVATION", "facetLimit": 12})
        c = {int(q["name"]): int(q["count"]) for q in j["facets"][0]["counts"]} if j.get("facets") else {}
        return np.array([c.get(m, 0) for m in range(1, 13)], float)
    except Exception as e:
        print("Sin los registros de RD por mes:", e)
        return None


# ==========================================================================
# 2. Individuos reales
# ==========================================================================
_OCC = "https://api.gbif.org/v1/occurrence/search"


def _por_individuo(ids, progreso=None, lote=20, **filtro):
    """Todos los registros de una lista de individuos (organismID)."""
    from concurrent.futures import ThreadPoolExecutor
    grupos = [ids[i:i + lote] for i in range(0, len(ids), lote)]

    def uno(q):
        R, o = [], 0
        while True:
            j = _get(_OCC, dict(filtro, organismId=q, limit=300, offset=o))
            R += j["results"]; o += 300
            if j["endOfRecords"]:
                return R
    out = []
    with ThreadPoolExecutor(5) as ex:
        for k, r in enumerate(ex.map(uno, grupos)):
            out += r
            if progreso:
                progreso((k + 1) / len(grupos), "GBIF: individuos, %d de %d" % (min((k + 1) * lote, len(ids)), len(ids)))
    return out


def _ids(**filtro):
    out, o = set(), 0
    while True:
        f = _get(_OCC, dict(filtro, limit=0, facet="organismId", facetLimit=1000, facetOffset=o)).get("facets") or []
        c = f[0]["counts"] if f else []
        out |= {x["name"] for x in c}; o += 1000
        if len(c) < 1000:
            return out


def _doy(r):
    try:
        return dt.date(2021, int(r["month"]), min(int(r["day"]), 28 if int(r["month"]) == 2 else 31)).timetuple().tm_yday
    except (KeyError, TypeError, ValueError):
        return None


def _guardado(ruta, hacer):
    import json
    if ruta and os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    r = hacer()
    if ruta:
        with open(ruta, "w", encoding="utf-8") as f:
            json.dump(r, f)
    return r


def ballenas_reconocidas(taxon, carpeta=None, progreso=None):
    """Ballenas identificadas por la foto de su cola en RD (diciembre a abril) y al norte de 35° N (abril a noviembre).
    [{nombre, rd: [doy, lat, lon], norte: [[doy, lat, lon], ...]}]. Todos los años juntos."""
    def hacer():
        c = {"taxonKey": taxon, "occurrenceStatus": "PRESENT"}
        ids = sorted(_ids(country="DO", **c) & _ids(decimalLatitude="35,85", decimalLongitude="-100,40", **c))
        por = {}
        for r in _por_individuo(ids, progreso, **c):
            d = _doy(r)
            if d and r.get("decimalLatitude") is not None:
                por.setdefault(r["organismID"], []).append((d, r["decimalLatitude"], r["decimalLongitude"], r["month"],
                                                            r.get("countryCode"), r.get("occurrenceRemarks") or ""))
        out = []
        for k, v in por.items():
            rd = [q for q in v if q[4] == "DO" and q[3] in (12, 1, 2, 3, 4) and q[1] > 17]
            no = [q for q in v if q[1] > 35 and 4 <= q[3] <= 11]
            if not rd or not no:
                continue
            m = next((re.search(r'"organism_name":"([^"]+)"', q[5]) for q in v if '"organism_name"' in q[5]), None)
            q = sorted(rd)[len(rd) // 2]
            meses = {}
            for x in sorted(no):
                meses.setdefault(x[3], x)                      # un avistamiento por mes basta
            out.append({"nombre": m.group(1) if m else "", "rd": list(q[:3]),
                        "norte": [list(x[:3]) for x in meses.values()], "n": len(v)})
        return out
    return _guardado(os.path.join(carpeta, "ballenas_reconocidas.json") if carpeta else None, hacer)


# receptores acústicos (no son trayectos) y proyectos del Pacífico o del Mediterráneo
_SIN_TRAYECTO = ("Jupiter Inlet", "Costa Rica", "Pacific", "California", "Peru", "Mediterranean")


def tortugas_rastreadas(taxon, carpeta=None, progreso=None):
    """Trayectos de tortugas con rastreador en el Atlántico norte: [{nombre, puntos: [[día absoluto, lat, lon], ...]}].
    Algunos proyectos publican solo la celda de 1° por la que pasó: esos trayectos son aproximados."""
    def hacer():
        c = {"taxonKey": taxon, "basisOfRecord": "MACHINE_OBSERVATION", "occurrenceStatus": "PRESENT",
             "decimalLongitude": "-100,-7", "decimalLatitude": "3,60"}
        f = _get(_OCC, dict(c, limit=0, facet="datasetKey", facetLimit=60)).get("facets") or []
        R = []
        for i, q in enumerate(f[0]["counts"] if f else []):
            titulo = _get("https://api.gbif.org/v1/dataset/" + q["name"], {}).get("title", "")
            if any(x in titulo for x in _SIN_TRAYECTO):
                continue
            o = 0
            while True:
                j = _get(_OCC, dict(c, datasetKey=q["name"], limit=300, offset=o))
                R += [(r, "aggregated" in titulo) for r in j["results"]]; o += 300
                if j["endOfRecords"]:
                    break
            if progreso:
                progreso((i + 1) / len(f[0]["counts"]), "GBIF: tortugas con rastreador, proyecto %d de %d" % (i + 1, len(f[0]["counts"])))
        por = {}
        for r, ag in R:
            fecha = (r.get("eventDate") or "").split("/")[0][:10]
            if not r.get("organismID") or len(fecha) < 10:
                continue
            dia = dt.date.fromisoformat(fecha).toordinal()
            for x in r["organismID"].split(";"):
                base = re.sub(r"(?<=\d)[a-z]\b", "", x.strip())
                por.setdefault((r.get("datasetKey"), base), []).append((dia, r["decimalLatitude"], r["decimalLongitude"], ag))
        out = []
        for (_, n), v in por.items():
            dias = {}
            for d, la, lo, ag in v:
                dias.setdefault(d, []).append((la, lo))
            p = [[d] + list(np.median(np.array(q), 0)) for d, q in sorted(dias.items())]
            if len(p) >= 5 and p[-1][0] - p[0][0] >= 20:
                out.append({"nombre": re.sub(r"^\d+\s*", "", n).title(), "puntos": [[int(a), float(b), float(c_)] for a, b, c_ in p],
                            "aprox": bool(v[0][3])})
        return out
    return _guardado(os.path.join(carpeta, "tortugas_%s.json" % taxon) if carpeta else None, hacer)


def pasa_por_rd(puntos):
    """¿El trayecto entra en aguas cercanas a RD?"""
    return any(17.0 <= la <= 21.3 and -72.5 <= lo <= -67.8 for _, la, lo in puntos)


# ==========================================================================
# 3. Encuadre, proyección y fondo
# ==========================================================================
class Encuadre:
    """Proyección azimutal de áreas iguales de Lambert y lienzo en píxeles."""

    def __init__(self, lon_c, lat_c, alto_km, W=1080, H=1920, dx_km=0.0, dy_km=0.0):
        self.W, self.H = W, H
        self.lon_c, self.lat_c = lon_c, lat_c
        self.alto_m = alto_km * 1000.0
        self.ancho_m = self.alto_m * W / H
        self.dx, self.dy = dx_km * 1000.0, dy_km * 1000.0
        crs = "+proj=laea +lat_0=%f +lon_0=%f +datum=WGS84 +units=m" % (lat_c, lon_c)
        self.fwd = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
        self.inv = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
        self.m_por_px = self.alto_m / H

    def a_px(self, lon, lat):
        x, y = self.fwd.transform(np.asarray(lon, float), np.asarray(lat, float))
        px = (x - self.dx + self.ancho_m / 2) / self.m_por_px
        py = (self.alto_m / 2 - (y - self.dy)) / self.m_por_px
        return px, py

    def px_a_m(self, px, py):
        x = px * self.m_por_px - self.ancho_m / 2 + self.dx
        y = self.alto_m / 2 - py * self.m_por_px + self.dy
        return x, y

    def px_a_lonlat(self, px, py):
        return self.inv.transform(*self.px_a_m(px, py))


ALTO_VISIBLE_MAX_KM = 7600.0   # alto máximo de la zona del mapa con datos (evita encuadres de medio planeta)


def encuadre_auto(datos, W=1080, H=1920, incluir=((-71.0, 19.0),), margen=0.10, marco=None):
    """Elige centro y escala a partir de los registros (percentiles 3-97) e incluye RD. En vertical el 34 % de abajo
    queda para la tarjeta y el 9 % de arriba para el título; en horizontal, la tarjeta ocupa la izquierda."""
    lon, lat = np.asarray(datos["lon"], float), np.asarray(datos["lat"], float)
    peso = np.sqrt(np.asarray(datos["n"], float))     # raíz: unas pocas zonas muy visitadas no deciden solas el encuadre

    def cuantiles(v):
        o = np.argsort(v); c = np.cumsum(peso[o]) / peso.sum()
        return np.interp([0.03, 0.97], c, v[o])
    lo1, lo2 = cuantiles(lon); la1, la2 = cuantiles(lat)
    if marco:
        lo1, la1, lo2, la2 = marco; margen = 0.02
    for (x, y) in incluir:
        lo1, lo2 = min(lo1, x), max(lo2, x); la1, la2 = min(la1, y), max(la2, y)
    lon_c, lat_c = (lo1 + lo2) / 2, (la1 + la2) / 2
    e = Encuadre(lon_c, lat_c, 1000, W, H)
    bl = np.linspace(lo1, lo2, 25); bt = np.linspace(la1, la2, 25)
    xs, ys = e.fwd.transform(np.r_[bl, bl, np.full(25, lo1), np.full(25, lo2)],
                             np.r_[np.full(25, la1), np.full(25, la2), bt, bt])
    ancho, alto = (xs.max() - xs.min()), (ys.max() - ys.min())
    xc, yc = (xs.max() + xs.min()) / 2, (ys.max() + ys.min()) / 2
    reserva = 0.34 if H > W else 0.0           # abajo, para la tarjeta
    arriba = 0.09 if H > W else 0.0            # arriba, para el título y el reloj
    izq = 0.0 if H > W else 0.45               # en horizontal, la tarjeta ocupa la izquierda
    ancho_util = W * (1 - izq)
    alto_vis = max(alto, ancho * H / ancho_util) * (1 + 2 * margen)
    alto_vis = min(alto_vis, ALTO_VISIBLE_MAX_KM * 1000.0)
    ancho_vis = alto_vis * ancho_util / H
    # RD (u otro punto de `incluir`) dentro, con un margen del 15 %
    xr, yr = e.fwd.transform([float(p[0]) for p in incluir], [float(p[1]) for p in incluir])
    for a, b in zip(xr, yr):
        mx, my = ancho_vis * 0.35, alto_vis * 0.35
        xc = min(max(xc, a - mx), a + mx)
        yc = min(max(yc, b - my), b + my)
    alto_m = alto_vis / (1 - reserva - arriba)
    dy = yc - alto_m * (reserva - arriba) * 0.5
    return Encuadre(lon_c, lat_c, alto_m / 1000.0, W, H, (xc - alto_m * W / H * izq * 0.5) / 1000.0, dy / 1000.0)


def relieve_mar(enc, carpeta=None, z=5):
    """Altura y profundidad (m) en cada píxel del cuadro: Terrain Tiles de AWS (ETOPO1, GMTED y otros), sin clave."""
    import requests
    from concurrent.futures import ThreadPoolExecutor
    py, px = np.mgrid[0:enc.H, 0:enc.W].astype(np.float64)
    lon, lat = enc.px_a_lonlat(px + 0.5, py + 0.5)
    mal = ~(np.isfinite(lon) & np.isfinite(lat)); lon = np.where(mal, 0, lon); lat = np.clip(np.where(mal, 0, lat), -84, 84)
    N = 256 * 2 ** z
    X = ((lon + 180) / 360 * N) % N
    Y = (1 - np.arcsinh(np.tan(np.radians(lat))) / math.pi) / 2 * N
    tx, ty = (X // 256).astype(int), (Y // 256).astype(int)
    usadas = np.unique(np.c_[tx.ravel(), ty.ravel()], axis=0)
    d = os.path.join(carpeta, "relieve_z%d" % z) if carpeta else None
    if d:
        os.makedirs(d, exist_ok=True)

    def baja(q):
        f = os.path.join(d, "%d_%d.png" % tuple(q)) if d else None
        if f and os.path.exists(f):
            with open(f, "rb") as h:
                b = h.read()
        else:
            for k in range(5):
                try:
                    r = requests.get("https://s3.amazonaws.com/elevation-tiles-prod/terrarium/%d/%d/%d.png" % (z, q[0], q[1]), timeout=60)
                    if r.status_code == 200:
                        break
                except requests.RequestException:
                    pass
                time.sleep(2 ** k)
            else:
                raise RuntimeError("No se pudo bajar el relieve del mar. Vuelve a intentarlo.")
            b = r.content
            if f:
                with open(f, "wb") as h:
                    h.write(b)
        a = np.asarray(Image.open(io.BytesIO(b)).convert("RGB"), np.float32)
        return tuple(q), a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    x0, y0 = usadas.min(0); x1, y1 = usadas.max(0)
    M = np.zeros(((y1 - y0 + 1) * 256, (x1 - x0 + 1) * 256), np.float32)
    with ThreadPoolExecutor(8) as ex:
        for (a, b), t in ex.map(baja, usadas):
            M[(b - y0) * 256:(b - y0 + 1) * 256, (a - x0) * 256:(a - x0 + 1) * 256] = t
    Z = cv2.remap(M, (X - x0 * 256 - 0.5).astype(np.float32), (Y - y0 * 256 - 0.5).astype(np.float32), cv2.INTER_LINEAR,
                  borderMode=cv2.BORDER_REPLICATE)
    return np.where(mal, -4000, Z).astype(np.float32)


def fondo(enc, carpeta=None):
    """Tierra gris con sombreado y mar azul según la profundidad. Devuelve (imagen, mar): `mar` es la máscara del océano
    conectado (sin lagos ni mares cerrados), por donde pueden ir los animales."""
    Z = relieve_mar(enc, carpeta)
    s = min(enc.W, enc.H) / 1080.0
    zz = ndimage.gaussian_filter(Z, 0.8 * s)
    gy, gx = np.gradient(zz)
    luz = np.clip((-gx - gy) / (0.035 * enc.m_por_px), -1, 1)           # luz del noroeste
    agua = Z <= 0
    prof = np.clip(-zz, 0, 6000)
    ramp_z = [0, 150, 1000, 3000, 5000, 6000]
    mar = np.stack([np.interp(prof, ramp_z, c) for c in ([.075, .055, .034, .022, .015, .012], [.215, .165, .105, .070, .048, .040],
                                                       [.310, .250, .180, .130, .098, .085])], -1)
    mar *= (1 + 0.22 * luz)[..., None]
    alto = np.clip(zz / 3000, 0, 1)
    gris = (0.205 + 0.07 * alto) * (1 + 0.42 * luz)
    tierra = np.stack([gris * 0.97, gris * 0.99, gris * 1.04], -1)
    t = ndimage.gaussian_filter((~agua).astype(np.float32), 0.7 * s)[..., None]
    img = tierra * t + mar * (1 - t)
    et, _ = ndimage.label(agua)
    n = np.bincount(et.ravel()); n[0] = 0
    return np.clip(img, 0, 1).astype(np.float32), et == int(n.argmax())


def anillos_rd(carpeta):
    """Contorno de República Dominicana (Natural Earth 10 m, dominio público), para resaltarla. [] si no se puede bajar."""
    import requests
    z = os.path.join(carpeta, "ne_10m_admin_0_countries.zip")
    try:
        if not os.path.exists(z):
            r = requests.get("https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_0_countries.zip", timeout=120)
            r.raise_for_status()
            with open(z, "wb") as f:
                f.write(r.content)
        import shapefile
        with zipfile.ZipFile(z) as zf:
            b = [n[:-4] for n in zf.namelist() if n.endswith(".shp")][0]
            sf = shapefile.Reader(**{e: io.BytesIO(zf.read(b + "." + e)) for e in ("shp", "shx", "dbf")}, encoding="latin1")
        ia = [f[0] for f in sf.fields[1:]].index("ADM0_A3")
        for rec, shp in zip(sf.iterRecords(), sf.iterShapes()):
            if rec[ia] == "DOM":
                c = list(shp.parts) + [len(shp.points)]
                return [np.array(shp.points[c[k]:c[k + 1]]) for k in range(len(c) - 1)]
    except Exception as e:
        print("Sin el contorno de RD (Natural Earth):", repr(e)[:90])
    return []


def segmentos(enc, tipo="coast", res="i"):
    """Líneas de costa, fronteras o ríos de GSHHG/basemap-data, en píxeles."""
    from mpl_toolkits.basemap import Basemap
    lon, lat = enc.px_a_lonlat(np.array([0, enc.W, 0, enc.W, enc.W / 2, enc.W / 2, 0, enc.W]),
                                np.array([0, 0, enc.H, enc.H, 0, enc.H, enc.H / 2, enc.H / 2]))
    m = Basemap(projection="cyl", llcrnrlon=max(-180, lon.min() - 3), urcrnrlon=min(180, lon.max() + 3),
                llcrnrlat=max(-89, lat.min() - 3), urcrnrlat=min(89, lat.max() + 3), resolution=res)
    if tipo == "coast":
        segs = m.coastsegs
    elif tipo == "countries":
        segs, _ = m._readboundarydata("countries")
    elif tipo == "rivers":
        segs, _ = m._readboundarydata("rivers")
    else:
        raise ValueError(tipo)
    out = []
    for s in segs:
        a = np.asarray(s)
        if len(a) < 2:
            continue
        px, py = enc.a_px(a[:, 0], a[:, 1])
        out.append(np.c_[px, py])
    return out


# ==========================================================================
# 4. Rutas por el mar, densidad semanal y trayectorias
# ==========================================================================
PASOS = 8                       # posiciones por semana de cada animal
K = 52 * PASOS


class Mar:
    """Red de casillas navegables: distancias y caminos por agua, rodeando la tierra."""

    def __init__(self, mar, enc, paso_px=10):
        self.p = p = max(4, int(round(paso_px * min(enc.W, enc.H) / 1080.0)))
        H, W = mar.shape[0] // p, mar.shape[1] // p
        self.nav = mar[:H * p, :W * p].reshape(H, p, W, p).mean((1, 3)) >= 0.5
        et, _ = ndimage.label(self.nav); n = np.bincount(et.ravel()); n[0] = 0
        self.nav = et == n.argmax()                                    # solo el océano conectado
        self.W = W
        idx = -np.ones((H, W), int); idx[self.nav] = np.arange(self.nav.sum())
        fil, col, w = [], [], []
        for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
            a = np.zeros((H, W), bool)
            y0, y1, x0, x1 = 0, H - dy, max(0, -dx), W - max(0, dx)
            a[y0:y1, x0:x1] = self.nav[y0:y1, x0:x1] & self.nav[y0 + dy:y1 + dy, x0 + dx:x1 + dx]
            if dx and dy:                                              # en diagonal, sin cortar esquinas de tierra
                a[y0:y1, x0:x1] &= self.nav[y0 + dy:y1 + dy, x0:x1] & self.nav[y0:y1, x0 + dx:x1 + dx]
            y, x = np.nonzero(a)
            fil.append(idx[y, x]); col.append(idx[y + dy, x + dx]); w.append(np.full(len(y), math.hypot(dx, dy) * p))
        n = int(self.nav.sum())
        self.G = sparse.csr_matrix((np.concatenate(w), (np.concatenate(fil), np.concatenate(col))), (n, n))
        y, x = np.nonzero(self.nav)
        self.xy = np.c_[x + 0.5, y + 0.5] * p
        self.arbol = cKDTree(self.xy)
        self.dist = {}; self.pred = {}

    def nodo(self, xy):
        return self.arbol.query(np.atleast_2d(xy))[1]

    def calcular(self, nodos):
        falta = [int(k) for k in np.unique(nodos) if int(k) not in self.dist]
        for i in range(0, len(falta), 400):
            q = falta[i:i + 400]
            d, p = dijkstra(self.G, directed=False, indices=q, return_predecessors=True)
            for k, a, b in zip(q, d.astype(np.float32), p.astype(np.int32)):
                self.dist[k] = a; self.pred[k] = b

    def camino(self, a, b, n):
        """n puntos repartidos por igual en el camino por agua de a a b (sin el último)."""
        a, b = int(a), int(b)
        if a == b:
            return np.repeat(self.xy[a:a + 1], n, 0)
        p = self.pred[a]; c = [b]
        while c[-1] != a:
            c.append(int(p[c[-1]]))
        q = self.xy[c[::-1]]
        if len(q) > 4:                                                 # quita el zigzag de la red
            q = np.r_[q[:1], ndimage.uniform_filter1d(q, 5, axis=0, mode="nearest")[1:-1], q[-1:]]
        s = np.r_[0, np.cumsum(np.hypot(*np.diff(q, axis=0).T))]
        u = np.arange(n) / n * s[-1]
        return np.c_[np.interp(u, s, q[:, 0]), np.interp(u, s, q[:, 1])]


def densidades_semanales(datos, enc, celda_px=None, sigma_celdas=1.1, mar=None, corte=0.03,
                         semanas_suavizado=(1, 2, 3, 4, 3, 2, 1), corregir=True):
    """Rejilla de densidad (52, ny, nx), normalizada por semana (cada semana suma 1). Con `corregir`, cada celda se
    divide entre los avistamientos de cetáceos y tortugas marinas en esas semanas (dónde hay quien mire el mar).
    Los conteos entran como raíz cuadrada, para que un sitio con campañas intensas no borre a los demás."""
    s_ = min(enc.W, enc.H) / 1080.0
    celda_px = celda_px or max(6, int(round(20 * s_)))
    pad = 6
    nx = int(math.ceil(enc.W / celda_px)) + 2 * pad
    ny = int(math.ceil(enc.H / celda_px)) + 2 * pad
    w = np.array(semanas_suavizado, float); r = len(w) // 2

    def rejilla(d):
        px, py = enc.a_px(d["lon"], d["lat"])
        ok = np.isfinite(px) & np.isfinite(py)
        ix = np.floor(px[ok] / celda_px).astype(int) + pad; iy = np.floor(py[ok] / celda_px).astype(int) + pad
        v = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
        A = np.zeros((52, ny, nx))
        np.add.at(A, (d["sem"][ok][v], iy[v], ix[v]), d["n"][ok][v])
        conteo = A.sum(axis=(1, 2)); A = np.sqrt(A)
        At = sum(wk * np.roll(A, k - r, axis=0) for k, wk in enumerate(w)) / w.sum()
        return np.stack([ndimage.gaussian_filter(q, sigma_celdas) for q in At]), conteo

    Dt, conteo = rejilla(datos)
    t = np.ones((ny, nx))
    if mar is not None:                              # parte de océano de cada celda
        g = np.zeros(((ny - 2 * pad) * celda_px, (nx - 2 * pad) * celda_px)); g[:enc.H, :enc.W] = mar
        t[:] = 0
        t[pad:-pad, pad:-pad] = g.reshape(ny - 2 * pad, celda_px, nx - 2 * pad, celda_px).mean(axis=(1, 3))
    if corregir and datos.get("esfuerzo") is not None:
        E, _ = rejilla(datos["esfuerzo"])
        # E0: esfuerzo típico donde vive la especie; evita que un ave suelta en un sitio casi sin visitas domine
        usadas = Dt.sum(0) > Dt.sum(0).max() * 1e-3
        E0 = 0.25 * np.median(E.mean(0)[usadas])
        Dt = Dt / (E + E0)
    Dt = Dt * np.where(t > 0.15, np.clip(t * 1.5, 0, 1), 0)[None]
    # lo que queda detrás de la tarjeta no se ve: esas celdas no cuentan, para que los animales que pasan el invierno
    # más al sur no dejen el mapa vacío justo cuando otras están en RD
    if enc.H > enc.W:
        tapa = int((_medidas_tarjeta(enc.W, enc.H)[4] - 40 * s_) / celda_px) + pad
        Dt[:, tapa:, :] = 0
    else:
        g = zona_grafico(enc.W, enc.H)
        Dt[:, :, :int((g[0] + g[2]) / celda_px) + pad] = 0
    suma = Dt.sum(axis=(1, 2))
    llenas = np.flatnonzero(suma > 0)
    if len(llenas) == 0:
        raise ValueError("Ningún registro cae dentro del mapa (%d celdas; centro del mapa %.1f, %.1f). "
                         "Prueba otros años u otra especie." % (len(datos["lat"]), enc.lat_c, enc.lon_c))
    Dt[llenas] /= suma[llenas][:, None, None]
    # quita las celdas más débiles hasta `corte` del total (registros sueltos lejos del área)
    for s in llenas:
        v = np.sort(Dt[s].ravel()); corte = v[np.searchsorted(np.cumsum(v), corte)]
        Dt[s][Dt[s] < corte] = 0
    # semanas sin registros: mezcla de la semana con datos anterior y la siguiente (en ciclo)
    vacias = [k for k in range(52) if suma[k] <= 0]
    for k in vacias:
        ant = max((j for j in llenas if j < k), default=llenas[-1])
        sig = min((j for j in llenas if j > k), default=llenas[0])
        d_ant, d_sig = (k - ant) % 52 or 52, (sig - k) % 52 or 52
        f = d_ant / float(d_ant + d_sig)
        Dt[k] = (1 - f) * Dt[ant] + f * Dt[sig]
    Dt /= np.maximum(Dt.sum(axis=(1, 2), keepdims=True), 1e-12)
    return {"D": Dt, "celda": celda_px, "pad": pad, "nx": nx, "s": s_, "conteo": conteo, "semanas_rellenas": vacias}


def _lse(X, axis):
    m = X.max(axis=axis, keepdims=True)
    return (m + np.log(np.exp(X - m).sum(axis=axis, keepdims=True))).squeeze(axis)


def _sinkhorn(a, b, C, eps, iters=80):
    """Transporte óptimo entrópico en dominio logarítmico (float32 para ir rápido)."""
    loga, logb = np.log(a + 1e-30).astype(np.float32), np.log(b + 1e-30).astype(np.float32)
    f = np.zeros(len(a), np.float32); g = np.zeros(len(b), np.float32)
    M = (-C / eps).astype(np.float32)
    for _ in range(iters):
        f = loga - _lse(M + g[None, :], 1)
        g = logb - _lse(M + f[:, None], 0)
    return np.exp(M + f[:, None] + g[None, :]).astype(np.float64)


def _al_mar(P, mar, cerca):
    """Lleva al agua más cercana los puntos que caen en tierra (dentro del cuadro)."""
    x = np.clip(P[..., 0].astype(int), 0, mar.shape[1] - 1); y = np.clip(P[..., 1].astype(int), 0, mar.shape[0] - 1)
    f = ~mar[y, x]
    P[..., 0] = np.where(f, cerca[1][y, x] + 0.5, P[..., 0]); P[..., 1] = np.where(f, cerca[0][y, x] + 0.5, P[..., 1])
    return P


def _suaviza(P, mar, cerca, sigma=1.4):
    return _al_mar(ndimage.gaussian_filter1d(P, sigma, axis=0, mode="wrap"), mar, cerca)


def trayectorias(dens, red, mar, n=6000, semana_ini=0, max_celdas=600, eps=0.004, semilla=2, progreso=None):
    """Posiciones (K, n, 2) en píxeles, PASOS por semana (transporte óptimo entre semanas, con distancias por mar).
    Cada animal vuelve a su celda de partida y el video cierra el ciclo."""
    rng = np.random.default_rng(semilla)
    D, c, nx = dens["D"], dens["celda"], dens["nx"]
    cerca = ndimage.distance_transform_edt(~mar, return_distances=False, return_indices=True)
    pad = dens["pad"]

    def soporte(s):
        v = D[s].ravel(); idx = np.flatnonzero(v > 0)
        if len(idx) > max_celdas:
            idx = np.sort(idx[np.argsort(v[idx])[::-1][:max_celdas]])
        p = v[idx] / v[idx].sum()
        yy, xx = np.divmod(idx, nx)
        return p, np.c_[xx, yy].astype(float)

    semanas = [(semana_ini + k) % 52 for k in range(53)]
    sop = [soporte(s) for s in semanas]
    nod = [red.nodo((q[1] + 0.5 - pad) * c) for q in sop]
    red.calcular(np.concatenate(nod))
    def limpia(m):
        m[m < 1e-15] = 0                                 # los números diminutos frenan mucho las multiplicaciones
        return m

    # matrices de paso de una semana a la siguiente
    P = []
    for k in range(52):
        pa, pb = sop[k][0], sop[k + 1][0]
        d2 = (np.stack([red.dist[int(q)][nod[k + 1]] for q in nod[k]]) / 1000.0 / dens["s"]) ** 2
        d2 = np.where(np.isfinite(d2), d2, 1e3)
        M = _sinkhorn(pa, pb, d2, eps)
        P.append(limpia((M / np.maximum(M.sum(1, keepdims=True), 1e-300)).astype(np.float32)))
        if progreso and k % 4 == 0:
            progreso((k + 1) / 52.0)
    # Cada ave debe volver a su celda x0 en la semana 52. V[k][x, x0] mide lo probable que es lograrlo desde x en la
    # semana k. Exigirlo cambia un poco el reparto de las semanas intermedias; phi[k] lo corrige por iteraciones
    # hasta que cada semana vuelve a tener su densidad.
    p0 = sop[0][0].astype(np.float32)
    phi = [np.ones(len(q[0]), np.float32) for q in sop]
    V = [None] * 53

    def atras():
        V[52] = np.eye(len(p0), dtype=np.float32)
        for k in range(51, -1, -1):
            v = P[k] @ (phi[k + 1][:, None] * V[k + 1])
            V[k] = limpia(v / np.maximum(v.max(0, keepdims=True), 1e-30))

    def adelante(corrige):
        """Reparto de cada semana con las condiciones puestas; devuelve su diferencia media con la densidad (0 a 1)."""
        A = np.eye(len(p0), dtype=np.float32)            # A[x0, x]: animales que salieron de x0 y van por x
        dif = 0.0
        for k in range(1, 52):
            A = (A @ P[k - 1]) * phi[k]
            q = A * V[k].T
            q = p0 @ (q / np.maximum(q.sum(1, keepdims=True), 1e-30))
            dif += 0.5 * np.abs(q - sop[k][0]).sum() / 51
            if corrige:
                r = np.clip(sop[k][0] / np.maximum(q, 1e-9), 0.05, 20).astype(np.float32)
                phi[k] = phi[k] * r / (phi[k] * r).max()
                A *= r
            A = limpia(A / np.maximum(A.max(1, keepdims=True), 1e-30))
        return dif

    # no siempre mejora en cada vuelta (hay grupos de sitios sin paso entre ellos): se guarda la mejor
    mejor = (np.inf, None)
    for vuelta in range(5):
        atras()
        dif = adelante(False)
        if dif < mejor[0]:
            mejor = (dif, [q.copy() for q in phi])
        if vuelta < 4:
            adelante(True)
    phi = mejor[1]
    atras()
    cel0 = rng.choice(len(p0), size=n, p=sop[0][0])
    cel = cel0.copy()
    C = np.zeros((52, n), int); C[0] = cel
    for k in range(51):
        w = P[k][cel] * phi[k + 1] * V[k + 1][:, cel0].T
        cdf = np.cumsum(w, axis=1, dtype=np.float64)
        u = rng.random(n)[:, None] * cdf[:, -1:]
        cel = np.minimum((cdf <= u).sum(1), w.shape[1] - 1); C[k + 1] = cel
    pos = np.zeros((K, n, 2), np.float32); caminos = {}
    for k in range(52):
        a, b = nod[k][C[k]], nod[k + 1][C[(k + 1) % 52]]
        for i, (u, v) in enumerate(zip(a, b)):
            if (u, v) not in caminos:
                caminos[(u, v)] = red.camino(u, v, PASOS)
            pos[k * PASOS:(k + 1) * PASOS, i] = caminos[(u, v)]
    # cada animal lleva su propia separación, que cambia despacio, para que no vayan en fila
    off = np.clip(rng.normal(0, 0.45, size=(n, 2)), -1.1, 1.1)
    vaiven = rng.uniform(0, 2 * math.pi, size=(n, 2)); t = np.arange(K)[:, None] / K * 2 * math.pi
    off = np.stack([off[:, j] + 0.45 * np.sin(m * t + vaiven[:, j]) for j, m in ((0, 7), (1, 9))], -1) * c
    return {"pos": _suaviza(pos + off.astype(np.float32), mar, cerca), "ini": semana_ini, "diferencia": float(mejor[0])}


def rutas_ballenas(ballenas, enc, red, mar, semana_ini=0, km_dia=100.0, semilla=5):
    """Recorrido de un año de cada ballena reconocida. Los avistamientos son reales; el camino entre ellos no se conoce:
    se dibuja por mar, a unos 100 km por día y con la salida al azar dentro del tiempo libre entre dos avistamientos."""
    rng = np.random.default_rng(semilla)
    cerca = ndimage.distance_transform_edt(~mar, return_distances=False, return_indices=True)
    W, H = enc.W, enc.H
    pos, quien = [], []
    for b in ballenas:
        pts = [b["rd"]] + sorted(q for q in b["norte"] if q[0] > b["rd"][0] or b["rd"][0] > 330)
        x, y = enc.a_px([q[2] for q in pts], [q[1] for q in pts])
        if not (np.isfinite(x).all() and (x > 0).all() and (x < W).all() and (y > 0).all() and (y < H).all()) or len(pts) < 2:
            continue
        nod = red.nodo(np.c_[x, y]); red.calcular(nod)
        dia = [q[0] / 365.0 * K for q in pts]
        if b["rd"][0] > 330:
            dia[0] -= K
        P = np.zeros((K, 2), np.float32)
        for i in range(len(pts)):
            j = (i + 1) % len(pts)
            a, z = dia[i], dia[j] + (K if j == 0 else 0)
            L = float(red.dist[int(nod[i])][nod[j]])
            if not np.isfinite(L):
                break
            dur = min(L * enc.m_por_px / 1000.0 / km_dia / 365.0 * K, 0.95 * (z - a))
            sal = a + rng.uniform(0.02, 0.98) * max(0.0, z - a - dur)
            m = max(2, int(math.ceil(dur)) + 1)
            cam = np.r_[red.camino(nod[i], nod[j], m), red.xy[nod[j]][None]]
            f = np.arange(math.ceil(a), math.ceil(z))
            u = np.clip((f - sal) / max(dur, 1e-6), 0, 1) * m
            P[f % K] = np.c_[np.interp(u, np.arange(m + 1), cam[:, 0]), np.interp(u, np.arange(m + 1), cam[:, 1])]
        else:
            pos.append(P); quien.append(b)
    if not pos:
        return None
    P = np.stack(pos, 1)
    n = P.shape[1]; s = min(W, H) / 1080.0; t = np.arange(K)[:, None] / K * 2 * math.pi
    v = rng.uniform(0, 2 * math.pi, size=(n, 2)); o = rng.normal(0, 7 * s, size=(n, 2))
    P += np.stack([o[:, j] + 5 * s * np.sin(m * t + v[:, j]) for j, m in ((0, 9), (1, 11))], -1)
    P = np.roll(_suaviza(P, mar, cerca, 1.2), -semana_ini * PASOS, axis=0)
    return {"pos": P, "vis": np.ones((K, n), np.float32), "quien": quien}


def _sin_saltos(p, km_dia=120.0):
    """Quita posiciones imposibles del rastreador: las que piden ir y volver a más de `km_dia`."""
    def v(a, b):
        km = math.hypot((a[1] - b[1]) * 111.2, (a[2] - b[2]) * 111.2 * math.cos(math.radians(a[1])))
        return km / max(1.0, abs(b[0] - a[0]))
    ok = [i for i in range(len(p)) if not (0 < i < len(p) - 1 and v(p[i - 1], p[i]) > km_dia and v(p[i], p[i + 1]) > km_dia)]
    return p[ok]


def rutas_tortugas(tortugas, enc, mar, semana_ini=0, hueco=25):
    """Trayectos reales por día del año (los años se juntan). Donde el rastreador calló más de `hueco` días no se dibuja.
    Las posiciones que caen en tierra (error del rastreador o centro de una celda de 1°) se llevan al agua más cercana."""
    cerca = ndimage.distance_transform_edt(~mar, return_distances=False, return_indices=True)
    pos, vis, quien = [], [], []
    for q in tortugas:
        p = _sin_saltos(np.array(q["puntos"], float))
        x, y = enc.a_px(p[:, 2], p[:, 1])
        if not np.isfinite(x).all():
            continue
        d = p[:, 0]
        dia1 = np.array([dt.date.fromordinal(int(k)).timetuple().tm_yday for k in d[:1]])[0]
        t = (d - d[0] + dia1 - 1) / 365.25 * K                         # tiempo en pasos desde el 1 de enero del primer año
        for v in range(int(t[-1] // K) + 1):                           # cada año del trayecto es una estela aparte
            f = np.arange(K) + v * K
            dentro = (f >= t[0]) & (f <= t[-1])
            j = np.clip(np.searchsorted(t, f), 1, len(t) - 1)
            dentro &= (t[j] - t[j - 1]) <= hueco / 365.25 * K
            km = np.hypot(x[j] - x[j - 1], y[j] - y[j - 1]) * enc.m_por_px / 1000
            dentro &= km / np.maximum(1, d[j] - d[j - 1]) < 150        # más rápido no es una tortuga nadando
            if dentro.sum() < 10:
                continue
            P = np.c_[np.interp(f, t, x), np.interp(f, t, y)]
            pos.append(_al_mar(ndimage.gaussian_filter1d(P, 1.0, axis=0, mode="nearest"), mar, cerca))
            vis.append(np.clip(ndimage.uniform_filter1d(dentro.astype(float), 5, mode="constant") * 1.6 - 0.6, 0, 1)); quien.append(q)
    if not pos:
        return None
    return {"pos": np.roll(np.stack(pos, 1).astype(np.float32), -semana_ini * PASOS, axis=0),
            "vis": np.roll(np.stack(vis, 1).astype(np.float32), -semana_ini * PASOS, axis=0), "quien": quien}


def huella(bg, reales):
    """Pinta en el fondo el recorrido completo de los individuos rastreados; los que pasaron cerca de RD, más claros."""
    H, W = bg.shape[:2]; s = min(W, H) / 1080.0
    A = np.zeros((H, W), np.float32)
    P, V = reales["pos"], reales["vis"]
    for i, q in enumerate(reales["quien"]):
        a, b = P[:, i], np.roll(P[:, i], -1, 0); v = np.minimum(V[:, i], np.roll(V[:, i], -1)) > 0.3
        L = np.zeros((H, W), np.uint8)
        for u, w in zip(a[v], b[v]):
            if np.abs(u - w).max() < 200 * s:
                cv2.line(L, tuple(int(k * 16) for k in u), tuple(int(k * 16) for k in w), 255, max(1, int(round(1.3 * s))), cv2.LINE_AA, 4)
        A = np.maximum(A, L.astype(np.float32) / 255 * (0.62 if pasa_por_rd(q["puntos"]) else 0.28))
    return bg + (COLOR_REAL - bg) * A[..., None]


def posicion_en(tray, s, desfase=0.0):
    """(posición, visibilidad) en el tiempo s (semanas desde el inicio); s y s + 52 dan lo mismo."""
    P = tray["pos"]; n = P.shape[1]
    u = ((s + np.broadcast_to(np.asarray(desfase, float), (n,))) % 52.0) * PASOS
    i = np.floor(u).astype(int) % K; t = (u - np.floor(u))[:, None]; k = np.arange(n); j = (i + 1) % K
    xy = P[i, k] * (1 - t) + P[j, k] * t
    if "vis" not in tray:
        return xy, np.ones(n, np.float32)
    return xy, tray["vis"][i, k] * tray["vis"][j, k]


# ==========================================================================
# 5. Dibujo
# ==========================================================================
def _fuente(dir_fuentes, peso, tam):
    nombres = {"black": ["Montserrat-ExtraBold.ttf", "Montserrat-Bold.ttf", "FiraSans-Bold.ttf", "FiraSans-Medium.ttf"],
               "bold": ["Montserrat-Bold.ttf", "FiraSans-Bold.ttf", "FiraSans-Medium.ttf"],
               "semibold": ["Montserrat-SemiBold.ttf", "FiraSans-Medium.ttf"],
               "medium": ["Montserrat-Medium.ttf", "FiraSans-Medium.ttf"],
               "regular": ["Montserrat-Regular.ttf", "FiraSans-Regular.ttf"],
               "light": ["Montserrat-Light.ttf", "FiraSans-Light.ttf"],
               "italic": ["Montserrat-Italic.ttf", "FiraSans-Italic.ttf", "FiraSans-Regular.ttf"]}
    for n in nombres.get(peso, []) + ["Montserrat-Regular.ttf", "FiraSans-Regular.ttf", "FiraSans-Medium.ttf"]:
        if os.path.exists(os.path.join(dir_fuentes, n)):
            return ImageFont.truetype(os.path.join(dir_fuentes, n), tam)
    return ImageFont.load_default(size=tam)


def _texto_sombra(dr, xy, txt, f, fill=(255, 255, 255, 235), sombra=(0, 0, 0, 170), anchor="la", r=2):
    x, y = xy
    for dx in (-r, 0, r):
        for dy in (-r, 0, r):
            if dx or dy:
                dr.text((x + dx, y + dy), txt, font=f, fill=sombra, anchor=anchor)
    dr.text((x, y), txt, font=f, fill=fill, anchor=anchor)


def _partir(dr, txt, f, ancho):
    """Parte un texto en líneas que caben en `ancho`."""
    out, act = [], ""
    for p in txt.split():
        q = (act + " " + p).strip()
        if act and dr.textlength(q, font=f) > ancho:
            out.append(act); act = p
        else:
            act = q
    return out + [act]


def _medidas_tarjeta(W, H):
    s = min(W, H) / 1080.0
    pw = int(min(0.41 * W, 0.30 * H / 0.75))
    ph = int(pw * 0.75)
    y_cient = int(H - 270 * s)
    fy = y_cient - int(14 * s) - ph
    y0 = fy - int(70 * s)
    return s, pw, ph, fy, y0, y_cient


def zona_grafico(W, H):
    """Rectángulo (x, y, ancho, alto) del gráfico de presencia en RD, a la derecha de la foto."""
    s, pw, ph, fy, _, _ = _medidas_tarjeta(W, H)
    x = int(36 * s) + pw + int(30 * s)
    return x, fy, (W - int(36 * s) - x) if H > W else int(430 * s), ph


def _sombra_paneles(W, H):
    """Oscurece suavemente la zona del título y la de la tarjeta: ahí el relieve y las estelas estorban al texto."""
    s, pw, ph, fy, y0, _ = _medidas_tarjeta(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    suave = lambda t: np.clip(t, 0, 1) ** 2 * (3 - 2 * np.clip(t, 0, 1))
    if H > W:
        a = 0.93 * suave((yy - (y0 - 70 * s)) / (90 * s))
        a = np.maximum(a, 0.80 * suave((250 * s - yy) / (130 * s)))
        a = np.maximum(a, 0.62 * suave((400 * s - yy) / (90 * s)) * suave((330 * s - xx) / (120 * s)))
    else:
        gx, _, gw, _ = zona_grafico(W, H)
        a = 0.93 * suave((gx + gw + 100 * s - xx) / (150 * s))
        a = np.maximum(a, 0.75 * suave((yy - (H - 90 * s)) / (40 * s)))
    im = np.zeros((H, W, 4), np.uint8); im[..., :3] = (8, 13, 22); im[..., 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(im, "RGBA")


def capa_estatica(enc, opciones, info):
    """RGBA con líneas de referencia, etiquetas, tarjeta, leyenda y créditos."""
    W, H = enc.W, enc.H
    F = opciones["dir_fuentes"]
    s, pw, ph, fy, y0, y_cient = _medidas_tarjeta(W, H)
    x_t = int(36 * s)
    capa = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    lin = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dl = ImageDraw.Draw(lin)
    if opciones.get("costas", True):
        for a in segmentos(enc, "coast"):
            dl.line([tuple(p) for p in a], fill=(150, 160, 175, 60), width=max(1, int(1.0 * s)))
    if opciones.get("fronteras", True):
        for a in segmentos(enc, "countries"):
            dl.line([tuple(p) for p in a], fill=(150, 160, 175, 40), width=1)
    if opciones.get("rios", False):
        for a in segmentos(enc, "rivers"):
            dl.line([tuple(p) for p in a], fill=(110, 150, 200, 85), width=max(1, int(1.3 * s)))
    c = tuple(int(v * 255) for v in info.get("color", color_rgb(COLOR_OTRA)))
    for a in info.get("rd", []):                 # República Dominicana resaltada
        x, y = enc.a_px(a[:, 0], a[:, 1])
        dl.line(list(zip(x, y)), fill=(255, 255, 255, 230), width=max(2, int(2.0 * s)), joint="curve")
    capa = Image.alpha_composite(Image.alpha_composite(capa, lin), _sombra_paneles(W, H))
    dr = ImageDraw.Draw(capa)
    ocupado = []
    zona_tarjeta = y0 - 10 * s if H > W else H - 60 * s

    def dentro(px, py, margen=40):
        if not (margen < px < W - margen and 40 * s < py < zona_tarjeta - 20):
            return False
        if px < 320 * s and py < 430 * s:          # estación y reloj
            return False
        if H > W and py < 200 * s:                 # título
            return False
        gx, _, gw, _ = zona_grafico(W, H)
        if H <= W and px < gx + gw + 60 * s:   # tarjeta en horizontal
            return False
        return True

    def libre(caja):
        a0, b0, a1, b1 = caja
        if a1 > W - 6 or a0 < 6:                   # no cabe en el cuadro
            return False
        for (c0, d0, c1, d1) in ocupado:
            if a0 < c1 and c0 < a1 and b0 < d1 and d0 < b1:
                return False
        ocupado.append(caja)
        return True

    def caja_txt(x, y, txt, f, anchor):
        b = dr.textbbox((x, y), txt, font=f, anchor=anchor)
        return (b[0] - 5, b[1] - 4, b[2] + 5, b[3] + 4)

    # cabecera (arriba a la derecha del reloj)
    f1 = _fuente(F, "medium", int(17 * s)); f2 = _fuente(F, "semibold", int(27 * s))
    hx, hy = int(W * 0.40) if H > W else int(380 * s), int(118 * s)
    dr.text((hx, hy), " ".join("MAPA ANIMADO"), font=f1, fill=(200, 205, 215, 200), anchor="ls")
    t1 = "vida marina en "
    _texto_sombra(dr, (hx, hy + 38 * s), t1, f2, anchor="ls", r=1)
    ancho1 = dr.textlength(t1, font=f2)
    _texto_sombra(dr, (hx + ancho1, hy + 38 * s), "RD", f2, fill=c + (255,), anchor="ls", r=1)
    ocupado.append((hx - 10, hy - 30 * s, hx + ancho1 + 80 * s, hy + 50 * s))

    def etiqueta(px, py, txt, f, r):
        """Sitio libre a la derecha o, si no cabe, a la izquierda del punto."""
        for lado, anc in ((1, "lm"), (-1, "rm")):
            cj = caja_txt(px + lado * 10 * s, py, txt, f, anc)
            if libre((min(cj[0], px - r), cj[1], max(cj[2], px + r), cj[3])):
                return px + lado * 10 * s, anc
        return None

    def ciudad(n, la, lo):
        px, py = (float(v) for v in enc.a_px(lo, la)); f = _fuente(F, "semibold", int(23 * s))
        e = etiqueta(px, py, n, f, 7 * s) if dentro(px, py) else None
        if e:
            r = 4.0 * s
            dr.ellipse([px - r, py - r, px + r, py + r], outline=(255, 255, 255, 235), width=max(1, int(1.6 * s)))
            _texto_sombra(dr, (e[0], py), n, f, anchor=e[1], sombra=(0, 0, 0, 150))

    def pico(n, la, lo):
        px, py = (float(v) for v in enc.a_px(lo, la)); f = _fuente(F, "medium", int(18 * s))
        alturas = info.get("alturas_picos", {})
        txt = n + ("  %s m" % format(alturas[n], ",").replace(",", " ") if n in alturas else "")
        e = etiqueta(px, py, txt, f, 7 * s) if dentro(px, py) else None
        if e:
            t = 6 * s
            dr.polygon([(px, py - t), (px - t, py + t * 0.8), (px + t, py + t * 0.8)], fill=(240, 228, 205, 235))
            _texto_sombra(dr, (e[0], py), txt, f, fill=(240, 228, 205, 235), anchor=e[1], r=1)

    if opciones.get("lugares", True):                       # sitios de ballenas de RD
        f = _fuente(F, "semibold", int(18 * s))
        for n, la, lo in info.get("lugares", []):
            px, py = (float(v) for v in enc.a_px(lo, la))
            e = etiqueta(px, py, n, f, 6 * s) if dentro(px, py) else None
            if e:
                r = 4 * s
                dr.ellipse([px - r, py - r, px + r, py + r], fill=(255, 255, 255, 240))
                _texto_sombra(dr, (e[0], py), n, f, fill=c + (255,), anchor=e[1], r=1)
        f1 = _fuente(F, "bold", int(18 * s)); f2 = _fuente(F, "regular", int(15 * s))
        for n, la, lo, cuantas in info.get("destinos", []):  # a dónde van las ballenas reconocidas en RD
            px, py = (float(v) for v in enc.a_px(lo, la)); t2 = "%d ballenas vistas en RD" % cuantas
            an = max(dr.textlength(n, font=f1), dr.textlength(t2, font=f2)) / 2 + 6 * s
            px = min(max(px, an + 8 * s), W - an - 8 * s)
            if dentro(px, py, 8) and libre((px - an, py - 22 * s, px + an, py + 22 * s)):
                _texto_sombra(dr, (px, py - 9 * s), n, f1, anchor="mm", r=2)
                _texto_sombra(dr, (px, py + 11 * s), t2, f2, fill=(225, 240, 250, 255), anchor="mm", r=2)

    # lo primero es lo de RD (Santo Domingo y Pico Duarte); luego lo demás donde quede sitio
    ciudades = CIUDADES if opciones.get("ciudades", True) else []
    picos = PICOS if opciones.get("picos", False) else []
    for q in ciudades[:1]: ciudad(*q)
    for q in picos[:1]: pico(*q)
    for q in ciudades[1:]: ciudad(*q)
    for q in picos[1:]: pico(*q)
    if opciones.get("montanas", False):
        f = _fuente(F, "medium", int(16 * s))
        for n, la, lo in MONTANAS:
            px, py = enc.a_px(lo, la)
            t = " ".join(n.upper())
            if dentro(px, py, 90) and libre(caja_txt(float(px), float(py), t, f, "mm")):
                dr.text((float(px), float(py)), t, font=f, fill=(185, 175, 160, 150), anchor="mm")
    if opciones.get("mares", True):
        f = _fuente(F, "medium", int(17 * s))
        for n, la, lo in MARES:
            px, py = enc.a_px(lo, la)
            if dentro(px, py, 140) and libre(caja_txt(float(px), float(py), n, f, "mm")):
                dr.text((float(px), float(py)), n, font=f, fill=(150, 160, 175, 150), anchor="mm")

    # ---- tarjeta de la especie ----
    fT = _fuente(F, "black", int(54 * s))
    nombre = info["nombre"].upper()
    while dr.textlength(nombre, font=fT) > W - 2 * x_t and fT.size > 20:
        fT = _fuente(F, "black", fT.size - 2)
    _texto_sombra(dr, (x_t, y0), nombre, fT, anchor="la", r=2, sombra=(0, 0, 0, 140))
    borde = tuple(int(v) for v in (0.55 * np.array(c) + 0.45 * 255)) + (255,)
    foto = info.get("foto")
    if foto is not None:
        im = foto.convert("RGB")
        r_ = max(pw / im.width, ph / im.height)
        im = im.resize((int(im.width * r_ + 1), int(im.height * r_ + 1)), Image.LANCZOS)
        l, t = (im.width - pw) // 2, (im.height - ph) // 2
        im = im.crop((l, t, l + pw, t + ph))
        mask = Image.new("L", (pw, ph), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, pw - 1, ph - 1], int(12 * s), fill=255)
        capa.paste(im, (x_t, fy), mask)
    else:
        dr.rounded_rectangle([x_t, fy, x_t + pw, fy + ph], int(12 * s), fill=(22, 28, 38, 220))
        fc = _fuente(F, "light", int(21 * s))
        dr.text((x_t + pw / 2, fy + ph / 2), "foto de la especie", font=fc, fill=(190, 195, 205, 170), anchor="mm")
    dr.rounded_rectangle([x_t, fy, x_t + pw, fy + ph], int(12 * s), outline=borde, width=max(2, int(3 * s)))
    fi = _fuente(F, "regular", int(20 * s))
    dr.text((x_t + pw / 2, y_cient), info["cientifico"], font=fi, fill=(220, 222, 228, 235), anchor="ma")
    if info.get("foto_credito"):
        fc = _fuente(F, "light", int(13 * s))
        dr.text((x_t + pw / 2, y_cient + 28 * s), info["foto_credito"], font=fc, fill=(190, 192, 200, 170), anchor="ma")

    # ---- leyenda ----
    fl = _fuente(F, "regular", int(19 * s))
    ly = y_cient + int(82 * s)
    dr.text((x_t, ly), info["leyenda"][0], font=_fuente(F, "bold", int(25 * s)), fill=(255, 255, 255, 255), anchor="ls")
    ancho = (W if H > W else sum(zona_grafico(W, H)[::2])) - 2 * x_t
    ln = [q for t in info["leyenda"][1:] for q in _partir(dr, t, fl, ancho)]
    for k, q in enumerate(ln[:3]):
        dr.text((x_t, ly + (27 + 25 * k) * s), q, font=fl, fill=(205, 208, 215, 230), anchor="ls")

    # ---- créditos ----
    fc = _fuente(F, "regular", int(15 * s))
    yc = H - int(62 * s)
    for k, linea in enumerate(info["creditos"]):
        while dr.textlength(linea, font=fc) > W - 30 * s and fc.size > 9:
            fc = _fuente(F, "regular", fc.size - 1)
        dr.text((W / 2, yc + k * int(21 * s)), linea, font=fc, fill=(185, 188, 198, 200), anchor="ma")
    if info.get("marca_prueba"):
        fm = _fuente(F, "bold", int(30 * s))
        dr.text((W * 0.62, H * 0.47), info["marca_prueba"], font=fm, fill=(255, 120, 100, 140), anchor="mm")
    return capa


def estacion(doy):
    if 80 <= doy < 172: return "PRIMAVERA"
    if 172 <= doy < 266: return "VERANO"
    if 266 <= doy < 355: return "OTOÑO"
    return "INVIERNO"


def capa_reloj(W, H, doy, F):
    """Estación + reloj anual con marcas de mes y la fecha (arriba a la izquierda)."""
    s = min(W, H) / 1080.0
    capa = Image.new("RGBA", (int(420 * s), int(420 * s)), (0, 0, 0, 0))
    dr = ImageDraw.Draw(capa)
    fE = _fuente(F, "black", int(50 * s))
    ancho = (int(W * 0.40) if H > W else int(380 * s)) - int(26 * s) - 24 * s     # hasta el título
    while dr.textlength("PRIMAVERA", font=fE) > ancho and fE.size > 12:
        fE = _fuente(F, "black", fE.size - 1)
    _texto_sombra(dr, (int(26 * s), int(118 * s)), estacion(doy), fE, anchor="ls", sombra=(0, 0, 0, 120))
    cx, cy, R = int(122 * s), int(268 * s), int(76 * s)
    dr.ellipse([cx - R, cy - R, cx + R, cy + R], outline=(205, 208, 215, 200), width=max(1, int(1.6 * s)))
    for k in range(12):                      # marcas en el límite de cada mes
        a = 2 * math.pi * k / 12 - math.pi / 2
        r1, r2 = R - 6 * s, R + 6 * s
        dr.line([(cx + r1 * math.cos(a), cy + r1 * math.sin(a)), (cx + r2 * math.cos(a), cy + r2 * math.sin(a))],
                fill=(205, 208, 215, 210), width=max(1, int(1.6 * s)))
    fi = _fuente(F, "medium", int(15 * s))
    for k, l in enumerate(INICIALES):
        a = 2 * math.pi * (k + 0.5) / 12 - math.pi / 2
        dr.text((cx + (R + 22 * s) * math.cos(a), cy + (R + 22 * s) * math.sin(a)), l, font=fi,
                fill=(200, 203, 210, 220), anchor="mm")
    a = 2 * math.pi * (doy - 1) / 365.0 - math.pi / 2
    px, py = cx + R * math.cos(a), cy + R * math.sin(a)
    qx, qy = cx + (R - 22 * s) * math.cos(a), cy + (R - 22 * s) * math.sin(a)
    dr.line([(px, py), (qx, qy)], fill=(255, 255, 255, 255), width=max(2, int(3 * s)))
    rr = 7.5 * s
    dr.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(255, 255, 255, 255))
    fecha = dt.date(2021, 1, 1) + dt.timedelta(days=int(doy) - 1)
    fM = _fuente(F, "black", int(32 * s)); fD = _fuente(F, "semibold", int(30 * s))
    dr.text((cx, cy - 16 * s), MESES[fecha.month - 1], font=fM, fill=(255, 255, 255, 255), anchor="mm")
    dr.text((cx, cy + 22 * s), str(fecha.day), font=fD, fill=(255, 255, 255, 255), anchor="mm")
    return capa


def _salpicar(H, W, x, y, w):
    """Suma puntos con peso w en una imagen (H, W), repartidos entre los 4 píxeles vecinos."""
    ok = (x >= 0) & (x < W - 1) & (y >= 0) & (y < H - 1) & (w > 0)
    x, y, w = x[ok], y[ok], w[ok]
    x0 = x.astype(np.int32); y0 = y.astype(np.int32)
    fx, fy = x - x0, y - y0
    k = y0 * W + x0
    a, b = w * (1 - fy), w * fy
    A = np.bincount(np.concatenate([k, k + 1, k + W, k + W + 1]),
                    np.concatenate([a * (1 - fx), a * fx, b * (1 - fx), b * fx]), minlength=H * W)
    return A.reshape(H, W).astype(np.float32)


def grafico_rd(W, H, info, F):
    """Barras por mes: avistamientos en RD, sin corregir."""
    _, _, gw, gh = zona_grafico(W, H); s = min(W, H) / 1080.0
    im = Image.new("RGBA", (gw, gh), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    c = tuple(int(v * 255) for v in info["color"])
    dr.rounded_rectangle([0, 0, gw - 1, gh - 1], int(12 * s), fill=(10, 20, 32, 220), outline=(80, 92, 112, 190),
                         width=max(1, int(1.2 * s)))
    ft = _fuente(F, "regular", int(15 * s)); x0, x1 = 22 * s, gw - 22 * s
    dr.text((x0, 18 * s), "Avistamientos en RD por mes", font=_fuente(F, "semibold", int(21 * s)), fill=(240, 243, 248, 245))
    m12 = info.get("por_mes")
    total = 0 if m12 is None else int(m12.sum())
    y = 50 * s
    for ln in _partir(dr, "%s avistamientos. %s" % (format(total, ",").replace(",", " "), info["nota_grafico"]), ft, x1 - x0)[:4]:
        dr.text((x0, y), ln, font=ft, fill=(255, 205, 120, 240) if total < 100 else (185, 190, 202, 225)); y += 20 * s
    if total < 30:                                          # sin base para un gráfico: qué dicen los rastreadores
        y += 24 * s; fg = _fuente(F, "medium", int(23 * s))
        for ln in _partir(dr, info.get("resumen") or "", fg, x1 - x0)[:6]:
            dr.text((x0, y), ln, font=fg, fill=(235, 239, 246, 245)); y += 32 * s
        return im, None
    y1, y2 = y + 12 * s, gh - 44 * s; b = (x1 - x0) / 12.0
    for m in range(12):
        x = x0 + b * m; h = (y2 - y1) * m12[m] / m12.max()
        dr.rectangle([x + b * 0.12, y2 - h, x + b * 0.88, y2], fill=c + (225,))
        dr.text((x + b / 2, y2 + 18 * s), INICIALES[m], font=ft, fill=(190, 196, 208, 230), anchor="mm")
    dr.line([(x0, y2), (x1, y2)], fill=(130, 140, 158, 160), width=1)
    return im, (x0, x1, y1, y2)


def render_video(tray, enc, bg, estatica, salida, segundos=55, fps=30, estela=26,
                 dir_fuentes=".", intensidad=1.0, solo_frames=None, progreso=None,
                 crf=22, color=COLOR_OTRA, grafico=None, reales=None):
    """Dibuja y codifica en MP4. `solo_frames`: lista de fotogramas que se devuelven como imágenes en lugar del
    video. `reales`: recorridos de individuos reales, que se dibujan en blanco encima del reparto."""
    W, H = enc.W, enc.H
    s_ = min(W, H) / 1080.0
    azar = np.random.default_rng(7)
    desfase = {id(t): azar.uniform(-0.5, 0.5, t["pos"].shape[1]) if t is tray else 0.0 for t in (tray, reales) if t}
    C = color_rgb(color) if isinstance(color, str) else np.asarray(color, np.float32)
    claro = C + (1 - C) * 0.35
    total = int(segundos * fps)
    paso = 52.0 / total
    doy0 = tray["ini"] * 7 + 1
    graf, geo = (grafico if grafico else (None, None))
    gx, gy, _, _ = zona_grafico(W, H)
    est = np.asarray(estatica, np.float32) / 255.0
    est_a = est[..., 3:4]
    est_c = est[..., :3] * est_a
    # debajo de la tarjeta no se dibuja nada nuevo: solo se rehace el mapa, y el resto se compone una vez
    alto = min(H, _medidas_tarjeta(W, H)[4] + int(30 * s_)) if H > W else H
    base = Image.fromarray((np.clip(bg * (1 - est_a) + est_c, 0, 1) * 255).astype(np.uint8), "RGB")
    bg_m, est_a, est_c = bg[:alto].astype(np.float32), est_a[:alto], est_c[:alto]
    mh, mw = alto, W
    mitad = (mw // 4, mh // 4)
    caches = {}

    def estelas(tr, f, largo):
        """(líneas, cabezas) de un grupo de recorridos en el fotograma f."""
        cache = caches.setdefault(id(tr), {})
        for ff in [q for q in cache if not f - largo < q <= f]:
            del cache[ff]
        for k in range(largo):
            if f - k not in cache:
                cache[f - k] = posicion_en(tr, ((f - k) % total) * paso, desfase[id(tr)])
        xy = np.stack([cache[f - k][0] for k in range(largo)]); v = np.stack([cache[f - k][1] for k in range(largo)])
        wk = (1 - np.arange(1, largo) / float(largo)) ** 1.6
        cab = _salpicar(mh, mw, xy[0, :, 0], xy[0, :, 1], v[0])
        # cada tramo lleva más puntos cuanto más rápido va el animal, para que la estela sea una línea y no puntos
        a, b = xy[:-1].reshape(-1, 2), xy[1:].reshape(-1, 2)
        m = np.clip(np.ceil(np.abs(b - a).max(1) / 1.2), 1, 40).astype(int)
        q = np.repeat(np.arange(len(m)), m)
        t = ((np.arange(len(q)) - np.repeat(np.cumsum(m) - m, m)) / m[q])[:, None]
        w = np.minimum(v[:-1], v[1:]).ravel() * np.repeat(wk, xy.shape[1])
        X = a[q] * (1 - t) + b[q] * t
        return _salpicar(mh, mw, X[:, 0], X[:, 1], (w / m)[q]), cab

    area = (W * H) / (1080.0 * 1920.0)

    def luz(f):
        A, cab = estelas(tray, f, estela)
        gain = intensidad * (6000.0 / tray["pos"].shape[1]) * area
        S = (A + cab) * gain
        nube = cv2.GaussianBlur(cv2.resize(S, mitad, interpolation=cv2.INTER_AREA), (0, 0), 4.0)
        nube = cv2.resize(nube, (mw, mh), interpolation=cv2.INTER_LINEAR)
        halo = cv2.GaussianBlur(S, (0, 0), 1.3)
        # donde se juntan muchos animales se baja la exposición, para que se sigan viendo las líneas y el color
        v = ((A + 1.6 * cab) * gain * 2.4 + halo * 1.3 + nube * 0.45) / (1 + 1.3 * nube)
        return 1 - np.exp(-v)

    def luz_real(f):
        A, cab = estelas(reales, f, int(estela * 1.6))
        n = reales["pos"].shape[1]; g = min(1.0, (150.0 / n) ** 0.5)
        punto = cv2.GaussianBlur(cab, (0, 0), 1.9 * s_) * 22 * s_ ** 2
        linea = cv2.GaussianBlur(A, (0, 0), 0.8 * s_) * 2.6 * s_
        junto = cv2.resize(cv2.GaussianBlur(cv2.resize(cab, mitad, interpolation=cv2.INTER_AREA), (0, 0), 4.0), (mw, mh))
        return 1 - np.exp(-(punto + linea * g) / (1 + 25 * junto))

    proc = err = None
    if solo_frames is None:
        import tempfile
        err = tempfile.TemporaryFile()
        proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                 "-s", "%dx%d" % (W, H), "-r", str(fps), "-i", "-", "-c:v", "libx264",
                                 "-pix_fmt", "yuv420p", "-crf", str(crf), "-preset", "medium",
                                 "-movflags", "+faststart", salida], stdin=subprocess.PIPE, stderr=err)
    frames = solo_frames if solo_frames is not None else range(total)
    salidas = []
    doy_ant = None
    try:
        for i, f in enumerate(frames):
            L = luz(f)[..., None]
            col = C + (claro - C) * L ** 3
            img = bg_m + (col - bg_m) * (L * ((0.62 if reales["pos"].shape[1] > 300 else 0.45) if reales else 0.94))
            if reales:
                Lr = luz_real(f)[..., None]
                img = img + (COLOR_REAL - img) * (Lr * 0.95)
            img = img * (1 - est_a) + est_c
            out = base.copy()
            out.paste(Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8), "RGB"), (0, 0))
            doy = int((doy0 - 1 + f * paso * 7) % 365) + 1
            if doy != doy_ant:
                rel = capa_reloj(W, H, doy, dir_fuentes); doy_ant = doy
                g = None
                if graf is not None:
                    g = graf.copy()
                    if geo is not None:                    # línea del día
                        x = geo[0] + (geo[1] - geo[0]) * (doy - 1) / 365.0
                        ImageDraw.Draw(g).line([(x, geo[2] - 4 * s_), (x, geo[3])], fill=(255, 255, 255, 235),
                                               width=max(2, int(2 * s_)))
            out.paste(rel, (0, 0), rel)
            if g is not None:
                out.paste(g, (gx, gy), g)
            if proc is not None:
                proc.stdin.write(out.tobytes())
            else:
                salidas.append(out)
            if progreso and (i % 10 == 0):
                progreso((i + 1) / len(frames), "fotograma %d de %d" % (i + 1, len(frames)))
        if proc is None:
            return salidas
        proc.stdin.close()
    except (BrokenPipeError, OSError):
        if proc is None:
            raise                                # ffmpeg se cerró antes de tiempo: el motivo se lee abajo
    except BaseException:                        # detenido por el usuario u otro error: no dejar ffmpeg corriendo
        if proc is not None:
            proc.kill(); proc.wait()
        raise
    cod = proc.wait()
    if cod != 0 or not os.path.exists(salida) or os.path.getsize(salida) == 0:
        err.seek(0); motivo = err.read().decode("utf-8", "replace").strip()[-300:]; err.close()
        raise RuntimeError("ffmpeg no pudo hacer el video: %s" % (motivo or "código %d" % cod))
    err.close()
    return salida


# ==========================================================================
# 6. Foto de iNaturalist y alturas del DEM (Copernicus GLO-90)
# ==========================================================================
LICENCIAS_OK = {"cc0": "CC0", "cc-by": "CC BY", "cc-by-sa": "CC BY-SA", "cc-by-nc": "CC BY-NC",
                "cc-by-nc-sa": "CC BY-NC-SA"}


def foto_inat(cientifico):
    """Foto principal del taxón en iNaturalist, solo si su licencia es abierta.
    Devuelve (imagen PIL, crédito) o (None, None)."""
    import requests
    try:
        j = _get("https://api.inaturalist.org/v1/taxa", {"q": cientifico, "rank": "species", "per_page": 5})
        for t in j.get("results", []):
            if t.get("name", "").lower() != cientifico.lower():
                continue
            fotos = [{"photo": t.get("default_photo") or {}}]
            try:
                fotos += _get("https://api.inaturalist.org/v1/taxa/%d" % t["id"], {})["results"][0].get("taxon_photos", [])
            except Exception:
                pass
            for tp in fotos:
                ph = tp.get("photo") or {}
                lic = (ph.get("license_code") or "").lower()
                if lic in LICENCIAS_OK and ph.get("medium_url"):
                    url = ph.get("original_url") or ph["medium_url"].replace("medium", "large")
                    r = requests.get(url, timeout=60)
                    if r.status_code != 200:
                        r = requests.get(ph["medium_url"], timeout=60)
                    im = Image.open(io.BytesIO(r.content)).convert("RGB")
                    autor = (ph.get("attribution") or "").replace("(c) ", "© ").split(",")[0]
                    return im, "Foto: %s, %s, vía iNaturalist" % (autor, LICENCIAS_OK[lic])
    except Exception as e:
        print("Sin foto de iNaturalist:", e)
    return None, None


def alturas_dem(picos=PICOS, radio_m=1000):
    """Altura de cada pico leída del DEM Copernicus GLO-90 (AWS Open Data, sin clave):
    el valor máximo en un radio de ~1 km alrededor del punto."""
    import rasterio
    from rasterio.windows import from_bounds
    out = {}
    for n, la, lo in picos:
        flat, flon = int(math.floor(la)), int(math.floor(lo))
        tile = "Copernicus_DSM_COG_30_%s%02d_00_%s%03d_00_DEM" % ("N" if flat >= 0 else "S", abs(flat),
                                                                 "E" if flon >= 0 else "W", abs(flon))
        url = "https://copernicus-dem-90m.s3.amazonaws.com/%s/%s.tif" % (tile, tile)
        try:
            with rasterio.open(url) as src:
                d = radio_m / 111320.0
                dlon = d / max(0.2, math.cos(math.radians(la)))
                win = from_bounds(lo - dlon, la - d, lo + dlon, la + d, src.transform)
                a = src.read(1, window=win, boundless=True, fill_value=-9999)
                if (a > -1000).any():
                    out[n] = int(round(float(a[a > -1000].max())))
        except Exception as e:
            print("Sin DEM para", n, e)
    return out


def mp4_a_gif(mp4, gif, ancho=480, fps=12, segundos=None, colores=128):
    """Convierte el MP4 en GIF con paleta propia (ffmpeg). `segundos` acelera el video
    para que el GIF dure eso (un GIF largo pesa mucho). Devuelve el tamaño en MB."""
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                "-of", "default=nw=1:nk=1", mp4], capture_output=True, text=True).stdout or 0)
    vel = (dur / float(segundos)) if (segundos and dur > segundos) else 1.0
    vf = ("setpts=PTS/%.4f,fps=%d,scale=%d:-2:flags=lanczos,split[a][b];"
          "[a]palettegen=max_colors=%d:stats_mode=diff[p];"
          "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle") % (vel, fps, ancho, colores)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp4, "-vf", vf, "-loop", "0", gif], check=True)
    return os.path.getsize(gif) / 1e6


# ==========================================================================
# 7. Todo junto
# ==========================================================================
def preparar(datos, nombre, W=1080, H=1920, n=5000, semana_ini=0, capas=None, dir_fuentes=".", foto=None, foto_credito=None,
             progreso=None, color=None, corregir=True, individuos=True, carpeta="."):
    """`nombre`: clave de ESPECIES. Devuelve todo lo que necesita render_video."""
    prog = progreso or (lambda f, t: None)
    capas = dict(capas or {}); esp = ESPECIES[nombre]; taxon = datos["taxonKey"]
    total = int(datos["n"].sum())
    if total < 300:
        raise ValueError("Solo hay %d avistamientos en el Atlántico norte; prueba otros años." % total)
    enc = encuadre_auto(datos, W, H, marco=esp.get("marco"))
    prog(0.05, "fondo: profundidad del mar"); bg, mar = fondo(enc, carpeta)
    prog(0.15, "rutas por el mar"); red = Mar(mar, enc)
    satelite = esp["individuos"] == "satelite"
    dens = densidades_semanales(datos, enc, mar=mar, corregir=corregir, corte=0.10 if satelite else 0.03)
    tray = trayectorias(dens, red, mar, n=n, semana_ini=semana_ini,
                        progreso=lambda f: prog(0.2 + 0.3 * f, "reparto por semana: %d de 52" % int(f * 52)))
    reales, destinos, leyenda2, resumen = None, [], "", ""
    if individuos:
        cb = lambda f, t: prog(0.55 + 0.2 * f, t)
        if not satelite:
            quien = ballenas_reconocidas(taxon, carpeta, cb)
            reales = rutas_ballenas(quien, enc, red, mar, semana_ini)
            for z, la, lo, f in ZONAS_NORTE:
                k = sum(any(f(q[1], q[2]) for q in b["norte"]) for b in quien)
                if k:
                    destinos.append((z, la, lo, k))
            leyenda2 = ("Blanco: %d ballenas reales, reconocidas por su cola en RD y en el norte. Los avistamientos son reales; "
                        "el camino entre ellos es simulado." % (reales["pos"].shape[1] if reales else 0))
        else:
            todas = tortugas_rastreadas(taxon, carpeta, cb)
            reales = rutas_tortugas(todas, enc, mar, semana_ini)
            pasaron = [q for q in todas if pasa_por_rd(q["puntos"])]; cerca = len(pasaron)
            if reales:
                bg = huella(bg, reales)
                nombres = [q["nombre"] for q in pasaron if q["nombre"].replace(" ", "").isalpha()]
                resumen = ("%s con rastreador %s cerca de RD%s." % ("%d tortugas" % cerca if cerca > 1 else "1 tortuga",
                           "pasaron" if cerca > 1 else "pasó", ", entre ellas " + " y ".join([", ".join(nombres[:-1]), nombres[-1]] if len(nombres) > 1
                                                                                          else nombres) if nombres else "")
                           if cerca else "Ninguna de las tortugas con rastreador publicadas pasó cerca de RD.")
                leyenda2 = "Blanco: %d tortugas reales con rastreador; %s cerca de RD. Algunos trayectos son aproximados (celdas de 1°)." % (
                    len({id(q) for q in reales["quien"]}), "%d pasaron" % cerca if cerca > 1 else "1 pasó" if cerca else "ninguna pasó")
    prog(0.8, "avistamientos en RD")
    por_mes = registros_rd(taxon, *datos["anios"])
    rd = int(por_mes.sum()) if por_mes is not None else 0
    nota = ("Casi todos son de campañas hechas en temporada" if not satelite else
            "Muy pocos para ver una temporada" if rd < 30 else "Pocos: solo orienta" if rd < 100 else "")
    info = {"nombre": nombre, "cientifico": esp["cientifico"], "color": color_rgb(color or esp["color"]), "n_registros": total,
            "por_mes": por_mes, "nota_grafico": nota, "resumen": resumen, "rd": anillos_rd(carpeta), "destinos": destinos,
            "lugares": LUGARES if not satelite else [], "foto": foto, "foto_credito": foto_credito,
            "leyenda": [esp["frase"], leyenda2 or "Solo se muestra el reparto de los avistamientos.",
                        "Color: %s avistamientos%s; no son rutas." % (format(total, ",").replace(",", " "),
                                                                        ", corregidos por esfuerzo" if corregir else "")]}
    fuente2 = "Happywhale" if not satelite else "OBIS-SEAMAP"
    info["creditos"] = ["Datos: GBIF.org y %s, %s–%s, consultados %s; CC0, CC BY y CC BY-NC" % (
        (fuente2,) + tuple(datos["anios"]) + (datos["consultado"],)),
        "Relieve y fondo marino: Terrain Tiles (ETOPO1, GMTED) · Costas: GSHHG · Contorno de RD: Natural Earth · @elisaurysuárez"]
    if capas.get("picos"):
        prog(0.9, "alturas de los picos (DEM Copernicus GLO-90)")
        info["alturas_picos"] = alturas_dem(); info["creditos"][0] += " · Alturas: Copernicus GLO-90"
    capas["dir_fuentes"] = dir_fuentes
    diag = {"version": VERSION, "avistamientos": total, "en_rd": rd, "individuos_reales": reales["pos"].shape[1] if reales else 0,
            "centro": "%.1f, %.1f" % (enc.lat_c, enc.lon_c), "alto_km": int(enc.alto_m / 1000), "diferencia": tray["diferencia"]}
    return {"enc": enc, "bg": bg, "mar": mar, "red": red, "tray": tray, "reales": reales, "estatica": capa_estatica(enc, capas, info),
            "info": info, "color": color or esp["color"], "diag": diag, "grafico": grafico_rd(W, H, info, dir_fuentes)}
