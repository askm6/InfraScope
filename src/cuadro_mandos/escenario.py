"""El escenario a la vista y su exportación (issue #64).

Cada pantalla enseña arriba la misma tira con lo que se está mirando: de dónde salen los datos, la inversión,
los años, la refrigeración, la prioridad, la métrica y los filtros. Cada descarga en CSV lleva delante esos
mismos parámetros, la unidad de cada columna y la versión de los datos y de los modelos, así que un CSV
siempre se corresponde con lo que se veía al descargarlo.

El CSV se lee con pandas saltando la cabecera: pd.read_csv(archivo, comment="#").
"""
import hashlib
import subprocess
from datetime import datetime
from enum import Enum
from html import escape

import streamlit as st

from src.cuadro_mandos import componentes as ui
from src.cuadro_mandos import modelos_reales
from src.cuadro_mandos.datos import Fuente, c


class Vista(Enum):
    """Qué tabla se exporta (y su nombre de archivo)."""
    RANKING = ("ranking de provincias", "ranking_provincias")
    MUNICIPIOS = ("todos los municipios del escenario", "municipios_escenario")
    COMPARACION = ("comparación de municipios", "comparacion_municipios")

    def __init__(self, descripcion, archivo):
        self.descripcion, self.archivo = descripcion, archivo


DIMENSIONES = [d.columna for d in c.Dimension]
COLUMNAS = {
    Vista.RANKING: ["posicion", "codigo_provincia", "provincia", "ccaa", "nota", "semaforo", "codigo_ine_recomendado",
                    "municipio_recomendado", "latitud", "longitud", "coste_operativo_meur", *c.COLUMNAS_RENTABILIDAD,
                    "n_aptos", *c.COLUMNAS_CALIDAD],
    Vista.MUNICIPIOS: ["ranking", "codigo_ine", "municipio", "codigo_provincia", "provincia", "ccaa", "latitud",
                       "longitud", "apto", "motivo_descarte", "nota", "semaforo", *DIMENSIONES, "potencia_mw",
                       "energia_gwh_anual", "agua_m3_anual", "coste_energia_meur", "coste_agua_meur",
                       "coste_operativo_meur", *c.COLUMNAS_RENTABILIDAD, "probabilidad_cpd", *c.COLUMNAS_CALIDAD,
                       "estimado_clima", "fuente_clima", "estimado_suelo_y_riesgos", "fuente_suelo_y_riesgos"],
}
COLUMNAS[Vista.COMPARACION] = COLUMNAS[Vista.MUNICIPIOS]

# Unidad (o qué es) de cada columna que se exporta: va en la cabecera del CSV
UNIDADES = {
    "posicion": "puesto en el ranking (1 = el mejor)",
    "ranking": "puesto del municipio entre los 8.132 de España (1 = el mejor)",
    "nota": "nota de viabilidad (vista previa: de 0 a 10; real: de 1 a 10)",
    "semaforo": "tramo de la nota: VERDE de 7 a 10, NARANJA de 5 a 7, ROJO menos de 5",
    "latitud": "grados (WGS84); punto de referencia del municipio, no una parcela",
    "longitud": "grados (WGS84); punto de referencia del municipio, no una parcela",
    "dim_*": "nota de cada dimensión, de 0 a 10",
    "apto": "False: el punto de referencia cae en un espacio protegido (motivo_descarte)",
    "potencia_mw": "MW de potencia TI que se pueden construir con la inversión",
    "energia_gwh_anual": "GWh al año (TI + refrigeración)",
    "agua_m3_anual": "m³ al año",
    "coste_energia_meur": "M€ en los años del proyecto",
    "coste_agua_meur": "M€ en los años del proyecto",
    "coste_operativo_meur": "M€ de luz y agua en los años del proyecto",
    "van_meur": "M€ de hoy (valor actual neto a la tasa de config.yaml)",
    "tir_pct": "% al año (vacío: no tiene sentido con esos flujos)",
    "anios_recuperacion": "años (vacío: no se recupera en los años del proyecto)",
    "probabilidad_cpd": "de 0 a 1: cuánto se parece a los municipios que ya tienen CPD",
    "n_aptos": "municipios aptos de la provincia",
    "datos_suficientes": "False: a una dimensión crítica le faltan todos los datos y la nota no es fiable",
    "cobertura_pct": "% de indicadores con dato (propio o estimado)",
    "dimensiones_sin_datos": "dimensiones sin ningún dato (cuentan como un 5)",
    "datos_estimados": "dimensiones con el dato de otro municipio, y de cuál",
    "estimado_clima": "True: el clima es el del municipio con estación más cercano (fuente_clima)",
    "estimado_suelo_y_riesgos": "True: el riesgo es el del municipio con dato más cercano (fuente_suelo_y_riesgos)",
}

