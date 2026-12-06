"""Cuenca hidrográfica de cada municipio: data/processed/cuencas_municipios.csv.

Fuente: «Demarcaciones hidrográficas» (ámbito terrestre), capa oficial del Ministerio para la
Transición Ecológica y el Reto Demográfico, licencia CC BY 4.0.
© Ministerio para la Transición Ecológica y el Reto Demográfico.
Se descarga a mano de https://gis.miteco.gob.es/descargas/app/DescargaFichero?f=demarcaciones_a_terrestres.zip
(la página pide pasar un captcha) y se extrae en data/raw/agua/demarcaciones_hidrograficas/.

Cada municipio se asigna a la demarcación con la que MÁS se solapa en área: se cruzan los contornos de
data/gold/cuadro_mandos/municipios_geometria.parquet (latitud/longitud, ETRS89) con la capa, ambos
reproyectados a ETRS89 / UTM 30N (EPSG:25830) para medir áreas en metros. Un municipio con varios
trozos (exclaves, islas) suma el área de todos.

Después se enlaza la demarcación con la cuenca de los datos de embalses (data/processed/cuencas_semanal.csv).
Canarias, Baleares, Ceuta y Melilla no tienen datos de embalses: su cuenca queda vacía. Tampoco se asigna
«Cuencas Internas del País Vasco»: la capa oficial no la trae como demarcación (sus municipios caen en
Cantábrico Oriental), así que esa cuenca de los datos de embalses no se usa.

Columnas: codigo_ine (texto de 5 cifras), cod_demarcacion, demarcacion, cuenca (vacía si la demarcación no
tiene datos de embalses) y porcentaje_solape (% del municipio que cae dentro de esa demarcación).
La usa el cuadro de mandos para enseñar los embalses de la cuenca de cada municipio.

Uso: python -m src.cuencas_municipios
"""
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

# ---------------- Configuración ----------------
RAIZ = Path(__file__).resolve().parent.parent
RUTA_DEMARCACIONES = RAIZ / "data/raw/agua/demarcaciones_hidrograficas"     # carpeta con el .shp
RUTA_GEOMETRIA = RAIZ / "data/gold/cuadro_mandos/municipios_geometria.parquet"
RUTA_SALIDA = RAIZ / "data/processed/cuencas_municipios.csv"
RUTA_CUENCAS = RAIZ / "data/processed/cuencas_semanal.csv"
CRS_CONTORNOS = "EPSG:4258"        # ETRS89 en latitud/longitud (el de los límites del IGN)
CRS_AREAS = "EPSG:25830"           # ETRS89 / UTM 30N, en metros
FUENTE = "© Ministerio para la Transición Ecológica y el Reto Demográfico (Demarcaciones hidrográficas, CC BY 4.0)"

# Demarcación de la capa (sin tildes, tal cual NOM_DEMAR) -> cuenca de los datos de embalses.
# Las demarcaciones que no salen aquí (Canarias, Baleares, Ceuta y Melilla) no tienen datos de embalses.
CUENCA_DE_DEMARCACION = {
    "CUENCAS INTERNAS DE CATALUÑA": "Cuencas Internas de Cataluña",
    "MIÑO-SIL": "Miño - Sil",
    "GALICIA-COSTA": "Galicia Costa",
    "CANTABRICO ORIENTAL": "Cantábrico Oriental",
    "CANTABRICO OCCIDENTAL": "Cantábrico Occidental",
    "DUERO": "Duero",
    "TAJO": "Tajo",
    "GUADIANA": "Guadiana",
    "GUADALQUIVIR": "Guadalquivir",
    "CUENCAS MEDITERRANEAS ANDALUZAS": "Cuenca Mediterránea Andaluza",
    "GUADALETE Y BARBATE": "Guadalete-Barbate",
    "TINTO, ODIEL Y PIEDRAS": "Tinto, Odiel y Piedras",
    "SEGURA": "Segura",
    "JUCAR": "Júcar",
    "EBRO": "Ebro",
}


def _sin_tildes(texto):
    """Pasa a mayúsculas y quita las tildes (conserva la Ñ), para comparar nombres de la capa."""
    texto = texto.upper().replace("Ñ", "\0")
    texto = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    return texto.replace("\0", "Ñ").strip()


def cargar_demarcaciones(carpeta=RUTA_DEMARCACIONES):
    """Lee la capa de demarcaciones (el .shp de la carpeta) reproyectada a EPSG:25830.
    Devuelve un GeoDataFrame con cod_demarcacion, demarcacion y geometry."""
    import geopandas as gpd
    archivos = sorted(Path(carpeta).glob("*.shp"))
    if not archivos:
        raise FileNotFoundError(f"No hay ningún .shp en {carpeta}. Descarga la capa de demarcaciones "
                                "hidrográficas del MITECO (ver la cabecera de este módulo).")
    capa = gpd.read_file(archivos[0])
    capa = capa.rename(columns={"COD_DEMAR": "cod_demarcacion", "NOM_DEMAR": "demarcacion"})
    capa["demarcacion"] = capa["demarcacion"].map(lambda t: " ".join(str(t).split()))
    return capa[["cod_demarcacion", "demarcacion", "geometry"]].to_crs(CRS_AREAS)


