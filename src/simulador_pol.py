"""Simulador del CPD, versión de Pol: consumos de energía y agua (issue #61) y rentabilidad (issue #62).

La versión del grupo irá en src/simulador.py (ahora vacío). Esta calcula, para cada municipio y con lo
que elige el usuario (inversión, años y refrigeración):

  Consumos (#61)     energía TI = potencia × utilización × horas; energía total = energía TI × PUE;
                     agua = energía TI × WUE. El PUE y el WUE se ajustan con el clima del municipio.
  Rentabilidad (#62) flujos de caja anuales (ingresos − luz, agua, personal y mantenimiento) con la
                     inversión en el año 0, y de ahí VAN, TIR, ROI y años para recuperar la inversión.

Todo en euros de hoy (términos reales) y con los supuestos de config.yaml (secciones simulador y
economia). Detalle en docs/simulacion_pol.md.

El precio de la luz no se calcula aquí: entra como dato (un precio por año), así que puede salir de
cualquier modelo de previsiones (el de Pol, el de Olalla o un escenario fijo).
"""
from functools import lru_cache
from math import isfinite
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from scipy.optimize import brentq

RAIZ = Path(__file__).resolve().parents[1]
CONFIG = RAIZ / "config" / "config.yaml"
HORAS_ANIO = 8760
MAX_ANIOS = 50
POTENCIA_RAZONABLE_MW = (1, 300)   # fuera de esto la inversión no cuadra con un CPD
TASA_VALIDA = (-1, 1)              # (excluido, incluido)
TIR_BUSQUEDA = (-0.99, 10.0)
FACTORES_SENSIBILIDAD = (0.7, 0.85, 1.0, 1.15, 1.3)


@lru_cache(maxsize=1)
def _config():
    with open(CONFIG, encoding="utf-8") as archivo:
        return yaml.safe_load(archivo)


def supuestos():
    """Supuestos físicos (sección simulador) más los euros por MW del CPD de referencia."""
    config = _config()
    referencia = config["cpd_referencia"]
    return {**config["simulador"], "meur_por_mw": referencia["inversion_inicial_meur"] / referencia["potencia_ti_mw"]}


def economia():
    return dict(_config()["economia"])


# ---------------- Consumos (#61) ----------------

def _validar_positivo(nombre, valor):
    if not isfinite(valor) or valor <= 0:
        raise ValueError(f"La {nombre} tiene que ser un número mayor que 0 (es {valor}).")


def energia_ti_mwh(potencia_mw, utilizacion, horas=HORAS_ANIO):
    """Energía que consumen los equipos TI en un año (MWh)."""
    _validar_positivo("potencia", potencia_mw)
    if not isfinite(utilizacion) or not 0 < utilizacion <= 1:
        raise ValueError(f"La utilización tiene que estar entre 0 (sin incluir) y 1 (es {utilizacion}).")
    return potencia_mw * utilizacion * horas


def balance(potencia_mw, utilizacion, pue, wue_l_kwh, fv_propia_mw=0.0, eolica_propia_mw=0.0):
    """Balance físico de un año: energía TI, total, propia, de la red, agua y emisiones."""
    if not isfinite(pue) or pue < 1:
        raise ValueError(f"El PUE no puede ser menor que 1 (es {pue}).")
    if not isfinite(wue_l_kwh) or wue_l_kwh < 0:
        raise ValueError(f"El WUE no puede ser negativo (es {wue_l_kwh}).")
    datos = supuestos()
    ti = energia_ti_mwh(potencia_mw, utilizacion)
    total = ti * pue
    propia = min(total, (fv_propia_mw * datos["factor_capacidad_fv"]
                         + eolica_propia_mw * datos["factor_capacidad_eolica"]) * HORAS_ANIO)
    red = total - propia
    return {"energia_ti_mwh": ti, "energia_total_mwh": total, "generacion_propia_mwh": propia,
            "energia_red_mwh": red, "agua_m3": ti * wue_l_kwh,           # MWh × l/kWh = m³
            "emisiones_tco2": red * datos["emisiones_tco2_mwh"]}


