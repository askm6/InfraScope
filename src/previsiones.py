"""Previsiones de series temporales para el simulador (issue #60).

Prepara series mensuales de demanda eléctrica, precio de la electricidad y reservas de
los embalses, compara tres modelos y guarda la previsión en la capa Gold:

  - Referencia estacional ("seasonal naive"): repite el valor del mismo mes del año anterior.
  - Holt-Winters: suavizado exponencial con nivel, tendencia amortiguada y estacionalidad.
  - SARIMA: ARIMA estacional; el orden se elige por AIC entre unos pocos candidatos.

La evaluación es cronológica: los últimos MESES_PRUEBA meses se separan como prueba y los
modelos solo se entrenan con los meses anteriores (así no hay fuga de información).
Después, el modelo con menor RMSE se vuelve a entrenar con toda la serie y proyecta
HORIZONTE_MESES meses (10 años). Ver docs/previsiones.md.

Uso, desde la raíz del proyecto:
    python -m src.previsiones                      # todas las series
    python -m src.previsiones --solo demanda       # solo demanda (también: precio, embalses)

Salidas en data/gold/:
    previsiones.parquet             previsión mes a mes de cada serie y modelo, con intervalo
    previsiones_evaluacion.parquet  comparación de modelos (MAE, RMSE, MAPE) y diagnósticos
    previsiones_series.parquet      las series mensuales históricas usadas para entrenar
"""
import argparse
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.tsa.exponential_smoothing.ets import ETSModel
from statsmodels.tsa.statespace.sarimax import SARIMAX

try:                                    # python -m src.previsiones
    from src.lago import DIR_DATOS, Capa, ruta
except ImportError:                     # python src/previsiones.py
    from lago import DIR_DATOS, Capa, ruta

# ---------------- Configuración ----------------
RUTA_DEMANDA_NACIONAL = DIR_DATOS / "raw/energia/ree_demanda_nacional_mensual.csv"
RUTA_DEMANDA_CCAA = DIR_DATOS / "raw/energia/ree_demanda_ccaa_mensual.csv"
RUTA_PRECIOS = DIR_DATOS / "raw/energia/ree_precios_horarios.csv"
RUTA_EMBALSES = DIR_DATOS / "raw/agua/embalses_semanal_2016_2026.csv"

# La demanda nacional llega hasta 2025-12. Los meses de 2026 por comunidad son
# provisionales en REE (p. ej. Cantabria tiene valores negativos en julio y agosto de 2026),
# así que se usa el mismo corte para todas las series de demanda: años completos 2016-2025.
ULTIMO_MES_DEMANDA = "2025-12"
SERIES_PRECIO = {"Precio mercado spot": "precio_spot", "PVPC": "precio_pvpc"}

ESTACIONALIDAD = 12            # datos mensuales: el patrón se repite cada 12 meses
MESES_PRUEBA = 24              # los 2 últimos años se reservan para evaluar
MIN_MESES_ENTRENAMIENTO = 36   # 3 ciclos estacionales; Holt-Winters necesita al menos 2
HORIZONTE_MESES = 120          # 10 años
NIVEL_CONFIANZA = 0.95

# Órdenes SARIMA candidatos: ((p, d, q), (P, D, Q)). Se elige el de menor AIC
# con los datos de entrenamiento. Pocos y sencillos para que sea rápido y explicable.
CANDIDATOS_SARIMA = [
    ((0, 1, 1), (0, 1, 1)),    # el modelo "airline" clásico
    ((1, 1, 1), (0, 1, 1)),
    ((1, 0, 0), (0, 1, 1)),
    ((1, 0, 1), (1, 0, 0)),
]

REFERENCIA = "referencia_estacional"
HOLT_WINTERS = "holt_winters"
SARIMA = "sarima"


class HistoriaInsuficiente(ValueError):
    """La serie no tiene meses suficientes para entrenar y evaluar los modelos."""


class MesesFaltantes(ValueError):
    """La serie tiene huecos: faltan meses entre el primero y el último."""


