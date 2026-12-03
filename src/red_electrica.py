"""Nudos de la red eléctrica de transporte y su relación con los municipios (issue #71).

Junta tres fuentes de data/raw/energia/:
- REE, «Capacidad de acceso de demanda por nudo» (xlsx publicado el 03/11/2026): un nudo
  de la red de transporte por fila, con su comunidad autónoma, pero SIN coordenadas.
- REE, umbrales WSCR por nudo (xlsx): umbral nodal y zonal del criterio de potencia de
  cortocircuito.
- OpenStreetMap, subestaciones de 220 y 400 kV (csv): CON coordenadas, pero sin el código
  de REE.

Pasos:
1. Leer la ficha de REE: tiene 4 filas de cabecera (bloque, subbloque, columna y E/P), que
   se unen en una «ruta» por columna para elegir cada columna por su significado y no por
   su posición.
2. Emparejar cada nudo de REE con una subestación de OSM por nombre y tensión. Cada nudo
   lleva su estado: exacto, aproximado, ambiguo o sin pareja. Solo los emparejados
   (exacto o aproximado) tienen coordenadas.
3. Para cada municipio, distancia en línea recta (fórmula del semiverseno) al nudo
   emparejado más cercano y al más cercano con capacidad publicada.

Importante: estar cerca de un nudo con capacidad publicada NO garantiza el suministro. La
capacidad de acceso es la que REE publica en una fecha; conectar un CPD exige pedir acceso
y conexión, y la capacidad puede estar ya pedida por otros. Por eso la columna
`evaluacion_conexion` nunca dice «suministro garantizado».

Uso desde la raíz del proyecto:
    python -m src.red_electrica
    python -m pytest tests/test_red_electrica.py

Fuentes, columnas y unidades: docs/fuentes.md. Comprobaciones: docs/evidencias/P22.md.
"""
import re
import sys
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import pandas as pd

try:                                    # python -m src.red_electrica
    from src.territorio import PROVINCIAS
except ImportError:                     # python src/red_electrica.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from src.territorio import PROVINCIAS

# ---------------- Configuración ----------------
CARPETA_ENTRADA = "data/raw/energia/"
RUTA_REE = CARPETA_ENTRADA + "ree_capacidad_acceso_demanda_nudos_2026_11_03.xlsx"
RUTA_WSCR = CARPETA_ENTRADA + "ree_umbrales_wscr_nudos.xlsx"
RUTA_OSM = CARPETA_ENTRADA + "osm_subestaciones_220_400kv_espana.csv"
RUTA_MUNICIPIOS = "data/processed/municipios.csv"      # codigo_ine, municipio, latitud, longitud

RUTA_SALIDA_NUDOS = "data/processed/red_electrica_nudos.csv"
RUTA_SALIDA_MUNICIPIOS = "data/processed/red_electrica_municipios.csv"

HOJA_FICHA = "Ficha Capacidades"
HOJA_ZONAS = "Zonas"
FILAS_CABECERA = 4                     # bloque / subbloque / columna / E-P

RADIO_TIERRA_KM = 6371.0               # radio medio de la Tierra
SIMILITUD_MINIMA = 0.87                # emparejamiento aproximado de nombres (0 a 1)
MISMO_SITIO_KM = 1.0                   # varios polígonos de OSM a menos de esto = misma subestación
EMPATE_KM = 0.001                      # distancias que difieren menos de 1 m se tratan como empate

# Tipos de OSM que no son subestaciones de la red de transporte o distribución
TIPOS_OSM_EXCLUIDOS = {"generation", "traction", "industrial"}

# REE escribe las comunidades de otra forma; se pasan a los nombres del INE (territorio.py)
NOMBRES_CCAA_REE = {
    "Andalucía": "Andalucía",
    "Aragón": "Aragón",
    "Principado de Asturias": "Asturias, Principado de",
    "Islas Baleares": "Balears, Illes",
    "Canarias": "Canarias",
    "Cantabria": "Cantabria",
    "Castilla-La Mancha": "Castilla - La Mancha",
    "Castilla y León": "Castilla y León",
    "Cataluña": "Cataluña",
    "Comunidad Valenciana": "Comunitat Valenciana",
    "Extremadura": "Extremadura",
    "Galicia": "Galicia",
    "Comunidad de Madrid": "Madrid, Comunidad de",
    "Región de Murcia": "Murcia, Región de",
    "Comunidad Foral de Navarra": "Navarra, Comunidad Foral de",
    "País Vasco": "País Vasco",
    "La Rioja": "Rioja, La",
    "Ceuta": "Ceuta",
    "Melilla": "Melilla",
}