def _tecnologia(refrigeracion):
    clave = getattr(refrigeracion, "value", refrigeracion)
    tabla = supuestos()["refrigeracion"]
    if clave not in tabla:
        raise ValueError(f"Refrigeración desconocida: {clave}. Hay: {', '.join(tabla)}.")
    return tabla[clave]


def pue_con_clima(refrigeracion, tm_media):
    """PUE a la temperatura media del municipio: el de la tabla + su sensibilidad por cada grado de más
    (o de menos) respecto a la temperatura de referencia. Sin temperatura, el de la tabla."""
    datos, tecnologia = supuestos(), _tecnologia(refrigeracion)
    diferencia = np.nan_to_num(np.asarray(tm_media, float) - datos["temperatura_referencia"])
    resultado = np.maximum(datos["pue_minimo"], tecnologia["pue"] + tecnologia["pue_por_grado"] * diferencia)
    return float(resultado) if resultado.ndim == 0 else resultado


def wue_con_clima(refrigeracion, tm_media):
    datos, tecnologia = supuestos(), _tecnologia(refrigeracion)
    diferencia = np.nan_to_num(np.asarray(tm_media, float) - datos["temperatura_referencia"])
    resultado = np.maximum(0.0, tecnologia["wue"] * (1 + tecnologia["wue_por_grado"] * diferencia))
    return float(resultado) if resultado.ndim == 0 else resultado


def potencia_de(inversion_meur):
    """Potencia TI que se puede construir con la inversión, al precio por MW del CPD de referencia."""
    _validar_positivo("inversión", inversion_meur)
    return inversion_meur / supuestos()["meur_por_mw"]


def consumos_municipios(municipios, inversion_meur, refrigeracion, anios=10, precio_luz_eur_mwh=None,
                        utilizacion=None):
    """Consumos de un año y su coste en `anios`, para cada municipio (las mismas columnas que la vista
    previa del cuadro de mandos). El peso sobre la demanda local solo se da si esa demanda se conoce y no
    es 0; la demanda local es una estimación regional (REE por comunidad) y se marca."""
    datos, eco = supuestos(), economia()
    utilizacion = datos["utilizacion_media"] if utilizacion is None else utilizacion
    potencia = potencia_de(inversion_meur)
    ti = energia_ti_mwh(potencia, utilizacion)
    pue = pue_con_clima(refrigeracion, municipios["tm_media"])
    wue = wue_con_clima(refrigeracion, municipios["tm_media"])
    propia = potencia * eco["fv_propia_por_mw_ti"] * datos["factor_capacidad_fv"] * HORAS_ANIO
    total = ti * pue
    red = np.maximum(total - propia, 0)
    agua = ti * wue
    if precio_luz_eur_mwh is None:
        precio_luz_eur_mwh = municipios.get("precio_medio_eur_mwh", eco["precio_luz_defecto_eur_mwh"])
    coste_luz = red * (np.asarray(precio_luz_eur_mwh, float) + eco["peaje_red_eur_mwh"]) * anios / 1e6
    coste_agua = agua * municipios["coste_unitario_eur_m3"].to_numpy(float) * anios / 1e6
    demanda = municipios["demanda_mwh_estimada"].to_numpy(float)
    peso = np.where(np.nan_to_num(demanda) > 0, red / np.where(demanda > 0, demanda, 1) * 100, np.nan)
    return pd.DataFrame({
        "codigo_ine": municipios["codigo_ine"].to_numpy(), "potencia_mw": round(potencia, 1),
        "pue": np.round(pue, 3), "wue_l_kwh": np.round(wue, 3),
        "energia_gwh_anual": np.round(total / 1000, 2), "energia_red_mwh_anual": np.round(red),
        "agua_m3_anual": np.round(agua), "emisiones_tco2_anual": np.round(red * datos["emisiones_tco2_mwh"]),
        "empleo": round(potencia * datos["personas_por_mw"]),
        "peso_demanda_local_pct": np.round(peso, 2), "demanda_local_estimada": True,
        "coste_energia_meur": np.round(coste_luz, 2), "coste_agua_meur": np.round(coste_agua, 3),
        "coste_operativo_meur": np.round(coste_luz + coste_agua, 2),
    })


