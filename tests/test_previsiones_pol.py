"""Tests de las previsiones (issue #60, versión de Pol: src/previsiones_pol.py). Los primeros usan series inventadas; los del
final, los datos reales de REE y de los embalses (se saltan si no están)."""
import numpy as np
import pandas as pd
import pytest

from src import previsiones_pol as pv


def _mensual(valores, inicio="2016-01"):
    return pd.Series(np.asarray(valores, dtype=float), index=pd.period_range(inicio, periods=len(valores), freq="M"))


def _estacional(meses=120, nivel=100.0, tendencia=0.2, amplitud=10.0, ruido=1.0, semilla=0):
    rng = np.random.default_rng(semilla)
    t = np.arange(meses)
    return _mensual(nivel + tendencia * t + amplitud * np.sin(2 * np.pi * t / 12) + rng.normal(0, ruido, meses))


def _serie(valores, limites=None, nombre="prueba"):
    return pv.Serie(nombre, "España", "unidad", valores, limites)


# ---------------- Preparación de las series ----------------

def test_se_detectan_los_meses_que_faltan():
    valores = _estacional(60).drop(pd.Period("2018-03", "M"))
    assert pv.meses_que_faltan(valores) == [pd.Period("2018-03", "M")]
    with pytest.raises(pv.SerieIncompleta, match="2018-03"):
        pv.evaluar(_serie(valores))


def test_con_poca_historia_da_un_diagnostico_claro():
    with pytest.raises(pv.HistoriaInsuficiente, match="30 meses"):
        pv.evaluar(_serie(_estacional(30)))


def test_la_validacion_va_ano_a_ano_entrena_hasta_diciembre_y_predice_el_ano_siguiente():
    valores = _estacional(96)                                    # de enero de 2016 a diciembre de 2023
    hasta = pv.inicio_prueba(valores)                            # el 20 % final (la prueba) no se toca
    ventanas = pv.ventanas(valores, hasta)
    entrena, fin = ventanas[0]
    assert str(valores.index[entrena - 1]) == "2017-12"           # entrena con 2016 y 2017...
    assert (str(valores.index[entrena]), str(valores.index[fin - 1])) == ("2018-01", "2018-12")   # ...y predice 2018
    assert all(b[0] == a[0] + 12 for a, b in zip(ventanas, ventanas[1:]))   # cada vez, un año más de historia
    assert max(f for _, f in ventanas) <= hasta


def test_el_error_de_validacion_es_la_media_de_los_errores_de_cada_ano():
    valores = _estacional(96)
    tabla = pv.evaluar(_serie(valores), pv.CANDIDATOS[:2]).set_index("candidato")
    cortes = pv.ventanas(valores, pv.inicio_prueba(valores))
    maes = [pv.metricas(valores.iloc[e:f], pv.estacional_ingenuo(valores.iloc[:e], f - e))["mae"] for e, f in cortes]
    fila = tabla.loc["estacional_ingenuo"]
    assert fila["mae_validacion"] == pytest.approx(np.mean(maes))
    assert fila["n_ventanas"] == len(cortes) and fila["anios_validados"] == "2018–2022"
    assert fila["mae_por_anio"].startswith("2018: ")


def test_el_reparto_es_60_20_20_por_fechas():
    entrena, valida, prueba = pv.repartir(_estacional(100))
    assert (len(entrena), len(valida), len(prueba)) == (60, 20, 20)
    assert entrena.index.max() < valida.index.min() and valida.index.max() < prueba.index.min()


# ---------------- Candidatos y métricas ----------------

def test_el_estacional_ingenuo_repite_el_mismo_mes_del_ano_anterior():
    historial = _estacional(36)
    prevision = pv.estacional_ingenuo(historial, 15)
    assert np.allclose(prevision[:12], historial.iloc[-12:].to_numpy())
    assert np.allclose(prevision[12:], historial.iloc[-12:-9].to_numpy())


def test_el_mape_no_sale_infinito_si_hay_ceros():
    resultado = pv.metricas(np.array([0.0, 2.0]), np.array([1.0, 2.0]))
    assert resultado["mae"] == 0.5 and resultado["mape"] is None


def test_cada_candidato_da_tantos_valores_como_meses_pide():
    historial = _estacional(60)
    for candidato in pv.CANDIDATOS:
        prevision = candidato.prever(historial, 7)
        assert len(prevision) == 7 and np.isfinite(prevision).all(), candidato.nombre


def test_se_elige_el_candidato_con_menos_error_en_validacion():
    resultado = pv.evaluar(_serie(_estacional(96)))
    validos = resultado.dropna(subset=["mae_validacion"])
    elegido = resultado[resultado["elegido"]]
    assert len(elegido) == 1
    assert elegido["mae_validacion"].iloc[0] == validos["mae_validacion"].min()
    assert elegido["mae_prueba"].notna().all()


def test_un_candidato_que_falla_queda_apuntado_sin_parar_la_evaluacion():
    def roto(historial, meses):
        raise RuntimeError("no converge")
    candidatos = [*pv.CANDIDATOS[:1], pv.Candidato("roto", "prueba", roto)]
    resultado = pv.evaluar(_serie(_estacional(60)), candidatos).set_index("candidato")
    assert "no converge" in resultado.loc["roto", "error"]
    assert resultado.loc["estacional_ingenuo", "elegido"]


