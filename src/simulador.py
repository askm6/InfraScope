"""Simulador del CPD: consumo de energía y agua e impacto local (issue #61).

Responde a dos preguntas del enunciado:
- «¿Qué impacto tendrá el CPD sobre los recursos locales?»
- «¿Existe suficiente disponibilidad energética?»

Parte del escenario `CPD` de src/cpd.py y de las hipótesis de la sección `simulador` de
config/config.yaml. Las fórmulas, unidades, fuentes y límites están en docs/simulacion.md.

Uso desde la raíz del proyecto:
    python -m src.simulador                 # balance del CPD de referencia e impacto por municipio
    python run_pipeline.py --solo simulador # lo mismo, desde el pipeline (también va al final de todo)
    python -m pytest tests/test_simulador.py
"""
import math
import sys
from dataclasses import dataclass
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


# ---------------- Ejecución ----------------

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