# Columnas que se usan de la ficha de REE. Cada una se busca por su ruta de cabecera
# (bloque, subbloque, ...); basta con que cada nivel EMPIECE por el texto indicado.
# Siglas de REE: RdT = red de transporte, RdD = red de distribución,
# CEP = con electrónica de potencia, CH / SH = con / sin cumplimiento de hueco de tensión,
# MPE / MGES = módulos de almacenamiento, «valor de referencia» = capacidad acordada con
# la distribuidora para el consumo en la RdD.
_DISP_RDT = "CAPACIDAD DE ACCESO DISPONIBLE PARA SOLICITUDES CRITERIO GENERAL RDT"
_DISP_RDD = "CAPACIDAD DE ACCESO DISPONIBLE PARA SOLICITUDES CRITERIO GENERAL RDD"
_DENTRO_REF = "DEMANDA SE PUEDE ATENDER CON VALOR DE REFERENCIA"
_FUERA_REF = "DEMANDA NO SE PUEDE ATENDER CON VALOR DE REFERENCIA"
_LIMITANTE_RDT = "CRITERIO LIMITANTE RDT"

COLUMNAS_TEXTO = {
    "nudo": ("NOMBRE Y TENSIÓN DEL NUDO",),
    "codigo_subestacion": ("CÓDIGO DE SUBESTACIÓN",),
    "ccaa_ree": ("COMUNIDAD AUTÓNOMA",),
    "limitante_rdt_demanda_cep_ch": (_LIMITANTE_RDT, "DEMANDA", "CEP", "CH"),
    "limitante_rdt_demanda_no_cep": (_LIMITANTE_RDT, "DEMANDA", "NO CEP"),
    "motivo_no_otorgable_rdt": ("CAPACIDAD DE ACCESO NO OTORGABLE EN RDD",
                                "MOTIVO CAPACIDAD NO OTORGABLE EN RDT"),
    "nudo_concurso": ("NUDO DE CONCURSO",),
}
COLUMNAS_MW = {
    # Demanda, red de transporte (conexión directa a 220 o 400 kV)
    "disp_rdt_demanda_cep_ch_mw": (_DISP_RDT, "DEMANDA", "CEP", "CH"),
    "disp_rdt_demanda_cep_sh_mw": (_DISP_RDT, "DEMANDA", "CEP", "SH"),
    "disp_rdt_demanda_no_cep_mw": (_DISP_RDT, "DEMANDA", "NO CEP"),
    # Almacenamiento, red de transporte (se guarda aparte: NO es demanda)
    "disp_rdt_almacenamiento_mpe_mw": (_DISP_RDT, "ALMACENAMIENTO", "CEP (MPE)"),
    "disp_rdt_almacenamiento_mges_mw": (_DISP_RDT, "ALMACENAMIENTO", "NO CEP (MGES)"),
    # Demanda, red de distribución (a través de la distribuidora)
    "disp_rdd_demanda_dentro_ref_cep_ch_mw": (_DISP_RDD, _DENTRO_REF, "CEP CONECTADO", "CH"),
    "disp_rdd_demanda_dentro_ref_no_cep_mw": (_DISP_RDD, _DENTRO_REF, "NO CEP"),
    "disp_rdd_demanda_fuera_ref_cep_ch_mw": (_DISP_RDD, _FUERA_REF, "CEP CONECTADO", "CH"),
    "disp_rdd_demanda_fuera_ref_no_cep_mw": (_DISP_RDD, _FUERA_REF, "NO CEP"),
    # Peticiones de demanda en la RdT todavía sin resolver
    "en_curso_rdt_demanda_mw": ("SITUACIÓN NUDO CAPACIDAD DE ACCESO EN CURSO",
                                "CAPACIDAD DE ACCESO SOLICITADA EN CURSO Y PENDIENTE RESOLVER DEMANDA RDT"),
}
COLUMNAS_DEMANDA_RDT = ["disp_rdt_demanda_cep_ch_mw", "disp_rdt_demanda_cep_sh_mw",
                        "disp_rdt_demanda_no_cep_mw"]

ESTADOS_CON_COORDENADAS = {"exacto", "aproximado"}