# ---------------- Previsión del futuro ----------------

def test_el_futuro_marca_lo_extrapolado_y_el_intervalo_se_abre():
    serie = _serie(_estacional(96))
    futuro = pv.prever_futuro(serie, pv.CANDIDATOS[0], anios=5, meses_evaluados=18, rmse=2.0)
    assert len(futuro) == 60
    assert not futuro["extrapolado"].iloc[:18].any() and futuro["extrapolado"].iloc[18:].all()
    ancho = futuro["superior"] - futuro["inferior"]
    assert (ancho.diff().dropna() >= -1e-9).all() and ancho.iloc[-1] > ancho.iloc[0]


def test_los_porcentajes_de_los_embalses_no_pasan_de_0_a_100():
    subiendo = _mensual(np.linspace(80, 99.5, 60) + 3 * np.sin(np.arange(60)))
    serie = _serie(subiendo, limites=(0, 100))
    futuro = pv.prever_futuro(serie, pv.CANDIDATOS[0], anios=10, meses_evaluados=12, rmse=5.0)
    assert futuro[["valor", "inferior", "superior"]].stack().between(0, 100).all()


def test_los_precios_negativos_se_aceptan_y_se_pueden_prever():
    precios = _estacional(72, nivel=5, amplitud=20)
    assert (precios < 0).any()
    resultado = pv.evaluar(_serie(precios))
    assert resultado["elegido"].sum() == 1


def test_el_precio_anual_resume_cada_ano_con_su_media():
    futuro = pd.DataFrame({"serie": "precio_luz", "ambito": "España", "anio": [2027] * 12 + [2028] * 12,
                           "valor": [10.0] * 12 + [20.0] * 12})
    anual = pv.precio_anual(futuro)
    assert anual.to_dict() == {2027: 10.0, 2028: 20.0}


def test_el_coste_del_agua_con_cinco_datos_usa_una_tendencia_y_lo_dice():
    agua = pd.DataFrame({"ccaa": "Madrid", "anio": [2016, 2018, 2020, 2022, 2024],
                         "coste_unitario_eur_m3": [1.0, 1.1, 1.2, 1.3, 1.4]})
    futuro = pv.prever_coste_agua(agua, anios=3)
    assert futuro["valor"].round(2).tolist() == [1.45, 1.5, 1.55]
    assert futuro["modelo"].str.contains("historia insuficiente").all()


def test_la_historia_guarda_lo_observado_de_cada_serie_para_dibujarlo_junto_a_la_prevision():
    """El cuadro de mandos enseña el pasado junto a lo previsto sin tener que volver a leer los datos de origen."""
    serie = _serie(_mensual([1.0, 2.0, 3.0], inicio="2026-08"), nombre="precio_luz")
    agua = pd.DataFrame({"ccaa": "Madrid", "anio": [2022, 2024], "coste_unitario_eur_m3": [1.3, 1.4]})
    historia = pv.historia([serie], agua)
    luz = historia[historia["serie"] == "precio_luz"]
    assert luz["valor"].tolist() == [1.0, 2.0, 3.0]
    assert luz["fecha"].dt.strftime("%Y-%m").tolist() == ["2026-08", "2026-09", "2026-10"]
    assert set(luz.columns) >= {"serie", "ambito", "unidad", "frecuencia", "fecha", "anio", "valor"}
    madrid = historia[historia["serie"] == "coste_agua"]
    assert madrid[["ambito", "anio", "valor"]].values.tolist() == [["Madrid", 2022, 1.3], ["Madrid", 2024, 1.4]]
    assert (madrid["frecuencia"] == "anual").all()


# ---------------- Con los datos reales ----------------

@pytest.fixture(scope="module")
def series():
    try:
        return {(s.nombre, s.ambito): s for s in pv.cargar_series()}
    except FileNotFoundError:
        pytest.skip("faltan los datos de REE o de los embalses")


def test_las_series_reales_son_mensuales_y_sin_huecos(series):
    for serie in series.values():
        assert pv.meses_que_faltan(serie.valores) == [], (serie.nombre, serie.ambito)
        assert len(serie.valores) >= pv.MIN_MESES


def test_se_quita_el_ultimo_mes_a_medias_y_lo_roto_de_ree(series):
    precio = series[("precio_luz", "España")].valores
    assert str(precio.index.min()) == "2016-01" and str(precio.index.max()) == "2026-10"
    demandas = [s for (nombre, _), s in series.items() if nombre == "demanda_electrica_ccaa"]
    assert len(demandas) == 17 and {str(s.valores.index.max()) for s in demandas} == {"2026-06"}
    assert all((s.valores > 0).all() for s in demandas)


def test_hay_series_de_renovables_y_embalses_en_porcentaje(series):
    renovables = [s for (nombre, _), s in series.items() if nombre == "renovable_pct"]
    embalses = [s for (nombre, _), s in series.items() if nombre == "embalses_pct"]
    assert len(renovables) == 17 and len(embalses) == 16
    assert all(s.valores.between(0, 100).all() and s.limites == (0, 100) for s in renovables + embalses)
