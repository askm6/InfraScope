"""Previsiones de las series que deciden si un CPD es rentable (issue #60, versión de Pol).

La versión que ya está en main es src/previsiones.py (de Olalla). Sus modelos entran aquí como
candidatos con autor «Olalla», así que los de los dos se comparan con el mismo reparto 60/20/20.

Series mensuales (data/raw, de REE y del MITECO):
  - precio_luz              precio medio del mercado eléctrico (spot), €/MWh, toda España
  - demanda_electrica       demanda eléctrica de España, MWh
  - demanda_electrica_ccaa  demanda eléctrica de cada comunidad, MWh
  - renovable_pct           % de la generación de cada comunidad que es renovable
  - embalses_pct            llenado de los embalses de cada cuenca, %
y el coste del agua de cada comunidad (INE), que es anual y solo tiene 5 datos.

Cómo se aprende (más detalle en docs/previsiones_pol.md):
  - Reparto 60/20/20 POR FECHAS: el 20 % más reciente (prueba) da la nota final y no se toca hasta el
    final. En el 80 % anterior (entrenamiento + validación) se valida AÑO A AÑO: se entrena hasta cada
    diciembre y se predice el año siguiente, que se compara con lo que pasó; gana el candidato con menos
    error medio en todos esos años. El futuro nunca entra en el entrenamiento.
  - Candidatos: cada uno con su nombre y su autor (lista CANDIDATOS). Cada persona del grupo puede añadir
    los suyos y el mismo reparto decide cuál es mejor.
  - El elegido se reentrena con toda la historia y prevé el horizonte pedido (5 a 30 años). Lo que pasa
    de lo evaluado (lo que dura la prueba) se marca como «extrapolado» y su intervalo se va abriendo.

Uso (desde la raíz del proyecto):
    python -m src.previsiones_pol        # -> data/gold/previsiones_pol.parquet, previsiones_pol_metricas.parquet
                                         #    y previsiones_pol_historia.parquet (lo observado, para la app)
"""
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd
import yaml

RAIZ = Path(__file__).resolve().parents[1]
RAW = RAIZ / "data" / "raw"
GOLD = RAIZ / "data" / "gold"
SALIDA = GOLD / "previsiones_pol.parquet"
SALIDA_METRICAS = GOLD / "previsiones_pol_metricas.parquet"
SALIDA_HISTORIA = GOLD / "previsiones_pol_historia.parquet"     # lo observado, para dibujarlo en la app

REPARTO = (0.6, 0.2, 0.2)          # entrenamiento, validación y prueba
MIN_MESES = 36                     # menos que esto no da para entrenar, validar y probar con estacionalidad
ESTACION = 12                      # meses de un año
Z_95 = 1.96                        # intervalo del 95 % (aproximado con el error de la prueba)
ANIOS_POR_DEFECTO = 30             # lo máximo que se puede elegir en el cuadro de mandos
RANGO_PLAUSIBLE = (0.5, 1.5)       # un mes cuyo valor se va de esto respecto a su mediana anual, roto
SEMANAS_MIN_MES = 3                # un mes de los embalses con menos lecturas está a medias
PORCENTAJE = (0, 100)


def _semilla():
    with open(RAIZ / "config" / "config.yaml", encoding="utf-8") as archivo:
        return int(yaml.safe_load(archivo)["semilla"])


SEMILLA = _semilla()


class SerieIncompleta(ValueError):
    """A la serie le faltan meses por en medio: hay que arreglar los datos antes de entrenar."""


class HistoriaInsuficiente(ValueError):
    """La serie es demasiado corta para entrenar, validar y probar."""


@dataclass(frozen=True)
class Serie:
    nombre: str
    ambito: str                    # España, una comunidad o una cuenca
    unidad: str
    valores: pd.Series             # índice mensual (PeriodIndex, freq M) -> valor
    limites: tuple | None = None   # (mínimo, máximo) físico, por ejemplo (0, 100) en porcentajes


