import math

import pandas as pd
import pytest

from src.cpd import CPD
from src.simulador import (
    ESTADO_REGIONAL,
    NO_DETERMINABLE,
    NO_DISPONIBLE,
    Hipotesis,
    HipotesisFinancieras,
    agua_refrigeracion_m3,
    calcular_balance,
    cargar_finanzas,
    cargar_hipotesis,
    comprobar_declarado,
    comprobar_presupuesto,
    evaluar_inversion,
    ordenar_escenarios,
    payback,
    roi,
    sensibilidad,
    tasa_real,
    tir,
    van,
    emisiones_indirectas_tco2,
    energia_ti_mwh,
    energia_total_mwh,
    factor_emision,
    generacion_propia_mwh,
    impacto_local,
    m3_anio_a_litros_dia,
    porcentaje_impacto,
)


def cpd_basico(**cambios):
    """CPD de 1 MW TI sin generación propia (para cuentas fáciles de hacer a mano)."""
    parametros = dict(potencia_ti_mw=1, pue=1.5, renovable_requerida_pct=50, fv_propia_mw=0,
                      eolica_propia_mw=0, wue_l_kwh=1.2)
    parametros.update(cambios)
    return CPD(**parametros)


# ---------------- Energía ----------------

def test_1_mw_a_plena_carga_todo_el_anio_son_8760_mwh():
    assert energia_ti_mwh(1, 1.0) == 8760


def test_energia_total_aplica_el_pue():
    assert energia_total_mwh(8760, 1.5) == pytest.approx(13140)


@pytest.mark.parametrize("utilizacion", [0, -0.1, 1.01, math.nan, True, "0.7"])
def test_utilizacion_no_valida_da_error_claro(utilizacion):
    with pytest.raises((ValueError, TypeError), match="utilizacion"):
        energia_ti_mwh(1, utilizacion)


@pytest.mark.parametrize("utilizacion", [0, 1.5])
def test_hipotesis_rechaza_utilizacion_fuera_de_rango(utilizacion):
    with pytest.raises(ValueError, match="utilizacion"):
        Hipotesis(utilizacion=utilizacion)


def test_pue_menor_que_1_da_error():
    with pytest.raises(ValueError, match="pue"):
        energia_total_mwh(100, 0.9)


# ---------------- Agua y conversiones ----------------

def test_agua_mwh_por_l_kwh_son_m3():
    # 8.760 MWh = 8.760.000 kWh; × 1,2 L/kWh = 10.512.000 L = 10.512 m³
    assert agua_refrigeracion_m3(8760, 1.2) == pytest.approx(10512)


def test_wue_cero_no_consume_agua():
    assert agua_refrigeracion_m3(8760, 0) == 0


def test_m3_al_anio_a_litros_al_dia():
    assert m3_anio_a_litros_dia(365) == pytest.approx(1000)


# ---------------- Balance completo ----------------

def test_balance_coincide_con_el_calculo_a_mano():
    balance = calcular_balance(cpd_basico(), Hipotesis(utilizacion=1.0))

    assert balance.energia_ti_mwh == pytest.approx(8760)
    assert balance.energia_total_mwh == pytest.approx(13140)
    assert balance.agua_m3_anio == pytest.approx(10512)
    assert balance.agua_l_dia == pytest.approx(28800)
    assert balance.generacion_propia_mwh == 0
    assert balance.energia_red_mwh == pytest.approx(13140)
    assert balance.renovable_requerida_mwh == pytest.approx(6570)
    assert balance.renovable_a_contratar_mwh == pytest.approx(6570)
    assert balance.avisos == ()


def test_generacion_propia_con_horas_equivalentes():
    cpd = cpd_basico(fv_propia_mw=1)
    balance = calcular_balance(cpd, Hipotesis(utilizacion=1.0, horas_equivalentes_fv=1000))

    assert balance.generacion_propia_mwh == pytest.approx(1000)
    assert balance.energia_red_mwh == pytest.approx(12140)
    assert balance.excedente_propio_mwh == 0
    assert balance.renovable_a_contratar_mwh == pytest.approx(5570)


