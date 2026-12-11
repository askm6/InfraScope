"""Mejor sitio para un CPD: ranking por idoneidad (reglas) + logística como indicador aparte.

Dos cosas distintas, que no hay que mezclar:

  1. IDONEIDAD (esto decide el ranking). Nota global 0-100 de cada municipio = media ponderada de
     sus 10 notas de idoneidad por factor (energía, agua, clima, telecomunicaciones, suelo y riesgos,
     transporte, socioeconómico, mercado y paro). La energía y los dos últimos salen de src/modelos/red_mercado.py;
     el paro pesa 0 por defecto: más paro = más nota solo si se le da peso). Son reglas sin entrenar: miden las condiciones del sitio, no
     dónde hay ya CPD. Los pesos salen de config/config.yaml (viabilidad_olalla.pesos o el perfil
     elegido). Si a un municipio le falta un factor no obligatorio, la media se hace con los que
     tiene (se renormalizan los pesos) y se avisa; un factor estimado se marca, no se oculta.
  2. PARECIDO A LOS CPD ACTUALES (columna aparte, NO entra en la nota). Probabilidad de la
     regresión logística global (modelo_olalla.crear_modelo) de que el municipio se parezca a los
     que ya tienen CPD. Es una predicción fuera de pliegue: cada municipio se predice con un
     modelo entrenado sin su provincia.

Por qué no se mezclan: la idoneidad por reglas no se puede validar contra los CPD existentes (su
AUC-PR frente a `tiene_cpd` es 0,008: mide otra cosa, y los CPD de hoy están donde están también
por dinero, historia y decisiones de empresas). El modelo de ML sí se evalúa con AUC-PR frente a
`tiene_cpd` (ver docs/modelos.md).

Entradas (data/gold/): notas_factores.csv (lo genera `python run_pipeline.py`),
notas_red_mercado.csv (python run_pipeline.py) y
viabilidad_olalla_municipios.parquet / viabilidad_olalla_provincias.csv (src/modelos/viabilidad_olalla.py),
de donde salen los municipios descartados, qué datos son estimados y el nombre de la provincia.
Salida: data/gold/mejor_sitio.csv.

Uso (desde la raíz del proyecto; las opciones son las mismas que acepta `python run_pipeline.py --ranking`):
    python run_pipeline.py --ranking                             # perfil equilibrada
    python run_pipeline.py --ranking --perfil refrigeracion
    python run_pipeline.py --ranking --con telecomunicaciones    # vuelve a incluir un factor excluido
    python run_pipeline.py --ranking --sin transporte            # excluye otro factor más

Telecomunicaciones queda fuera de la nota por defecto (config.yaml, mejor_sitio.factores_excluidos):
su nota usa n_cpd_50km y redes_max_50km, que salen de los CPD que ya existen (fuga). Los pesos de
los factores que quedan se renormalizan a suma 1 y la nota sigue siendo de 0 a 100.
"""
import argparse
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from sklearn.base import clone
from sklearn.model_selection import StratifiedGroupKFold

RAIZ = Path(__file__).resolve().parents[2]
RUTA_CONFIG = RAIZ / "config" / "config.yaml"
RUTA_NOTAS = RAIZ / "data" / "gold" / "notas_factores.csv"
RUTA_NOTAS_NUEVAS = RAIZ / "data" / "gold" / "notas_red_mercado.csv"
RUTA_VIABILIDAD = RAIZ / "data" / "gold" / "viabilidad_olalla_municipios.parquet"
RUTA_PROVINCIAS = RAIZ / "data" / "gold" / "viabilidad_olalla_provincias.csv"
RUTA_SALIDA = RAIZ / "data" / "gold" / "mejor_sitio.csv"

FACTORES_CSV = ["energia", "agua", "clima", "telecomunicaciones", "suelo_y_riesgos", "transporte",
                "socioeconomico"]          # notas_factores.csv (src/modelos/modelos_por_factor.py)
# Las 8 dimensiones de la nota del proyecto (config.yaml: pesos_score): las 7 de arriba más regulatorio_ambiental,
# cuya nota sale de viabilidad_olalla (dim_regulatorio_ambiental, espacios protegidos de Red Natura 2000).
FACTORES_BASE = FACTORES_CSV + ["regulatorio_ambiental"]
FACTORES_NUEVOS = ["mercado", "paro", "cobertura_digital", "nodos_internet", "capital_humano"]   # notas_red_mercado.csv (src/modelos/red_mercado.py)
FACTORES_REEMPLAZADOS = ["energia", "transporte", "agua"]    # su nota sale de notas_red_mercado.csv, no de notas_factores.csv
FACTORES = FACTORES_BASE + FACTORES_NUEVOS
CORTO = {"energia": "energ", "agua": "agua", "clima": "clima", "telecomunicaciones": "telec",
         "suelo_y_riesgos": "suelo", "transporte": "trans", "socioeconomico": "socio",
         "mercado": "merc", "paro": "paro", "cobertura_digital": "digit", "nodos_internet": "nodos", "capital_humano": "capit",
         "regulatorio_ambiental": "ambie"}
# Qué columnas de viabilidad_olalla_municipios.parquet indican que el dato de un factor es estimado
# (solo hay estación meteorológica y de riesgo en unos 29 municipios; el resto toma el del más cercano).
ESTIMADOS = {"clima": ["estimado_tm_media", "estimado_dias_calor_30"],
             "suelo_y_riesgos": ["estimado_indice_riesgo"]}
AVISOS = [
    "Energía y agua no son datos de cada municipio: energía es por comunidad autónoma y agua por "
    "cuenca, así que municipios vecinos comparten parte de la nota.",
    "Clima y riesgo son estimados con el municipio con dato más cercano (se marcan como estimados). El clima se corrige "
    "además por la altitud con el gradiente estándar de -6,5 °C/km (src/clima_altitud.py).",
]


# ---------------- Configuración y pesos ----------------

def cargar_configuracion(ruta: Path = RUTA_CONFIG) -> dict:
    """Secciones mejor_sitio y viabilidad_olalla de config.yaml."""
    with open(ruta, encoding="utf-8") as archivo:
        todo = yaml.safe_load(archivo)
    return {"mejor_sitio": todo["mejor_sitio"], "viabilidad_olalla": todo["viabilidad_olalla"]}