# ---------------- Rentabilidad (#62) ----------------

def _validar_tasa(tasa):
    if not isfinite(tasa) or not TASA_VALIDA[0] < tasa <= TASA_VALIDA[1]:
        raise ValueError(f"La tasa de descuento tiene que estar entre -1 (sin incluir) y 1 (es {tasa}).")


def van(flujos, tasa):
    flujos = np.asarray(flujos, float)
    return float(np.sum(flujos / (1 + tasa) ** np.arange(len(flujos))))


def _cambios_de_signo(flujos):
    signos = np.sign([f for f in flujos if f != 0])
    return int(np.sum(signos[1:] != signos[:-1]))


def indicadores(flujos, tasa):
    """VAN, TIR (%), ROI sin descontar (%) y años para recuperar la inversión de unos flujos anuales
    (el primero, el año 0), con avisos cuando algo no se puede calcular."""
    _validar_tasa(tasa)
    flujos = [float(f) for f in flujos]
    avisos = []
    cambios = _cambios_de_signo(flujos)
    tir = None
    if cambios == 0:
        avisos.append("TIR indefinida: los flujos no cambian de signo.")
    elif cambios > 1:
        avisos.append(f"TIR ambigua: los flujos cambian de signo {cambios} veces y puede haber varias.")
    elif van(flujos, TIR_BUSQUEDA[0]) * van(flujos, TIR_BUSQUEDA[1]) < 0:
        tir = brentq(lambda r: van(flujos, r), *TIR_BUSQUEDA) * 100
    else:
        avisos.append("TIR fuera del rango buscado (de -99 % a 1.000 %).")
    acumulado = np.cumsum(flujos)
    recuperacion = None
    for anio in range(1, len(flujos)):
        if acumulado[anio] >= 0 > acumulado[anio - 1]:
            recuperacion = anio - 1 + (-acumulado[anio - 1] / flujos[anio])
            break
    if recuperacion is None and flujos[0] < 0:
        avisos.append(f"La inversión no se recupera en {len(flujos) - 1} años.")
    roi = (sum(flujos[1:]) + flujos[0]) / -flujos[0] * 100 if flujos[0] < 0 else None
    return {"van": van(flujos, tasa), "tir_pct": tir, "roi_pct": roi, "anios_recuperacion": recuperacion,
            "avisos": avisos}


def _ocupacion(anios, factor):
    rampa = economia()["ocupacion"]
    return np.clip(np.array([rampa[min(a, len(rampa)) - 1] for a in range(1, anios + 1)]) * factor, 0, 1)


def _indice_renta(municipios):
    renta = municipios["renta_persona"].to_numpy(float)
    mediana = np.nanmedian(renta) if np.isfinite(renta).any() else 1.0
    return np.clip(np.nan_to_num(renta / mediana, nan=1.0), *economia()["indice_renta"])


def flujos_municipios(municipios, inversion_meur, refrigeracion, anios, precios_luz, factor_precio=1.0,
                      factor_ocupacion=1.0):
    """Flujos de caja (M€) de cada municipio: columna 0 la inversión (negativa) y después un año por
    columna. `precios_luz` es el precio del mercado (€/MWh) de cada año, al menos `anios` valores."""
    if not isinstance(anios, (int, np.integer)) or not 1 <= anios <= MAX_ANIOS:
        raise ValueError(f"Los años tienen que ser un entero entre 1 y {MAX_ANIOS} (son {anios}).")
    precios = np.asarray(precios_luz, float)
    if len(precios) < anios or not np.isfinite(precios[:anios]).all():
        raise ValueError(f"Hace falta un precio de la luz válido para cada uno de los {anios} años "
                         f"(hay {len(precios)}).")
    datos, eco = supuestos(), economia()
    potencia = potencia_de(inversion_meur)
    ocupacion = _ocupacion(anios, factor_ocupacion)                                 # (años,)
    pue = np.asarray(pue_con_clima(refrigeracion, municipios["tm_media"]), float)[:, None]
    wue = np.asarray(wue_con_clima(refrigeracion, municipios["tm_media"]), float)[:, None]
    ti = potencia * ocupacion[None, :] * HORAS_ANIO                                 # MWh TI de cada año
    propia = potencia * eco["fv_propia_por_mw_ti"] * datos["factor_capacidad_fv"] * HORAS_ANIO
    red = np.maximum(ti * pue - propia, 0)
    luz = red * (precios[None, :anios] * factor_precio + eco["peaje_red_eur_mwh"])
    agua = ti * wue * municipios["coste_unitario_eur_m3"].to_numpy(float)[:, None]
    personal = potencia * datos["personas_por_mw"] * eco["sueldo_medio_eur"] * _indice_renta(municipios)[:, None]
    mantenimiento = eco["mantenimiento_pct_inversion"] * inversion_meur * 1e6
    ingresos = potencia * 1000 * ocupacion[None, :] * eco["ingreso_kw_mes_eur"] * 12
    anuales = (ingresos - luz - agua - personal - mantenimiento) / 1e6
    inicial = np.full((len(municipios), 1), -float(inversion_meur))
    return np.hstack([inicial, anuales]), {"luz": luz.sum(axis=1) / 1e6, "agua": agua.sum(axis=1) / 1e6,
                                           "ingresos": np.repeat(ingresos.sum() / 1e6, len(municipios))}


