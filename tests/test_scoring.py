"""Tests de la nota de viabilidad de 1 a 10 (issue #56, src/scoring.py)."""
import numpy as np
import pandas as pd
import pytest

from src import scoring

# Un ejemplo pequeño que se puede calcular a mano: dos dimensiones con un indicador cada una
INDICADORES_EJEMPLO = {"a": [("x", True)], "b": [("y", False)]}
PESOS_EJEMPLO = {"a": 0.75, "b": 0.25}


def _ejemplo():
    return pd.DataFrame({"codigo_ine": ["00001", "00002", "00003"], "x": [10, 20, 30], "y": [5, 5, 1]})


def _puntuar(tabla, pesos=PESOS_EJEMPLO, criticas=()):
    return scoring.puntuar(tabla, pesos, indicadores=INDICADORES_EJEMPLO, criticas=criticas)


def test_un_ejemplo_pequeno_coincide_con_el_calculo_a_mano():
    """x (más es mejor): 10, 20, 30 -> 0, 0,5 y 1. y (menos es mejor): 5, 5, 1 -> 0,25, 0,25 y 1
    (los dos 5 empatan en el puesto medio). Nota = 1 + 9 × (0,75·a + 0,25·b)."""
    resultado = _puntuar(_ejemplo()).set_index("codigo_ine")
    assert resultado["nota"].tolist() == [1.56, 4.94, 10.0]
    assert resultado["dim_a"].tolist() == [0.0, 5.0, 10.0]
    assert resultado["dim_b"].tolist() == [2.5, 2.5, 10.0]


def test_todas_las_notas_van_de_1_a_10():
    rng = np.random.default_rng(0)
    tabla = pd.DataFrame({"codigo_ine": [f"{i:05d}" for i in range(200)], "x": rng.normal(size=200),
                          "y": rng.normal(size=200)})
    notas = _puntuar(tabla)["nota"]
    assert notas.between(1, 10).all()


def test_los_pesos_negativos_dan_un_error_claro():
    with pytest.raises(ValueError, match="negativ"):
        _puntuar(_ejemplo(), {"a": 1.2, "b": -0.2})


def test_si_los_pesos_suman_cero_da_un_error_claro():
    with pytest.raises(ValueError, match="suman 0"):
        _puntuar(_ejemplo(), {"a": 0, "b": 0})


def test_una_dimension_desconocida_da_un_error_claro():
    with pytest.raises(ValueError, match="desconocida"):
        _puntuar(_ejemplo(), {"a": 0.5, "z": 0.5})


def test_los_pesos_se_normalizan_para_que_sumen_1():
    doble = _puntuar(_ejemplo(), {"a": 1.5, "b": 0.5})
    assert doble["nota"].equals(_puntuar(_ejemplo())["nota"])


def test_un_indicador_constante_no_premia_ni_castiga_a_nadie():
    tabla = _ejemplo().assign(x=7)
    resultado = _puntuar(tabla)
    assert (resultado["dim_a"] == 5.0).all()


def test_una_dimension_sin_datos_vale_lo_neutro_y_se_avisa():
    tabla = _ejemplo().assign(y=[np.nan, 5, 1])
    fila = _puntuar(tabla).set_index("codigo_ine").loc["00001"]
    assert fila["dim_b"] == 5.0
    assert fila["dimensiones_sin_datos"] == "b"
    assert fila["cobertura_pct"] == 50.0


def test_si_falta_una_dimension_critica_el_resultado_es_datos_insuficientes():
    tabla = _ejemplo().assign(y=[np.nan, 5, 1])
    resultado = _puntuar(tabla, criticas=("b",)).set_index("codigo_ine")
    assert not resultado.loc["00001", "suficiente"]
    assert "b" in resultado.loc["00001", "motivo"]
    assert resultado.loc[["00002", "00003"], "suficiente"].all()


def test_los_datos_estimados_quedan_marcados():
    tabla = _ejemplo().assign(estimado_a=[True, False, False])
    resultado = _puntuar(tabla).set_index("codigo_ine")
    assert resultado.loc["00001", "dimensiones_estimadas"] == "a"
    assert resultado.loc["00002", "dimensiones_estimadas"] == ""


def test_repetir_el_calculo_da_lo_mismo_aunque_cambie_el_orden_de_las_filas():
    tabla = _ejemplo()
    una = _puntuar(tabla).set_index("codigo_ine").sort_index()
    otra = _puntuar(tabla.sample(frac=1, random_state=3)).set_index("codigo_ine").sort_index()
    pd.testing.assert_frame_equal(una, otra)


def test_los_perfiles_de_prioridad_vienen_de_la_configuracion_y_suman_1():
    perfiles = scoring.perfiles()
    assert {"equilibrada", "energia_verde", "conectividad", "refrigeracion", "bajo_riesgo"} <= set(perfiles)
    for nombre, pesos in perfiles.items():
        assert set(pesos) == set(scoring.INDICADORES), nombre
        assert sum(pesos.values()) == pytest.approx(1), nombre


def test_un_perfil_que_no_existe_da_un_error_claro():
    with pytest.raises(KeyError, match="no existe"):
        scoring.pesos_de("inventado")


# ---------------- Con los datos reales (se saltan si no están) ----------------

@pytest.fixture(scope="module")
def indicadores():
    try:
        return scoring.cargar_indicadores()
    except FileNotFoundError:
        pytest.skip("faltan los datos de la capa Gold")


def test_con_los_datos_reales_hay_una_nota_de_1_a_10_para_cada_municipio(indicadores):
    resultado = scoring.puntuar(indicadores, scoring.pesos_de("equilibrada"))
    assert len(resultado) == 8132 and resultado["codigo_ine"].is_unique
    assert resultado["nota"].between(1, 10).all()


def test_ceuta_y_melilla_salen_con_datos_insuficientes_por_la_energia(indicadores):
    resultado = scoring.puntuar(indicadores, scoring.pesos_de("equilibrada")).set_index("codigo_ine")
    for codigo in ("51001", "52001"):
        assert not resultado.loc[codigo, "suficiente"]
        assert "Energía" in resultado.loc[codigo, "motivo"]
    assert resultado["suficiente"].sum() == 8130


def test_cambiar_de_perfil_cambia_el_orden(indicadores):
    comparacion = scoring.comparar_perfiles(indicadores)
    assert comparacion.loc["equilibrada", "correlacion_con_equilibrada"] == pytest.approx(1)
    assert (comparacion["correlacion_con_equilibrada"] < 1).sum() == 4