def pesos_del_perfil(configuracion: dict, perfil: str, sin=(), peso_paro: float | None = None) -> pd.Series:
    """Pesos de los 13 factores para el perfil (normalizados a suma 1). `sin` los pone a 0 y `peso_paro`
    (parte de 1, p. ej. 0,4) sustituye al peso del paro de config.yaml."""
    base = configuracion["viabilidad_olalla"]
    if perfil == "equilibrada":
        pesos = base["pesos"]
    elif perfil in (base.get("perfiles") or {}):
        pesos = base["perfiles"][perfil]
    else:
        validos = ["equilibrada", *(base.get("perfiles") or {})]
        raise ValueError(f"Perfil desconocido {perfil!r}. Perfiles: {', '.join(validos)}")
    adicionales = pesos_adicionales(configuracion, perfil)
    if peso_paro is not None:
        adicionales["paro"] = peso_paro
    return pesos_desde_dict(pesos, sin, adicionales)


def excluidos_por_defecto(configuracion: dict) -> list:
    """Factores que no entran en la nota (config.yaml: mejor_sitio.factores_excluidos)."""
    return list(configuracion["mejor_sitio"].get("factores_excluidos", []))


def pesos_adicionales(configuracion: dict, perfil: str) -> dict:
    """Peso (parte de 1) de mercado, paro, cobertura digital, nodos de Internet y capital humano en el perfil (config.yaml: mejor_sitio.pesos_adicionales)."""
    tabla = configuracion["mejor_sitio"].get("pesos_adicionales") or {}
    return {f: float((tabla.get(perfil) or tabla.get("equilibrada") or {}).get(f, 0.0)) for f in FACTORES_NUEVOS}


def pesos_desde_dict(pesos: dict, sin=(), adicionales: dict | None = None) -> pd.Series:
    """Pesos de los 13 factores, normalizados a suma 1.

    `pesos` son los de los 8 factores de FACTORES_BASE (los del perfil o los que elige el usuario en la web;
    regulatorio_ambiental incluido). Se ponen a 0 los de `sin` y se
    normalizan. `adicionales` da el peso de mercado, paro, cobertura digital, nodos de Internet y capital humano como parte de 1: los
    7 factores base se reparten el resto y todo suma 1. Un factor de `sin` pesa 0 y su parte no se reparte."""
    desconocidos = [f for f in sin if f not in FACTORES]
    if desconocidos:
        raise ValueError(f"Factores desconocidos en --sin: {desconocidos}. Factores: {FACTORES}")
    extra = {f: 0.0 if f in sin else float((adicionales or {}).get(f, 0.0)) for f in FACTORES_NUEVOS}
    if any(v < 0 for v in extra.values()) or sum(extra.values()) >= 1:
        raise ValueError(f"Los pesos adicionales deben ser >= 0 y sumar menos de 1: {extra}")
    base = pd.Series({f: 0.0 if f in sin else float(pesos[f]) for f in FACTORES_BASE})
    if base.sum() > 0:
        base = base / base.sum() * (1 - sum(extra.values()))
    elif sum(extra.values()) == 0:
        raise ValueError("Los pesos de los factores elegidos suman 0")
    serie = pd.concat([base, pd.Series(extra)])
    return serie / serie.sum()


# ---------------- Nota de idoneidad ----------------

def nota_global(notas: pd.DataFrame, pesos: pd.Series) -> pd.DataFrame:
    """Media ponderada de las notas por factor con los pesos del perfil. Si falta una nota en un
    municipio, se hace la media con las que tiene (sus pesos se renormalizan) y se anota en
    `factores_sin_nota`. Con todos los factores con peso sin nota, la nota queda vacía."""
    valores = notas[[f"nota_{f}" for f in FACTORES]].to_numpy(float)
    peso = pesos.to_numpy(float)[None, :]
    hay = ~np.isnan(valores) & (peso > 0)
    usado = (peso * hay).sum(axis=1)
    suma = (np.nan_to_num(valores) * peso * hay).sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        nota = np.where(usado > 0, suma / usado, np.nan)
    aportes = {f"aporte_{f}": np.where(usado > 0, np.nan_to_num(valores[:, i]) * peso[0, i] * hay[:, i] / usado,
                                       np.nan)
               for i, f in enumerate(FACTORES)}
    sin_nota = [", ".join(f for f, falta in zip(FACTORES, fila) if falta) for fila in (peso > 0) & ~hay]
    return pd.DataFrame({"nota_global": nota, "factores_sin_nota": sin_nota, **aportes}, index=notas.index)


def comprobar_escala(pesos: pd.Series, tabla: pd.DataFrame) -> None:
    """La nota global debe seguir siendo de 0 a 100: pesos que suman 1 y notas dentro de [0, 100]."""
    if abs(pesos.sum() - 1) > 1e-9:
        raise ValueError(f"Los pesos suman {pesos.sum()}, no 1")
    columnas = ["nota_global", *[f"nota_{f}" for f in FACTORES]]
    fuera = [c for c in columnas if ((tabla[c].dropna() < -1e-9) | (tabla[c].dropna() > 100 + 1e-9)).any()]
    if fuera:
        raise ValueError(f"Notas fuera de 0-100 en: {fuera}")


def aplicar_filtros(tabla: pd.DataFrame, configuracion: dict) -> pd.DataFrame:
    """Añade `estado` ('en ranking' o 'excluido') y `motivo`. Filtros de config.yaml (mejor_sitio):
    factores_obligatorios sin nota y espacio protegido. No se rellena ningún dato."""
    cfg = configuracion["mejor_sitio"]
    motivos = pd.Series("", index=tabla.index)
    for factor in cfg.get("factores_obligatorios", []):
        falta = tabla[f"nota_{factor}"].isna()
        motivos = motivos.mask(falta & (motivos == ""), f"sin datos de {factor}")
    if cfg.get("excluir_espacio_protegido", True):
        protegido = tabla["descartado_espacio_protegido"].fillna(False).astype(bool)
        motivos = motivos.mask(protegido & (motivos == ""), "centro dentro de un espacio protegido (Red Natura 2000)")
    sin_nota = tabla["nota_global"].isna()
    motivos = motivos.mask(sin_nota & (motivos == ""), "sin ninguna nota por factor")
    tabla = tabla.copy()
    tabla["motivo"] = motivos
    tabla["estado"] = np.where(motivos == "", "en ranking", "excluido")
    return tabla