@dataclass(frozen=True)
class Candidato:
    nombre: str
    autor: str
    prever: Callable[[pd.Series, int], np.ndarray]   # (historial, meses) -> los meses siguientes


# ---------------- Comprobaciones, reparto y métricas ----------------

def meses_que_faltan(valores):
    """Los meses que faltan entre el primero y el último de la serie."""
    completos = pd.period_range(valores.index.min(), valores.index.max(), freq="M")
    return sorted(set(completos) - set(valores.index))


def comprobar(serie):
    faltan = meses_que_faltan(serie.valores)
    if faltan:
        raise SerieIncompleta(f"A {serie.nombre} ({serie.ambito}) le faltan meses: "
                              f"{', '.join(str(m) for m in faltan[:6])}{'…' if len(faltan) > 6 else ''}.")
    if len(serie.valores) < MIN_MESES:
        raise HistoriaInsuficiente(f"{serie.nombre} ({serie.ambito}) solo tiene {len(serie.valores)} meses: hacen "
                                   f"falta al menos {MIN_MESES} para entrenar, validar y probar.")


def repartir(valores, reparto=REPARTO):
    """Entrenamiento, validación y prueba, en orden de fechas."""
    n = len(valores)
    corte_entrena = int(n * reparto[0])
    corte_valida = corte_entrena + int(n * reparto[1])
    return valores.iloc[:corte_entrena], valores.iloc[corte_entrena:corte_valida], valores.iloc[corte_valida:]


def metricas(reales, previstos):
    """MAE, RMSE y MAPE (%). El MAPE solo si ningún valor real es 0: con ceros saldría infinito."""
    reales, previstos = np.asarray(reales, float), np.asarray(previstos, float)
    error = previstos - reales
    mape = None if np.any(reales == 0) else float(np.mean(np.abs(error / reales)) * 100)
    return {"mae": float(np.mean(np.abs(error))), "rmse": float(np.sqrt(np.mean(error ** 2))), "mape": mape}


def _limitar(valores, limites):
    return np.clip(valores, *limites) if limites else valores


# ---------------- Candidatos ----------------

def estacional_ingenuo(historial, meses):
    """La referencia: cada mes repite el mismo mes del último año."""
    ultimo_anio = historial.to_numpy(float)[-ESTACION:]
    return np.resize(ultimo_anio, meses)


def holt_winters(historial, meses):
    """Suavizado exponencial con tendencia amortiguada y estacionalidad (Holt-Winters)."""
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        modelo = ExponentialSmoothing(historial.to_numpy(float), trend="add", damped_trend=True, seasonal="add",
                                      seasonal_periods=ESTACION, initialization_method="estimated").fit()
    return np.asarray(modelo.forecast(meses), float)


def sarima(historial, meses):
    """SARIMA(1,1,1)(0,1,1)12: la tendencia y la estacionalidad se quitan con diferencias."""
    from statsmodels.tsa.statespace.sarimax import SARIMAX
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        modelo = SARIMAX(historial.to_numpy(float), order=(1, 1, 1), seasonal_order=(0, 1, 1, ESTACION),
                         enforce_stationarity=False, enforce_invertibility=False).fit(disp=False, maxiter=200)
    return np.asarray(modelo.forecast(meses), float)


def _meses_del_anio(historial, meses):
    """Mes del año (1-12) de cada uno de los `meses` siguientes al historial."""
    ultimo = historial.index[-1]
    return np.array([(ultimo + paso).month for paso in range(1, meses + 1)])


def regresion_estacional(historial, meses):
    """Regresión lineal con tendencia y un efecto por mes del año."""
    from sklearn.linear_model import LinearRegression

    def matriz(t, mes):
        return np.column_stack([t, np.eye(ESTACION)[mes - 1][:, 1:]])

    t = np.arange(len(historial))
    modelo = LinearRegression().fit(matriz(t, historial.index.month.to_numpy()), historial.to_numpy(float))
    futuro = np.arange(len(historial), len(historial) + meses)
    return modelo.predict(matriz(futuro, _meses_del_anio(historial, meses)))