def cargar_municipios(ruta=RUTA_GEOMETRIA):
    """Lee los contornos de los municipios (una fila por trozo) como GeoDataFrame en EPSG:25830.
    El contorno de cada fila es una lista de anillos de puntos [longitud, latitud]; el primero es el exterior
    y los demás son huecos."""
    import geopandas as gpd
    from shapely.geometry import Polygon
    datos = pd.read_parquet(ruta, columns=["codigo_ine", "contorno"])
    poligonos = []
    for anillos in datos["contorno"]:
        anillos = [np.array([list(p) for p in anillo], dtype=float) for anillo in anillos]
        poligono = Polygon(anillos[0], anillos[1:])
        poligonos.append(poligono if poligono.is_valid else poligono.buffer(0))
    trozos = gpd.GeoDataFrame({"codigo_ine": datos["codigo_ine"].astype(str).str.zfill(5)},
                              geometry=poligonos, crs=CRS_CONTORNOS)
    return trozos.to_crs(CRS_AREAS)


def asignar_demarcacion(municipios, demarcaciones):
    """Para cada municipio, la demarcación con la que más área comparte.
    Devuelve codigo_ine, cod_demarcacion, demarcacion y porcentaje_solape (% del área del municipio que cae
    dentro de esa demarcación). Un municipio sin solape con ninguna demarcación no sale en la tabla."""
    import geopandas as gpd
    import shapely
    area_municipio = municipios.assign(area=municipios.geometry.area).groupby("codigo_ine")["area"].sum()
    # Parejas trozo-demarcación que se tocan. Si el trozo cae entero dentro de la demarcación, su solape es su
    # área; solo los que cruzan una frontera se cortan de verdad (así el cruce tarda segundos, no minutos).
    parejas = gpd.sjoin(municipios, demarcaciones, how="inner", predicate="intersects")
    trozos = municipios.geometry.loc[parejas.index].to_numpy()
    zonas = demarcaciones.geometry.loc[parejas["index_right"]].to_numpy()
    shapely.prepare(zonas)
    dentro = shapely.contains(zonas, trozos)
    parejas["area"] = shapely.area(trozos)
    cruzan = ~dentro
    parejas.loc[cruzan, "area"] = shapely.area(shapely.intersection(trozos[cruzan], zonas[cruzan]))
    por_demarcacion = (parejas.groupby(["codigo_ine", "cod_demarcacion", "demarcacion"], as_index=False)["area"].sum()
                       .sort_values(["codigo_ine", "area", "cod_demarcacion"], ascending=[True, False, True]))
    mayor = por_demarcacion.drop_duplicates("codigo_ine").copy()
    mayor["porcentaje_solape"] = (mayor["area"] / mayor["codigo_ine"].map(area_municipio) * 100).round(2)
    return mayor.drop(columns="area").reset_index(drop=True)


def cuenca_de_embalses(demarcacion, cuencas_con_datos=None):
    """Nombre de la cuenca de los datos de embalses que corresponde a una demarcación, o '' si no tiene.
    Si se pasa `cuencas_con_datos` (los nombres de cuencas_semanal.csv), solo vale una cuenca de esa lista."""
    cuenca = CUENCA_DE_DEMARCACION.get(_sin_tildes(str(demarcacion)), "")
    if cuencas_con_datos is not None and cuenca not in set(cuencas_con_datos):
        return ""
    return cuenca


def construir(carpeta_demarcaciones=RUTA_DEMARCACIONES, ruta_geometria=RUTA_GEOMETRIA, ruta_cuencas=RUTA_CUENCAS):
    """Tabla con la demarcación y la cuenca de embalses de cada municipio (una fila por municipio)."""
    tabla = asignar_demarcacion(cargar_municipios(ruta_geometria), cargar_demarcaciones(carpeta_demarcaciones))
    con_datos = pd.read_csv(ruta_cuencas, encoding="utf-8-sig", usecols=["cuenca"])["cuenca"].unique()
    tabla["cuenca"] = tabla["demarcacion"].map(lambda d: cuenca_de_embalses(d, con_datos))
    return tabla[["codigo_ine", "cod_demarcacion", "demarcacion", "cuenca", "porcentaje_solape"]]


def cargar_cuencas_municipios(ruta=RUTA_SALIDA):
    """Lee cuencas_municipios.csv con codigo_ine como texto de 5 cifras y la cuenca vacía como ''.
    Si el archivo no existe devuelve una tabla vacía (la ficha dirá «sin datos de embalses»)."""
    columnas = ["codigo_ine", "cod_demarcacion", "demarcacion", "cuenca", "porcentaje_solape"]
    ruta = Path(ruta)
    if not ruta.exists():
        return pd.DataFrame(columns=columnas)
    tabla = pd.read_csv(ruta, dtype={"codigo_ine": str, "cod_demarcacion": str}, keep_default_na=False)
    tabla["codigo_ine"] = tabla["codigo_ine"].str.zfill(5)
    tabla["porcentaje_solape"] = pd.to_numeric(tabla["porcentaje_solape"], errors="coerce")
    return tabla


if __name__ == "__main__":
    resultado = construir()
    RUTA_SALIDA.parent.mkdir(parents=True, exist_ok=True)
    resultado.to_csv(RUTA_SALIDA, index=False, encoding="utf-8")
    print(f"{len(resultado)} municipios con demarcación -> {RUTA_SALIDA}")
    print(f"Sin cuenca de embalses: {(resultado['cuenca'] == '').sum()}")
    print(FUENTE)