def requisitos_cpd(potencia_ti_mw: float | None = None, refrigeracion: str | None = None,
                   wue_l_kwh: float | None = None, configuracion: dict | None = None) -> dict:
    """Lo que necesita el CPD de referencia (config.yaml, cpd_referencia; o con otra potencia, refrigeración o WUE),
    calculado con el simulador del proyecto (src/simulador.py) sin repetir sus fórmulas:
      potencia_red_mw   potencia que pide a la red = potencia TI × PUE (a plena carga; o la potencia máxima declarada)
      agua_m3_anio      agua de refrigeración al año = energía TI (con la utilización de `simulador`) × WUE
      agua_aplica       False si la refrigeración está en mejor_sitio.filtro_cpd.refrigeraciones_sin_agua (aire,
                        inmersión): se supone que no consume agua en el sitio y el criterio del agua no se aplica."""
    from dataclasses import replace
    from src import simulador
    from src.cpd import Refrigeracion
    from src.cpd_config import cargar_cpd
    cpd = cargar_cpd(RUTA_CONFIG)
    cambios = {}
    if potencia_ti_mw is not None:
        if not potencia_ti_mw > 0:
            raise ValueError("La potencia del CPD (--potencia-mw) debe ser mayor que 0")
        # los valores declarados (consumo, agua, potencia máxima) eran para la potencia de referencia: se recalculan
        cambios.update(potencia_ti_mw=float(potencia_ti_mw), consumo_anual_previsto_mwh=None,
                       potencia_maxima_mw=None, agua_refrigeracion_l_dia=None)
    if refrigeracion is not None:
        try:
            cambios["refrigeracion"] = Refrigeracion(refrigeracion)
        except ValueError:
            raise ValueError(f"Refrigeración desconocida: {refrigeracion!r}. Opciones: "
                             + ", ".join(r.value for r in Refrigeracion)) from None
        cambios["agua_refrigeracion_l_dia"] = None
    if wue_l_kwh is not None:
        if wue_l_kwh < 0:
            raise ValueError("El WUE (--wue-l-kwh) no puede ser negativo")
        cambios.update(wue_l_kwh=float(wue_l_kwh), agua_refrigeracion_l_dia=None)
    if cambios:
        cpd = replace(cpd, **cambios)
    configuracion = configuracion or cargar_configuracion()
    sin_agua = (configuracion["mejor_sitio"].get("filtro_cpd") or {}).get("refrigeraciones_sin_agua", [])
    balance = simulador.calcular_balance(cpd, simulador.cargar_hipotesis(RUTA_CONFIG))
    return {"potencia_ti_mw": cpd.potencia_ti_mw, "pue": cpd.pue, "refrigeracion": cpd.refrigeracion.value,
            "potencia_red_mw": cpd.potencia_maxima_mw or cpd.potencia_ti_mw * cpd.pue,
            "agua_m3_anio": balance.agua_m3_anio, "agua_aplica": cpd.refrigeracion.value not in sin_agua}


def datos_para_el_cpd(codigos: pd.Series, potencia_red_mw: float) -> pd.DataFrame:
    """Por municipio (en el orden de `codigos`):
      mw_libres_nudo / km_nudo        nudo de REE con capacidad > 0 más cercano (dato de red_electrica_municipios)
      nudo_suficiente, mw_nudo_suficiente, km_nudo_suficiente
                                      nudo más cercano CON COORDENADAS (de OSM; más las de src/nudos_coordenadas.py) cuyos MW libres llegan a `potencia_red_mw`
                                      (de red_electrica_nudos; distancia en línea recta desde el centro del municipio)
      agua_municipio_m3               suministro de agua anual = litros por habitante y día (INE, por comunidad) ×
                                      habitantes del padrón × 365 / 1000 (estimación regional)
    Sin dato queda vacío: no se rellena. Los nudos de REE sin coordenadas conocidas no se pueden usar."""
    from src import lago
    from src.modelos.viabilidad_olalla import distancia_km
    red = lago.leer("red_electrica_municipios", ["codigo_ine", "nudo_con_capacidad_disp_rdt_demanda_mw",
                                                "nudo_con_capacidad_km", "subestacion_osm_km"]).drop_duplicates("codigo_ine")
    agua = lago.leer("agua_suministro_municipios", ["codigo_ine", "suministro_total_l_hab_dia"]).drop_duplicates("codigo_ine")
    poblacion = lago.leer("poblacion_municipios", ["codigo_ine", "poblacion"]).drop_duplicates("codigo_ine")
    centros = lago.leer("tabla_integrada", ["codigo_ine", "latitud", "longitud"]).drop_duplicates("codigo_ine")
    datos = (red.merge(agua, on="codigo_ine", how="outer").merge(poblacion, on="codigo_ine", how="outer")
             .merge(centros, on="codigo_ine", how="outer"))
    datos["codigo_ine"] = datos["codigo_ine"].astype(str).str.zfill(5)
    datos["agua_municipio_m3"] = datos["suministro_total_l_hab_dia"] * datos["poblacion"] * 365 / 1000
    nudos = lago.leer("red_electrica_nudos", ["nudo", "disp_rdt_demanda_max_mw", "latitud", "longitud"])
    from src import nudos_coordenadas              # posiciones extra de nudos que el CSV de OSM no tenía (si se han generado)
    extra = nudos_coordenadas.leer_extra().drop_duplicates("nudo").set_index("nudo")
    sin_posicion = nudos["latitud"].isna() & nudos["nudo"].isin(extra.index)
    nudos.loc[sin_posicion, "latitud"] = nudos.loc[sin_posicion, "nudo"].map(extra["latitud"])
    nudos.loc[sin_posicion, "longitud"] = nudos.loc[sin_posicion, "nudo"].map(extra["longitud"])
    nudos = nudos[nudos["latitud"].notna() & (nudos["disp_rdt_demanda_max_mw"] >= potencia_red_mw)].reset_index(drop=True)
    datos["nudo_suficiente"], datos["mw_nudo_suficiente"], datos["km_nudo_suficiente"] = None, np.nan, np.nan
    datos["nudo_suficiente"] = datos["nudo_suficiente"].astype(object)
    if len(nudos):
        con_centro = datos["latitud"].notna()
        d = distancia_km(datos.loc[con_centro, "latitud"].to_numpy()[:, None], datos.loc[con_centro, "longitud"].to_numpy()[:, None],
                         nudos["latitud"].to_numpy()[None, :], nudos["longitud"].to_numpy()[None, :])
        cercano = d.argmin(axis=1)
        datos.loc[con_centro, "nudo_suficiente"] = nudos["nudo"].to_numpy()[cercano]
        datos.loc[con_centro, "mw_nudo_suficiente"] = nudos["disp_rdt_demanda_max_mw"].to_numpy()[cercano]
        datos.loc[con_centro, "km_nudo_suficiente"] = d[np.arange(len(d)), cercano]
    datos = datos.set_index("codigo_ine")
    return datos.reindex(codigos.astype(str).str.zfill(5).to_numpy()).set_axis(codigos.index)


