import numpy as np
import pandas as pd
import pytest

from src import previsiones as p


def serie_estacional(meses=72, inicio="2016-01", nivel=100.0, pendiente=0.2):
    """Serie mensual sintética: tendencia suave + estacionalidad de 12 meses + ruido."""
    fechas = pd.date_range(inicio, periods=meses, freq="MS")
    t = np.arange(meses)
    ruido = np.random.default_rng(0).normal(0, 1, meses)
    valores = nivel + pendiente * t + 10 * np.sin(2 * np.pi * t / 12) + ruido
    return pd.Series(valores, index=fechas, name="valor")


def info(datos, unidad="MWh"):
    return {"serie": "prueba", "variable": "demanda_electrica", "ambito": "España",
            "unidad": unidad, "datos": datos}


# ---------- Referencia estacional ----------
def test_referencia_repite_el_mismo_mes_del_anio_anterior():
    serie = serie_estacional(meses=36)

    pred = p.prevision_referencia(serie, pasos=15)

    # Enero del año siguiente = enero del último año, y así con cada mes
    assert pred.index[0] == pd.Timestamp("2019-01-01")
    np.testing.assert_allclose(pred["prevision"].iloc[:12], serie.iloc[-12:].to_numpy())
    # Más allá de 12 meses vuelve a repetir el último año observado
    np.testing.assert_allclose(pred["prevision"].iloc[12:], serie.iloc[-12:-9].to_numpy())


# ---------- Comprobaciones antes de entrenar ----------
def test_detecta_meses_faltantes_antes_de_entrenar():
    serie = serie_estacional().drop(pd.Timestamp("2018-05-01"))

    assert p.meses_faltantes(serie) == ["2018-05"]
    with pytest.raises(p.MesesFaltantes, match="2018-05"):
        p.comprobar_serie(serie, "prueba")


def test_un_valor_vacio_cuenta_como_mes_faltante():
    serie = serie_estacional()
    serie.iloc[10] = np.nan

    assert p.meses_faltantes(serie) == ["2016-11"]


def test_historia_insuficiente_da_un_diagnostico_claro():
    serie = serie_estacional(meses=30)

    with pytest.raises(p.HistoriaInsuficiente, match="solo hay 30 meses"):
        p.comprobar_serie(serie, "prueba", meses_prueba=24, min_entrenamiento=36)

    evaluacion, previsiones = p.evaluar_serie(info(serie))
    assert evaluacion["estado"].tolist() == ["sin_prevision"]
    assert "30 meses" in evaluacion["mensaje"].iloc[0]
    assert previsiones.empty


def test_meses_repetidos_dan_error():
    with pytest.raises(ValueError, match="repetidos"):
        p.a_serie_mensual(["2020-01-01", "2020-01-15"], [1, 2])


def test_quita_el_ultimo_mes_si_esta_incompleto():
    serie = pd.Series([1.0, 2.0], index=pd.date_range("2026-10-01", periods=2, freq="MS"))

    # Dato semanal del 3 de noviembre: noviembre está a medias
    assert len(p.quitar_mes_incompleto(serie, "2026-11-03", dias_paso=7)) == 1
    # Dato semanal del 27 de noviembre: la semana llega a final de mes
    assert len(p.quitar_mes_incompleto(serie, "2026-11-27", dias_paso=7)) == 2


# ---------- Métricas ----------
def test_metricas_basicas():
    real, pred = [10, 20, 30], [12, 18, 30]

    assert p.mae(real, pred) == pytest.approx(4 / 3)
    assert p.rmse(real, pred) == pytest.approx(np.sqrt(8 / 3))
    assert p.mape(real, pred) == pytest.approx((20 + 10 + 0) / 3)


def test_mape_con_valores_reales_cero_no_es_infinito():
    resultado = p.mape([0, 10, 20], [1, 11, 19])

    assert np.isnan(resultado)
    assert not np.isinf(resultado)


# ---------- Límites físicos y precios negativos ----------
def test_porcentaje_de_embalses_entre_0_y_100():
    embalses = pd.DataFrame({
        "fecha": pd.to_datetime(["2020-01-07", "2020-01-07", "2020-01-14", "2020-01-14",
                                 "2020-01-21", "2020-01-28"]),
        "capacidad_hm3": [100.0, 50.0, 100.0, 50.0, 100.0, 100.0],
        "reserva_hm3": [150.0, 50.0, 80.0, 20.0, -5.0, 60.0],   # 150 > capacidad, -5 imposible
    })

    llenado = p.llenado_mensual(embalses)

    assert llenado.between(0, 100).all()
    # Semana 1: (100 + 50) / 150 = 100 %; semana 2: 100 / 150; semana 3 descartada; semana 4: 60 %
    esperado = np.mean([100, 100 / 150 * 100, 60])
    assert llenado.iloc[0] == pytest.approx(esperado)


def test_la_prevision_de_un_porcentaje_se_recorta_a_0_100():
    tabla = pd.DataFrame({"prevision": [105.0, 50.0], "limite_inferior": [-3.0, 40.0],
                          "limite_superior": [120.0, 60.0]})

    recortada = p.recortar_limites(tabla, "%")

    assert recortada.min().min() >= 0
    assert recortada.max().max() <= 100


def test_los_precios_negativos_se_conservan():
    precios = pd.DataFrame({
        "datetime": ["2024-04-01T00:00:00.000+02:00", "2024-04-01T01:00:00.000+02:00",
                     "2024-04-30T23:00:00.000+02:00"],
        "serie": "Precio mercado spot",
        "precio_eur_mwh": [-2.0, -1.0, 6.0],
    })

    mensual = p.precio_mensual(precios)
    tabla = p.recortar_limites(pd.DataFrame({"prevision": [-1.0], "limite_inferior": [-5.0],
                                             "limite_superior": [3.0]}), "€/MWh")

    assert mensual.loc["2024-04-01"] == pytest.approx(1.0)     # (-2 - 1 + 6) / 3
    assert tabla["limite_inferior"].iloc[0] == -5.0            # el precio no se recorta


# ---------- Evaluación completa ----------
def test_evaluacion_cronologica_y_prevision_a_10_anios():
    serie = serie_estacional(meses=72)

    evaluacion, previsiones = p.evaluar_serie(info(serie), meses_prueba=24, horizonte=120)

    assert set(evaluacion["modelo"]) == {p.REFERENCIA, p.HOLT_WINTERS, p.SARIMA}
    assert (evaluacion["estado"] == "ok").all()
    assert evaluacion["seleccionado"].sum() == 1
    # La prueba son los 24 últimos meses y el entrenamiento termina justo antes
    assert (evaluacion["n_entrenamiento"] == 48).all()
    assert (evaluacion["fin_entrenamiento"] == serie.index[47]).all()
    assert (evaluacion["inicio_prueba"] == serie.index[48]).all()
    # 120 meses de previsión por modelo, empezando el mes siguiente al último dato
    por_modelo = previsiones.groupby("modelo")
    assert (por_modelo.size() == 120).all()
    assert (por_modelo["fecha"].min() == pd.Timestamp("2022-01-01")).all()
    assert previsiones["dentro_horizonte_evaluado"].sum() == 3 * 24
    # Los modelos estadísticos dan intervalo; la referencia no
    con_intervalo = previsiones[previsiones["modelo"] != p.REFERENCIA]
    assert con_intervalo[["limite_inferior", "limite_superior"]].notna().all().all()
    assert (con_intervalo["limite_inferior"] <= con_intervalo["prevision"]).all()