def test_excedente_si_la_produccion_propia_supera_el_consumo():
    cpd = cpd_basico(eolica_propia_mw=10)
    balance = calcular_balance(cpd, Hipotesis(utilizacion=1.0, horas_equivalentes_eolica=2000))

    assert balance.energia_red_mwh == 0
    assert balance.excedente_propio_mwh == pytest.approx(20000 - 13140)
    assert balance.renovable_a_contratar_mwh == 0


def test_sin_horas_equivalentes_la_produccion_propia_no_se_inventa():
    balance = calcular_balance(cpd_basico(fv_propia_mw=5), Hipotesis(utilizacion=1.0))

    assert balance.generacion_propia_mwh is None
    assert balance.energia_red_mwh == pytest.approx(13140)
    assert balance.avisos


def test_generacion_sin_potencia_es_cero_aunque_falten_horas():
    assert generacion_propia_mwh(0, None) == 0


def test_consumo_declarado_incoherente_da_error():
    cpd = cpd_basico(consumo_anual_previsto_mwh=20000)

    with pytest.raises(ValueError, match="consumo_anual_previsto_mwh"):
        calcular_balance(cpd, Hipotesis(utilizacion=1.0))


def test_agua_declarada_incoherente_da_error():
    cpd = cpd_basico(agua_refrigeracion_l_dia=1000)

    with pytest.raises(ValueError, match="agua_refrigeracion_l_dia"):
        calcular_balance(cpd, Hipotesis(utilizacion=1.0))


def test_consumo_declarado_dentro_de_la_tolerancia_se_acepta():
    cpd = cpd_basico(consumo_anual_previsto_mwh=13500)          # +2,7 %

    balance = calcular_balance(cpd, Hipotesis(utilizacion=1.0, tolerancia_consumo_pct=5))

    assert balance.energia_total_mwh == pytest.approx(13140)    # manda el calculado


def test_declarado_cero_con_calculado_cero_cuadra():
    comprobar_declarado(0, 0, 5, "agua")


# ---------------- Emisiones ----------------

def test_factor_de_emision_usa_el_ultimo_anio_completo():
    meses = [f"2024-{m:02d}" for m in range(1, 13)] + ["2025-01"]
    emisiones = pd.DataFrame({"fecha": meses, "emisiones_tco2": [10.0] * 13})
    demanda = pd.DataFrame({"fecha": meses, "demanda_mwh": [100.0] * 13})

    factor = factor_emision(emisiones, demanda)

    assert factor.anio == 2024
    assert factor.tco2_por_mwh == pytest.approx(0.1)
    assert emisiones_indirectas_tco2(1000, factor) == pytest.approx(100)


# ---------------- Impacto local ----------------

def test_consumo_territorial_desconocido_o_cero_no_da_porcentaje():
    assert porcentaje_impacto(100, None) == (None, "Falta el consumo del municipio.")
    assert porcentaje_impacto(100, math.nan)[0] is None
    assert porcentaje_impacto(100, 0)[0] is None
    assert porcentaje_impacto(100, 1000)[0] == pytest.approx(10)


def test_impacto_local_identifica_estimaciones_y_huecos():
    indicadores = pd.DataFrame({
        "municipio": ["Con datos", "Sin demanda", "Sin población"],
        "demanda_mwh": [131400.0, None, 1000.0],
        "anio_energia": [2025, 2025, 2025],
        "suministro_l_hab_dia": [200.0, 200.0, 200.0],
        "poblacion": [1000, 1000, 0],
        "anio_agua": [2024, 2024, 2024],
        "anio_poblacion": [2025, 2025, 2025],
    }, index=pd.Index(["00001", "00002", "00003"], name="codigo_ine"))
    balance = calcular_balance(cpd_basico(), Hipotesis(utilizacion=1.0))

    impacto = impacto_local(balance, indicadores)

    con_datos = impacto.loc["00001"]
    assert con_datos["impacto_energia_pct"] == pytest.approx(10)
    # 200 L/hab/día × 1.000 hab × 365 días = 73.000 m³
    assert con_datos["agua_municipio_m3"] == pytest.approx(73000)
    assert con_datos["impacto_agua_pct"] == pytest.approx(10512 / 73000 * 100)
    assert con_datos["estado_energia"] == ESTADO_REGIONAL
    assert con_datos["estado_agua"] == ESTADO_REGIONAL
    assert con_datos["fuente_energia"] and con_datos["fuente_agua"]

    assert pd.isna(impacto.loc["00002", "impacto_energia_pct"])
    assert impacto.loc["00002", "estado_energia"] == NO_DISPONIBLE
    assert impacto.loc["00002", "motivo_energia"]

    assert pd.isna(impacto.loc["00003", "impacto_agua_pct"])
    assert impacto.loc["00003", "estado_agua"] == NO_DISPONIBLE
    assert (impacto["capacidad_suministro"] == NO_DETERMINABLE).all()