RETARDOS = (1, 2, 3, ESTACION)


def gradient_boosting(historial, meses):
    """Gradient boosting con los meses anteriores (1, 2, 3 y 12) y el mes del año como variables.
    Prevé mes a mes usando sus propias previsiones (recursivo)."""
    from sklearn.ensemble import GradientBoostingRegressor
    y, mes = historial.to_numpy(float), historial.index.month.to_numpy()
    filas = [[y[i - r] for r in RETARDOS] + [mes[i]] for i in range(max(RETARDOS), len(y))]
    modelo = GradientBoostingRegressor(n_estimators=300, max_depth=2, learning_rate=0.05, subsample=0.8,
                                       random_state=SEMILLA).fit(filas, y[max(RETARDOS):])
    serie = list(y)
    for mes_siguiente in _meses_del_anio(historial, meses):
        serie.append(float(modelo.predict([[serie[-r] for r in RETARDOS] + [mes_siguiente]])[0]))
    return np.array(serie[len(y):])


def theta(historial, meses):
    """Método Theta (ganó la competición de previsiones M3): quita las estaciones, mezcla una recta con un
    suavizado exponencial y las vuelve a poner."""
    from statsmodels.tsa.forecasting.theta import ThetaModel
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        modelo = ThetaModel(historial.to_numpy(float), period=ESTACION, method="additive").fit()
    return np.asarray(modelo.forecast(meses), float)


def stl_ets(historial, meses):
    """STL (separa estaciones, tendencia y resto de forma robusta a los valores raros) y suavizado
    exponencial con tendencia amortiguada sobre lo que queda."""
    from statsmodels.tsa.forecasting.stl import STLForecast
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        modelo = STLForecast(historial.to_numpy(float), ExponentialSmoothing, period=ESTACION, robust=True,
                             model_kwargs={"trend": "add", "damped_trend": True}).fit()
    return np.asarray(modelo.forecast(meses), float)


def combinacion(historial, meses):
    """La mediana de cinco modelos distintos: combinar previsiones suele fallar menos que cualquiera de ellas
    sola, porque los errores de unos compensan los de otros."""
    miembros = (estacional_ingenuo, holt_winters, sarima, theta, stl_ets)
    return np.median([miembro(historial, meses) for miembro in miembros], axis=0)


def media_anual(historial, meses):
    """Lo más prudente a largo plazo: la media de los últimos 12 meses, sin tendencia ni estaciones."""
    return np.full(meses, historial.to_numpy(float)[-ESTACION:].mean())


def _de_olalla(nombre_funcion):
    """Un modelo de src/previsiones.py (la versión de Olalla) como candidato de esta comparación: sus
    funciones reciben la serie con índice de fechas y devuelven una tabla con la columna «prevision»."""
    def prever(historial, meses):
        from src import previsiones as olalla
        serie = pd.Series(historial.to_numpy(float), index=historial.index.to_timestamp(), name="valor")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            resultado = getattr(olalla, nombre_funcion)(serie, meses)
        tabla = resultado[0] if isinstance(resultado, tuple) else resultado
        return tabla["prevision"].to_numpy(float)
    return prever


CANDIDATOS = [
    Candidato("estacional_ingenuo", "referencia", estacional_ingenuo),
    Candidato("media_anual", "Pol", media_anual),
    Candidato("holt_winters", "Pol", holt_winters),
    Candidato("sarima", "Pol", sarima),
    Candidato("regresion_estacional", "Pol", regresion_estacional),
    Candidato("gradient_boosting", "Pol", gradient_boosting),
    Candidato("theta", "Pol", theta),
    Candidato("stl_ets", "Pol", stl_ets),
    Candidato("combinacion", "Pol", combinacion),
    Candidato("holt_winters_olalla", "Olalla", _de_olalla("prevision_holt_winters")),
    Candidato("sarima_olalla", "Olalla", _de_olalla("prevision_sarima")),
]


# ---------------- Evaluación y previsión ----------------