CSS = """<style>
.escenario { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin: 0 0 10px; }
.escenario .cejilla { margin-right: 4px; }
.escenario .pieza { display: inline-flex; align-items: center; gap: 5px; padding: 3px 10px 3px 8px; border-radius: 999px;
  background: var(--campo); box-shadow: inset 0 0 0 1px var(--borde); font-size: 0.74rem; color: var(--suave); white-space: nowrap; }
.escenario .pieza b { color: var(--texto); font-weight: 600; }
.escenario .pieza.aviso-escenario { background: color-mix(in srgb, var(--oro) 16%, transparent);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--oro) 55%, transparent); color: var(--texto); white-space: normal; }
</style>"""


# ---------------- Lo que se ha elegido ----------------

def prioridad_texto(proyecto):
    """El perfil de prioridad, y si sus pesos se han tocado a mano."""
    prioridad = c.Prioridad[proyecto.prioridad]
    a_mano = any(abs(proyecto.pesos_dict[d] - p) > 1e-3 for d, p in c.normalizar_pesos(prioridad.pesos).items())
    return prioridad.etiqueta + (" · ajustada a mano" if a_mano else "")


def parametros(proyecto, metrica=None, filtros=None):
    """[(clave, valor)] del escenario: lo mismo en la tira de cada pantalla y en la cabecera del CSV."""
    r = proyecto.refrigeracion
    real = proyecto.fuente is Fuente.REAL
    pares = [("datos", f"{proyecto.fuente.etiqueta} ({'modelos del proyecto' if real else 'nota y costes provisionales'})"),
             ("inversion_meur", f"{proyecto.inversion_meur:g}"), ("anios", str(proyecto.anios)),
             ("refrigeracion", f"{r.etiqueta} (PUE {r.pue:g} y {r.wue_l_kwh:g} L de agua por kWh"
                               f"{', ajustados al clima de cada municipio' if real else ''})"),
             ("prioridad", prioridad_texto(proyecto)),
             ("pesos", "; ".join(f"{d.clave}={p:.3f}" for d, p in proyecto.pesos_dict.items()))]
    if metrica:
        pares.append(("metrica", metrica))
    pares += [(f"filtro_{clave}", valor) for clave, valor in (filtros or {}).items()]
    if proyecto.aviso:
        pares.append(("aviso", proyecto.aviso))
    return pares


def tira(proyecto, metrica=None, filtros=None):
    """HTML de la tira del escenario, para poner arriba de cada pantalla (su estilo, escenario.CSS, va aparte:
    ver componentes.estilos)."""
    real = proyecto.fuente is Fuente.REAL
    piezas = [("model_training" if real else "visibility", "Datos", proyecto.fuente.etiqueta),
              ("payments", "", f"{ui.numero(proyecto.inversion_meur, 0)} M€"),
              ("event", "", f"{proyecto.anios} años"),
              ("ac_unit", "", proyecto.refrigeracion.etiqueta.split(" (")[0]),
              ("balance", "Prioridad", prioridad_texto(proyecto).replace(" (pesos del proyecto)", ""))]
    if metrica:
        piezas.append(("sort", "Ordenado por", metrica))
    piezas += [("filter_alt", nombre.capitalize(), valor) for nombre, valor in (filtros or {}).items()]
    html = "".join(f"<span class='pieza'>{ui.icono(icono, 14)}{escape(etiqueta)} <b>{escape(valor)}</b></span>"
                   for icono, etiqueta, valor in piezas)
    if proyecto.aviso:
        html += f"<span class='pieza aviso-escenario'>{ui.icono('warning', 14)}{escape(proyecto.aviso)}</span>"
    return f"<div class='escenario'><span class='cejilla'>Escenario</span>{html}</div>"


# ---------------- Versiones de los datos y de los modelos ----------------

@st.cache_data(show_spinner=False)
def _huella(ruta, modificado):
    """12 primeros caracteres del sha256 del archivo (`modificado` solo sirve para la caché)."""
    return hashlib.sha256(ruta.read_bytes()).hexdigest()[:12]


def huella(ruta):
    return _huella(ruta, ruta.stat().st_mtime) if ruta.exists() else "no existe"


