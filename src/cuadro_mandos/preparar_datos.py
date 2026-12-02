"""Prepara los datos del cuadro de mandos a partir de la capa Gold.

Genera en data/gold/cuadro_mandos/ (no se sube a GitHub):
  - provincias.geojson: contorno simplificado de las 52 provincias (IGN, 3rdOrder).
  - municipios_puntuacion.parquet: puntuación PROVISIONAL de 0 a 10 por dimensión de cada
    municipio (la definitiva llega con el índice de la issue #40) + indicadores de la ficha.
  - cpd_existentes.parquet y aeropuertos.parquet: capas opcionales del mapa.
  - metadatos.json: qué indicadores forman cada dimensión y cuáles son estimados.


Uso (desde la raíz del repo): python -m src.cuadro_mandos.preparar_datos
"""
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from src import lago  # noqa: E402
from src.municipios_limites import ETIQUETA_UNIDAD, NS, RUTA_ZIP, puntos  # noqa: E402

SALIDA = RAIZ / "data" / "gold" / "cuadro_mandos"
ARCHIVO_PROVINCIAS = "au_AdministrativeUnit_3rdOrder0.gml"
ARCHIVO_CCAA = "au_AdministrativeUnit_2ndOrder0.gml"
TOLERANCIA_GRADOS = 0.004          # simplificación del contorno (unos 400 m)
AREA_MINIMA_GRADOS2 = 2e-4         # se quitan los islotes de menos de unos 2 km²
ARCHIVO_MUNICIPIOS = "au_AdministrativeUnit_4thOrder0.gml"
TOLERANCIA_MUNICIPIO = 0.001       # municipios: unos 100 m (se ven de cerca)
AREA_MINIMA_MUNICIPIO = 1e-5       # islotes de menos de unos 0,1 km²
RADIO_TIERRA_KM = 6371.0
RADIO_HEXAGONO_M = 7_500           # radio (centro a vértice) de los hexágonos del mapa de España
METROS_POR_GRADO_LAT = 110_540
METROS_POR_GRADO_LON_ECUADOR = 111_320
CAJA_ESPANA = (-18.5, 27.4, 4.6, 44.0)   # lon_min, lat_min, lon_max, lat_max (con Canarias)

# Dimensión -> [(columna, más es mejor)]. Las claves coinciden con pesos_score de config.yaml
INDICADORES = {
    "energia": [("renovable_pct", True), ("autoabastecimiento_pct", True)],
    "agua": [("coste_unitario_eur_m3", False), ("pct_perdidas_reales", False)],
    "clima": [("tm_media", False), ("dias_calor_30", False)],
    "telecomunicaciones": [("n_cpd_50km", True), ("redes_max_50km", True)],
    "suelo_y_riesgos": [("indice_riesgo", False), ("superficie_km2", True)],
    "transporte": [("indice_accesibilidad_aerea", True)],
    "socioeconomico": [("poblacion", True), ("crec_10a_pct", True)],
    "regulatorio_ambiental": [("puntuacion_ambiental", True)],
}
# Solo hay datos para 29 municipios: el resto toma el valor del más cercano con dato
ESTIMADOS = {"clima": ["tm_media", "dias_calor_30"], "suelo_y_riesgos": ["indice_riesgo"]}


# ---------------- Geometría de las provincias ----------------

def simplificar(anillo, tolerancia=TOLERANCIA_GRADOS):
    """Douglas-Peucker (versión iterativa) sobre un anillo cerrado de puntos (lat, lon)."""
    n = len(anillo)
    if n <= 4:
        return anillo
    conservar = np.zeros(n, dtype=bool)
    conservar[[0, -1]] = True
    pila = [(0, n - 1)]
    while pila:
        i, j = pila.pop()
        if j <= i + 1:
            continue
        a, b, tramo = anillo[i], anillo[j], anillo[i + 1:j]
        d = b - a
        norma = np.hypot(*d)
        if norma == 0:
            distancia = np.hypot(*(tramo - a).T)
        else:
            distancia = np.abs(d[0] * (tramo[:, 1] - a[1]) - d[1] * (tramo[:, 0] - a[0])) / norma
        k = int(np.argmax(distancia))
        if distancia[k] > tolerancia:
            conservar[i + 1 + k] = True
            pila += [(i, i + 1 + k), (i + 1 + k, j)]
    return anillo[conservar]


def area_grados2(anillo):
    x, y = anillo[:, 1], anillo[:, 0]
    return abs(np.dot(x[:-1], y[1:]) - np.dot(x[1:], y[:-1])) / 2