# ---------------- Preparación de las series ----------------
def a_serie_mensual(fechas, valores) -> pd.Series:
    """Serie con índice mensual (primer día de cada mes), ordenada y sin duplicados."""
    indice = pd.to_datetime(pd.Series(fechas)).dt.to_period("M").dt.to_timestamp()
    serie = pd.Series(pd.to_numeric(pd.Series(valores), errors="coerce").to_numpy(),
                      index=pd.DatetimeIndex(indice.to_numpy()), name="valor")
    if serie.index.duplicated().any():
        repetidos = sorted({f.strftime("%Y-%m") for f in serie.index[serie.index.duplicated()]})
        raise ValueError(f"Hay meses repetidos: {repetidos}")
    return serie.sort_index()


def meses_faltantes(serie: pd.Series) -> list[str]:
    """Meses (AAAA-MM) que faltan o no tienen valor entre el primer y el último mes."""
    if serie.empty:
        return []
    completo = pd.date_range(serie.index.min(), serie.index.max(), freq="MS")
    con_valor = serie.dropna().index
    return [f.strftime("%Y-%m") for f in completo if f not in con_valor]


def comprobar_serie(serie: pd.Series, nombre: str,
                    meses_prueba: int = MESES_PRUEBA,
                    min_entrenamiento: int = MIN_MESES_ENTRENAMIENTO) -> pd.Series:
    """Comprueba la serie ANTES de entrenar. Devuelve la serie con frecuencia mensual.

    Lanza MesesFaltantes si hay huecos y HistoriaInsuficiente si es demasiado corta.
    No se rellenan huecos: un valor inventado cambiaría la evaluación.
    """
    faltan = meses_faltantes(serie)
    if faltan:
        raise MesesFaltantes(f"{nombre}: faltan {len(faltan)} meses ({', '.join(faltan[:6])}"
                             f"{'...' if len(faltan) > 6 else ''}). Revisa los datos de origen.")
    minimo = min_entrenamiento + meses_prueba
    if len(serie) < minimo:
        raise HistoriaInsuficiente(
            f"{nombre}: solo hay {len(serie)} meses y hacen falta al menos {minimo} "
            f"({min_entrenamiento} para entrenar + {meses_prueba} para la prueba).")
    return serie.asfreq("MS")


def quitar_mes_incompleto(serie: pd.Series, ultima_fecha, dias_paso: int) -> pd.Series:
    """Quita el último mes si los datos de origen no llegan hasta su final.

    `ultima_fecha` es la fecha del último dato original y `dias_paso` la distancia entre
    datos (1/24 para horarios, 7 para semanales). Un mes a medias daría una media sesgada.
    """
    ultima_fecha = pd.Timestamp(ultima_fecha)
    fin_mes = ultima_fecha.to_period("M").to_timestamp(how="end")
    if ultima_fecha + pd.Timedelta(days=dias_paso) <= fin_mes:
        return serie.iloc[:-1]
    return serie


def preparar_demanda(ruta_nacional=RUTA_DEMANDA_NACIONAL, ruta_ccaa=RUTA_DEMANDA_CCAA,
                     ultimo_mes=ULTIMO_MES_DEMANDA) -> list[dict]:
    """Demanda eléctrica mensual (MWh) de España y de cada comunidad autónoma."""
    series = []
    nac = pd.read_csv(ruta_nacional, encoding="utf-8")
    s = a_serie_mensual(nac["fecha"], nac["demanda_mwh"])
    series.append({"serie": "demanda_nacional", "variable": "demanda_electrica",
                   "ambito": "España", "unidad": "MWh", "datos": s[:ultimo_mes]})

    ccaa = pd.read_csv(ruta_ccaa, encoding="utf-8")
    ccaa["fecha"] = pd.to_datetime(dict(year=ccaa["anio"], month=ccaa["mes"], day=1))
    for nombre, grupo in ccaa.groupby("ccaa"):
        s = a_serie_mensual(grupo["fecha"], grupo["demanda_mwh"])
        s = s.where(s > 0)              # una demanda <= 0 es imposible: se trata como hueco
        series.append({"serie": f"demanda_ccaa_{nombre}", "variable": "demanda_electrica",
                       "ambito": nombre.strip(), "unidad": "MWh", "datos": s[:ultimo_mes]})
    return series