def aplicar_viabilidad_cpd(tabla: pd.DataFrame, codigos: pd.Series, configuracion: dict,
                           potencia_ti_mw: float | None = None, activo: bool | None = None,
                           refrigeracion: str | None = None, wue_l_kwh: float | None = None,
                           distancia_max_nudo_km: float | None = None, impacto_agua_max_pct: float | None = None) -> pd.DataFrame:
    """Filtro duro «el CPD de referencia cabe aquí» (config.yaml, mejor_sitio.filtro_cpd). Añade a `tabla`:
      viabilidad_cpd   'cumple', 'no cumple: energía', 'no cumple: agua', 'no cumple: energía y agua',
                       'sin dato de energía' / 'sin dato de agua' (o los dos); 'no comprobado' si está apagado
      mw_libres_nudo, km_nudo, nudo_suficiente, mw_nudo_suficiente, km_nudo_suficiente, agua_cpd_m3,
      agua_municipio_m3, impacto_agua_pct
    Criterio (los umbrales son SUPUESTOS del proyecto, no datos; ver docs/modelos.md):
      energía  el nudo de REE más cercano cuyos MW libres llegan a la potencia que pide el CPD a la red está a
               ≤ distancia_max_nudo_km (línea recta). El MW es orientativo (REE no garantiza el acceso) y se
               usa un solo nudo: los nudos de una misma zona comparten límite y sumarlos sería inventar capacidad.
      agua     el agua anual del CPD ≤ impacto_agua_max_pct % del suministro anual del municipio (estimado).
               No se aplica si la refrigeración del CPD no consume agua en el sitio (refrigeraciones_sin_agua).
    Quien no cumple pasa a estado 'excluido' con su motivo. Quien no tiene el dato NO se descarta: se queda con la
    marca «sin dato» (no se inventa ninguna capacidad). `tabla` y `codigos` comparten índice. Los parámetros
    opcionales sustituyen a los de config.yaml (se usan para la sensibilidad)."""
    filtro = configuracion["mejor_sitio"].get("filtro_cpd") or {}
    if activo is None:
        activo = bool(filtro.get("activo", True))
    tabla = tabla.copy()
    columnas = ["mw_libres_nudo", "km_nudo", "nudo_suficiente", "mw_nudo_suficiente", "km_nudo_suficiente",
                "agua_cpd_m3", "agua_municipio_m3", "impacto_agua_pct"]
    if not activo:
        tabla["viabilidad_cpd"] = "no comprobado"
        for columna in columnas:
            tabla[columna] = np.nan
        return tabla
    requisitos = requisitos_cpd(potencia_ti_mw, refrigeracion, wue_l_kwh, configuracion)
    datos = datos_para_el_cpd(codigos, requisitos["potencia_red_mw"])
    max_km = filtro.get("distancia_max_nudo_km") if distancia_max_nudo_km is None else distancia_max_nudo_km
    max_pct = filtro.get("impacto_agua_max_pct") if impacto_agua_max_pct is None else impacto_agua_max_pct
    mw, km = datos["nudo_con_capacidad_disp_rdt_demanda_mw"], datos["nudo_con_capacidad_km"]
    km_ok = datos["km_nudo_suficiente"]
    agua = datos["agua_municipio_m3"].where(datos["agua_municipio_m3"] > 0)
    impacto = requisitos["agua_m3_anio"] / agua * 100
    sin_dato_e = mw.isna() | km.isna() | km_ok.isna()                    # Ceuta y Melilla: REE no publica nudo
    sin_dato_a = impacto.isna() & requisitos["agua_aplica"]
    falla_e = ~sin_dato_e & ((km_ok > max_km) if max_km is not None else False)
    falla_a = ~sin_dato_a & requisitos["agua_aplica"] & ((impacto > max_pct) if max_pct is not None else False)
    estado = pd.Series("cumple", index=tabla.index)
    estado = estado.mask(sin_dato_e, "sin dato de energía").mask(sin_dato_a, "sin dato de agua")
    estado = estado.mask(sin_dato_e & sin_dato_a, "sin dato de energía y de agua")
    estado = estado.mask(falla_e, "no cumple: energía").mask(falla_a, "no cumple: agua")
    estado = estado.mask(falla_e & falla_a, "no cumple: energía y agua")
    texto_e = ("el CPD (" + f"{requisitos['potencia_red_mw']:.1f}" + " MW a la red) no cabe en la red: el nudo con esa capacidad más cercano ("
               + datos["nudo_suficiente"].astype(str) + ", " + datos["mw_nudo_suficiente"].round(0).astype("Int64").astype(str)
               + " MW libres) está a " + km_ok.round(0).astype("Int64").astype(str) + " km")
    texto_a = ("el CPD consumiría " + impacto.round(0).astype("Int64").astype(str)
               + " % del agua que suministra el municipio")
    motivo = pd.Series("", index=tabla.index)
    motivo = motivo.mask(falla_e, texto_e).mask(falla_a, texto_a).mask(falla_e & falla_a, texto_e + "; " + texto_a)
    tabla["viabilidad_cpd"] = estado
    for columna in ("mw_libres_nudo", "km_nudo"):
        tabla[columna] = {"mw_libres_nudo": mw, "km_nudo": km}[columna]
    for columna in ("nudo_suficiente", "mw_nudo_suficiente", "km_nudo_suficiente"):
        tabla[columna] = datos[columna]
    tabla["agua_cpd_m3"] = requisitos["agua_m3_anio"] if requisitos["agua_aplica"] else 0.0
    tabla["agua_municipio_m3"], tabla["impacto_agua_pct"] = agua, (impacto if requisitos["agua_aplica"] else impacto * np.nan)
    sale = (falla_e | falla_a) & (tabla["estado"] == "en ranking")
    tabla["motivo"] = tabla["motivo"].mask(sale, motivo)
    tabla["estado"] = tabla["estado"].mask(sale, "excluido")
    return tabla