# ---------------- Configuración ----------------

def test_cargar_hipotesis_de_la_configuracion(tmp_path):
    ruta = tmp_path / "config.yaml"
    ruta.write_text(
        """
simulador:
  utilizacion: 0.7
  horas_equivalentes_fv: null
  horas_equivalentes_eolica: null
  tolerancia_consumo_pct: 5
""",
        encoding="utf-8",
    )

    hipotesis = cargar_hipotesis(ruta)

    assert hipotesis.utilizacion == 0.7
    assert hipotesis.horas_equivalentes_fv is None


def test_falta_la_seccion_simulador(tmp_path):
    ruta = tmp_path / "config.yaml"
    ruta.write_text("semilla: 42\n", encoding="utf-8")

    with pytest.raises(ValueError, match="simulador"):
        cargar_hipotesis(ruta)


# ---------------- Indicadores financieros (issue #62) ----------------
# Las cifras de estos tests son números de prueba para comprobar las fórmulas, no datos reales.

def test_roi_del_ejemplo_de_la_issue_es_20_por_ciento():
    # Inversión 100 y +60 dos años: (120 − 100) / 100 = 0,20
    assert roi([-100, 60, 60]) == pytest.approx(0.20)


def test_van_coincide_con_el_calculo_a_mano():
    # −100 + 60 / 1,1 + 60 / 1,1² = −100 + 54,5455 + 49,5868 = 4,1322
    assert van([-100, 60, 60], 0.10) == pytest.approx(4.132231, abs=1e-6)
    # Ejemplo clásico: −1.000 + 300/1,1 + 400/1,1² + 500/1,1³ = −21,04
    assert van([-1000, 300, 400, 500], 0.10) == pytest.approx(-21.0368, abs=1e-4)


def test_van_con_tasa_cero_es_la_suma_de_los_flujos():
    assert van([-100, 60, 60], 0) == pytest.approx(20)


def test_tir_hace_el_van_cero():
    # 60x + 60x² = 100 con x = 1/(1+TIR) -> x = 0,8844 -> TIR = 13,07 %
    valor, motivo = tir([-100, 60, 60])
    assert motivo is None
    assert valor == pytest.approx(0.130662, abs=1e-6)
    assert van([-100, 60, 60], valor) == pytest.approx(0, abs=1e-6)


def test_tir_no_existe_si_los_flujos_no_cambian_de_signo():
    valor, motivo = tir([-100, -10, -10])
    assert valor is None
    assert "no existe" in motivo


def test_tir_ambigua_con_varios_cambios_de_signo():
    # −100 + 230/(1+r) − 132/(1+r)² = 0 tiene dos soluciones: 10 % y 20 %
    assert van([-100, 230, -132], 0.10) == pytest.approx(0, abs=1e-9)
    assert van([-100, 230, -132], 0.20) == pytest.approx(0, abs=1e-9)
    valor, motivo = tir([-100, 230, -132])
    assert valor is None
    assert "ambigua" in motivo


def test_payback_interpola_dentro_del_anio():
    # Tras el año 1 faltan 40; el año 2 entran 60 -> 1 + 40/60 = 1,67 años
    anios, motivo = payback([-100, 60, 60])
    assert motivo is None
    assert anios == pytest.approx(1 + 40 / 60)


