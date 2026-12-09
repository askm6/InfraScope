"""Tests del simulador de Pol: consumos de energía y agua (#61) y rentabilidad (#62), en
src/simulador_pol.py. Los del final usan los datos reales (se saltan si no están)."""
import numpy as np
import pandas as pd
import pytest

from src import simulador_pol as sim

# ---------------- Consumos (#61) ----------------


def test_1_mw_a_plena_carga_durante_un_ano_son_8760_mwh_antes_del_pue():
    assert sim.energia_ti_mwh(1, 1.0) == 8760


def test_el_pue_multiplica_la_energia_total():
    balance = sim.balance(potencia_mw=1, utilizacion=1.0, pue=1.5, wue_l_kwh=1.2)
    assert balance["energia_ti_mwh"] == 8760 and balance["energia_total_mwh"] == pytest.approx(13140)


def test_el_agua_es_la_energia_ti_por_el_wue_en_metros_cubicos():
    balance = sim.balance(potencia_mw=1, utilizacion=1.0, pue=1.5, wue_l_kwh=1.2)
    assert balance["agua_m3"] == pytest.approx(10512)          # 8.760 MWh × 1,2 l/kWh


def test_con_wue_0_no_se_gasta_agua():
    assert sim.balance(potencia_mw=1, utilizacion=1.0, pue=1.1, wue_l_kwh=0)["agua_m3"] == 0


@pytest.mark.parametrize("utilizacion", [0, -0.1, 1.2, float("nan")])
def test_una_utilizacion_no_valida_da_un_error_claro(utilizacion):
    with pytest.raises(ValueError, match="utilizaci"):
        sim.energia_ti_mwh(1, utilizacion)


def test_una_potencia_no_valida_da_un_error_claro():
    with pytest.raises(ValueError, match="potencia"):
        sim.energia_ti_mwh(0, 0.5)


def test_la_generacion_propia_se_resta_de_la_energia_que_viene_de_la_red():
    sin = sim.balance(potencia_mw=10, utilizacion=0.7, pue=1.35, wue_l_kwh=1.2)
    con = sim.balance(potencia_mw=10, utilizacion=0.7, pue=1.35, wue_l_kwh=1.2, fv_propia_mw=5)
    assert con["generacion_propia_mwh"] == pytest.approx(5 * sim.HORAS_ANIO * sim.supuestos()["factor_capacidad_fv"])
    assert con["energia_red_mwh"] == pytest.approx(sin["energia_red_mwh"] - con["generacion_propia_mwh"])


def test_hace_mas_calor_y_el_pue_sube_sobre_todo_con_aire():
    frio, calor = sim.pue_con_clima("aire", 13.0), sim.pue_con_clima("aire", 20.0)
    assert calor > frio
    referencia = sim.supuestos()["temperatura_referencia"]
    assert sim.pue_con_clima("aire", referencia) == sim.supuestos()["refrigeracion"]["aire"]["pue"]
    assert (sim.pue_con_clima("inmersion", 20) - sim.pue_con_clima("inmersion", 13)) < (calor - frio)


def _municipios():
    return pd.DataFrame({"codigo_ine": ["00001", "00002", "00003"], "tm_media": [13.0, 20.0, 16.0],
                         "coste_unitario_eur_m3": [1.5, 1.5, 2.5], "renta_persona": [15000, 15000, 15000],
                         "demanda_mwh_estimada": [100_000.0, 0.0, np.nan]})


def test_el_peso_en_la_demanda_local_no_engana_si_no_se_conoce():
    consumos = sim.consumos_municipios(_municipios(), inversion_meur=150, refrigeracion="evaporativa").set_index("codigo_ine")
    assert consumos.loc["00001", "peso_demanda_local_pct"] > 0
    assert np.isnan(consumos.loc["00002", "peso_demanda_local_pct"]) and np.isnan(consumos.loc["00003", "peso_demanda_local_pct"])
    assert consumos["demanda_local_estimada"].all()            # es una estimación regional, y se dice


def test_los_consumos_dan_las_columnas_que_espera_el_cuadro_de_mandos():
    consumos = sim.consumos_municipios(_municipios(), inversion_meur=150, refrigeracion="evaporativa",
                                       anios=10, precio_luz_eur_mwh=80)
    for columna in ("potencia_mw", "energia_gwh_anual", "agua_m3_anual", "coste_energia_meur", "coste_agua_meur",
                    "coste_operativo_meur"):
        assert columna in consumos and consumos[columna].notna().all(), columna
    assert consumos["potencia_mw"].iloc[0] == pytest.approx(10)  # 150 M€ / 15 M€ por MW


# ---------------- Rentabilidad (#62) ----------------