def _avisos_presupuesto(potencia):
    bajo, alto = POTENCIA_RAZONABLE_MW
    if potencia < bajo:
        return [f"Con esa inversión la potencia es de {potencia:.2f} MW, muy pequeña para un CPD."]
    if potencia > alto:
        return [f"Con esa inversión la potencia es de {potencia:.0f} MW, más que cualquier CPD de España."]
    return []


def rentabilidad_municipios(municipios, inversion_meur, refrigeracion, anios, precios_luz, tasa=None, **factores):
    """VAN (M€), TIR (%), ROI (%) y años para recuperar la inversión de cada municipio, con avisos."""
    tasa = economia()["tasa_descuento"] if tasa is None else tasa
    _validar_tasa(tasa)
    flujos, partes = flujos_municipios(municipios, inversion_meur, refrigeracion, anios, precios_luz, **factores)
    presupuesto = _avisos_presupuesto(potencia_de(inversion_meur))
    filas = []
    for fila in flujos:
        resultado = indicadores(fila, tasa)
        filas.append({"van_meur": round(resultado["van"], 2),
                      "tir_pct": None if resultado["tir_pct"] is None else round(resultado["tir_pct"], 2),
                      "roi_pct": None if resultado["roi_pct"] is None else round(resultado["roi_pct"], 1),
                      "anios_recuperacion": None if resultado["anios_recuperacion"] is None
                      else round(resultado["anios_recuperacion"], 1),
                      "avisos": " ".join(presupuesto + resultado["avisos"])})
    tabla = pd.DataFrame(filas)
    tabla.insert(0, "codigo_ine", municipios["codigo_ine"].to_numpy())
    return tabla.assign(ingresos_meur=np.round(partes["ingresos"], 1), coste_luz_meur=np.round(partes["luz"], 1),
                        coste_agua_meur=np.round(partes["agua"], 2))


def sensibilidad(municipios, inversion_meur, refrigeracion, anios, precios_luz, factores=FACTORES_SENSIBILIDAD):
    """VAN medio (M€) con el precio de la luz y con la ocupación multiplicados por cada factor."""
    tasa = economia()["tasa_descuento"]
    filas = []
    for variable, clave in (("precio_luz", "factor_precio"), ("ocupacion", "factor_ocupacion")):
        for factor in factores:
            flujos, _ = flujos_municipios(municipios, inversion_meur, refrigeracion, anios, precios_luz,
                                          **{clave: factor})
            filas.append({"variable": variable, "factor": factor,
                          "van_meur": float(np.mean([van(f, tasa) for f in flujos]))})
    return pd.DataFrame(filas)


def cargar_municipios():
    """Los 8.132 municipios con lo que usa el simulador: temperatura, coste del agua, renta y demanda."""
    from src.cuadro_mandos.preparar_datos import anadir_estimados, tabla_base
    return anadir_estimados(tabla_base())