def test_sin_payback_si_nunca_se_recupera_la_inversion():
    anios, motivo = payback([-100, 10, 10])
    assert anios is None
    assert "No se recupera" in motivo


@pytest.mark.parametrize("tasa", [-1, -2, math.nan, math.inf, True, "0.05"])
def test_tasa_de_descuento_no_valida_da_error_claro(tasa):
    with pytest.raises((ValueError, TypeError), match="tasa_descuento"):
        van([-100, 60, 60], tasa)


@pytest.mark.parametrize("horizonte", [0, -5, 2.5, True, "10"])
def test_horizonte_no_valido_da_error_claro(horizonte):
    with pytest.raises((ValueError, TypeError), match="horizonte_anios"):
        HipotesisFinancieras(horizonte_anios=horizonte)


def test_flujo_inicial_debe_ser_la_inversion_negativa():
    with pytest.raises(ValueError, match="año 0"):
        roi([100, 60, 60])


def test_tasa_real_con_la_ecuacion_de_fisher():
    # (1 + 0,05) / (1 + 0,02) − 1 = 2,94 %
    assert tasa_real(0.05, 0.02) == pytest.approx(1.05 / 1.02 - 1)


def finanzas_basicas(**cambios):
    """Hipótesis de prueba para el CPD de 1 MW (cuentas fáciles de hacer a mano)."""
    parametros = dict(horizonte_anios=10, tasa_descuento=0.0, precio_electricidad_eur_mwh=100,
                      precio_agua_eur_m3=2, coste_persona_eur_anio=50000, mantenimiento_pct_inversion=1,
                      ocupacion=1.0, precio_alquiler_eur_kw_mes=300)
    parametros.update(cambios)
    return HipotesisFinancieras(**parametros)


def cpd_financiero(**cambios):
    parametros = dict(personal=2, inversion_inicial_eur=10_000_000)
    parametros.update(cambios)
    return cpd_basico(**parametros)


def test_costes_y_flujos_coinciden_con_el_calculo_a_mano():
    cpd = cpd_financiero()
    balance = calcular_balance(cpd, Hipotesis(utilizacion=1.0))

    resultado = evaluar_inversion(cpd, balance, finanzas_basicas())

    anio = resultado.tabla_anual.iloc[0]
    assert anio["ingresos_eur"] == pytest.approx(1000 * 1.0 * 300 * 12)          # 3.600.000
    assert anio["coste_electricidad_eur"] == pytest.approx(13140 * 100)          # 1.314.000
    assert anio["coste_agua_eur"] == pytest.approx(10512 * 2)                    # 21.024
    assert anio["coste_personal_eur"] == pytest.approx(2 * 50000)                # 100.000
    assert anio["coste_mantenimiento_eur"] == pytest.approx(10_000_000 * 0.01)   # 100.000
    assert anio["flujo_neto_eur"] == pytest.approx(2_064_976)
    assert resultado.flujos_eur[0] == -10_000_000
    assert len(resultado.flujos_eur) == 11
    assert resultado.van_eur == pytest.approx(10 * 2_064_976 - 10_000_000)       # tasa 0
    assert resultado.roi == pytest.approx(1.064976)
    assert resultado.payback_anios == pytest.approx(4 + (10_000_000 - 4 * 2_064_976) / 2_064_976)
    assert resultado.hipotesis["precio_agua_eur_m3"] == 2


def test_falta_un_precio_da_error_que_lo_nombra():
    cpd = cpd_financiero()
    balance = calcular_balance(cpd, Hipotesis(utilizacion=1.0))

    with pytest.raises(ValueError, match="precio_electricidad_eur_mwh"):
        evaluar_inversion(cpd, balance, finanzas_basicas(precio_electricidad_eur_mwh=None))


def test_precio_por_anio_de_la_prevision():
    cpd = cpd_financiero()
    balance = calcular_balance(cpd, Hipotesis(utilizacion=1.0))
    precios = [100, 110] + [100] * 8

    resultado = evaluar_inversion(cpd, balance, finanzas_basicas(precio_electricidad_eur_mwh=precios))

    assert resultado.tabla_anual.loc[1, "coste_electricidad_eur"] == pytest.approx(13140 * 110)


