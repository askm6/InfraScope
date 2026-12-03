import math

import pandas as pd
import pytest

from src.cpd import CPD
from src.simulador import (
    ESTADO_REGIONAL,
    NO_DETERMINABLE,
    NO_DISPONIBLE,
    Hipotesis,
    agua_refrigeracion_m3,
    calcular_balance,
    cargar_hipotesis,
    comprobar_declarado,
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
