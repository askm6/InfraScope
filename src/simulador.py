"""Simulador del CPD: energía, agua e impacto local (issue #61) y costes y rentabilidad (issue #62).

Responde a estas preguntas del enunciado:
- «¿Qué impacto tendrá el CPD sobre los recursos locales?»
- «¿Existe suficiente disponibilidad energética?»
- «¿Cuál será el coste operativo esperado?»
- «¿Cuál será el retorno de inversión estimado?»

Parte del escenario `CPD` de src/cpd.py y de las hipótesis de las secciones `simulador` y
`finanzas` de config/config.yaml. Las fórmulas, unidades, fuentes y límites están en
docs/simulacion.md.

Uso desde la raíz del proyecto:
    python -m src.simulador                 # balance del CPD de referencia e impacto por municipio
    python run_pipeline.py --solo simulador # lo mismo, desde el pipeline (también va al final de todo)
    python -m pytest tests/test_simulador.py
"""
import math
import sys
from dataclasses import dataclass, replace
from pathlib import Path

import pandas as pd
import yaml

try:                                    # python -m src.simulador
    from src.cpd import CPD
    from src.cpd_config import cargar_cpd
except ImportError:                     # python src/simulador.py (así lo lanza run_pipeline.py)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from src.cpd import CPD
    from src.cpd_config import cargar_cpd

# ---------------- Constantes de conversión ----------------
HORAS_ANIO = 8760                      # 365 días × 24 h (se usa año no bisiesto)
DIAS_ANIO = HORAS_ANIO // 24           # 365
KWH_POR_MWH = 1000
LITROS_POR_M3 = 1000

RAIZ = Path(__file__).resolve().parents[1]
RUTA_CONFIG = RAIZ / "config" / "config.yaml"

# Datos territoriales (los genera el pipeline; están fuera de Git y pueden faltar)
RUTA_ENERGIA = Path("data/silver/energia_municipios.parquet")
RUTA_AGUA = Path("data/silver/agua_suministro_municipios.parquet")
RUTA_POBLACION = Path("data/silver/poblacion_municipios.parquet")
RUTA_EMISIONES = Path("data/raw/energia/ree_emisiones_co2_mensual.csv")
RUTA_DEMANDA_NACIONAL = Path("data/raw/energia/ree_demanda_nacional_mensual.csv")

# Procedencia de cada indicador territorial (se copia en cada resultado)
FUENTE_ENERGIA = "REE, demanda anual por comunidad repartida por población (src/energia.py)"
FUENTE_AGUA = "INE, suministro de agua por comunidad en L/hab/día (src/agua_suministro.py) × padrón"
FUENTE_EMISIONES = "REE, emisiones de CO2 mensuales ÷ demanda nacional mensual"
ESTADO_REGIONAL = "estimación regional"
NO_DISPONIBLE = "no disponible"
NO_DETERMINABLE = "no determinable"
MOTIVO_CAPACIDAD = ("Los datos de capacidad de acceso de REE solo indican la comunidad autónoma, no el "
                    "municipio (pendiente de la issue #71).")


# ---------------- Comprobaciones ----------------