def test_roi_sin_descontar_del_ejemplo_de_la_issue():
    assert sim.indicadores([-100, 60, 60], tasa=0.08)["roi_pct"] == pytest.approx(20)


def test_el_van_coincide_con_un_calculo_independiente():
    assert sim.indicadores([-100, 60, 60], tasa=0.10)["van"] == pytest.approx(-100 + 60 / 1.1 + 60 / 1.1 ** 2)


def test_la_tir_hace_cero_el_van():
    tir = sim.indicadores([-100, 60, 60], tasa=0.08)["tir_pct"] / 100
    assert -100 + 60 / (1 + tir) + 60 / (1 + tir) ** 2 == pytest.approx(0, abs=1e-6)


def test_los_anos_para_recuperar_la_inversion():
    assert sim.indicadores([-100, 60, 60], tasa=0.08)["anios_recuperacion"] == pytest.approx(1 + 40 / 60)


def test_si_nunca_se_recupera_lo_dice():
    resultado = sim.indicadores([-100, 10, 10], tasa=0.08)
    assert resultado["anios_recuperacion"] is None
    assert any("no se recupera" in aviso for aviso in resultado["avisos"])


def test_una_tir_indefinida_o_ambigua_se_dice_claramente():
    sin_cambio = sim.indicadores([100, 10, 10], tasa=0.08)
    assert sin_cambio["tir_pct"] is None and any("TIR" in a for a in sin_cambio["avisos"])
    ambigua = sim.indicadores([-100, 230, -132], tasa=0.08)
    assert ambigua["tir_pct"] is None and any("ambigua" in a for a in ambigua["avisos"])


@pytest.mark.parametrize("tasa", [-1, float("nan"), 5])
def test_una_tasa_de_descuento_no_valida_da_un_error_claro(tasa):
    with pytest.raises(ValueError, match="tasa"):
        sim.indicadores([-100, 60, 60], tasa=tasa)


def test_un_horizonte_no_valido_o_sin_precios_da_un_error_claro():
    with pytest.raises(ValueError, match="años"):
        sim.flujos_municipios(_municipios(), inversion_meur=150, refrigeracion="aire", anios=0, precios_luz=[80])
    with pytest.raises(ValueError, match="precio"):
        sim.flujos_municipios(_municipios(), inversion_meur=150, refrigeracion="aire", anios=5, precios_luz=[80, 80])
    with pytest.raises(ValueError, match="precio"):
        sim.flujos_municipios(_municipios(), inversion_meur=150, refrigeracion="aire", anios=2, precios_luz=[80, np.nan])


def test_luz_mas_cara_da_menos_van_y_mas_ocupacion_da_mas():
    tabla = sim.sensibilidad(_municipios().iloc[[0]], inversion_meur=150, refrigeracion="evaporativa", anios=15,
                             precios_luz=[80] * 15)
    precio = tabla[tabla["variable"] == "precio_luz"].sort_values("factor")
    ocupacion = tabla[tabla["variable"] == "ocupacion"].sort_values("factor")
    assert precio["van_meur"].is_monotonic_decreasing and ocupacion["van_meur"].is_monotonic_increasing


def test_mas_calor_o_agua_mas_cara_dan_menos_rentabilidad():
    resultado = sim.rentabilidad_municipios(_municipios(), inversion_meur=150, refrigeracion="evaporativa", anios=15,
                                            precios_luz=[80] * 15).set_index("codigo_ine")
    assert resultado.loc["00002", "van_meur"] < resultado.loc["00001", "van_meur"]          # más calor
    assert resultado.loc["00003", "van_meur"] < resultado.loc["00001", "van_meur"]          # agua más cara y más calor
    for columna in ("van_meur", "tir_pct", "anios_recuperacion", "roi_pct"):
        assert columna in resultado


def test_un_presupuesto_que_no_cuadra_con_la_capacidad_avisa():
    pequeno = sim.rentabilidad_municipios(_municipios().iloc[[0]], inversion_meur=5, refrigeracion="aire", anios=5,
                                          precios_luz=[80] * 5)
    assert "potencia" in pequeno["avisos"].iloc[0]


# ---------------- Con los datos reales ----------------

@pytest.fixture(scope="module")
def municipios():
    try:
        return sim.cargar_municipios()
    except FileNotFoundError:
        pytest.skip("faltan los datos del cuadro de mandos")


def test_con_los_datos_reales_sale_la_rentabilidad_de_todos_los_municipios(municipios):
    resultado = sim.rentabilidad_municipios(municipios, inversion_meur=450, refrigeracion="evaporativa", anios=20,
                                            precios_luz=[70] * 20)
    assert len(resultado) == 8132 and np.isfinite(resultado["van_meur"]).all()
    assert resultado["van_meur"].nunique() > 100            # cambia de un municipio a otro (clima, agua, personal)