def precio_mensual(precios: pd.DataFrame) -> pd.Series:
    """Media mensual del precio (€/MWh) de una serie horaria o cuarto-horaria.

    Las fechas se pasan a hora de España antes de agrupar por mes. Los precios negativos
    son reales en el mercado eléctrico (mucha renovable y poca demanda) y se conservan.
    """
    fechas = pd.to_datetime(precios["datetime"], utc=True).dt.tz_convert("Europe/Madrid")
    valores = pd.to_numeric(precios["precio_eur_mwh"], errors="coerce")
    mes = fechas.dt.tz_localize(None).dt.to_period("M").dt.to_timestamp()
    media = valores.groupby(mes.to_numpy()).mean()
    media.index = pd.DatetimeIndex(media.index)
    media.name = "valor"
    ultima = fechas.max().tz_localize(None)
    return quitar_mes_incompleto(media.sort_index(), ultima, dias_paso=1 / 24)


def preparar_precios(ruta_precios=RUTA_PRECIOS) -> list[dict]:
    """Precio medio mensual del mercado spot y del PVPC (€/MWh)."""
    df = pd.read_csv(ruta_precios, encoding="utf-8")
    series = []
    for nombre_ree, serie_id in SERIES_PRECIO.items():
        datos = df[df["serie"] == nombre_ree]
        if datos.empty:
            print(f"Aviso: no hay datos de la serie de precios '{nombre_ree}'")
            continue
        series.append({"serie": serie_id, "variable": "precio_electricidad",
                       "ambito": "España", "unidad": "€/MWh", "datos": precio_mensual(datos)})
    return series


def llenado_mensual(embalses: pd.DataFrame) -> pd.Series:
    """% de llenado mensual = reserva total / capacidad total de los embalses que informan.

    Primero se calcula el % de cada semana (suma de reservas / suma de capacidades) y
    después la media del mes. Una reserva mayor que la capacidad se recorta, como en agua.py.
    """
    df = embalses.dropna(subset=["fecha", "capacidad_hm3", "reserva_hm3"])
    df = df[(df["capacidad_hm3"] > 0) & (df["reserva_hm3"] >= 0)].copy()
    df["reserva_hm3"] = df["reserva_hm3"].clip(upper=df["capacidad_hm3"])
    semanal = df.groupby("fecha")[["reserva_hm3", "capacidad_hm3"]].sum()
    pct = (semanal["reserva_hm3"] / semanal["capacidad_hm3"] * 100).clip(0, 100)
    mensual = pct.groupby(pct.index.to_period("M").to_timestamp()).mean()
    mensual.index = pd.DatetimeIndex(mensual.index)
    mensual.name = "valor"
    return quitar_mes_incompleto(mensual.sort_index(), df["fecha"].max(), dias_paso=7)