MIN_MESES_VENTANA = 2 * ESTACION     # el primer año que se predice tiene detrás dos (Holt-Winters los necesita)


def inicio_prueba(valores, reparto=REPARTO):
    """Dónde empieza la prueba (el 20 % final, que no se toca hasta el final): meses de entrenamiento +
    validación."""
    entrena, valida, _ = repartir(valores, reparto)
    return len(entrena) + len(valida)


def ventanas(valores, hasta):
    """La validación año a año dentro de los `hasta` primeros meses: una pareja (meses con los que se
    entrena, mes hasta el que se predice) por año. Se entrena hasta cada diciembre (con al menos
    MIN_MESES_VENTANA meses detrás) y se predice el año siguiente, o lo que quede antes de la prueba.
    Así cada candidato se pone a prueba en muchos años, no en uno solo."""
    return [(i + 1, min(i + 1 + ESTACION, hasta)) for i, periodo in enumerate(valores.index[:hasta])
            if periodo.month == 12 and MIN_MESES_VENTANA <= i + 1 < hasta]


def _validar_ano_a_ano(serie, candidato, cortes):
    """Errores de un candidato en cada año de la validación. Devuelve las métricas (sobre todos los meses
    predichos y la media del MAE de cada año), el MAE de cada año y los años en los que ha fallado."""
    reales, previstos, por_anio, fallos = [], [], {}, []
    for entrena, fin in cortes:
        anio = serie.valores.index[entrena].year
        try:
            prevision = _limitar(candidato.prever(serie.valores.iloc[:entrena], fin - entrena), serie.limites)
        except Exception as error:   # noqa: BLE001 - un año que falla se apunta y se sigue con los demás
            fallos.append(f"{anio}: {type(error).__name__}")
            continue
        real = serie.valores.iloc[entrena:fin].to_numpy(float)
        reales.append(real)
        previstos.append(prevision)
        por_anio[anio] = metricas(real, prevision)["mae"]
    if not por_anio:
        return None, por_anio, fallos
    total = metricas(np.concatenate(reales), np.concatenate(previstos))
    return {**total, "mae": float(np.mean(list(por_anio.values())))}, por_anio, fallos


def evaluar(serie, candidatos=CANDIDATOS):
    """Una fila por candidato con su error en la validación año a año y en la prueba.
    - Validación: en el 80 % más antiguo, se entrena hasta cada diciembre y se predice el año siguiente;
      su MAE es la media de los de cada año. Se elige el candidato con menos MAE de validación.
    - Prueba: el candidato, entrenado con todo ese 80 %, predice el 20 % final, que no se ha tocado.
    Si un candidato falla en más de la mitad de los años o en la prueba, queda apuntado y no se elige."""
    comprobar(serie)
    hasta = inicio_prueba(serie.valores)
    cortes = ventanas(serie.valores, hasta)
    if not cortes:
        raise HistoriaInsuficiente(f"{serie.nombre} ({serie.ambito}) no tiene ningún año completo que validar.")
    historia, prueba = serie.valores.iloc[:hasta], serie.valores.iloc[hasta:]
    anios = f"{serie.valores.index[cortes[0][0]].year}–{serie.valores.index[cortes[-1][1] - 1].year}"
    filas = []
    for candidato in candidatos:
        fila = {"serie": serie.nombre, "ambito": serie.ambito, "candidato": candidato.nombre, "autor": candidato.autor,
                "n_historia": hasta, "n_prueba": len(prueba), "n_ventanas": len(cortes), "anios_validados": anios}
        validacion, por_anio, fallos = _validar_ano_a_ano(serie, candidato, cortes)
        fila["mae_por_anio"] = " · ".join(f"{a}: {m:.4g}" for a, m in por_anio.items())
        errores = [f"falla en {len(fallos)} de {len(cortes)} años ({', '.join(fallos)})"] if fallos else []
        if validacion and 2 * len(por_anio) >= len(cortes):
            fila.update({f"{k}_validacion": v for k, v in validacion.items()})
        try:
            en_prueba = _limitar(candidato.prever(historia, len(prueba)), serie.limites)
        except Exception as error:   # noqa: BLE001 - un candidato que falla se apunta y se sigue con los demás
            errores.append(f"prueba: {type(error).__name__}: {error}")
        else:
            fila.update({f"{k}_prueba": v for k, v in metricas(prueba, en_prueba).items()})
        fila["error"] = " · ".join(errores)
        filas.append(fila)
    tabla = pd.DataFrame(filas)
    for columna in ("mae_validacion", "rmse_validacion", "mape_validacion", "mae_prueba", "rmse_prueba", "mape_prueba"):
        tabla[columna] = pd.to_numeric(tabla[columna], errors="coerce") if columna in tabla else np.nan
    elegibles = tabla["mae_validacion"].where(tabla["mae_prueba"].notna())
    if elegibles.isna().all():
        raise RuntimeError(f"Ningún candidato ha funcionado con {serie.nombre} ({serie.ambito}).")
    tabla["elegido"] = tabla.index == elegibles.idxmin()
    return tabla