def sensibilidad_filtro_cpd(tabla: pd.DataFrame, configuracion: dict, potencia_ti_mw: float | None = None,
                            refrigeracion: str | None = None, wue_l_kwh: float | None = None,
                            distancias_km=(25, 50, 100), impactos_pct=(50, 100, 200)) -> pd.DataFrame:
    """Cuántos municipios siguen en el ranking con cada combinación de distancia máxima al nudo y % máximo de agua.
    `tabla` es la de `construir` (con o sin filtro): se parte de los municipios en ranking sin contar el filtro del CPD."""
    base = tabla.copy()
    antes = base["motivo"].str.startswith("el CPD")
    base.loc[antes, "estado"], base.loc[antes, "motivo"] = "en ranking", ""
    resultado = {}
    for pct in impactos_pct:
        resultado[f"agua ≤ {pct} %"] = {
            f"nudo ≤ {km} km": int((aplicar_viabilidad_cpd(base, base["codigo_ine"], configuracion, potencia_ti_mw, True,
                                                          refrigeracion, wue_l_kwh, km, pct)["estado"] == "en ranking").sum())
            for km in distancias_km}
    return pd.DataFrame(resultado)


def resumen_viabilidad_cpd(tabla: pd.DataFrame) -> pd.Series:
    """Cuántos municipios caen en cada caso del filtro del CPD (columna viabilidad_cpd)."""
    return tabla["viabilidad_cpd"].value_counts()


def estabilidad(tabla: pd.DataFrame, pesos: pd.Series, sorteos: int = 1000, concentracion: float = 50.0,
                semilla: int = 42, tops=(5, 10)) -> tuple[pd.DataFrame, pd.DataFrame]:
    """¿Cuánto depende el Top de haber elegido esos pesos? Se sortean `sorteos` juegos de pesos alrededor de los del
    perfil (distribución de Dirichlet con parámetros concentracion × peso: cuanto mayor, más se parecen a los del perfil;
    con 50 un peso del 20 % varía unos ±5 puntos) y en cada sorteo se recalcula el ranking de los municipios que están
    en él. Los factores con peso 0 (telecomunicaciones, paro) siguen en 0. Devuelve (municipios, provincias) con el % de
    sorteos en que cada uno queda en los `tops` primeros puestos (la provincia, con su mejor municipio) y su nota media
    y rango entre percentiles 5 y 95. Es un análisis de sensibilidad a los pesos, no un intervalo estadístico: no
    incluye el error de los datos."""
    en_ranking = tabla[tabla["estado"] == "en ranking"].reset_index(drop=True)
    valores = en_ranking[[f"nota_{f}" for f in FACTORES]].to_numpy(float)
    activos = np.flatnonzero(pesos.to_numpy(float) > 0)
    hay = ~np.isnan(valores[:, activos])
    notas0 = np.nan_to_num(valores[:, activos])
    rng = np.random.default_rng(semilla)
    pesos_sorteados = rng.dirichlet(concentracion * pesos.to_numpy(float)[activos], size=sorteos).T      # factores × sorteos
    with np.errstate(invalid="ignore", divide="ignore"):
        notas = (notas0 @ pesos_sorteados) / (hay.astype(float) @ pesos_sorteados)                       # municipios × sorteos
    orden = (-np.nan_to_num(notas, nan=-1)).argsort(axis=0, kind="stable")
    puesto = np.empty_like(orden)
    np.put_along_axis(puesto, orden, np.arange(len(en_ranking))[:, None].repeat(sorteos, axis=1), axis=0)
    municipios = pd.DataFrame({"codigo_ine": en_ranking["codigo_ine"], "municipio": en_ranking["municipio"],
                               "codigo_provincia": en_ranking["codigo_provincia"],
                               "nota_media": np.nanmean(notas, axis=1),
                               "nota_p5": np.nanpercentile(notas, 5, axis=1), "nota_p95": np.nanpercentile(notas, 95, axis=1),
                               "puesto_mediano": np.median(puesto, axis=1) + 1})
    for k in tops:
        municipios[f"pct_top{k}"] = 100 * (puesto < k).mean(axis=1)
    municipios = municipios.sort_values(["pct_top5", "nota_media"], ascending=False).reset_index(drop=True)
    # provincia: su mejor municipio en cada sorteo
    provincia_de = en_ranking["codigo_provincia"].to_numpy()
    codigos = np.unique(provincia_de)
    mejor = np.vstack([np.nanmax(np.where((provincia_de == c)[:, None], notas, -1), axis=0) for c in codigos])   # provincias × sorteos
    rango = (-mejor).argsort(axis=0, kind="stable").argsort(axis=0)
    provincias = pd.DataFrame({"codigo_provincia": codigos, "nota_media": mejor.mean(axis=1),
                               "nota_p5": np.percentile(mejor, 5, axis=1), "nota_p95": np.percentile(mejor, 95, axis=1)})
    for k in tops:
        provincias[f"pct_top{k}"] = 100 * (rango < k).mean(axis=1)
    nombres = {}
    if RUTA_PROVINCIAS.exists():
        nombres = pd.read_csv(RUTA_PROVINCIAS, dtype={"codigo_provincia": str},
                              encoding="utf-8-sig").set_index("codigo_provincia")["provincia"].to_dict()
    provincias.insert(1, "provincia", provincias["codigo_provincia"].map(nombres).fillna(provincias["codigo_provincia"]))
    return municipios, provincias.sort_values(["pct_top5", "nota_media"], ascending=False).reset_index(drop=True)


def marcar_estimados(tabla: pd.DataFrame, viabilidad: pd.DataFrame) -> pd.Series:
    """Texto con los factores cuyo dato es estimado (del municipio más cercano), por municipio."""
    estimados = pd.DataFrame({
        f: viabilidad[columnas].fillna(False).astype(bool).any(axis=1) if set(columnas) <= set(viabilidad.columns)
        else pd.Series(False, index=viabilidad.index)
        for f, columnas in ESTIMADOS.items()}, index=viabilidad.index)
    texto = estimados.apply(lambda fila: ", ".join(f for f in ESTIMADOS if fila[f]), axis=1)
    return tabla["codigo_ine"].map(pd.Series(texto.to_numpy(), index=viabilidad["codigo_ine"].to_numpy())).fillna("")