def preparar_embalses(ruta_embalses=RUTA_EMBALSES) -> list[dict]:
    """% de llenado mensual de los embalses de España y de cada cuenca."""
    df = pd.read_csv(ruta_embalses, encoding="utf-8")
    df = df.rename(columns={"ambito_nombre": "cuenca", "embalse_nombre": "embalse",
                            "agua_total": "capacidad_hm3", "agua_actual": "reserva_hm3"})
    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    for col in ["capacidad_hm3", "reserva_hm3"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["cuenca"] = df["cuenca"].str.strip()
    df = df.drop_duplicates(subset=["fecha", "cuenca", "embalse"])

    series = [{"serie": "embalses_nacional", "variable": "llenado_embalses", "ambito": "España",
               "unidad": "%", "datos": llenado_mensual(df)}]
    for cuenca, grupo in df.groupby("cuenca"):
        series.append({"serie": f"embalses_{cuenca}", "variable": "llenado_embalses",
                       "ambito": cuenca, "unidad": "%", "datos": llenado_mensual(grupo)})
    return series


# ---------------- Modelos ----------------
def prevision_referencia(entrenamiento: pd.Series, pasos: int) -> pd.DataFrame:
    """Referencia estacional: cada mes futuro repite el mismo mes del último año observado."""
    ultimo_anio = entrenamiento.iloc[-ESTACIONALIDAD:].to_numpy()
    valores = np.resize(ultimo_anio, pasos)          # repite el ciclo de 12 meses
    indice = pd.date_range(entrenamiento.index[-1] + pd.DateOffset(months=1),
                           periods=pasos, freq="MS")
    return pd.DataFrame({"prevision": valores, "limite_inferior": np.nan,
                         "limite_superior": np.nan}, index=indice)


def _ajustar_holt_winters(datos: pd.Series):
    modelo = ETSModel(datos, error="add", trend="add", damped_trend=True,
                      seasonal="add", seasonal_periods=ESTACIONALIDAD)
    return modelo.fit(disp=False)


def prevision_holt_winters(entrenamiento: pd.Series, pasos: int) -> tuple[pd.DataFrame, str]:
    """Holt-Winters aditivo con tendencia amortiguada, con intervalo de confianza.

    La tendencia amortiguada se va aplanando con el tiempo: a 10 años es más prudente que
    prolongar una recta indefinidamente.
    """
    ajuste = _ajustar_holt_winters(entrenamiento)
    pred = ajuste.get_prediction(start=len(entrenamiento), end=len(entrenamiento) + pasos - 1)
    tabla = pred.summary_frame(alpha=1 - NIVEL_CONFIANZA)
    resultado = pd.DataFrame({"prevision": tabla["mean"].to_numpy(),
                              "limite_inferior": tabla["pi_lower"].to_numpy(),
                              "limite_superior": tabla["pi_upper"].to_numpy()},
                             index=pd.date_range(entrenamiento.index[-1] + pd.DateOffset(months=1),
                                                 periods=pasos, freq="MS"))
    return resultado, "ETS(A,Ad,A), m=12"


def elegir_orden_sarima(entrenamiento: pd.Series):
    """Prueba los órdenes candidatos y devuelve el de menor AIC (criterio de Akaike)."""
    mejor, mejor_aic = None, np.inf
    for orden, estacional in CANDIDATOS_SARIMA:
        try:
            ajuste = SARIMAX(entrenamiento, order=orden,
                             seasonal_order=(*estacional, ESTACIONALIDAD)).fit(disp=False)
        except (ValueError, np.linalg.LinAlgError):
            continue
        if np.isfinite(ajuste.aic) and ajuste.aic < mejor_aic:
            mejor, mejor_aic = (orden, estacional), ajuste.aic
    if mejor is None:
        raise ValueError("ningún orden SARIMA candidato se pudo ajustar")
    return mejor


def prevision_sarima(entrenamiento: pd.Series, pasos: int,
                     orden=None) -> tuple[pd.DataFrame, str]:
    """SARIMA con intervalo de confianza. Si no se da `orden`, se elige por AIC."""
    orden = orden or elegir_orden_sarima(entrenamiento)
    (p, d, q), (P, D, Q) = orden
    ajuste = SARIMAX(entrenamiento, order=(p, d, q),
                     seasonal_order=(P, D, Q, ESTACIONALIDAD)).fit(disp=False)
    pred = ajuste.get_forecast(steps=pasos)
    intervalo = pred.conf_int(alpha=1 - NIVEL_CONFIANZA)
    resultado = pd.DataFrame({"prevision": pred.predicted_mean.to_numpy(),
                              "limite_inferior": intervalo.iloc[:, 0].to_numpy(),
                              "limite_superior": intervalo.iloc[:, 1].to_numpy()},
                             index=pd.date_range(entrenamiento.index[-1] + pd.DateOffset(months=1),
                                                 periods=pasos, freq="MS"))
    return resultado, f"SARIMA({p},{d},{q})({P},{D},{Q})12"


# ---------------- Métricas ----------------
def mae(real, prevision) -> float:
    """Error absoluto medio: media de |real - previsión|, en las unidades de la serie."""
    return float(np.mean(np.abs(np.asarray(real) - np.asarray(prevision))))


def rmse(real, prevision) -> float:
    """Raíz del error cuadrático medio: penaliza más los errores grandes."""
    return float(np.sqrt(np.mean((np.asarray(real) - np.asarray(prevision)) ** 2)))


def mape(real, prevision) -> float:
    """Error porcentual absoluto medio (%). NaN si algún valor real es <= 0.

    Con valores reales cero el MAPE sería infinito, y con valores cercanos a cero o
    negativos (precios) el porcentaje no tiene sentido. En esos casos no se calcula.
    """
    real, prevision = np.asarray(real, dtype=float), np.asarray(prevision, dtype=float)
    if (real <= 0).any():
        return float("nan")
    return float(np.mean(np.abs((real - prevision) / real)) * 100)


# ---------------- Evaluación y previsión ----------------
def recortar_limites(tabla: pd.DataFrame, unidad: str) -> pd.DataFrame:
    """Respeta los límites físicos: un % de llenado está entre 0 y 100 y la demanda es >= 0.

    El precio no se recorta: puede ser negativo.
    """
    columnas = ["prevision", "limite_inferior", "limite_superior"]
    if unidad == "%":
        tabla[columnas] = tabla[columnas].clip(0, 100)
    elif unidad == "MWh":
        tabla[columnas] = tabla[columnas].clip(lower=0)
    return tabla


MODELOS = {
    REFERENCIA: lambda datos, pasos: (prevision_referencia(datos, pasos), "y(t) = y(t-12)"),
    HOLT_WINTERS: prevision_holt_winters,
    SARIMA: prevision_sarima,
}


def evaluar_serie(info: dict, meses_prueba: int = MESES_PRUEBA,
                  horizonte: int = HORIZONTE_MESES,
                  min_entrenamiento: int = MIN_MESES_ENTRENAMIENTO):
    """Evalúa los modelos de una serie y calcula su previsión a `horizonte` meses.

    Devuelve (evaluación, previsiones): dos DataFrames con una fila por modelo y una fila
    por modelo y mes futuro. Si la serie no pasa las comprobaciones, devuelve una única
    fila de diagnóstico y ninguna previsión.
    """
    base = {k: info[k] for k in ("serie", "variable", "ambito", "unidad")}
    try:
        datos = comprobar_serie(info["datos"], info["serie"], meses_prueba, min_entrenamiento)
    except (MesesFaltantes, HistoriaInsuficiente) as error:
        return pd.DataFrame([{**base, "estado": "sin_prevision", "mensaje": str(error)}]), \
            pd.DataFrame()

    entrenamiento, prueba = datos.iloc[:-meses_prueba], datos.iloc[-meses_prueba:]
    corte_prueba = entrenamiento.index[-1]
    evaluacion, previsiones = [], []
    for modelo, funcion in MODELOS.items():
        fila = {**base, "modelo": modelo, "n_entrenamiento": len(entrenamiento),
                "n_prueba": len(prueba), "fin_entrenamiento": corte_prueba,
                "inicio_prueba": prueba.index[0], "fin_prueba": prueba.index[-1]}
        try:
            with warnings.catch_warnings(record=True) as avisos:
                warnings.simplefilter("always")
                # 1) Evaluación: entrenar sin ver la prueba y comparar con lo ocurrido
                pred, parametros = funcion(entrenamiento, len(prueba))
                pred = recortar_limites(pred, info["unidad"])
                # 2) Previsión final: mismo modelo entrenado con toda la serie
                if modelo == SARIMA:   # se reutiliza el orden elegido con el entrenamiento
                    orden = _orden_desde_texto(parametros)
                    futuro, _ = prevision_sarima(datos, horizonte, orden)
                else:
                    futuro, _ = funcion(datos, horizonte)
                futuro = recortar_limites(futuro, info["unidad"])
            fila.update(parametros=parametros, estado="ok",
                        mae=mae(prueba, pred["prevision"]),
                        rmse=rmse(prueba, pred["prevision"]),
                        mape=mape(prueba, pred["prevision"]),
                        mensaje="; ".join(sorted({str(a.message)[:120] for a in avisos})) or None)
        except Exception as error:     # un modelo que falla no para el resto
            fila.update(estado="error", mensaje=f"{type(error).__name__}: {error}")
            evaluacion.append(fila)
            continue
        evaluacion.append(fila)
        futuro = futuro.rename_axis("fecha").reset_index()
        futuro.insert(0, "modelo", modelo)
        futuro["horizonte_meses"] = np.arange(1, horizonte + 1)
        previsiones.append(futuro)

    evaluacion = pd.DataFrame(evaluacion)
    correctos = evaluacion[evaluacion["estado"] == "ok"]
    # Gana el menor RMSE; si hay empate, el orden de MODELOS (el más sencillo primero)
    elegido = correctos.loc[correctos["rmse"].idxmin(), "modelo"] if len(correctos) else None
    evaluacion["seleccionado"] = evaluacion["modelo"] == elegido

    if not previsiones:
        return evaluacion, pd.DataFrame()
    previsiones = pd.concat(previsiones, ignore_index=True)
    for clave, valor in base.items():
        previsiones[clave] = valor
    previsiones["seleccionado"] = previsiones["modelo"] == elegido
    previsiones["fin_entrenamiento"] = datos.index[-1]          # fecha de corte del modelo final
    previsiones["nivel_confianza"] = NIVEL_CONFIANZA
    previsiones["dentro_horizonte_evaluado"] = previsiones["horizonte_meses"] <= meses_prueba
    columnas = ["serie", "variable", "ambito", "unidad", "modelo", "seleccionado",
                "fin_entrenamiento", "fecha", "horizonte_meses", "prevision",
                "limite_inferior", "limite_superior", "nivel_confianza",
                "dentro_horizonte_evaluado"]
    return evaluacion, previsiones[columnas]


def _orden_desde_texto(texto: str):
    """'SARIMA(1,1,1)(0,1,1)12' -> ((1, 1, 1), (0, 1, 1))."""
    partes = texto.replace("SARIMA", "").replace(")12", ")").strip("()").split(")(")
    no_estacional, estacional = (tuple(int(x) for x in p.split(",")) for p in partes)
    return no_estacional, estacional


# ---------------- Programa principal ----------------
PREPARADORES = {"demanda": preparar_demanda, "precio": preparar_precios,
                "embalses": preparar_embalses}


def series_a_tabla(series: list[dict]) -> pd.DataFrame:
    """Las series mensuales históricas en formato largo (una fila por serie y mes)."""
    filas = []
    for info in series:
        tabla = info["datos"].rename("valor").rename_axis("fecha").reset_index()
        for clave in ("serie", "variable", "ambito", "unidad"):
            tabla[clave] = info[clave]
        filas.append(tabla)
    return pd.concat(filas, ignore_index=True)[["serie", "variable", "ambito", "unidad",
                                                "fecha", "valor"]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Previsiones a 10 años (issue #60)")
    parser.add_argument("--solo", nargs="+", choices=list(PREPARADORES),
                        help="calcular solo estas variables")
    args = parser.parse_args(argv)

    series = []
    for nombre in args.solo or PREPARADORES:
        print(f"Preparando series de {nombre}...")
        series += PREPARADORES[nombre]()

    evaluaciones, previsiones = [], []
    for info in series:
        print(f"  {info['serie']} ({len(info['datos'])} meses)")
        evaluacion, prevision = evaluar_serie(info)
        evaluaciones.append(evaluacion)
        if not prevision.empty:
            previsiones.append(prevision)

    evaluacion = pd.concat(evaluaciones, ignore_index=True)
    salidas = {"previsiones_evaluacion": evaluacion, "previsiones_series": series_a_tabla(series)}
    if previsiones:
        salidas["previsiones"] = pd.concat(previsiones, ignore_index=True)
    for nombre, tabla in salidas.items():
        destino = ruta(nombre, Capa.GOLD)
        destino.parent.mkdir(parents=True, exist_ok=True)
        tabla.to_parquet(destino, index=False)
        print(f"Guardado {destino} ({len(tabla)} filas)")

    # Resumen por pantalla: modelo elegido de cada serie y las que no tienen previsión
    if "seleccionado" in evaluacion:
        elegidos = evaluacion[evaluacion["seleccionado"].fillna(False).astype(bool)]
    else:
        elegidos = evaluacion.iloc[0:0]
    if len(elegidos):
        print("\nModelo elegido por serie (menor RMSE en la prueba):")
        print(elegidos[["serie", "modelo", "mae", "rmse", "mape"]].to_string(index=False))
    sin_prevision = evaluacion[evaluacion["estado"] != "ok"]
    if len(sin_prevision):
        print("\nSeries o modelos sin previsión:")
        for _, fila in sin_prevision.iterrows():
            print(f"  - {fila['serie']} {fila.get('modelo') or ''}: {fila['mensaje']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