def a_geojson(anillo):
    """(lat, lon) -> [[lon, lat], ...] con 4 decimales (unos 10 m)."""
    return np.round(anillo[:, ::-1], 4).tolist()


def poligonos_unidad(unidad, contexto, tolerancia=TOLERANCIA_GRADOS, area_minima=AREA_MINIMA_GRADOS2):
    salida = []
    for poligono in unidad.findall(".//gml:Polygon", NS):
        exterior = puntos(poligono.find("gml:exterior//gml:posList", NS), contexto)
        if area_grados2(exterior) < area_minima:
            continue
        anillos = [simplificar(exterior, tolerancia)]
        for hueco in poligono.findall("gml:interior//gml:posList", NS):
            hueco = puntos(hueco, contexto)
            if area_grados2(hueco) >= area_minima:
                anillos.append(simplificar(hueco, tolerancia))
        salida.append([a_geojson(a) for a in anillos])
    return salida


def geometria_municipios(codigos_validos):
    """Contorno simplificado (unos 100 m) de cada municipio: una fila por trozo (exclaves e islas aparte).
    Sirve para dibujar la provincia elegida en 3D con la forma real de sus municipios."""
    filas = []
    for unidad in recorrer_unidades(ARCHIVO_MUNICIPIOS):
        codigo_ine = (unidad.findtext("au:nationalCode", namespaces=NS) or "")[-5:]
        if codigo_ine not in codigos_validos:          # condominios y territorios no tienen código INE
            continue
        for poligono in poligonos_unidad(unidad, f"municipio {codigo_ine}", TOLERANCIA_MUNICIPIO, AREA_MINIMA_MUNICIPIO):
            filas.append({"codigo_ine": codigo_ine, "codigo_provincia": codigo_ine[:2], "contorno": poligono})
    return pd.DataFrame(filas)


def recorrer_unidades(archivo):
    with zipfile.ZipFile(RAIZ / RUTA_ZIP) as z, z.open(archivo) as gml:
        raiz = None
        for evento, elemento in ET.iterparse(gml, events=("start", "end")):
            raiz = elemento if raiz is None else raiz
            if evento == "end" and elemento.tag == ETIQUETA_UNIDAD:
                yield elemento
                raiz.clear()


def nombres_ccaa():
    return {u.findtext("au:nationalCode", namespaces=NS)[2:4]: u.findtext(".//gn:text", namespaces=NS)
            for u in recorrer_unidades(ARCHIVO_CCAA)}


def geometria_provincias(provincias_validas, ccaa):
    features, filas = [], []
    for unidad in recorrer_unidades(ARCHIVO_PROVINCIAS):
        codigo = unidad.findtext("au:nationalCode", namespaces=NS)
        cod_prov, cod_ccaa = codigo[4:6], codigo[2:4]
        if cod_prov not in provincias_validas:
            continue
        nombre = unidad.findtext(".//gn:text", namespaces=NS)
        propiedades = {"codigo_provincia": cod_prov, "provincia": nombre,
                       "codigo_ccaa": cod_ccaa, "ccaa": ccaa.get(cod_ccaa)}
        features.append({"type": "Feature", "id": cod_prov, "properties": propiedades,
                         "geometry": {"type": "MultiPolygon",
                                      "coordinates": poligonos_unidad(unidad, f"provincia {codigo}")}})
        filas.append(propiedades)
    return {"type": "FeatureCollection", "features": features}, pd.DataFrame(filas)


# ---------------- Puntuación provisional ----------------

# ---------------- Rejilla de hexágonos ----------------

def distancia_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * RADIO_TIERRA_KM * np.arcsin(np.sqrt(a))


def rellenar_con_cercano(municipios, origen, columna):
    """Valor, municipio de origen y distancia del municipio más cercano que tiene `columna`."""
    con_dato = origen.dropna(subset=[columna])
    d = distancia_km(municipios["latitud"].to_numpy()[:, None], municipios["longitud"].to_numpy()[:, None],
                     con_dato["latitud"].to_numpy()[None, :], con_dato["longitud"].to_numpy()[None, :])
    cercano = d.argmin(axis=1)
    return (con_dato[columna].to_numpy()[cercano], con_dato["municipio"].to_numpy()[cercano],
            d[np.arange(len(d)), cercano])