def prever_futuro(serie, candidato, anios, meses_evaluados, rmse):
    """Los `anios` × 12 meses siguientes a la historia, con el candidato reentrenado con toda ella.
    Los `meses_evaluados` primeros salen del modelo; después se repite el perfil de su último año
    («extrapolado»). Intervalo: ±1,96 × RMSE de la prueba, que crece con la raíz del tiempo pasado lo
    evaluado."""
    total = anios * ESTACION
    calculados = max(meses_evaluados, ESTACION)
    modelo = candidato.prever(serie.valores, calculados)
    perfil_desde = calculados - ESTACION
    valores = np.array([modelo[i] if i < meses_evaluados else modelo[perfil_desde + (i - perfil_desde) % ESTACION]
                        for i in range(total)])
    semiancho = Z_95 * rmse * np.sqrt(np.maximum(1, np.arange(1, total + 1) / meses_evaluados))
    fechas = pd.period_range(serie.valores.index[-1] + 1, periods=total, freq="M")
    return pd.DataFrame({
        "serie": serie.nombre, "ambito": serie.ambito, "unidad": serie.unidad, "frecuencia": "mensual",
        "fecha": fechas.to_timestamp(), "anio": fechas.year, "mes": fechas.month,
        "valor": _limitar(valores, serie.limites), "inferior": _limitar(valores - semiancho, serie.limites),
        "superior": _limitar(valores + semiancho, serie.limites), "extrapolado": np.arange(total) >= meses_evaluados,
        "modelo": candidato.nombre, "autor": candidato.autor, "corte": str(serie.valores.index[-1]),
    })


def precio_anual(previsiones):
    """Precio medio previsto de la luz de cada año (€/MWh), para la rentabilidad."""
    precio = previsiones[(previsiones["serie"] == "precio_luz") & (previsiones["ambito"] == "España")]
    return precio.groupby("anio")["valor"].mean()


def prever_coste_agua(agua, anios):
    """El coste del agua de cada comunidad solo tiene 5 datos (cada dos años): no da para aprender ni para
    un reparto 60/20/20. Se usa su tendencia lineal y se dice."""
    filas = []
    for ccaa, datos in agua.groupby("ccaa"):
        pendiente, corte = np.polyfit(datos["anio"], datos["coste_unitario_eur_m3"], 1)
        ultimo = int(datos["anio"].max())
        for anio in range(ultimo + 1, ultimo + anios + 1):
            filas.append({"serie": "coste_agua", "ambito": ccaa, "unidad": "€/m³", "frecuencia": "anual",
                          "anio": anio, "valor": max(0.0, pendiente * anio + corte), "extrapolado": True,
                          "modelo": f"tendencia_lineal (historia insuficiente: {len(datos)} datos)",
                          "autor": "referencia", "corte": str(ultimo)})
    return pd.DataFrame(filas)


# ---------------- Datos reales ----------------