def test_lista_de_precios_con_otra_longitud_da_error():
    with pytest.raises(ValueError, match="horizonte"):
        finanzas_basicas(precio_electricidad_eur_mwh=[100, 110])


def test_horizonte_mayor_que_la_vida_util_da_error():
    cpd = cpd_financiero(vida_util_anios=5)
    balance = calcular_balance(cpd, Hipotesis(utilizacion=1.0))

    with pytest.raises(ValueError, match="vida útil"):
        evaluar_inversion(cpd, balance, finanzas_basicas())


def test_escenario_sin_payback_lo_dice_en_los_avisos():
    cpd = cpd_financiero()
    balance = calcular_balance(cpd, Hipotesis(utilizacion=1.0))

    resultado = evaluar_inversion(cpd, balance, finanzas_basicas(precio_alquiler_eur_kw_mes=100))

    assert resultado.payback_anios is None
    assert resultado.motivo_payback in resultado.avisos


def test_presupuesto_fuera_de_rango_da_aviso():
    cpd = cpd_financiero()                                   # 10 M€ / 1 MW = 10 M€/MW
    assert comprobar_presupuesto(cpd, (5, 20)) is None
    assert "fuera del rango" in comprobar_presupuesto(cpd, (1, 2))
    assert "rango_inversion_meur_mw" in comprobar_presupuesto(cpd, None)


def test_sensibilidad_a_precio_y_utilizacion():
    cpd = cpd_financiero()

    tabla = sensibilidad(cpd, Hipotesis(utilizacion=1.0), finanzas_basicas(), [50, 100, 150], [0.5, 1.0])

    assert len(tabla) == 6
    for _, grupo in tabla.groupby("utilizacion"):
        assert grupo["van_eur"].is_monotonic_decreasing              # luz más cara -> menos VAN
    van_media = tabla.query("precio_electricidad_eur_mwh == 100").set_index("utilizacion")["van_eur"]
    assert van_media[0.5] > van_media[1.0]                            # más consumo -> menos VAN


def test_ordenar_escenarios_por_van():
    cpd = cpd_financiero()
    balance = calcular_balance(cpd, Hipotesis(utilizacion=1.0))
    barato = evaluar_inversion(cpd, balance, finanzas_basicas(precio_electricidad_eur_mwh=50))
    caro = evaluar_inversion(cpd, balance, finanzas_basicas(precio_electricidad_eur_mwh=150))

    ranking = ordenar_escenarios({"caro": caro, "barato": barato})

    assert ranking["escenario"].tolist() == ["barato", "caro"]
    assert ranking["puesto"].tolist() == [1, 2]


def test_escenarios_con_distinto_horizonte_no_se_comparan():
    cpd = cpd_financiero()
    balance = calcular_balance(cpd, Hipotesis(utilizacion=1.0))
    a = evaluar_inversion(cpd, balance, finanzas_basicas())
    b = evaluar_inversion(cpd, balance, finanzas_basicas(horizonte_anios=5))

    with pytest.raises(ValueError, match="no son comparables"):
        ordenar_escenarios({"a": a, "b": b})


def test_cargar_finanzas_de_la_configuracion(tmp_path):
    ruta = tmp_path / "config.yaml"
    ruta.write_text(
        """
finanzas:
  horizonte_anios: 3
  tasa_descuento: 0.05
  precio_electricidad_eur_mwh: [80, 90, 100]
  precio_agua_eur_m3: null
""",
        encoding="utf-8",
    )

    finanzas = cargar_finanzas(ruta)

    assert finanzas.precio_electricidad_eur_mwh == (80, 90, 100)
    assert "precio_agua_eur_m3" in finanzas.faltan()


def test_falta_la_seccion_finanzas(tmp_path):
    ruta = tmp_path / "config.yaml"
    ruta.write_text("semilla: 42\n", encoding="utf-8")

    with pytest.raises(ValueError, match="finanzas"):
        cargar_finanzas(ruta)
