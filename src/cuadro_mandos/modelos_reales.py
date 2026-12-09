"""Enganche de los modelos del proyecto: el modo «Real» del cuadro de mandos.

La app tiene dos fuentes de datos (botón «Vista previa / Real» de la barra de arriba):

- Vista previa: lo de ahora. Nota y costes provisionales calculados en el prototipo con los datos limpios
  (contrato.calcular_nota y contrato.estimar_costes; ver AVISO_PROVISIONAL y AVISO_COSTES).
- Real: lo que den los modelos. Cada función de abajo es el sitio donde se conecta uno. Mientras lleve
  @pendiente, la app sabe que falta y lo enseña, en vez de inventarse datos.

Para conectar un modelo: quitar @pendiente de su función y hacer que devuelva lo que dice su docstring.
En cuanto estén los dos necesarios (índice y consumos), el mapa, las tarjetas y el ranking salen con los
datos reales sin tocar nada más: municipios() devuelve la misma tabla que la vista previa (mismas
columnas). El test test_al_conectar_los_modelos_el_modo_real_da_las_mismas_tablas comprueba ese contrato.
"""
import functools
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from src.cuadro_mandos import contrato as c


@dataclass(frozen=True)
class Modelo:
    nombre: str
    issue: str
    da: str               # qué aporta a la app, en una frase
    necesario: bool       # sin él no hay mapa (la nota y el coste de cada sitio)


INDICE = Modelo("Índice de viabilidad", "#56", "la nota de 0 a 10 de cada municipio", True)
CLASIFICADOR = Modelo("Clasificador con los CPD que ya existen", "#59", "cuánto se parece cada sitio a los CPD reales", False)
CONSUMOS = Modelo("Energía, agua e impacto del CPD", "#61", "la luz, el agua y lo que cuestan en cada sitio", True)
SIMULADOR = Modelo("Simulador económico", "#62", "el coste total, el VAN, la TIR y los años para recuperar la inversión", False)
PREVISIONES = Modelo("Previsiones a 10 años", "#60", "la demanda eléctrica, el precio de la luz y los embalses", False)
MODELOS = (INDICE, CLASIFICADOR, CONSUMOS, SIMULADOR, PREVISIONES)

# Las columnas que tiene que dar el modelo de consumos (las mismas que contrato.estimar_costes)
COLUMNAS_CONSUMOS = ("potencia_mw", "energia_gwh_anual", "agua_m3_anual", "coste_energia_meur", "coste_agua_meur",
                     "coste_operativo_meur")
COLUMNAS_ECONOMIA = ("van_meur", "tir_pct", "anios_recuperacion")


class ModeloNoConectado(Exception):
    """Se ha llamado a la función de un modelo que aún no está conectado."""


class ModelosPendientes(Exception):
    """El modo Real aún no puede dar el mapa: falta conectar algún modelo necesario."""

    def __init__(self, pendientes):
        self.pendientes = tuple(pendientes)
        super().__init__("Faltan por conectar: " + ", ".join(f"{m.nombre} ({m.issue})" for m in self.pendientes))


def pendiente(modelo):
    """Marca la función de un modelo que aún no está conectado: al llamarla, avisa en vez de inventar datos."""
    def marcar(funcion):
        @functools.wraps(funcion)
        def sin_conectar(*args, **kwargs):
            raise ModeloNoConectado(f"{modelo.nombre} ({modelo.issue}) aún no está conectado")
        sin_conectar.modelo_pendiente = modelo
        return sin_conectar
    return marcar


# ---------------- Aquí se conecta cada modelo ----------------
# Conectados los de Pol (sin subir: el grupo elegirá qué versión se queda). Para cambiar de versión, basta
# con que cada función llame a otro módulo y devuelva lo mismo.

GOLD = Path(__file__).resolve().parents[2] / "data" / "gold"
PREVISIONES_PARQUET = GOLD / "previsiones_pol.parquet"
METRICAS_PREVISIONES_PARQUET = GOLD / "previsiones_pol_metricas.parquet"
HISTORIA_PREVISIONES_PARQUET = GOLD / "previsiones_pol_historia.parquet"
PROBABILIDAD_PARQUET = GOLD / "probabilidad_cpd_pol.parquet"
CLASIFICADOR_JSON = GOLD.parent / "modelos" / "clasificador_pol.json"