# ---------------- Logística (aparte) ----------------

def parecido_logistica(n_pliegues: int = 5) -> pd.Series:
    """Probabilidad (de 0 a 1) de la logística de Olalla (sin modificarla) de que cada municipio se parezca a
    los que ya tienen CPD. Fuera de pliegue: cada municipio se predice con un modelo entrenado sin
    los municipios de su provincia (StratifiedGroupKFold por provincias, semilla de config.yaml).
    En la tabla final se multiplica por 100 (0-100, como las notas). Con clases equilibradas, la probabilidad sirve para ordenar, no como porcentaje real."""
    from src.modelos.modelo_olalla import crear_modelo
    from src.validacion_modelos import CLAVE, cargar_conjunto, leer_semilla, separar_xy
    datos = cargar_conjunto()
    X, y, grupos = separar_xy(datos)
    probabilidad = np.zeros(len(datos))
    pliegues = StratifiedGroupKFold(n_splits=n_pliegues, shuffle=True, random_state=leer_semilla())
    for entrenamiento, fuera in pliegues.split(X, y, np.asarray(grupos)):
        modelo = clone(crear_modelo()).fit(X.iloc[entrenamiento], y[entrenamiento])
        probabilidad[fuera] = modelo.predict_proba(X.iloc[fuera])[:, list(modelo.classes_).index(1)]
    return pd.Series(probabilidad, index=datos[CLAVE].to_numpy(), name="parecido_logistica")


# ---------------- Construcción de la tabla ----------------

def cargar_notas() -> pd.DataFrame:
    """Las notas 0-100 de los 13 factores por municipio: los 7 de notas_factores.csv, pero con las notas de energía
    (red + mix regional), transporte (aeropuerto, autopista y puerto) y agua (coste, pérdidas, embalses y sequías) de notas_red_mercado.csv, que sustituyen a
    las antiguas, más mercado, paro, cobertura digital y capital humano de ese mismo CSV. Error claro, con el comando para generarlo, si falta algún archivo."""
    for ruta, comando in ((RUTA_NOTAS, "python run_pipeline.py"),
                          (RUTA_NOTAS_NUEVAS, "python run_pipeline.py")):
        if not ruta.exists():
            raise FileNotFoundError(f"Falta {ruta.relative_to(RAIZ)}. Se genera con `{comando}`.")
    tipos = {"codigo_ine": str, "codigo_provincia": str}
    base = pd.read_csv(RUTA_NOTAS, dtype=tipos, encoding="utf-8-sig")
    base = base[["codigo_ine", "municipio", "codigo_provincia", *[f"nota_{f}" for f in FACTORES_CSV]]]
    nuevas = pd.read_csv(RUTA_NOTAS_NUEVAS, dtype=tipos, encoding="utf-8-sig")
    nuevas = nuevas[["codigo_ine", *[f"nota_{f}" for f in FACTORES_REEMPLAZADOS + FACTORES_NUEVOS]]]
    # las notas antiguas de energía (mezclaba red y mix regional) y transporte (solo aeropuertos) se sustituyen
    base = base.drop(columns=[f"nota_{f}" for f in FACTORES_REEMPLAZADOS])
    for nombre, tabla in (("notas_factores.csv", base), ("notas_red_mercado.csv", nuevas)):
        if tabla["codigo_ine"].duplicated().any():
            raise ValueError(f"{nombre} tiene códigos INE repetidos")
    if set(base["codigo_ine"]) != set(nuevas["codigo_ine"]):
        raise ValueError("notas_factores.csv y notas_red_mercado.csv no tienen los mismos municipios")
    notas = base.merge(nuevas, on="codigo_ine", how="left", validate="one_to_one")
    if not RUTA_VIABILIDAD.exists():
        raise FileNotFoundError(f"Falta {RUTA_VIABILIDAD.relative_to(RAIZ)}. Se genera con `python run_pipeline.py`.")
    ambiental = pd.read_parquet(RUTA_VIABILIDAD, columns=["codigo_ine", "dim_regulatorio_ambiental"]).astype({"codigo_ine": str})
    ambiental = ambiental.rename(columns={"dim_regulatorio_ambiental": "nota_regulatorio_ambiental"})
    notas = notas.merge(ambiental, on="codigo_ine", how="left", validate="one_to_one")
    return corregir_clima_por_altitud(notas)


def corregir_clima_por_altitud(notas: pd.DataFrame, activo: bool | None = None) -> pd.DataFrame:
    """Sustituye nota_clima por la calculada con la temperatura y los días de calor corregidos por la altitud del
    municipio (src/clima_altitud.py). Se apaga con mejor_sitio.clima.ajuste_altitud: false en config.yaml. Si faltan
    los datos de altitud no se inventa nada: avisa y deja la nota de clima de notas_factores.csv (sin corregir)."""
    if activo is None:
        activo = bool(cargar_configuracion()["mejor_sitio"].get("clima", {}).get("ajuste_altitud", True))
    if not activo:
        return notas
    from src import clima_altitud
    try:
        nueva = clima_altitud.nota_clima()
    except FileNotFoundError as error:
        warnings.warn(f"El clima NO se corrige por altitud: {error}", UserWarning, stacklevel=2)
        return notas
    notas = notas.copy()
    notas["nota_clima"] = notas["codigo_ine"].map(nueva).fillna(notas["nota_clima"])
    return notas