# Sistemas eléctricos separados: un municipio solo se compara con nudos de su sistema
# (Baleares, Canarias, Ceuta y Melilla no se conectan por tierra con la península)
SISTEMAS_NO_PENINSULARES = {"Balears, Illes": "Baleares", "Canarias": "Canarias",
                            "Ceuta": "Ceuta", "Melilla": "Melilla"}


def sistema_electrico(ccaa):
    """'Peninsular', 'Baleares', 'Canarias', 'Ceuta' o 'Melilla' (vacío si no se sabe)."""
    if pd.isna(ccaa):
        return None
    return SISTEMAS_NO_PENINSULARES.get(ccaa, "Peninsular")


# ---------------- Utilidades ----------------
def normalizar_texto(texto):
    """Mayúsculas y espacios simples, para comparar cabeceras."""
    if pd.isna(texto):
        return ""
    return re.sub(r"\s+", " ", str(texto)).strip().upper()


PALABRAS_VACIAS = {
    "SUBESTACION", "SUBESTACIO", "ELECTRICA", "ESTACION", "TRANSFORMADORA", "CENTRAL",
    "SET", "SE", "ST", "REE", "KV", "DE", "DEL", "LA", "LAS", "LOS", "EL", "L", "D",
    "DA", "DO", "DOS", "DAS", "I", "Y",
}


def clave_nombre(nombre):
    """Nombre reducido para comparar REE con OSM: sin tildes, sin paréntesis, sin
    números y sin palabras como «Subestación» o «de».
    Ej.: 'Subestación de Majadahonda' -> 'MAJADAHONDA'; 'BEGUES (BEGUES B)' -> 'BEGUES'."""
    if pd.isna(nombre):
        return ""
    texto = unicodedata.normalize("NFKD", str(nombre)).encode("ascii", "ignore").decode()
    texto = re.sub(r"\(.*?\)", " ", texto.upper())
    palabras = re.sub(r"[^A-Z ]", " ", texto).split()
    return " ".join(p for p in palabras if p not in PALABRAS_VACIAS)