def _leer(ruta, **opciones):
    if not ruta.exists():
        raise FileNotFoundError(f"No existe {ruta.relative_to(RAIZ)}: hay que descargar los datos (README).")
    return pd.read_csv(ruta, **opciones)


def _mensual(fechas, valores):
    return pd.Series(np.asarray(valores, float), index=pd.PeriodIndex(fechas, freq="M")).sort_index()


def _corte_comun(tabla):
    """Último mes en el que TODAS las columnas tienen dato y un valor plausible (dentro de RANGO_PLAUSIBLE
    respecto a la mediana de sus 12 meses anteriores). Desde julio de 2026 REE da datos rotos o a medias por
    comunidad, y así se quitan."""
    relacion = tabla / tabla.rolling(ESTACION, min_periods=6).median().shift(1)
    for mes in tabla.index[::-1]:
        completo = tabla.loc[mes].notna().all()
        plausible = relacion.loc[mes].fillna(1).between(*RANGO_PLAUSIBLE).all()
        if completo and plausible:
            return mes
    raise ValueError("No hay ningún mes completo y plausible.")


def _precio_luz():
    precios = _leer(RAW / "energia" / "ree_precios_horarios.csv")
    precios = precios[precios["serie"] == "Precio mercado spot"]
    momento = pd.to_datetime(precios["datetime"].str[:19])
    mensual = precios.groupby(momento.dt.to_period("M"))["precio_eur_mwh"].mean()
    ultimo = momento.max()
    if ultimo.day < ultimo.days_in_month:                      # el último mes está a medias
        mensual = mensual.drop(ultimo.to_period("M"))
    return Serie("precio_luz", "España", "€/MWh", mensual.astype(float))


def _demanda_espana():
    demanda = _leer(RAW / "energia" / "ree_demanda_nacional_mensual.csv")
    return Serie("demanda_electrica", "España", "MWh", _mensual(demanda["fecha"], demanda["demanda_mwh"]), (0, None))


def _por_ccaa(tabla, columna):
    indice = pd.PeriodIndex.from_fields(year=tabla["anio"], month=tabla["mes"], freq="M")
    return tabla.assign(mes_periodo=indice).pivot_table(index="mes_periodo", columns=columna, values=tabla.columns[-1])


def _demanda_y_renovables_ccaa():
    demanda = _leer(RAW / "energia" / "ree_demanda_ccaa_mensual.csv")
    demanda = _por_ccaa(demanda[["anio", "mes", "ccaa", "demanda_mwh"]], "ccaa")
    generacion = _leer(RAW / "energia" / "ree_generacion_renovable_ccaa_mensual.csv")
    generacion = generacion.assign(clave=generacion["ccaa"] + "|" + generacion["tipo"])
    generacion = _por_ccaa(generacion[["anio", "mes", "clave", "generacion_mwh"]], "clave")
    renovable = {ccaa: generacion[f"{ccaa}|Renovable"] for ccaa in demanda.columns}
    total = pd.DataFrame({ccaa: renovable[ccaa] + generacion[f"{ccaa}|No renovable"] for ccaa in demanda.columns})
    # La plausibilidad se mira en el total: la renovable sola cambia mucho de un mes a otro (agua, viento)
    corte = min(_corte_comun(demanda), _corte_comun(total))
    series = []
    for ccaa in demanda.columns:
        series.append(Serie("demanda_electrica_ccaa", ccaa, "MWh", demanda.loc[:corte, ccaa].astype(float), (0, None)))
        porcentaje = (renovable[ccaa] / total[ccaa] * 100).loc[:corte]
        series.append(Serie("renovable_pct", ccaa, "%", porcentaje.astype(float), PORCENTAJE))
    return series