def tabla_base():
    tabla = lago.leer("tabla_integrada")
    extra = {
        "aeropuertos_municipios": ["aeropuerto_nombre", "aeropuerto_km", "indice_accesibilidad_aerea"],
        "cpd_municipios": ["cpd_mas_cercano", "dist_cpd_km", "n_cpd_50km", "redes_max_50km"],
        "espacios_protegidos_municipios": ["espacio_mas_cercano", "dist_min_km", "puntuacion_ambiental",
                                           "centro_dentro_espacio"],
        "socioeconomico_municipios": ["renta_persona"],
        "proyeccion_poblacion_municipios": ["crec_10a_pct"],
        "agua_suministro_municipios": ["pct_perdidas_reales"],
    }
    for nombre, columnas in extra.items():
        tabla = tabla.merge(lago.leer(nombre, columnas=["codigo_ine", *columnas]), on="codigo_ine", how="left")
    return tabla


def anadir_estimados(tabla):
    coordenadas = tabla[["codigo_ine", "municipio", "latitud", "longitud"]]
    fuentes = {"clima": lago.leer("clima"), "suelo_y_riesgos": lago.leer("riesgos_municipios")}
    nuevas = {}
    for dimension, columnas in ESTIMADOS.items():
        origen = fuentes[dimension].drop(columns="municipio").merge(coordenadas, on="codigo_ine")
        for columna in columnas:
            valor, municipio, km = rellenar_con_cercano(tabla, origen, columna)
            nuevas[columna] = valor
            if columna == columnas[0]:
                nuevas[f"estimado_{dimension}"] = km > 0.5
                nuevas[f"fuente_{dimension}"] = [f"{m} ({k:.0f} km)" for m, k in zip(municipio, km)]
    return tabla.assign(**nuevas)


def puntuar(tabla):
    dimensiones = {}
    for dimension, indicadores in INDICADORES.items():
        notas = [tabla[c].rank(pct=True, ascending=mas_es_mejor) * 10 for c, mas_es_mejor in indicadores]
        dimensiones[f"dim_{dimension}"] = pd.concat(notas, axis=1).mean(axis=1).fillna(5).round(2)
    apto = ~tabla["centro_dentro_espacio"].fillna(False).astype(bool)
    motivo = np.where(apto, None, "El centro del municipio está dentro de un espacio protegido (Red Natura 2000)")
    return tabla.assign(**dimensiones, apto=apto, motivo_descarte=motivo)


def metadatos():
    return {
        "generado": date.today().isoformat(),
        "aviso": "Puntuación provisional: percentil de cada indicador entre los 8.132 municipios (0-10). "
                 "La definitiva llega con el índice de la issue #40.",
        "dimensiones": {d: [{"columna": c, "mas_es_mejor": m, "estimado": c in sum(ESTIMADOS.values(), [])}
                            for c, m in ind] for d, ind in INDICADORES.items()},
        "notas": {
            "energia": "Renovables y autoabastecimiento son datos por comunidad autónoma (REE).",
            "clima": "Solo hay estación para 29 municipios: el resto usa la más cercana (dato estimado).",
            "suelo_y_riesgos": "El índice de riesgo solo existe para 29 municipios (dato estimado).",
            "telecomunicaciones": "Ecosistema de CPD y redes a menos de 50 km (PeeringDB + OSM).",
            "precio_luz": "El precio medio de la luz es el mismo en toda España (mercado mayorista).",
        },
    }


def main():
    SALIDA.mkdir(parents=True, exist_ok=True)
    tabla = puntuar(anadir_estimados(tabla_base()))
    print("Leyendo provincias y comunidades del IGN ...")
    geojson, provincias = geometria_provincias(set(tabla["codigo_provincia"]), nombres_ccaa())
    tabla = tabla.merge(provincias, on="codigo_provincia", how="left")
    (SALIDA / "provincias.geojson").write_text(json.dumps(geojson, ensure_ascii=False), encoding="utf-8")
    tabla.to_parquet(SALIDA / "municipios_puntuacion.parquet", index=False)
    lago.leer("cpd_existentes").to_parquet(SALIDA / "cpd_existentes.parquet", index=False)
    lago.leer("aeropuertos").to_parquet(SALIDA / "aeropuertos.parquet", index=False)
    (SALIDA / "metadatos.json").write_text(json.dumps(metadatos(), ensure_ascii=False, indent=2), encoding="utf-8")
    print("Leyendo los contornos de los municipios (tarda un poco) ...")
    geometria_municipios(set(tabla["codigo_ine"])).to_parquet(SALIDA / "municipios_geometria.parquet", index=False)
    mb = (SALIDA / "provincias.geojson").stat().st_size / 1e6
    print(f"{len(geojson['features'])} provincias ({mb:.1f} MB), {len(tabla)} municipios "
          f"({(~tabla['apto']).sum()} descartados) -> {SALIDA}")


if __name__ == "__main__":
    main()