def construir(configuracion: dict, perfil: str, sin=(), con_logistica: bool = True,
              peso_paro: float | None = None, filtro_cpd: bool | None = None,
              potencia_ti_mw: float | None = None, refrigeracion: str | None = None,
              wue_l_kwh: float | None = None) -> tuple[pd.DataFrame, pd.Series]:
    """Tabla de municipios con nota, estado, aportes y (opcional) la columna de la logística.
    `peso_paro` (parte de 1) sustituye al peso del paro del perfil. `filtro_cpd` (True/False; None = el de config.yaml)
    y `potencia_ti_mw` controlan el filtro de viabilidad del CPD de referencia (aplicar_viabilidad_cpd)."""
    if not RUTA_VIABILIDAD.exists():
        raise FileNotFoundError(f"Falta {RUTA_VIABILIDAD.relative_to(RAIZ)}. Se genera con "
                                "`python run_pipeline.py`.")
    notas = cargar_notas()
    viabilidad = pd.read_parquet(RUTA_VIABILIDAD)
    viabilidad["codigo_ine"] = viabilidad["codigo_ine"].astype(str)
    faltan = set(notas["codigo_ine"]) ^ set(viabilidad["codigo_ine"])
    if faltan:
        raise ValueError(f"Los municipios de notas_factores.csv y de viabilidad_olalla no coinciden ({len(faltan)} códigos)")
    pesos = pesos_del_perfil(configuracion, perfil, sin, peso_paro)
    tabla = pd.concat([notas, nota_global(notas, pesos)], axis=1)
    descartado = viabilidad.set_index("codigo_ine")["estado"].eq("descartado")
    tabla["descartado_espacio_protegido"] = tabla["codigo_ine"].map(descartado)
    tabla = aplicar_filtros(tabla, configuracion).drop(columns="descartado_espacio_protegido")
    tabla = aplicar_viabilidad_cpd(tabla, tabla["codigo_ine"], configuracion, potencia_ti_mw, filtro_cpd, refrigeracion, wue_l_kwh)
    tabla["datos_estimados"] = marcar_estimados(tabla, viabilidad)
    en_ranking = tabla["estado"] == "en ranking"
    tabla["ranking"] = tabla["nota_global"].where(en_ranking).rank(ascending=False, method="min")
    tabla["perfil"] = perfil
    comprobar_escala(pesos, tabla)
    if con_logistica:
        tabla["parecido_logistica"] = (100 * tabla["codigo_ine"].map(parecido_logistica())).round(1)
    return tabla, pesos