def _refrigeracion(proyecto):
    return proyecto.refrigeracion.name.lower()          # AIRE -> «aire», como en config.yaml


def _precios_anuales():
    """Precio medio previsto de la luz (€/MWh) de cada año completo de la previsión (pd.Series año -> precio)."""
    from src import previsiones_pol
    previstas = pd.read_parquet(PREVISIONES_PARQUET)
    meses = previstas[previstas["serie"] == "precio_luz"].groupby("anio").size()
    return previsiones_pol.precio_anual(previstas).loc[meses[meses == 12].index]     # solo años completos


def _precios_luz(anios):
    """Precio previsto de la luz (€/MWh) de cada uno de los `anios` años completos siguientes. Sin
    previsiones (python -m src.previsiones_pol), el precio de referencia de config.yaml. Si la previsión
    tiene menos años completos (con 30 años de proyecto le falta uno), los que faltan repiten el ÚLTIMO año
    previsto, que es lo mismo que hace el modelo al extrapolar (repite el perfil de su último año), y
    precio_luz_texto lo dice."""
    from src import simulador_pol
    if not PREVISIONES_PARQUET.exists():
        return np.full(anios, simulador_pol.economia()["precio_luz_defecto_eur_mwh"])
    anual = _precios_anuales().to_numpy(float)
    if len(anual) >= anios:
        return anual[:anios]
    return np.concatenate([anual, np.full(anios - len(anual), anual[-1])])


def precio_luz_texto(anios):
    """De dónde sale el precio de la luz del simulador, en una frase (para la ficha, el ranking y el CSV)."""
    from src import simulador_pol
    if not PREVISIONES_PARQUET.exists():
        precio = simulador_pol.economia()["precio_luz_defecto_eur_mwh"]
        return (f"con el precio fijo de la luz de config.yaml ({precio:g} €/MWh), porque no hay previsiones "
                "(python -m src.previsiones_pol)")
    anual = _precios_anuales()
    ultimo = anual.index[min(anios, len(anual)) - 1]                   # el último año previsto que se usa
    texto = f"con la previsión del precio de la luz año a año ({anual.index[0]}-{ultimo})"
    if len(anual) < anios:
        faltan = anios - len(anual)
        texto += (f"; {'el último año repite' if faltan == 1 else f'los {faltan} últimos años repiten'} el precio "
                  f"de {anual.index[-1]}, porque la previsión no llega a {anios} años completos")
    return texto


def nota_viabilidad(municipios, pesos):
    """Nota de 1 a 10 de cada municipio (src/scoring.py, #56): pd.Series con el mismo índice que
    `municipios`. `pesos` es {Dimension: peso}, lo que elige el usuario en «¿Qué es lo más importante?»."""
    from src import scoring
    resultado = scoring.puntuar(municipios, {d.clave: p for d, p in pesos.items()})
    return pd.Series(resultado["nota"].to_numpy(), index=municipios.index)


def probabilidad_cpd(municipios):
    """De 0 a 1, cuánto se parece cada sitio a los CPD que ya existen (src/modelos_pol.py, #59)."""
    if not PROBABILIDAD_PARQUET.exists():
        raise ModeloNoConectado("Falta data/gold/probabilidad_cpd_pol.parquet: python -m src.modelos_pol")
    probabilidad = pd.read_parquet(PROBABILIDAD_PARQUET).set_index("codigo_ine")["probabilidad_cpd"]
    return pd.Series(municipios["codigo_ine"].map(probabilidad).to_numpy(), index=municipios.index)


def consumos(municipios, proyecto):
    """Energía, agua y su coste en los años del proyecto (src/simulador_pol.py, #61), con el precio
    medio previsto de la luz en esos años."""
    from src import simulador_pol
    precio = float(np.mean(_precios_luz(proyecto.anios)))
    tabla = simulador_pol.consumos_municipios(municipios, proyecto.inversion_meur, _refrigeracion(proyecto),
                                              proyecto.anios, precio_luz_eur_mwh=precio)
    return tabla.set_index(municipios.index)[list(COLUMNAS_CONSUMOS)]


def economia(municipios, proyecto):
    """VAN, TIR y años para recuperar la inversión (src/simulador_pol.py, #62), con la previsión del
    precio de la luz año a año."""
    from src import simulador_pol
    tabla = simulador_pol.rentabilidad_municipios(municipios, proyecto.inversion_meur, _refrigeracion(proyecto),
                                                  proyecto.anios, _precios_luz(proyecto.anios))
    return tabla.set_index(municipios.index)[list(COLUMNAS_ECONOMIA)]