def _numero(valor, nombre):
    """Comprueba que `valor` es un número finito (no bool) y lo devuelve como float."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise TypeError(f"{nombre} debe ser un número.")
    if not math.isfinite(valor):
        raise ValueError(f"{nombre} debe ser un número finito.")
    return float(valor)


def _no_negativo(valor, nombre):
    valor = _numero(valor, nombre)
    if valor < 0:
        raise ValueError(f"{nombre} no puede ser negativo.")
    return valor


# ---------------- Hipótesis ----------------

@dataclass(frozen=True)
class Hipotesis:
    """Supuestos que no forman parte del CPD y que el cálculo necesita.

    - utilizacion: fracción media (0-1] de la potencia TI que está en uso.
    - horas_equivalentes_fv / _eolica: horas al año a plena potencia de la generación propia.
      None significa «sin fuente todavía»: la producción propia queda como no determinable.
    - tolerancia_consumo_pct: diferencia máxima admitida entre un consumo declarado en el CPD y el
      calculado (regla del equipo).
    """

    utilizacion: float
    horas_equivalentes_fv: float | None = None
    horas_equivalentes_eolica: float | None = None
    tolerancia_consumo_pct: float = 5

    def __post_init__(self):
        utilizacion = _numero(self.utilizacion, "utilizacion")
        if not 0 < utilizacion <= 1:
            raise ValueError("utilizacion debe estar entre 0 (sin incluir) y 1.")
        for nombre in ("horas_equivalentes_fv", "horas_equivalentes_eolica"):
            horas = getattr(self, nombre)
            if horas is not None and not 0 <= _numero(horas, nombre) <= HORAS_ANIO:
                raise ValueError(f"{nombre} debe estar entre 0 y {HORAS_ANIO} horas.")
        _no_negativo(self.tolerancia_consumo_pct, "tolerancia_consumo_pct")


def cargar_hipotesis(ruta=RUTA_CONFIG):
    """Lee la sección `simulador` de config.yaml y devuelve unas Hipotesis validadas."""
    with Path(ruta).open(encoding="utf-8") as archivo:
        configuracion = yaml.safe_load(archivo)
    if not isinstance(configuracion, dict):
        raise TypeError("La configuración debe ser un diccionario.")
    if "simulador" not in configuracion:
        raise ValueError("Falta la sección «simulador» en la configuración.")
    if not isinstance(configuracion["simulador"], dict):
        raise TypeError("La sección «simulador» debe ser un diccionario.")
    return Hipotesis(**configuracion["simulador"])


# ---------------- Balances físicos ----------------

def energia_ti_mwh(potencia_ti_mw, utilizacion, horas=HORAS_ANIO):
    """Energía de los equipos TI en un año (MWh) = potencia (MW) × utilización × horas."""
    potencia = _numero(potencia_ti_mw, "potencia_ti_mw")
    if potencia <= 0:
        raise ValueError("potencia_ti_mw debe ser mayor que 0.")
    utilizacion = _numero(utilizacion, "utilizacion")
    if not 0 < utilizacion <= 1:
        raise ValueError("utilizacion debe estar entre 0 (sin incluir) y 1.")
    horas = _numero(horas, "horas")
    if not 0 < horas <= HORAS_ANIO:
        raise ValueError(f"horas debe estar entre 0 (sin incluir) y {HORAS_ANIO}.")
    return potencia * utilizacion * horas


def energia_total_mwh(energia_ti, pue):
    """Energía de toda la instalación (MWh) = energía TI × PUE (PUE = energía total / energía TI)."""
    energia_ti = _no_negativo(energia_ti, "energia_ti_mwh")
    if _numero(pue, "pue") < 1:
        raise ValueError("pue debe ser como mínimo 1.")
    return energia_ti * pue


def agua_refrigeracion_m3(energia_ti, wue_l_kwh):
    """Agua de refrigeración en un año (m³) = energía TI (kWh) × WUE (L/kWh) / 1.000.

    WUE se define sobre la energía de los equipos TI (The Green Grid), no sobre la total.
    Atajo: MWh × L/kWh = m³, porque 1 MWh = 1.000 kWh y 1 m³ = 1.000 L.
    """
    energia_ti = _no_negativo(energia_ti, "energia_ti_mwh")
    wue = _no_negativo(wue_l_kwh, "wue_l_kwh")
    return mwh_a_kwh(energia_ti) * wue / LITROS_POR_M3


def mwh_a_kwh(mwh):
    return mwh * KWH_POR_MWH


def m3_a_litros(m3):
    return m3 * LITROS_POR_M3


def m3_anio_a_litros_dia(m3_anio):
    return m3_a_litros(m3_anio) / DIAS_ANIO


def generacion_propia_mwh(potencia_mw, horas_equivalentes):
    """Producción anual de una instalación propia (MWh) = potencia (MW) × horas equivalentes.

    Devuelve None si la potencia es > 0 pero las horas equivalentes son desconocidas (None):
    sin esa hipótesis no se puede saber cuánto produce.
    """
    potencia = _no_negativo(potencia_mw, "potencia de generación propia")
    if potencia == 0:
        return 0.0
    if horas_equivalentes is None:
        return None
    return potencia * horas_equivalentes


def comprobar_declarado(calculado, declarado, tolerancia_pct, nombre):
    """Lanza ValueError si un valor declarado se aleja del calculado más que la tolerancia (%).

    Manda el valor calculado: el declarado solo se usa para detectar entradas incoherentes.
    """
    if declarado is None:
        return
    if calculado == 0:
        diferencia_pct = 0.0 if declarado == 0 else math.inf
    else:
        diferencia_pct = abs(declarado - calculado) / calculado * 100
    if diferencia_pct > tolerancia_pct:
        raise ValueError(
            f"{nombre} declarado ({declarado:,.1f}) no cuadra con el calculado ({calculado:,.1f}): "
            f"diferencia del {diferencia_pct:.1f} %, más que la tolerancia del {tolerancia_pct} %."
        )


@dataclass(frozen=True)
class Balance:
    """Resultado del balance anual de un CPD. Las unidades van en el nombre de cada campo."""

    energia_ti_mwh: float
    energia_total_mwh: float
    agua_m3_anio: float
    agua_l_dia: float
    generacion_propia_mwh: float | None      # None = no determinable (faltan horas equivalentes)
    energia_red_mwh: float                   # lo que se compra a la red
    excedente_propio_mwh: float | None       # producción propia que sobra
    renovable_requerida_mwh: float
    renovable_a_contratar_mwh: float | None  # renovable requerida que no cubre la producción propia
    empleo_directo: int
    empleo_indirecto: None                   # sin multiplicador con fuente
    avisos: tuple


def calcular_balance(cpd: CPD, hipotesis: Hipotesis) -> Balance:
    """Energía, agua, generación propia, renovable y empleo de un CPD en un año."""
    if not isinstance(cpd, CPD):
        raise TypeError("cpd debe ser un CPD (src/cpd.py).")
    if not isinstance(hipotesis, Hipotesis):
        raise TypeError("hipotesis debe ser unas Hipotesis.")
    avisos = []

    e_ti = energia_ti_mwh(cpd.potencia_ti_mw, hipotesis.utilizacion)
    e_total = energia_total_mwh(e_ti, cpd.pue)
    agua_m3 = agua_refrigeracion_m3(e_ti, cpd.wue_l_kwh)
    agua_l_dia = m3_anio_a_litros_dia(agua_m3)

    comprobar_declarado(e_total, cpd.consumo_anual_previsto_mwh, hipotesis.tolerancia_consumo_pct,
                        "consumo_anual_previsto_mwh")
    comprobar_declarado(agua_l_dia, cpd.agua_refrigeracion_l_dia, hipotesis.tolerancia_consumo_pct,
                        "agua_refrigeracion_l_dia")

    fv = generacion_propia_mwh(cpd.fv_propia_mw, hipotesis.horas_equivalentes_fv)
    eolica = generacion_propia_mwh(cpd.eolica_propia_mw, hipotesis.horas_equivalentes_eolica)
    renovable_requerida = e_total * cpd.renovable_requerida_pct / 100

    if fv is None or eolica is None:
        avisos.append("Producción propia no determinable: faltan las horas equivalentes en config.yaml. "
                      "Se supone que toda la energía viene de la red.")
        propia = excedente = renovable_a_contratar = None
        energia_red = e_total
    else:
        propia = fv + eolica
        usada = min(propia, e_total)
        energia_red = e_total - usada
        excedente = propia - usada
        renovable_a_contratar = max(renovable_requerida - usada, 0.0)

    return Balance(energia_ti_mwh=e_ti, energia_total_mwh=e_total, agua_m3_anio=agua_m3, agua_l_dia=agua_l_dia,
                   generacion_propia_mwh=propia, energia_red_mwh=energia_red, excedente_propio_mwh=excedente,
                   renovable_requerida_mwh=renovable_requerida, renovable_a_contratar_mwh=renovable_a_contratar,
                   empleo_directo=cpd.personal, empleo_indirecto=None, avisos=tuple(avisos))


# ---------------- Emisiones indirectas ----------------

@dataclass(frozen=True)
class FactorEmision:
    tco2_por_mwh: float
    anio: int
    fuente: str = FUENTE_EMISIONES
    estado: str = "estimación nacional (emisiones de la generación ÷ demanda)"


def factor_emision(emisiones, demanda, anio=None):
    """Factor medio de emisión de la red (tCO2/MWh) de un año completo.

    `emisiones` tiene columnas fecha (AAAA-MM) y emisiones_tco2; `demanda`, fecha y demanda_mwh.
    Sin `anio`, usa el último año con los 12 meses en las dos tablas.
    """
    anual = []
    for tabla, columna in ((emisiones, "emisiones_tco2"), (demanda, "demanda_mwh")):
        anios = tabla["fecha"].astype(str).str[:4].astype(int)
        anual.append(tabla.groupby(anios)[columna].agg(["sum", "count"]))
    # Se renombran las columnas antes de unir para no repetir nombres (sum y count)
    anual[0].columns = ["sum_emis", "count_emis"]
    anual[1].columns = ["sum_dem", "count_dem"]
    completos = anual[0].join(anual[1], how="inner")
    completos = completos[(completos["count_emis"] == 12) & (completos["count_dem"] == 12)]
    if anio is None:
        if completos.empty:
            raise ValueError("No hay ningún año completo con emisiones y demanda.")
        anio = int(completos.index.max())
    if anio not in completos.index:
        raise ValueError(f"El año {anio} no tiene los 12 meses de emisiones y demanda.")
    fila = completos.loc[anio]
    if fila["sum_dem"] <= 0:
        raise ValueError(f"La demanda nacional de {anio} no es positiva.")
    return FactorEmision(tco2_por_mwh=fila["sum_emis"] / fila["sum_dem"], anio=int(anio))


def emisiones_indirectas_tco2(energia_red, factor: FactorEmision):
    """Emisiones de alcance 2 según la ubicación (tCO2/año) = energía comprada a la red × factor."""
    return _no_negativo(energia_red, "energia_red_mwh") * factor.tco2_por_mwh


# ---------------- Impacto local ----------------

def porcentaje_impacto(consumo_cpd, consumo_territorio):
    """(porcentaje, motivo). Si el consumo del territorio falta o no es positivo, el porcentaje es None
    y `motivo` lo explica: así nunca sale un % engañoso (infinito o dividido entre 0)."""
    if consumo_territorio is None or pd.isna(consumo_territorio):
        return None, "Falta el consumo del municipio."
    if consumo_territorio <= 0:
        return None, "El consumo del municipio es 0 o negativo."
    return consumo_cpd / consumo_territorio * 100, None


def cargar_indicadores(raiz=RAIZ):
    """Indicadores municipales de consumo (uno por municipio, índice codigo_ine).

    Columnas: municipio, demanda_mwh, anio_energia, suministro_l_hab_dia, anio_agua, poblacion,
    anio_poblacion. Lanza FileNotFoundError si falta algún archivo (hay que ejecutar antes el pipeline).
    """
    raiz = Path(raiz)
    faltan = [str(r) for r in (RUTA_ENERGIA, RUTA_AGUA, RUTA_POBLACION) if not (raiz / r).exists()]
    if faltan:
        raise FileNotFoundError("Faltan datos para el impacto local: " + ", ".join(faltan)
                                + ". Ejecuta antes python run_pipeline.py.")
    energia = pd.read_parquet(raiz / RUTA_ENERGIA, columns=["codigo_ine", "municipio", "anio", "demanda_mwh_estimada"])
    agua = pd.read_parquet(raiz / RUTA_AGUA, columns=["codigo_ine", "anio", "suministro_total_l_hab_dia"])
    poblacion = pd.read_parquet(raiz / RUTA_POBLACION, columns=["codigo_ine", "anio", "poblacion"])
    tablas = []
    for tabla, sufijo in ((energia, "energia"), (agua, "agua"), (poblacion, "poblacion")):
        tabla = tabla.assign(codigo_ine=tabla["codigo_ine"].astype(str).str.zfill(5))
        if tabla["codigo_ine"].duplicated().any():
            raise ValueError(f"Hay códigos INE repetidos en los datos de {sufijo}.")
        tablas.append(tabla.rename(columns={"anio": f"anio_{sufijo}"}).set_index("codigo_ine"))
    indicadores = tablas[0].join(tablas[1], how="left").join(tablas[2], how="left")
    return indicadores.rename(columns={"demanda_mwh_estimada": "demanda_mwh",
                                       "suministro_total_l_hab_dia": "suministro_l_hab_dia"})


def impacto_local(balance: Balance, indicadores: pd.DataFrame) -> pd.DataFrame:
    """Peso del consumo del CPD sobre el consumo de cada municipio (%), con su procedencia.

    - Energía: energía que el CPD compra a la red / demanda eléctrica del municipio.
    - Agua: agua de refrigeración / agua suministrada (L/hab/día × población × 365).
    Los consumos municipales son estimaciones regionales (columna estado_*), no medidas.
    """
    agua_municipio_m3 = (indicadores["suministro_l_hab_dia"] * indicadores["poblacion"] * DIAS_ANIO
                         / LITROS_POR_M3)
    energia = [porcentaje_impacto(balance.energia_red_mwh, d) for d in indicadores["demanda_mwh"]]
    agua = [porcentaje_impacto(balance.agua_m3_anio, a) for a in agua_municipio_m3]

    def columnas(resultados, nombre):
        """Separa (porcentaje, motivo) en tres columnas: el %, su estado y el motivo si falta."""
        pct = pd.Series([r[0] for r in resultados], index=indicadores.index, dtype="float64")
        motivo = pd.Series([r[1] for r in resultados], index=indicadores.index, dtype="object")
        estado = pd.Series(ESTADO_REGIONAL, index=indicadores.index).where(pct.notna(), NO_DISPONIBLE)
        return {f"impacto_{nombre}_pct": pct, f"estado_{nombre}": estado, f"motivo_{nombre}": motivo}

    return pd.DataFrame({
        "municipio": indicadores["municipio"],
        "energia_cpd_mwh": balance.energia_red_mwh,
        "demanda_municipio_mwh": indicadores["demanda_mwh"],
        **columnas(energia, "energia"),
        "anio_energia": indicadores["anio_energia"],
        "fuente_energia": FUENTE_ENERGIA,
        "agua_cpd_m3": balance.agua_m3_anio,
        "agua_municipio_m3": agua_municipio_m3,
        **columnas(agua, "agua"),
        "anio_agua": indicadores["anio_agua"],
        "anio_poblacion": indicadores["anio_poblacion"],
        "fuente_agua": FUENTE_AGUA,
        "capacidad_suministro": NO_DETERMINABLE,
        "motivo_capacidad": MOTIVO_CAPACIDAD,
    }, index=indicadores.index)


# ---------------- Costes e indicadores financieros (issue #62) ----------------
#
# Todo va a precios constantes (euros de hoy) y la tasa de descuento es real. Los flujos de caja
# son anuales: el año 0 es la inversión (negativa) y los años 1..N, ingresos − costes de operación.
# No se incluyen impuestos, financiación ni valor residual (ver docs/simulacion.md).

MESES_ANIO = 12
KW_POR_MW = 1000
EUR_POR_MEUR = 1_000_000

# Hipótesis que hacen falta para calcular los flujos de caja (todas deben tener valor)
HIPOTESIS_FINANCIERAS_OBLIGATORIAS = (
    "tasa_descuento", "precio_electricidad_eur_mwh", "precio_agua_eur_m3", "coste_persona_eur_anio",
    "mantenimiento_pct_inversion", "ocupacion", "precio_alquiler_eur_kw_mes",
)


def _precios_por_anio(precio, horizonte, nombre):
    """Convierte un precio (número o lista con uno por año) en una tupla de `horizonte` valores."""
    if isinstance(precio, (list, tuple)):
        if len(precio) != horizonte:
            raise ValueError(f"{nombre} tiene {len(precio)} valores, pero el horizonte es de {horizonte} años.")
        return tuple(_numero(p, nombre) for p in precio)
    return (_numero(precio, nombre),) * horizonte


@dataclass(frozen=True)
class HipotesisFinancieras:
    """Supuestos económicos del escenario (sección `finanzas` de config.yaml).

    None significa «sin fuente todavía»: se puede crear el objeto, pero evaluar_inversion() da
    un error que dice qué falta. Las tasas van en fracción (0.07 = 7 %).

    - horizonte_anios: años de la proyección (entero > 0).
    - tasa_descuento: tasa real anual (> −1). 0 significa no descontar.
    - precio_electricidad_eur_mwh: número o lista con un precio por año del horizonte. Puede ser
      negativo (en el mercado eléctrico hay horas con precio negativo, issue #60).
    - precio_agua_eur_m3, coste_persona_eur_anio, precio_alquiler_eur_kw_mes: ≥ 0.
    - mantenimiento_pct_inversion: % de la inversión inicial que se gasta cada año (≥ 0).
    - ocupacion: fracción (0-1] de la potencia TI alquilada a clientes.
    - rango_inversion_meur_mw: (mínimo, máximo) de M€ por MW TI para comprobar el presupuesto.
    """

    horizonte_anios: int = 10
    tasa_descuento: float | None = None
    precio_electricidad_eur_mwh: float | tuple | None = None
    precio_agua_eur_m3: float | None = None
    coste_persona_eur_anio: float | None = None
    mantenimiento_pct_inversion: float | None = None
    ocupacion: float | None = None
    precio_alquiler_eur_kw_mes: float | None = None
    rango_inversion_meur_mw: tuple | None = None

    def __post_init__(self):
        comprobar_horizonte(self.horizonte_anios)
        if self.tasa_descuento is not None:
            comprobar_tasa(self.tasa_descuento)
        if self.precio_electricidad_eur_mwh is not None:
            precios = _precios_por_anio(self.precio_electricidad_eur_mwh, self.horizonte_anios,
                                        "precio_electricidad_eur_mwh")
            if isinstance(self.precio_electricidad_eur_mwh, list):   # lista de YAML -> tupla (inmutable)
                object.__setattr__(self, "precio_electricidad_eur_mwh", precios)
        for nombre in ("precio_agua_eur_m3", "coste_persona_eur_anio", "mantenimiento_pct_inversion",
                       "precio_alquiler_eur_kw_mes"):
            if getattr(self, nombre) is not None:
                _no_negativo(getattr(self, nombre), nombre)
        if self.ocupacion is not None and not 0 < _numero(self.ocupacion, "ocupacion") <= 1:
            raise ValueError("ocupacion debe estar entre 0 (sin incluir) y 1.")
        if self.rango_inversion_meur_mw is not None:
            rango = self.rango_inversion_meur_mw
            if not isinstance(rango, (list, tuple)) or len(rango) != 2:
                raise TypeError("rango_inversion_meur_mw debe ser [mínimo, máximo].")
            minimo = _no_negativo(rango[0], "rango_inversion_meur_mw")
            maximo = _no_negativo(rango[1], "rango_inversion_meur_mw")
            if minimo > maximo:
                raise ValueError("En rango_inversion_meur_mw el mínimo no puede ser mayor que el máximo.")
            object.__setattr__(self, "rango_inversion_meur_mw", (minimo, maximo))

    def faltan(self):
        """Nombres de las hipótesis obligatorias que todavía no tienen valor (None)."""
        return [nombre for nombre in HIPOTESIS_FINANCIERAS_OBLIGATORIAS if getattr(self, nombre) is None]


def cargar_finanzas(ruta=RUTA_CONFIG):
    """Lee la sección `finanzas` de config.yaml y devuelve unas HipotesisFinancieras validadas."""
    with Path(ruta).open(encoding="utf-8") as archivo:
        configuracion = yaml.safe_load(archivo)
    if not isinstance(configuracion, dict):
        raise TypeError("La configuración debe ser un diccionario.")
    if "finanzas" not in configuracion:
        raise ValueError("Falta la sección «finanzas» en la configuración.")
    if not isinstance(configuracion["finanzas"], dict):
        raise TypeError("La sección «finanzas» debe ser un diccionario.")
    return HipotesisFinancieras(**configuracion["finanzas"])


# ---- Comprobaciones de entradas ----

def comprobar_horizonte(horizonte):
    """El horizonte debe ser un número entero de años mayor que 0."""
    if isinstance(horizonte, bool) or not isinstance(horizonte, int):
        raise TypeError("horizonte_anios debe ser un número entero de años.")
    if horizonte <= 0:
        raise ValueError("horizonte_anios debe ser mayor que 0.")
    return horizonte


def comprobar_tasa(tasa):
    """La tasa de descuento debe ser un número finito mayor que −1 (con −1 se dividiría entre 0)."""
    tasa = _numero(tasa, "tasa_descuento")
    if tasa <= -1:
        raise ValueError("tasa_descuento debe ser mayor que −1 (−100 %).")
    return tasa


def _comprobar_flujos(flujos):
    """Los flujos deben ser una lista de números con la inversión (negativa) en el año 0."""
    if len(flujos) < 2:
        raise ValueError("Hacen falta al menos dos flujos: la inversión (año 0) y un año de operación.")
    flujos = [_numero(f, "flujo de caja") for f in flujos]
    if flujos[0] >= 0:
        raise ValueError("El flujo del año 0 debe ser la inversión, con signo negativo.")
    return flujos


def tasa_real(tasa_nominal, inflacion):
    """Tasa real a partir de una nominal (ecuación de Fisher): (1 + nominal) / (1 + inflación) − 1.

    Sirve para pasar a precios constantes una tasa nominal publicada (p. ej. un tipo de interés).
    """
    tasa_nominal = comprobar_tasa(tasa_nominal)
    inflacion = _numero(inflacion, "inflacion")
    if inflacion <= -1:
        raise ValueError("inflacion debe ser mayor que −1 (−100 %).")
    return (1 + tasa_nominal) / (1 + inflacion) - 1


# ---- Indicadores ----

def van(flujos, tasa):
    """Valor actual neto (VAN) = Σ flujo_t / (1 + tasa)^t, con t = 0 (inversión), 1, ..., N."""
    flujos = _comprobar_flujos(flujos)
    tasa = comprobar_tasa(tasa)
    return sum(flujo / (1 + tasa) ** t for t, flujo in enumerate(flujos))


def roi(flujos):
    """Retorno de la inversión sin descontar (fracción) = (Σ flujos netos de los años 1..N − inversión) / inversión.

    Ejemplo: −100, +60, +60 -> (120 − 100) / 100 = 0,20 (20 %).
    """
    flujos = _comprobar_flujos(flujos)
    inversion = -flujos[0]
    return (sum(flujos[1:]) - inversion) / inversion


def payback(flujos):
    """(años, motivo) hasta recuperar la inversión con los flujos sin descontar.

    Dentro del año en que se recupera se interpola: se supone que el flujo llega repartido por
    igual durante el año. Si no se recupera dentro del horizonte, años es None y `motivo` lo dice.
    """
    flujos = _comprobar_flujos(flujos)
    acumulado = flujos[0]
    for anio, flujo in enumerate(flujos[1:], start=1):
        if flujo > 0 and acumulado + flujo >= 0:
            return anio - 1 + (-acumulado / flujo), None
        acumulado += flujo
    return None, (f"No se recupera la inversión en {len(flujos) - 1} años: "
                  f"al final faltan {-acumulado:,.0f} €.")


def _cambios_de_signo(flujos):
    signos = [1 if f > 0 else -1 for f in flujos if f != 0]
    return sum(1 for a, b in zip(signos, signos[1:]) if a != b)


def tir(flujos, tolerancia=1e-10, max_iteraciones=500):
    """(tir, motivo): tasa que hace VAN = 0 (fracción). Se calcula por bisección.

    Regla de los signos de Descartes: si los flujos cambian de signo una sola vez, hay una única
    TIR. Si no cambian nunca, no existe (VAN siempre positivo o siempre negativo). Si cambian más
    de una vez, puede haber varias TIR y el resultado es ambiguo. En esos dos casos devuelve
    (None, motivo) en lugar de un número engañoso.
    """
    flujos = _comprobar_flujos(flujos)
    cambios = _cambios_de_signo(flujos)
    if cambios == 0:
        return None, "La TIR no existe: los flujos no cambian de signo (nunca se recupera la inversión)."
    if cambios > 1:
        return None, (f"La TIR es ambigua: los flujos cambian de signo {cambios} veces y puede haber "
                      "varias tasas con VAN = 0. Usa el VAN para decidir.")

    def van_en(tasa):
        return sum(flujo / (1 + tasa) ** t for t, flujo in enumerate(flujos))

    # Con la inversión negativa y un solo cambio de signo, el VAN es positivo cerca de −100 % y
    # negativo para tasas muy altas. Se busca un tramo [bajo, alto] donde cambie de signo.
    bajo, alto = -0.9999, 1.0
    while van_en(alto) > 0:
        alto *= 2
        if alto > 1e6:
            return None, "La TIR es mayor que 100.000.000 %: no tiene sentido económico."
    if van_en(bajo) < 0:
        return None, "La TIR es menor que −99,99 %: se pierde prácticamente toda la inversión."
    for _ in range(max_iteraciones):
        medio = (bajo + alto) / 2
        if van_en(medio) > 0:
            bajo = medio
        else:
            alto = medio
        if alto - bajo < tolerancia:
            break
    return (bajo + alto) / 2, None


# ---- Costes, ingresos y flujos de caja ----

def comprobar_presupuesto(cpd: CPD, rango_meur_mw=None):
    """Aviso (texto) si la inversión por MW TI está fuera del rango, o None si cuadra.

    Inversión por MW (M€/MW) = inversión inicial (M€) / potencia TI (MW).
    """
    meur_mw = cpd.inversion_inicial_eur / EUR_POR_MEUR / cpd.potencia_ti_mw
    if rango_meur_mw is None:
        return (f"No se ha comprobado el presupuesto ({meur_mw:,.1f} M€/MW): falta "
                "rango_inversion_meur_mw en config.yaml.")
    minimo, maximo = rango_meur_mw
    if not minimo <= meur_mw <= maximo:
        return (f"La inversión ({meur_mw:,.1f} M€/MW) está fuera del rango esperado "
                f"[{minimo:,.1f}, {maximo:,.1f}] M€/MW: revisa el presupuesto o la potencia TI.")
    return None


def costes_ingresos_anuales(cpd: CPD, balance: Balance, finanzas: HipotesisFinancieras) -> pd.DataFrame:
    """Tabla con una fila por año de operación (1..N): ingresos, cada coste y flujo neto (€).

    - Electricidad = energía comprada a la red (MWh) × precio (€/MWh) del año.
    - Agua = agua de refrigeración (m³) × precio (€/m³).
    - Personal = personas × coste por persona y año.
    - Mantenimiento = inversión inicial × % de mantenimiento / 100.
    - Ingresos = potencia TI (kW) × ocupación × alquiler (€/kW/mes) × 12.
    """
    faltan = finanzas.faltan()
    if faltan:
        raise ValueError("Faltan hipótesis financieras en config.yaml (sección finanzas): "
                         + ", ".join(faltan) + ". Pon un valor con fuente o márcalo como supuesto.")
    horizonte = finanzas.horizonte_anios
    precios_luz = _precios_por_anio(finanzas.precio_electricidad_eur_mwh, horizonte, "precio_electricidad_eur_mwh")

    ingresos = (cpd.potencia_ti_mw * KW_POR_MW * finanzas.ocupacion
                * finanzas.precio_alquiler_eur_kw_mes * MESES_ANIO)
    tabla = pd.DataFrame({
        "anio": range(1, horizonte + 1),
        "ingresos_eur": ingresos,
        "coste_electricidad_eur": [balance.energia_red_mwh * p for p in precios_luz],
        "coste_agua_eur": balance.agua_m3_anio * finanzas.precio_agua_eur_m3,
        "coste_personal_eur": cpd.personal * finanzas.coste_persona_eur_anio,
        "coste_mantenimiento_eur": cpd.inversion_inicial_eur * finanzas.mantenimiento_pct_inversion / 100,
    })
    columnas_coste = ["coste_electricidad_eur", "coste_agua_eur", "coste_personal_eur", "coste_mantenimiento_eur"]
    tabla["coste_operativo_eur"] = tabla[columnas_coste].sum(axis=1)
    tabla["flujo_neto_eur"] = tabla["ingresos_eur"] - tabla["coste_operativo_eur"]
    return tabla


@dataclass(frozen=True)
class ResultadoFinanciero:
    """Indicadores de un escenario, con las hipótesis usadas y los avisos.

    Las tasas (tasa_descuento, tir, roi) van en fracción: 0.20 = 20 %.
    """

    tabla_anual: pd.DataFrame          # años 1..N: ingresos, costes y flujo neto (€)
    flujos_eur: tuple                  # año 0 (−inversión), años 1..N
    coste_operativo_medio_eur_anio: float
    van_eur: float
    tir: float | None
    motivo_tir: str | None
    roi: float
    payback_anios: float | None
    motivo_payback: str | None
    horizonte_anios: int
    tasa_descuento: float
    hipotesis: dict
    avisos: tuple


def evaluar_inversion(cpd: CPD, balance: Balance, finanzas: HipotesisFinancieras,
                      tolerancia_pct=5, componentes=None, potencia_referencia_mw=None) -> ResultadoFinanciero:
    """Costes, flujos de caja, VAN, TIR, ROI y payback de un CPD con su balance físico.

    `balance` sale de calcular_balance() (issue #61): de ahí se toman la energía de la red y el agua.
    `componentes` (opcional, HipotesisComponentes de src/componentes_cpd.py): si los equipos con precio
    cuestan más que la inversión declarada, la inversión se sube a ese coste (inversión = máximo de las dos).
    Sin `componentes` el comportamiento es el de siempre.
    """
    if not isinstance(cpd, CPD):
        raise TypeError("cpd debe ser un CPD (src/cpd.py).")
    if not isinstance(balance, Balance):
        raise TypeError("balance debe ser un Balance (calcular_balance).")
    if not isinstance(finanzas, HipotesisFinancieras):
        raise TypeError("finanzas debe ser unas HipotesisFinancieras.")
    if finanzas.horizonte_anios > cpd.vida_util_anios:
        raise ValueError(f"El horizonte ({finanzas.horizonte_anios} años) supera la vida útil del CPD "
                         f"({cpd.vida_util_anios} años).")
    avisos = list(balance.avisos)
    if componentes is not None:
        try:
            from src.componentes_cpd import con_inversion_efectiva
        except ImportError:
            sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
            from src.componentes_cpd import con_inversion_efectiva
        cpd, aviso_componentes = con_inversion_efectiva(cpd, componentes, potencia_referencia_mw)
        if aviso_componentes:
            avisos.append(aviso_componentes)

    tabla = costes_ingresos_anuales(cpd, balance, finanzas)
    flujos = (-cpd.inversion_inicial_eur, *tabla["flujo_neto_eur"].tolist())
    coste_medio = float(tabla["coste_operativo_eur"].mean())

    aviso_presupuesto = comprobar_presupuesto(cpd, finanzas.rango_inversion_meur_mw)
    if aviso_presupuesto:
        avisos.append(aviso_presupuesto)
    if cpd.coste_operativo_previsto_eur_anio is not None:
        try:
            comprobar_declarado(coste_medio, cpd.coste_operativo_previsto_eur_anio, tolerancia_pct,
                                "coste_operativo_previsto_eur_anio")
        except ValueError as error:      # en costes es un aviso: las hipótesis son inciertas
            avisos.append(str(error))
    if finanzas.horizonte_anios < cpd.vida_util_anios:
        avisos.append(f"El VAN solo cuenta {finanzas.horizonte_anios} de los {cpd.vida_util_anios} años de "
                      "vida útil y no incluye valor residual: es una estimación prudente.")

    valor_tir, motivo_tir = tir(flujos)
    anios_payback, motivo_payback = payback(flujos)
    for motivo in (motivo_tir, motivo_payback):
        if motivo:
            avisos.append(motivo)

    hipotesis = {nombre: getattr(finanzas, nombre) for nombre in finanzas.__dataclass_fields__}
    hipotesis.update(energia_red_mwh_anio=balance.energia_red_mwh, agua_m3_anio=balance.agua_m3_anio,
                     inversion_inicial_eur=cpd.inversion_inicial_eur, personal=cpd.personal,
                     potencia_ti_mw=cpd.potencia_ti_mw, precios="constantes (euros de hoy), tasa real")

    return ResultadoFinanciero(
        tabla_anual=tabla, flujos_eur=flujos, coste_operativo_medio_eur_anio=coste_medio,
        van_eur=van(flujos, finanzas.tasa_descuento), tir=valor_tir, motivo_tir=motivo_tir,
        roi=roi(flujos), payback_anios=anios_payback, motivo_payback=motivo_payback,
        horizonte_anios=finanzas.horizonte_anios, tasa_descuento=finanzas.tasa_descuento,
        hipotesis=hipotesis, avisos=tuple(avisos))


# ---- Sensibilidad y comparación de escenarios ----

def sensibilidad(cpd: CPD, hipotesis: Hipotesis, finanzas: HipotesisFinancieras,
                 precios_eur_mwh, utilizaciones) -> pd.DataFrame:
    """VAN, TIR, ROI y payback para cada combinación de precio de la electricidad y utilización.

    Cambia solo esos dos valores; el resto de hipótesis se mantiene. La utilización cambia el
    consumo (issue #61), no los ingresos: los ingresos dependen de la ocupación.
    """
    filas = []
    for utilizacion in utilizaciones:
        balance = calcular_balance(cpd, replace(hipotesis, utilizacion=utilizacion))
        for precio in precios_eur_mwh:
            resultado = evaluar_inversion(cpd, balance, replace(finanzas, precio_electricidad_eur_mwh=precio),
                                          hipotesis.tolerancia_consumo_pct)
            filas.append({"precio_electricidad_eur_mwh": precio, "utilizacion": utilizacion,
                          "van_eur": resultado.van_eur, "tir": resultado.tir, "roi": resultado.roi,
                          "payback_anios": resultado.payback_anios})
    return pd.DataFrame(filas)


def ordenar_escenarios(resultados: dict) -> pd.DataFrame:
    """Ordena escenarios ({nombre: ResultadoFinanciero}) de mayor a menor VAN.

    Métrica: VAN con el mismo horizonte y la misma tasa de descuento. Si no coinciden, los
    escenarios no son comparables y se lanza un error.
    """
    if not resultados:
        raise ValueError("No hay escenarios que comparar.")
    horizontes = {r.horizonte_anios for r in resultados.values()}
    tasas = {r.tasa_descuento for r in resultados.values()}
    if len(horizontes) > 1 or len(tasas) > 1:
        raise ValueError("Los escenarios no son comparables: deben tener el mismo horizonte y la misma "
                         f"tasa de descuento (horizontes {sorted(horizontes)}, tasas {sorted(tasas)}).")
    tabla = pd.DataFrame([{"escenario": nombre, "van_eur": r.van_eur, "tir": r.tir, "roi": r.roi,
                           "payback_anios": r.payback_anios, "horizonte_anios": r.horizonte_anios,
                           "tasa_descuento": r.tasa_descuento} for nombre, r in resultados.items()])
    tabla = tabla.sort_values("van_eur", ascending=False, ignore_index=True)
    tabla.insert(0, "puesto", range(1, len(tabla) + 1))
    return tabla


# ---------------- Ejecución ----------------

def mostrar_finanzas(cpd, balance, hipotesis):
    """Imprime costes, VAN, TIR, ROI y payback, o qué hipótesis faltan para calcularlos."""
    print("\nCostes y rentabilidad (sección finanzas de config.yaml)")
    try:
        finanzas = cargar_finanzas(RUTA_CONFIG)
        resultado = evaluar_inversion(cpd, balance, finanzas, hipotesis.tolerancia_consumo_pct)
    except ValueError as error:
        print("  No disponible:", error)
        return
    tir_texto = f"{resultado.tir:.2%}" if resultado.tir is not None else "no definida"
    payback_texto = (f"{resultado.payback_anios:.1f} años" if resultado.payback_anios is not None
                     else "no se recupera")
    print(f"  Horizonte: {resultado.horizonte_anios} años, tasa de descuento real {resultado.tasa_descuento:.2%}")
    print(f"  Coste operativo medio: {resultado.coste_operativo_medio_eur_anio / EUR_POR_MEUR:>10,.2f} M€/año")
    print(f"  VAN:                   {resultado.van_eur / EUR_POR_MEUR:>10,.2f} M€")
    print(f"  TIR:                   {tir_texto:>10}")
    print(f"  ROI (sin descontar):   {resultado.roi:>10.2%}")
    print(f"  Payback:               {payback_texto:>10}")
    for aviso in resultado.avisos:
        if aviso not in balance.avisos:
            print("  Aviso:", aviso)
    mostrar_con_componentes(cpd, balance, finanzas, hipotesis, resultado)


def mostrar_con_componentes(cpd, balance, finanzas, hipotesis, sin):
    """Compara con el resultado `sin` el VAN, la TIR y el payback incluyendo el precio de los componentes
    (sección componentes_cpd de config.yaml): la inversión pasa a ser el mayor entre la declarada y su coste."""
    try:
        from src.componentes_cpd import cargar_componentes
        con = evaluar_inversion(cpd, balance, finanzas, hipotesis.tolerancia_consumo_pct,
                                componentes=cargar_componentes(RUTA_CONFIG))
    except (ValueError, ImportError) as error:
        print("  Con componentes: no disponible:", error)
        return
    inversion = con.hipotesis["inversion_inicial_eur"] / EUR_POR_MEUR
    tir_texto = f"{con.tir:.2%}" if con.tir is not None else "no definida"
    payback_texto = f"{con.payback_anios:.1f} años" if con.payback_anios is not None else "no se recupera"
    print("  Incluyendo el precio de los componentes en la inversión:")
    print(f"    Inversión:  {inversion:>10,.2f} M€ (sin componentes: {sin.hipotesis['inversion_inicial_eur'] / EUR_POR_MEUR:,.2f} M€)")
    print(f"    VAN:        {con.van_eur / EUR_POR_MEUR:>10,.2f} M€ (sin componentes: {sin.van_eur / EUR_POR_MEUR:,.2f} M€)")
    print(f"    TIR:        {tir_texto:>10}")
    print(f"    Payback:    {payback_texto:>10}")


def main():
    cpd = cargar_cpd(RUTA_CONFIG)
    hipotesis = cargar_hipotesis(RUTA_CONFIG)
    balance = calcular_balance(cpd, hipotesis)
    print("Balance anual del CPD de referencia (config.yaml)")
    print(f"  Energía TI:          {balance.energia_ti_mwh:>14,.0f} MWh")
    print(f"  Energía total:       {balance.energia_total_mwh:>14,.0f} MWh  (PUE {cpd.pue})")
    print(f"  Energía de la red:   {balance.energia_red_mwh:>14,.0f} MWh")
    print(f"  Agua refrigeración:  {balance.agua_m3_anio:>14,.0f} m³/año = {balance.agua_l_dia:,.0f} L/día")
    print(f"  Empleo directo:      {balance.empleo_directo:>14} personas (indirecto: sin fuente)")
    try:
        factor = factor_emision(pd.read_csv(RAIZ / RUTA_EMISIONES), pd.read_csv(RAIZ / RUTA_DEMANDA_NACIONAL))
        print(f"  Emisiones indirectas: {emisiones_indirectas_tco2(balance.energia_red_mwh, factor):>13,.0f} tCO2 "
              f"(factor {factor.tco2_por_mwh:.4f} tCO2/MWh, {factor.anio})")
    except FileNotFoundError:
        print("  Emisiones indirectas: no disponibles (faltan los datos de REE en data/raw/energia/)")
    for aviso in balance.avisos:
        print("  Aviso:", aviso)
    mostrar_finanzas(cpd, balance, hipotesis)
    try:
        impacto = impacto_local(balance, cargar_indicadores())
    except FileNotFoundError as error:
        print(error)
        return
    print("\nMunicipios donde el CPD pesa menos sobre la demanda eléctrica:")
    print(impacto.dropna(subset=["impacto_energia_pct"]).nsmallest(10, "impacto_energia_pct")
          [["municipio", "impacto_energia_pct", "impacto_agua_pct"]].round(1).to_string())
    sin_dato = impacto["impacto_energia_pct"].isna().sum()
    print(f"\nMunicipios sin dato de consumo eléctrico: {sin_dato}")


if __name__ == "__main__":
    main()