def _embalses():
    embalses = _leer(RAW / "agua" / "embalses_semanal_2016_2026.csv")
    semanal = embalses.groupby(["fecha", "ambito_nombre"])[["agua_actual", "agua_total"]].sum()
    semanal = (semanal["agua_actual"] / semanal["agua_total"] * 100).rename("pct").reset_index()
    semanal["mes"] = pd.to_datetime(semanal["fecha"]).dt.to_period("M")
    series = []
    for cuenca, datos in semanal.groupby("ambito_nombre"):
        mensual = datos.groupby("mes")["pct"].agg(["mean", "size"])
        if mensual["size"].iloc[-1] < SEMANAS_MIN_MES:             # el último mes está a medias
            mensual = mensual.iloc[:-1]
        series.append(Serie("embalses_pct", cuenca, "%", mensual["mean"].astype(float), PORCENTAJE))
    return series


def cargar_series():
    return [_precio_luz(), _demanda_espana(), *_demanda_y_renovables_ccaa(), *_embalses()]


def cargar_agua():
    return _leer(RAW / "agua" / "ine_suministro_agua_ccaa_2016_2024.csv")


def historia(series, agua):
    """Lo observado de cada serie (lo mismo con lo que se entrenó, ya sin los meses rotos o a medias), para
    dibujarlo junto a la previsión en el cuadro de mandos sin volver a leer los datos de origen."""
    mensuales = [pd.DataFrame({"serie": s.nombre, "ambito": s.ambito, "unidad": s.unidad, "frecuencia": "mensual",
                               "fecha": s.valores.index.to_timestamp(), "anio": s.valores.index.year,
                               "valor": s.valores.to_numpy(float)}) for s in series]
    anuales = pd.DataFrame({"serie": "coste_agua", "ambito": agua["ccaa"].to_numpy(), "unidad": "€/m³",
                            "frecuencia": "anual", "fecha": pd.NaT, "anio": agua["anio"].astype(int).to_numpy(),
                            "valor": agua["coste_unitario_eur_m3"].astype(float).to_numpy()})
    return pd.concat([*mensuales, anuales], ignore_index=True)


def guardar_historia():
    """Escribe data/gold/previsiones_pol_historia.parquet (tarda unos segundos: no vuelve a entrenar nada)."""
    GOLD.mkdir(parents=True, exist_ok=True)
    historia(cargar_series(), cargar_agua()).to_parquet(SALIDA_HISTORIA, index=False)
    return SALIDA_HISTORIA


def _una_serie(serie, anios, candidatos):
    """Evalúa los candidatos en una serie y prevé `anios` con el elegido, reentrenado con toda la historia."""
    tabla = evaluar(serie, candidatos)
    elegido = tabla[tabla["elegido"]].iloc[0]
    candidato = next(c for c in candidatos if c.nombre == elegido["candidato"])
    return tabla, prever_futuro(serie, candidato, anios, int(elegido["n_prueba"]), elegido["rmse_prueba"])


def ejecutar(anios=ANIOS_POR_DEFECTO, series=None, candidatos=CANDIDATOS, nucleos=-1):
    """Evalúa todos los candidatos en cada serie y prevé `anios` con el elegido. Las series se reparten entre
    los núcleos del ordenador (`nucleos`=-1: todos), porque la validación año a año entrena muchas veces."""
    from joblib import Parallel, delayed
    lista = series if series is not None else cargar_series()
    resultados = Parallel(n_jobs=nucleos)(delayed(_una_serie)(serie, anios, candidatos) for serie in lista)
    agua = prever_coste_agua(cargar_agua(), anios) if series is None else pd.DataFrame()
    return (pd.concat([futuro for _, futuro in resultados] + [agua], ignore_index=True),
            pd.concat([tabla for tabla, _ in resultados], ignore_index=True))


def main():
    previsiones, tabla = ejecutar()
    GOLD.mkdir(parents=True, exist_ok=True)
    previsiones.to_parquet(SALIDA, index=False)
    tabla.to_parquet(SALIDA_METRICAS, index=False)
    guardar_historia()
    elegidos = tabla[tabla["elegido"]]
    print(f"{tabla[['serie', 'ambito']].drop_duplicates().shape[0]} series · candidatos elegidos: "
          f"{elegidos['candidato'].value_counts().to_dict()} -> {SALIDA}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