def previsiones(proyecto):
    """Las series previstas (src/previsiones_pol.py, #60) hasta los años del proyecto."""
    if not PREVISIONES_PARQUET.exists():
        raise ModeloNoConectado("Falta data/gold/previsiones_pol.parquet: python -m src.previsiones_pol")
    previstas = pd.read_parquet(PREVISIONES_PARQUET)
    return previstas[previstas["anio"] < previstas["anio"].min() + proyecto.anios]       # `anios` años, no uno más


FUNCION = {INDICE: "nota_viabilidad", CLASIFICADOR: "probabilidad_cpd", CONSUMOS: "consumos",
           SIMULADOR: "economia", PREVISIONES: "previsiones"}


def conectado(modelo):
    """True si la función del modelo ya no lleva @pendiente (se mira la del módulo en ese momento)."""
    return not hasattr(globals()[FUNCION[modelo]], "modelo_pendiente")


def municipios(proyecto):
    """La tabla de municipios del modo Real: las mismas columnas que la vista previa, con los datos de los
    modelos. Si falta un modelo necesario, lanza ModelosPendientes (la app enseña cuáles)."""
    faltan = [m for m in MODELOS if m.necesario and not conectado(m)]
    if faltan:
        raise ModelosPendientes(faltan)
    tabla = c.cargar_municipios()
    nota = nota_viabilidad(tabla, proyecto.pesos_dict)
    semaforo = nota.map(c.Semaforo.de_nota)
    tabla = tabla.assign(nota=nota, semaforo=semaforo.map(lambda s: s.name), color=semaforo.map(lambda s: s.color),
                         ranking=nota.rank(ascending=False, method="min").astype(int))
    tabla = tabla.join(consumos(tabla, proyecto)[list(COLUMNAS_CONSUMOS)])
    if conectado(CLASIFICADOR):
        tabla = tabla.assign(probabilidad_cpd=probabilidad_cpd(tabla))
    if conectado(SIMULADOR):
        tabla = tabla.join(economia(tabla, proyecto)[list(COLUMNAS_ECONOMIA)])
    return tabla


# ---------------- Resultados de los modelos (pantallas Previsiones y Modelos, #64) ----------------
# Solo se leen: cada modelo los escribe al entrenarse. Si falta un archivo, ModeloNoConectado dice qué orden lo crea.

def _ruta_corta(ruta):
    """La ruta desde la raíz del proyecto (o entera, si está fuera), para los avisos."""
    try:
        return ruta.relative_to(GOLD.parents[1]).as_posix()
    except ValueError:
        return str(ruta)


def _leer(ruta, orden):
    if not ruta.exists():
        raise ModeloNoConectado(f"Falta {_ruta_corta(ruta)}: {orden}")
    return pd.read_parquet(ruta)


def previsiones_completas():
    """Todas las series previstas (30 años), con su intervalo y si están extrapoladas."""
    return _leer(PREVISIONES_PARQUET, "python -m src.previsiones_pol")


def historia_previsiones():
    """Lo observado de cada serie (lo que vio el modelo), para dibujarlo junto a la previsión."""
    return _leer(HISTORIA_PREVISIONES_PARQUET, "python -m src.previsiones_pol")


def metricas_previsiones():
    """Error de cada candidato en cada serie: validación año a año y prueba final (el 20 % más reciente)."""
    return _leer(METRICAS_PREVISIONES_PARQUET, "python -m src.previsiones_pol")


def evaluacion_clasificador():
    """El clasificador elegido, su reparto, las métricas de cada candidato y la importancia de las variables."""
    import json
    if not CLASIFICADOR_JSON.exists():
        raise ModeloNoConectado("Falta data/modelos/clasificador_pol.json: python -m src.modelos_pol")
    return json.loads(CLASIFICADOR_JSON.read_text(encoding="utf-8"))


def municipios_con_cpd():
    """Serie codigo_ine -> 1 si el municipio ya tiene un CPD (la etiqueta con la que aprendió el clasificador)."""
    return _leer(PROBABILIDAD_PARQUET, "python -m src.modelos_pol").set_index("codigo_ine")["tiene_cpd"]