def guardar(tabla: pd.DataFrame, ruta: Path = RUTA_SALIDA) -> Path:
    """Guarda la tabla en data/gold/mejor_sitio.csv (primero los municipios en ranking, por nota)."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tabla.sort_values(["estado", "ranking", "codigo_ine"]).to_csv(ruta, index=False, encoding="utf-8-sig")
    return ruta


def por_provincia(tabla: pd.DataFrame) -> pd.DataFrame:
    """Mejor municipio de cada provincia entre los que están en el ranking: la nota de la
    provincia es la de su mejor municipio (es donde se pondría el CPD)."""
    en_ranking = tabla[tabla["estado"] == "en ranking"]
    mejores = en_ranking.sort_values(["nota_global", "codigo_ine"], ascending=[False, True]).drop_duplicates("codigo_provincia")
    nombres = {}
    if RUTA_PROVINCIAS.exists():
        nombres = pd.read_csv(RUTA_PROVINCIAS, dtype={"codigo_provincia": str},
                              encoding="utf-8-sig").set_index("codigo_provincia")["provincia"].to_dict()
    mejores = mejores.assign(provincia=mejores["codigo_provincia"].map(nombres).fillna(mejores["codigo_provincia"]))
    mejores["n_en_ranking"] = mejores["codigo_provincia"].map(en_ranking["codigo_provincia"].value_counts())
    return mejores.reset_index(drop=True)


# ---------------- Explicación ----------------

def por_que(fila: pd.Series, top: int = 2) -> str:
    """Frase corta: qué factores empujan más la nota, cuál es el más flojo y qué es estimado."""
    notas = {f: fila[f"nota_{f}"] for f in FACTORES if pd.notna(fila[f"nota_{f}"]) and fila.get(f"aporte_{f}", 1) > 0}   # solo los que cuentan
    aportes = {f: fila[f"aporte_{f}"] for f in notas}
    fuertes = sorted(aportes, key=aportes.get, reverse=True)[:top]
    debil = min(notas, key=notas.get)
    texto = ("pesa más: " + ", ".join(f"{f} ({notas[f]:.0f})" for f in fuertes)
             + f"; lo más flojo: {debil} ({notas[debil]:.0f})")
    if fila.get("datos_estimados"):
        texto += f"; estimado: {fila['datos_estimados']}"
    if fila.get("factores_sin_nota"):
        texto += f"; sin nota: {fila['factores_sin_nota']}"
    return texto


def mostrar_top(titulo: str, tabla: pd.DataFrame, etiqueta, top: int, logistica: bool) -> None:
    print(f"\n{titulo}")
    columnas_nota = [f"nota_{f}" for f in FACTORES]
    cabecera = f"{'#':>2} {etiqueta[0]:<30} {'nota':>5}  " + " ".join(f"{CORTO[f]:>5}" for f in FACTORES)
    print(cabecera + ("  parecido_CPD(0-100)" if logistica else ""))
    for posicion, (_, fila) in enumerate(tabla.head(top).iterrows(), start=1):
        notas = " ".join(f"{fila[c]:5.0f}" if pd.notna(fila[c]) else f"{'-':>5}" for c in columnas_nota)
        extra = f"  {fila['parecido_logistica']:.1f}" if logistica else ""
        print(f"{posicion:>2} {str(fila[etiqueta[1]])[:30]:<30} {fila['nota_global']:5.1f}  {notas}{extra}")
        print(f"     {por_que(fila)}")


def main() -> int:
    configuracion = cargar_configuracion()
    cfg = configuracion["mejor_sitio"]
    parser = argparse.ArgumentParser(description="Mejor sitio para un CPD (idoneidad por factores) con la logística aparte")
    parser.add_argument("--perfil", default=cfg.get("perfil_por_defecto", "equilibrada"),
                        help="perfil de pesos de config.yaml (equilibrada, energia_verde, conectividad, refrigeracion, bajo_riesgo)")
    parser.add_argument("--sin", nargs="*", default=[], metavar="FACTOR", help="excluye además estos factores (peso 0)")
    parser.add_argument("--con", nargs="*", default=[], metavar="FACTOR",
                        help="vuelve a incluir factores excluidos por defecto (p. ej. telecomunicaciones)")
    parser.add_argument("--peso-paro", type=float, default=None, metavar="PORCENTAJE",
                        help="peso del paro en la nota, en %% (0-100; por defecto el de config.yaml, 0): más paro = más nota")
    parser.add_argument("--sin-filtro-cpd", action="store_true",
                        help="no comprueba si el CPD de referencia cabe (red y agua del municipio)")
    parser.add_argument("--potencia-mw", type=float, default=None, metavar="MW",
                        help="potencia TI del CPD para el filtro (por defecto la de cpd_referencia en config.yaml)")
    parser.add_argument("--refrigeracion", default=None, choices=["aire", "evaporativa", "adiabatica", "inmersion"],
                        help="refrigeración del CPD para el filtro del agua (por defecto la de cpd_referencia)")
    parser.add_argument("--wue-l-kwh", type=float, default=None, metavar="L_POR_KWH",
                        help="litros de agua por kWh de TI (por defecto el de cpd_referencia)")
    parser.add_argument("--sensibilidad", action="store_true",
                        help="cuántos municipios pasan el filtro del CPD con 25/50/100 km y 50/100/200 %% de agua")
    parser.add_argument("--estabilidad", type=int, nargs="?", const=1000, default=None, metavar="SORTEOS",
                        help="estabilidad del Top al variar los pesos (por defecto 1000 sorteos de Dirichlet)")
    parser.add_argument("--top", type=int, default=cfg.get("top", 10))
    parser.add_argument("--sin-logistica", action="store_true", help="no calcula la columna de la logística (más rápido)")
    argumentos = parser.parse_args()
    pd.set_option("display.width", 220)
    warnings.filterwarnings("ignore", category=UserWarning)
    excluidos = sorted((set(cfg.get("factores_excluidos", [])) | set(argumentos.sin)) - set(argumentos.con))
    try:
        peso_paro = None if argumentos.peso_paro is None else argumentos.peso_paro / 100
        if peso_paro is not None and not 0 <= peso_paro < 1:
            raise ValueError("--peso-paro debe estar entre 0 y 100 (en %, sin llegar a 100)")
        tabla, pesos = construir(configuracion, argumentos.perfil, excluidos, not argumentos.sin_logistica, peso_paro,
                                filtro_cpd=False if argumentos.sin_filtro_cpd else None, potencia_ti_mw=argumentos.potencia_mw,
                                refrigeracion=argumentos.refrigeracion, wue_l_kwh=argumentos.wue_l_kwh)
    except (FileNotFoundError, ValueError) as error:
        print(f"ERROR: {error}")
        return 1
    logistica = "parecido_logistica" in tabla.columns

    print(f"Perfil: {argumentos.perfil} · pesos: " + ", ".join(f"{f} {p:.0%}" for f, p in pesos.items() if p > 0))
    print("Pesos renormalizados a suma 1: " + f"{pesos.sum():.2f}")
    if excluidos:
        print("Factores fuera de la nota: " + ", ".join(excluidos))
        if "telecomunicaciones" in excluidos:
            print("AVISO: telecomunicaciones se excluye por fuga: su nota usa n_cpd_50km y redes_max_50km, es decir, los "
                  "CPD que ya existen (--con telecomunicaciones para incluirla).")
    notas_ranking = tabla.loc[tabla["estado"] == "en ranking", "nota_global"]
    print(f"Nota global (0-100): mínima {notas_ranking.min():.1f} · mediana {notas_ranking.median():.1f} · "
          f"máxima {notas_ranking.max():.1f}")
    print(tabla["estado"].value_counts().to_string())
    if (tabla["viabilidad_cpd"] != "no comprobado").any():
        requisitos = requisitos_cpd(argumentos.potencia_mw, argumentos.refrigeracion, argumentos.wue_l_kwh, configuracion)
        print(f"Filtro del CPD ({requisitos['potencia_ti_mw']:g} MW TI → {requisitos['potencia_red_mw']:.1f} MW a la red y "
              f"{requisitos['agua_m3_anio']:,.0f} m³ de agua al año):".replace(",", "."))
        print(resumen_viabilidad_cpd(tabla).to_string())
    motivos = tabla.loc[tabla["estado"] == "excluido", "motivo"]
    otros = motivos[~motivos.str.startswith("el CPD")]
    print(otros.value_counts().to_string())
    print(f"el CPD no cabe (energía o agua, con su motivo en la columna motivo): {(~motivos.index.isin(otros.index)).sum()}")
    print("\nLa nota global es idoneidad por reglas; la columna parecido_CPD (logística) NO entra en la nota.")

    ranking = tabla[tabla["estado"] == "en ranking"].sort_values(["nota_global", "codigo_ine"], ascending=[False, True])
    mostrar_top(f"Top {argumentos.top} municipios", ranking, ("municipio", "municipio"), argumentos.top, logistica)
    provincias = por_provincia(tabla)
    mostrar_top(f"Top {argumentos.top} provincias (su mejor municipio)",
                provincias.assign(etiqueta=provincias["provincia"] + " · " + provincias["municipio"]),
                ("provincia · municipio", "etiqueta"), argumentos.top, logistica)

    if argumentos.sensibilidad:
        print("\nSensibilidad del filtro del CPD (municipios que siguen en el ranking):")
        print(sensibilidad_filtro_cpd(tabla, configuracion, argumentos.potencia_mw, argumentos.refrigeracion,
                                      argumentos.wue_l_kwh).to_string())
    if argumentos.estabilidad:
        est_mun, est_prov = estabilidad(tabla, pesos, argumentos.estabilidad)
        print(f"\nEstabilidad del Top con {argumentos.estabilidad} sorteos de pesos alrededor del perfil (% de sorteos en el Top 5 / Top 10):")
        print(est_mun.head(argumentos.top).assign(**{c: est_mun[c].round(1) for c in ("nota_media", "nota_p5", "nota_p95", "pct_top5", "pct_top10")})
              [["municipio", "pct_top5", "pct_top10", "nota_media", "nota_p5", "nota_p95"]].head(argumentos.top).to_string(index=False))
        print(est_prov.head(argumentos.top).round(1)[["provincia", "pct_top5", "pct_top10", "nota_media", "nota_p5", "nota_p95"]].to_string(index=False))
        est_mun.to_csv(RUTA_SALIDA.with_name("mejor_sitio_estabilidad.csv"), index=False, encoding="utf-8-sig")
    guardar(tabla)
    print(f"\nGuardado en {RUTA_SALIDA.relative_to(RAIZ)} ({len(tabla)} municipios)")
    print("\nAvisos:")
    for aviso in AVISOS:
        print(f"  - {aviso}")
    print("  - La idoneidad por reglas no se puede validar contra los CPD existentes (AUC-PR 0,008): mide otra cosa. "
          "El modelo de ML (logística) se evalúa con AUC-PR (`python run_pipeline.py --modelo-olalla`).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