@st.cache_data(show_spinner=False, ttl=60)
def version_app():
    """Commit del código y si hay cambios sin guardar en git (o «sin git»)."""
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=c.RAIZ, capture_output=True,
                                text=True, timeout=5, check=True).stdout.strip()
        cambios = subprocess.run(["git", "status", "--porcelain", "--", "src", "config"], cwd=c.RAIZ,
                                 capture_output=True, text=True, timeout=5, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "sin git"
    return f"git {commit}" + (" con cambios sin commit en src/ o config/" if cambios else "")


@st.cache_data(show_spinner=False)
def _corte_precio(modificado):
    """Último mes con datos del precio de la luz en la previsión («?» si no está esa serie). `modificado` (la fecha
    del archivo) solo sirve para la caché: así no se relee el parquet en cada clic."""
    corte = modelos_reales.previsiones_completas().query("serie == 'precio_luz'")["corte"]
    return str(corte.iloc[0]) if len(corte) else "?"


@st.cache_data(show_spinner=False)
def _candidato_clasificador(modificado):
    return modelos_reales.evaluacion_clasificador().get("candidato", "?")


def _version_previsiones(proyecto):
    ruta = modelos_reales.PREVISIONES_PARQUET
    if not ruta.exists():
        return modelos_reales.precio_luz_texto(proyecto.anios)
    return (f"src/previsiones_pol.py, datos hasta {_corte_precio(ruta.stat().st_mtime)} (previsiones_pol.parquet "
            f"sha256 {huella(ruta)}); {modelos_reales.precio_luz_texto(proyecto.anios)}")


def _version_clasificador():
    ruta = modelos_reales.CLASIFICADOR_JSON
    if not ruta.exists():
        return "sin clasificador (python -m src.modelos_pol)"
    return (f"src/modelos_pol.py, {_candidato_clasificador(ruta.stat().st_mtime)} "
            f"(clasificador_pol.json sha256 {huella(ruta)})")


def versiones(proyecto):
    """[(clave, valor)]: con qué datos, modelos y código se ha calculado el escenario."""
    meta = c.cargar_metadatos()
    pares = [("version_datos", f"data/gold/cuadro_mandos generado el {meta.get('generado', '?')} "
                               f"(municipios_puntuacion.parquet sha256 {huella(c.DATOS / 'municipios_puntuacion.parquet')})"),
             ("version_app", version_app()), ("version_config", f"config/config.yaml sha256 {huella(c.CONFIG)}")]
    if proyecto.fuente is Fuente.PREVIA:
        return pares + [("version_nota", "provisional de la vista previa (contrato.calcular_nota)"),
                        ("version_costes", "estimación provisional (contrato.estimar_costes)")]
    return pares + [("version_nota", "src/scoring.py (#56)"),
                    ("version_consumos_y_rentabilidad", "src/simulador_pol.py (#61 y #62), supuestos de config.yaml"),
                    ("version_precio_luz", _version_previsiones(proyecto)),
                    ("version_clasificador", _version_clasificador())]


# ---------------- CSV ----------------

def _unidad(columna):
    return UNIDADES.get("dim_*" if columna.startswith("dim_") else columna)


def _preparar(tabla, proyecto, vista, metrica, filtros):
    """(título, resto de la cabecera, columnas): las líneas «# clave: valor» (escenario, versiones y unidades) y
    qué columnas van. La hora de exportación no va aquí: se pone al generar el archivo (_juntar)."""
    columnas = [col for col in COLUMNAS[vista] if col in tabla.columns]
    lineas = [*(f"{clave}: {valor}" for clave, valor in parametros(proyecto, metrica, filtros)),
              *(f"{clave}: {valor}" for clave, valor in versiones(proyecto)),
              "unidades:", *(f"  {col}: {_unidad(col)}" for col in columnas if _unidad(col))]
    return (f"InfraScope · {vista.descripcion} ({len(tabla)} filas)", "".join(f"# {linea}\n" for linea in lineas),
            columnas)


def _juntar(titulo, cabecera, tabla, columnas):
    return (f"# {titulo}\n# exportado: {datetime.now():%Y-%m-%d %H:%M}\n{cabecera}"
            + tabla[columnas].to_csv(index=False)).encode("utf-8-sig")


def csv(tabla, proyecto, vista, metrica=None, filtros=None):
    """CSV (bytes, UTF-8 con BOM para Excel): la cabecera del escenario y debajo la tabla de la vista, con las
    mismas filas y en el mismo orden que en pantalla."""
    titulo, cabecera, columnas = _preparar(tabla, proyecto, vista, metrica, filtros)
    return _juntar(titulo, cabecera, tabla, columnas)


def boton_csv(tabla, proyecto, vista, metrica=None, filtros=None, etiqueta="Descargar CSV", clave=None):
    """Botón de descarga del CSV de la vista. El escenario se apunta ya (lo que se ve ahora) y la tabla y la hora,
    al pulsar: el de los 8.132 municipios pesa varios MB y no se rehace en cada clic de la página."""
    titulo, cabecera, columnas = _preparar(tabla, proyecto, vista, metrica, filtros)
    st.download_button(etiqueta, lambda: _juntar(titulo, cabecera, tabla, columnas),
                       file_name=f"infrascope_{vista.archivo}_{datetime.now():%Y%m%d}.csv", mime="text/csv",
                       icon=":material/download:", width="stretch", key=clave or f"csv_{vista.archivo}")