def distancia_km(lat1, lon1, lat2, lon2):
    """Distancia en línea recta sobre la esfera (fórmula del semiverseno, «haversine»).
    Acepta números o arrays de numpy (se combinan por difusión)."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return 2 * RADIO_TIERRA_KM * np.arcsin(np.sqrt(a))


def ccaa_por_codigo(codigos):
    """Comunidad autónoma (nombre INE) de cada código de municipio de 5 cifras."""
    return pd.Series(codigos).astype(str).str[:2].map(
        lambda c: PROVINCIAS.get(c, (None, None))[1])


# ---------------- 1. Ficha de capacidad de REE ----------------
def rutas_cabecera(cabecera):
    """Une las filas de cabecera en una ruta por columna.

    Las celdas combinadas de Excel solo tienen texto en la primera columna, así que cada
    nivel se arrastra hacia la derecha hasta que aparece un texto nuevo en ese nivel o en
    uno superior (que reinicia los inferiores)."""
    rutas, actual = [], [None] * len(cabecera)
    for j in range(cabecera.shape[1]):
        for i in range(len(cabecera)):
            valor = normalizar_texto(cabecera.iat[i, j])
            if valor:
                actual[i] = valor
                actual[i + 1:] = [None] * (len(cabecera) - i - 1)
        rutas.append(tuple(v for v in actual if v))
    return rutas


def buscar_columna(rutas, claves, nombre):
    """Posición de la única columna cuya ruta encaja con `claves` (mismo número de
    niveles y cada nivel empieza por la clave). Si no hay una sola, error claro."""
    claves = tuple(normalizar_texto(c) for c in claves)
    encontradas = [j for j, ruta in enumerate(rutas)
                   if len(ruta) == len(claves)
                   and all(r.startswith(c) for r, c in zip(ruta, claves))]
    if len(encontradas) != 1:
        raise ValueError(f"Columna '{nombre}': se esperaba 1 columna con la cabecera "
                         f"{' | '.join(claves)} y hay {len(encontradas)}. "
                         "¿Ha cambiado el formato del archivo de REE?")
    return encontradas[0]


def detectar_unidad(textos_ficha, textos_otras_hojas=()):
    """Unidad de las capacidades. Se busca «MW» primero en la cabecera de la ficha y
    después en las otras hojas del libro. Devuelve (unidad, dónde se ha encontrado).
    Si no aparece en ningún sitio, error: no se supone la unidad."""
    def tiene_mw(textos):
        return any(re.search(r"\bMW\b", normalizar_texto(t)) for t in textos)

    if tiene_mw(textos_ficha):
        return "MW", "cabecera de la ficha"
    if tiene_mw(textos_otras_hojas):
        print("Aviso: la ficha de REE no indica la unidad; se toma «MW» de la hoja "
              f"'{HOJA_ZONAS}' del mismo libro.")
        return "MW", f"hoja '{HOJA_ZONAS}' (la ficha no la indica)"
    raise ValueError("No se encuentra la unidad de la capacidad de acceso (MW) en el "
                     "archivo de REE. Revisa el archivo antes de usar los valores.")


def fecha_de_ruta(ruta):
    """Fecha de publicación a partir del nombre del archivo (..._AAAA_MM_DD.xlsx)."""
    encontrada = re.search(r"(\d{4})_(\d{2})_(\d{2})", Path(ruta).name)
    if not encontrada:
        raise ValueError(f"El nombre de {ruta} no lleva la fecha (_AAAA_MM_DD): indícala "
                         "con el argumento `fecha`.")
    return "-".join(encontrada.groups())


def estado_capacidad(valor):
    """Distingue 0 MW (REE publica que no hay capacidad) de vacío (no se sabe)."""
    if pd.isna(valor):
        return "desconocida"
    return "sin capacidad (0 MW)" if valor == 0 else "con capacidad"


def procesar_ficha(crudo, fecha, unidad, origen_unidad):
    """Tabla limpia de nudos a partir de la hoja tal cual (sin cabecera de pandas)."""
    cabecera = crudo.iloc[:FILAS_CABECERA]
    datos = crudo.iloc[FILAS_CABECERA:].reset_index(drop=True)
    rutas = rutas_cabecera(cabecera)

    nudos = pd.DataFrame()
    for nombre, claves in {**COLUMNAS_TEXTO, **COLUMNAS_MW}.items():
        nudos[nombre] = datos.iloc[:, buscar_columna(rutas, claves, nombre)].values
    nudos = nudos.dropna(subset=["nudo"])
    nudos["nudo"] = nudos["nudo"].astype(str).str.strip()

    # "ABADES 400" -> nombre "ABADES" y tensión 400 kV
    partes = nudos["nudo"].str.extract(r"^(?P<nombre_base>.*\S)\s+(?P<tension_kv>\d+)$")
    sin_tension = partes["tension_kv"].isna()
    if sin_tension.any():
        print(f"Aviso: {sin_tension.sum()} nudos sin tensión en el nombre: "
              f"{nudos.loc[sin_tension, 'nudo'].tolist()[:5]}")
    nudos.insert(1, "nombre_base", partes["nombre_base"])
    nudos.insert(2, "tension_kv", pd.to_numeric(partes["tension_kv"]).astype("Int64"))
    nudos["codigo_subestacion"] = pd.to_numeric(nudos["codigo_subestacion"],
                                                errors="coerce").astype("Int64")

    # Comunidad: nombre de REE y nombre del INE (para cruzar con municipios)
    nudos["ccaa_ree"] = nudos["ccaa_ree"].astype(str).str.strip()
    nudos.insert(nudos.columns.get_loc("ccaa_ree") + 1, "ccaa",
                 nudos["ccaa_ree"].map(NOMBRES_CCAA_REE))
    sin_ccaa = nudos["ccaa"].isna()
    if sin_ccaa.any():
        print(f"Aviso: comunidades de REE sin traducir: {sorted(set(nudos.loc[sin_ccaa, 'ccaa_ree']))}")

    for col in COLUMNAS_MW:            # vacío = desconocido (NO se rellena con 0)
        nudos[col] = pd.to_numeric(nudos[col], errors="coerce")
    nudos["nudo_concurso"] = nudos["nudo_concurso"].map(
        lambda v: normalizar_texto(v) == "SI")
    for col in ["limitante_rdt_demanda_cep_ch", "limitante_rdt_demanda_no_cep",
                "motivo_no_otorgable_rdt"]:
        nudos[col] = nudos[col].where(nudos[col].isna(), nudos[col].astype(str).str.strip())

    # Indicador resumen: la mayor capacidad de demanda en la RdT entre los tres tipos de
    # instalación (CEP CH, CEP SH, no CEP). Vacío solo si los tres son desconocidos.
    nudos["disp_rdt_demanda_max_mw"] = nudos[COLUMNAS_DEMANDA_RDT].max(axis=1, skipna=True)
    nudos["estado_capacidad_rdt"] = nudos["disp_rdt_demanda_max_mw"].map(estado_capacidad)
    nudos["unidad_capacidad"] = unidad
    nudos["origen_unidad"] = origen_unidad
    nudos["fecha_publicacion"] = fecha
    return nudos.reset_index(drop=True)


def leer_capacidad_ree(ruta=RUTA_REE, fecha=None):
    """Lee el libro de REE, comprueba la unidad y devuelve la tabla de nudos."""
    libro = pd.ExcelFile(ruta)
    crudo = pd.read_excel(libro, HOJA_FICHA, header=None)
    otras = []
    if HOJA_ZONAS in libro.sheet_names:
        otras = pd.read_excel(libro, HOJA_ZONAS, header=None, nrows=10).stack().tolist()
    unidad, origen = detectar_unidad(crudo.iloc[:FILAS_CABECERA].stack().tolist(), otras)
    return procesar_ficha(crudo, fecha or fecha_de_ruta(ruta), unidad, origen)


def anadir_umbrales_wscr(nudos, ruta=RUTA_WSCR):
    """Umbral WSCR nodal y zonal de cada nudo (adimensional), por nombre y tensión."""
    wscr = pd.read_excel(ruta)
    wscr.columns = ["nombre_wscr", "tension_kv", "umbral_wscr_nodal", "umbral_wscr_zonal"]
    wscr["clave"] = wscr["nombre_wscr"].map(clave_nombre)
    wscr["tension_kv"] = pd.to_numeric(wscr["tension_kv"], errors="coerce").astype("Int64")
    wscr = wscr.drop_duplicates(subset=["clave", "tension_kv"])
    nudos = nudos.assign(clave=nudos["nombre_base"].map(clave_nombre))
    res = nudos.merge(wscr[["clave", "tension_kv", "umbral_wscr_nodal", "umbral_wscr_zonal"]],
                      on=["clave", "tension_kv"], how="left").drop(columns="clave")
    sin = res["umbral_wscr_nodal"].isna().sum()
    if sin:
        print(f"Aviso: {sin} nudos sin umbral WSCR (el nombre no coincide en los dos archivos)")
    return res


# ---------------- 2. Subestaciones de OSM y emparejamiento ----------------
def tensiones_kv(texto):
    """'400000;220000' (voltios) -> {400, 220} (kV)."""
    valores = set()
    for parte in str(texto).split(";"):
        try:
            valores.add(int(round(float(parte) / 1000)))
        except ValueError:
            pass
    return valores


def leer_subestaciones_osm(ruta=RUTA_OSM, municipios=None):
    """Subestaciones de OSM con nombre, tensiones en kV y comunidad.

    La comunidad se toma del municipio cuyas coordenadas están más cerca (aproximado en
    las fronteras: solo se usa para deshacer empates de nombre)."""
    osm = pd.read_csv(ruta, encoding="utf-8-sig")
    osm["tensiones_kv"] = osm["voltaje_v"].map(tensiones_kv)
    osm["clave"] = osm["nombre"].map(clave_nombre)
    osm["candidata"] = (~osm["tipo"].isin(TIPOS_OSM_EXCLUIDOS)) & (osm["clave"] != "")
    if municipios is not None:
        cerca = municipio_mas_cercano(osm["latitud"].to_numpy(), osm["longitud"].to_numpy(),
                                      municipios)
        osm["ccaa"] = ccaa_por_codigo(cerca).values
    else:
        osm["ccaa"] = None
    return osm


def municipio_mas_cercano(lat, lon, municipios):
    """Código INE del municipio más cercano a cada punto."""
    d = distancia_km(lat[:, None], lon[:, None],
                     municipios["latitud"].to_numpy()[None, :],
                     municipios["longitud"].to_numpy()[None, :])
    return municipios["codigo_ine"].to_numpy()[d.argmin(axis=1)]


def _mismo_sitio(candidatas):
    """True si todas las candidatas están a menos de MISMO_SITIO_KM entre sí."""
    lat, lon = candidatas["latitud"].to_numpy(), candidatas["longitud"].to_numpy()
    d = distancia_km(lat[:, None], lon[:, None], lat[None, :], lon[None, :])
    return d.max() <= MISMO_SITIO_KM


def _elegir(candidatas, ccaa):
    """Entre varias candidatas: primero las de la misma comunidad; si quedan varias y
    están en el mismo sitio, la de menor osm_id. Devuelve (fila o None, nota)."""
    if len(candidatas) > 1 and ccaa is not None:
        misma = candidatas[candidatas["ccaa"] == ccaa]
        if len(misma) >= 1:
            candidatas = misma
    if len(candidatas) == 1:
        return candidatas.iloc[0], ""
    if _mismo_sitio(candidatas):
        return (candidatas.sort_values("osm_id").iloc[0],
                f"{len(candidatas)} elementos de OSM a menos de {MISMO_SITIO_KM:g} km")
    return None, "candidatas de OSM: " + ";".join(map(str, candidatas["osm_id"]))


def emparejar_nudo(nudo, osm):
    """Busca la subestación de OSM de un nudo de REE.

    - exacto:      mismo nombre reducido y OSM incluye la tensión del nudo.
    - aproximado:  en la misma comunidad, mismo nombre pero OSM no recoge la tensión
                   del nudo, o nombre parecido (similitud >= SIMILITUD_MINIMA) con la
                   tensión del nudo.
    - ambiguo:     varias candidatas en sitios distintos, o una sola de otra comunidad.
    - sin pareja:  ninguna candidata.
    Devuelve un diccionario con el estado, la subestación elegida y una nota."""
    vacio = {"osm_id": None, "nombre_osm": None, "latitud": np.nan, "longitud": np.nan}
    clave, tension = clave_nombre(nudo["nombre_base"]), nudo["tension_kv"]
    ccaa = nudo.get("ccaa") if pd.notna(nudo.get("ccaa")) else None
    if not clave:
        return {**vacio, "estado_emparejamiento": "sin pareja", "similitud": np.nan,
                "nota_emparejamiento": "nudo sin nombre"}
    pool = osm[osm["candidata"] & osm["tensiones_kv"].map(lambda t: tension in t)]

    exactas = pool[pool["clave"] == clave]
    if len(exactas):
        elegida, nota = _elegir(exactas, ccaa)
        if (elegida is not None and len(exactas) == 1 and ccaa
                and pd.notna(elegida["ccaa"]) and elegida["ccaa"] != ccaa):
            elegida, nota = None, f"única candidata en otra comunidad ({elegida['ccaa']})"
        if elegida is None:
            return {**vacio, "estado_emparejamiento": "ambiguo", "similitud": 1.0,
                    "nota_emparejamiento": nota}
        return {"osm_id": elegida["osm_id"], "nombre_osm": elegida["nombre"],
                "latitud": elegida["latitud"], "longitud": elegida["longitud"],
                "estado_emparejamiento": "exacto", "similitud": 1.0,
                "nota_emparejamiento": nota}

    # Aproximado (solo dentro de la misma comunidad, para no casar nombres lejanos):
    # a) mismo nombre, pero OSM no recoge la tensión del nudo (etiquetas incompletas);
    # b) nombre parecido y con la tensión del nudo.
    if ccaa:
        sin_tension = osm[osm["candidata"] & (osm["clave"] == clave) & (osm["ccaa"] == ccaa)]
        if len(sin_tension):
            elegida, nota = _elegir(sin_tension, ccaa)
            if elegida is None:
                return {**vacio, "estado_emparejamiento": "ambiguo", "similitud": 1.0,
                        "nota_emparejamiento": nota}
            return {"osm_id": elegida["osm_id"], "nombre_osm": elegida["nombre"],
                    "latitud": elegida["latitud"], "longitud": elegida["longitud"],
                    "estado_emparejamiento": "aproximado", "similitud": 1.0,
                    "nota_emparejamiento": f"mismo nombre, pero OSM no recoge {tension} kV "
                                           f"({elegida['voltaje_v']})"}
    misma = pool[pool["ccaa"] == ccaa] if ccaa else pool.iloc[0:0]
    if len(misma):
        misma = misma.assign(similitud=misma["clave"].map(
            lambda c: SequenceMatcher(None, clave, c).ratio()))
        mejores = misma[misma["similitud"] >= SIMILITUD_MINIMA]
        if len(mejores):
            mejores = mejores[mejores["similitud"] == mejores["similitud"].max()]
            elegida, nota = _elegir(mejores, ccaa)
            s = round(float(mejores["similitud"].max()), 3)
            if elegida is None:
                return {**vacio, "estado_emparejamiento": "ambiguo", "similitud": s,
                        "nota_emparejamiento": nota}
            return {"osm_id": elegida["osm_id"], "nombre_osm": elegida["nombre"],
                    "latitud": elegida["latitud"], "longitud": elegida["longitud"],
                    "estado_emparejamiento": "aproximado", "similitud": s,
                    "nota_emparejamiento": nota}
    return {**vacio, "estado_emparejamiento": "sin pareja", "similitud": np.nan,
            "nota_emparejamiento": "ninguna subestación de OSM con ese nombre y tensión"}


def emparejar_nudos(nudos, osm):
    """Añade a cada nudo su subestación de OSM, sus coordenadas y el estado."""
    pares = pd.DataFrame([emparejar_nudo(fila, osm) for _, fila in nudos.iterrows()],
                         index=nudos.index)
    return pd.concat([nudos, pares], axis=1)


# ---------------- 3. Indicadores por municipio ----------------
def _ordenar_empates(candidatos):
    """Orden fijo entre nudos igual de cerca (p. ej. 400 y 220 kV de la misma
    subestación): primero mayor tensión, después nombre del nudo."""
    return candidatos.sort_values(["tension_kv", "nudo"], ascending=[False, True])


def nudo_mas_cercano(dist, nudos, mascara=None):
    """Para cada municipio (fila de `dist`), el nudo más cercano entre los permitidos
    por `mascara` (matriz municipios × nudos o vector de nudos). Devuelve una tabla con
    el índice del nudo, la distancia y los empatados."""
    if mascara is not None:
        dist = np.where(mascara if np.ndim(mascara) == 2 else mascara[None, :], dist, np.inf)
    minimo = dist.min(axis=1)
    filas = []
    for i, d_min in enumerate(minimo):
        if not np.isfinite(d_min):
            filas.append({"indice": None, "distancia_km": np.nan, "empatados": ""})
            continue
        cerca = np.flatnonzero(dist[i] <= d_min + EMPATE_KM)
        orden = _ordenar_empates(nudos.iloc[cerca])
        filas.append({"indice": orden.index[0], "distancia_km": round(float(d_min), 2),
                      "empatados": ";".join(orden["nudo"]) if len(orden) > 1 else ""})
    return pd.DataFrame(filas)


def evaluacion_conexion(estado):
    """Texto de evaluación. Nunca afirma que el suministro esté garantizado."""
    return {
        "con capacidad": "capacidad publicada en el nudo más cercano (orientativa; "
                         "no garantiza el acceso ni la conexión)",
        "sin capacidad (0 MW)": "el nudo más cercano no tiene capacidad publicada (0 MW)",
        "desconocida": "capacidad del nudo más cercano desconocida",
    }.get(estado, "sin nudo de REE localizado")


def indicadores_municipios(municipios, nudos, osm=None):
    """Una fila por municipio con la distancia a los nudos de REE emparejados.

    Columnas (distancias en km, en línea recta desde las coordenadas del municipio):
    - sistema_electrico: peninsular, Baleares, Canarias, Ceuta o Melilla. Solo se buscan
      nudos del mismo sistema;
    - nudo_cercano, ..._km, tensión, código, estado de emparejamiento, capacidad de
      demanda en la RdT (MW), estado de la capacidad, fecha y nudos empatados;
    - nudo_con_capacidad_cercano: el más cercano con capacidad publicada > 0 MW;
    - subestacion_osm_cercana: la subestación de OSM (220-400 kV) más cercana, esté o no
      emparejada con REE;
    - evaluacion_conexion: lectura prudente del resultado."""
    ubicados = nudos[nudos["estado_emparejamiento"].isin(ESTADOS_CON_COORDENADAS)]
    ubicados = ubicados.dropna(subset=["latitud", "longitud"])
    res = municipios[["codigo_ine", "municipio"]].copy().reset_index(drop=True)
    if ubicados.empty:
        raise ValueError("Ningún nudo de REE tiene coordenadas: revisa el emparejamiento.")

    lat_m = municipios["latitud"].to_numpy(dtype=float)[:, None]
    lon_m = municipios["longitud"].to_numpy(dtype=float)[:, None]
    dist = distancia_km(lat_m, lon_m, ubicados["latitud"].to_numpy(dtype=float)[None, :],
                        ubicados["longitud"].to_numpy(dtype=float)[None, :])

    # Solo nudos del mismo sistema eléctrico que el municipio
    sistema_muni = ccaa_por_codigo(municipios["codigo_ine"]).map(sistema_electrico).to_numpy()
    sistema_nudo = ubicados["ccaa"].map(sistema_electrico).to_numpy()
    mismo_sistema = sistema_muni[:, None] == sistema_nudo[None, :]
    res["sistema_electrico"] = sistema_muni

    cercano = nudo_mas_cercano(dist, ubicados, mismo_sistema)
    datos = ubicados.reindex(cercano["indice"]).reset_index(drop=True)
    res["nudo_cercano"] = datos["nudo"]
    res["nudo_cercano_km"] = cercano["distancia_km"]
    res["nudo_cercano_tension_kv"] = datos["tension_kv"]
    res["nudo_cercano_codigo_subestacion"] = datos["codigo_subestacion"]
    res["nudo_cercano_ccaa"] = datos["ccaa"]
    res["nudo_cercano_emparejamiento"] = datos["estado_emparejamiento"]
    res["nudo_cercano_disp_rdt_demanda_mw"] = datos["disp_rdt_demanda_max_mw"]
    res["nudo_cercano_estado_capacidad"] = datos["estado_capacidad_rdt"]
    res["nudo_cercano_empatados"] = cercano["empatados"]

    con_capacidad = (ubicados["disp_rdt_demanda_max_mw"] > 0).to_numpy()
    cap = nudo_mas_cercano(dist, ubicados, mismo_sistema & con_capacidad[None, :])
    hay = cap["indice"].notna()
    datos_cap = ubicados.reindex(cap["indice"]).reset_index(drop=True)
    res["nudo_con_capacidad_cercano"] = datos_cap["nudo"].where(hay)
    res["nudo_con_capacidad_km"] = cap["distancia_km"]
    res["nudo_con_capacidad_disp_rdt_demanda_mw"] = datos_cap["disp_rdt_demanda_max_mw"].where(hay)

    if osm is not None:
        sub = osm[~osm["tipo"].isin(TIPOS_OSM_EXCLUIDOS)].reset_index(drop=True)
        d_osm = distancia_km(lat_m, lon_m, sub["latitud"].to_numpy()[None, :],
                             sub["longitud"].to_numpy()[None, :])
        j = d_osm.argmin(axis=1)
        res["subestacion_osm_cercana"] = sub["nombre"].to_numpy()[j]
        res["subestacion_osm_id"] = sub["osm_id"].to_numpy()[j]
        res["subestacion_osm_km"] = d_osm.min(axis=1).round(2)

    res["evaluacion_conexion"] = res["nudo_cercano_estado_capacidad"].map(evaluacion_conexion)
    res["unidad_capacidad"] = nudos["unidad_capacidad"].iloc[0]
    res["fecha_capacidad"] = nudos["fecha_publicacion"].iloc[0]
    return res


def resumen(nudos):
    """Recuento por estado de emparejamiento y de capacidad (para la evidencia P22)."""
    print("\nEmparejamiento REE - OSM:")
    print(nudos["estado_emparejamiento"].value_counts().to_string())
    print("\nCapacidad de demanda en la RdT:")
    print(nudos["estado_capacidad_rdt"].value_counts().to_string())


if __name__ == "__main__":
    municipios = pd.read_csv(RUTA_MUNICIPIOS, dtype={"codigo_ine": str}, encoding="utf-8-sig")
    municipios["codigo_ine"] = municipios["codigo_ine"].str.zfill(5)

    nudos = anadir_umbrales_wscr(leer_capacidad_ree(RUTA_REE), RUTA_WSCR)
    osm = leer_subestaciones_osm(RUTA_OSM, municipios)
    nudos = emparejar_nudos(nudos, osm)
    nudos.to_csv(RUTA_SALIDA_NUDOS, index=False, encoding="utf-8-sig")
    resumen(nudos)

    tabla = indicadores_municipios(municipios, nudos, osm)
    tabla.to_csv(RUTA_SALIDA_MUNICIPIOS, index=False, encoding="utf-8-sig")
    print(f"\nGuardado: {RUTA_SALIDA_NUDOS} ({len(nudos)} nudos)")
    print(f"Guardado: {RUTA_SALIDA_MUNICIPIOS} ({len(tabla)} municipios)")
