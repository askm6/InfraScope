"""Pruebas del desglose de componentes del CPD (src/componentes_cpd.py)."""
from dataclasses import replace

import pytest

from src.componentes_cpd import HipotesisComponentes, cargar_componentes, desglosar
from src.cpd import CPD

CPD_PRUEBA = CPD(potencia_ti_mw=30, pue=1.35, renovable_requerida_pct=70, racks=2000, servidores=40000,
                 almacenamiento_pb=200, inversion_inicial_eur=450_000_000)
# Precios de MENTIRA, solo para probar las cuentas (no son datos reales).
PRECIOS = HipotesisComponentes(ram_gb_por_servidor=512, precio_servidor_eur=10_000, precio_ram_eur_gb=5,
                               precio_almacenamiento_eur_tb=20, precio_rack_eur=3_000)


def test_sin_precios_todo_queda_pendiente_y_no_se_inventa_nada():
    d = desglosar(CPD_PRUEBA, HipotesisComponentes())
    assert d.tabla["coste_eur"].isna().all()
    assert d.total_eur == 0 and d.resto_eur == CPD_PRUEBA.inversion_inicial_eur
    assert len(d.pendientes) == 4 and d.avisos


def test_cantidades_y_costes_con_precios():
    d = desglosar(CPD_PRUEBA, PRECIOS).tabla.set_index("componente")
    assert d.loc["Servidores (sin RAM ni almacenamiento)", "coste_eur"] == 40_000 * 10_000
    assert d.loc["Memoria RAM", "cantidad"] == 40_000 * 512
    assert d.loc["Memoria RAM", "coste_eur"] == 40_000 * 512 * 5
    assert d.loc["Almacenamiento", "cantidad"] == 200_000            # 200 PB = 200 000 TB
    assert d.loc["Racks (con PDU)", "coste_eur"] == 2_000 * 3_000


def test_el_total_no_se_suma_a_la_inversion():
    d = desglosar(CPD_PRUEBA, PRECIOS)
    assert d.total_eur == pytest.approx(d.tabla["coste_eur"].sum())
    assert d.total_eur + d.resto_eur == pytest.approx(CPD_PRUEBA.inversion_inicial_eur)
    assert d.inversion_eur == CPD_PRUEBA.inversion_inicial_eur


def test_un_precio_pendiente_deja_total_parcial():
    d = desglosar(CPD_PRUEBA, replace(PRECIOS, precio_rack_eur=None))
    assert d.pendientes == ["Racks (con PDU)"]
    assert d.total_eur == pytest.approx(40_000 * 10_000 + 40_000 * 512 * 5 + 200_000 * 20)


def test_ram_sin_gb_por_servidor_es_pendiente():
    d = desglosar(CPD_PRUEBA, replace(PRECIOS, ram_gb_por_servidor=None))
    assert "Memoria RAM" in d.pendientes


def test_escala_con_la_potencia():
    mitad = replace(CPD_PRUEBA, potencia_ti_mw=15)
    d = desglosar(mitad, PRECIOS, potencia_referencia_mw=30).tabla.set_index("componente")
    assert d.loc["Racks (con PDU)", "cantidad"] == 1_000
    assert d.loc["Almacenamiento", "cantidad"] == 100_000


def test_avisa_si_los_componentes_superan_la_inversion():
    caro = replace(PRECIOS, precio_servidor_eur=1_000_000)
    assert any("más que la inversión" in a for a in desglosar(CPD_PRUEBA, caro).avisos)


def test_valores_invalidos():
    with pytest.raises(ValueError):
        HipotesisComponentes(precio_rack_eur=-1)
    with pytest.raises(TypeError):
        HipotesisComponentes(precio_rack_eur="caro")
    with pytest.raises(ValueError):
        desglosar(CPD_PRUEBA, PRECIOS, potencia_referencia_mw=0)


def test_la_configuracion_real_se_carga():
    from src.componentes_cpd import RUTA_CONFIG
    assert isinstance(cargar_componentes(RUTA_CONFIG), HipotesisComponentes)


def test_falta_la_seccion(tmp_path):
    ruta = tmp_path / "c.yaml"
    ruta.write_text("cpd_referencia: {}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="componentes_cpd"):
        cargar_componentes(ruta)


def test_inversion_efectiva_sube_si_los_componentes_superan_la_inversion():
    from src.componentes_cpd import con_inversion_efectiva
    caro = replace(PRECIOS, precio_servidor_eur=1_000_000)
    cpd, aviso = con_inversion_efectiva(CPD_PRUEBA, caro)
    assert cpd.inversion_inicial_eur == desglosar(CPD_PRUEBA, caro).total_eur > CPD_PRUEBA.inversion_inicial_eur
    assert "se sube" in aviso


def test_inversion_efectiva_no_cambia_si_caben_o_no_hay_precios():
    from src.componentes_cpd import con_inversion_efectiva
    barato = replace(PRECIOS, precio_servidor_eur=5_000)           # 312 M€ en total: caben en 450
    assert con_inversion_efectiva(CPD_PRUEBA, barato) == (CPD_PRUEBA, None)
    assert con_inversion_efectiva(CPD_PRUEBA, HipotesisComponentes()) == (CPD_PRUEBA, None)


def test_evaluar_inversion_usa_la_inversion_efectiva():
    from src.simulador import (HipotesisFinancieras, calcular_balance, evaluar_inversion, Hipotesis)
    finanzas = HipotesisFinancieras(horizonte_anios=10, tasa_descuento=0.04, precio_electricidad_eur_mwh=65,
                                    precio_agua_eur_m3=2, coste_persona_eur_anio=40000,
                                    mantenimiento_pct_inversion=0.5, ocupacion=0.9, precio_alquiler_eur_kw_mes=160)
    balance = calcular_balance(CPD_PRUEBA, Hipotesis(utilizacion=0.7))
    base = evaluar_inversion(CPD_PRUEBA, balance, finanzas)
    sin_cambio = evaluar_inversion(CPD_PRUEBA, balance, finanzas, componentes=replace(PRECIOS, precio_servidor_eur=5_000))
    assert sin_cambio.van_eur == base.van_eur                       # caben en la inversión: nada cambia
    caro = replace(PRECIOS, precio_servidor_eur=30_000)             # 1 200 M€ de servidores
    subido = evaluar_inversion(CPD_PRUEBA, balance, finanzas, componentes=caro)
    assert subido.hipotesis["inversion_inicial_eur"] > CPD_PRUEBA.inversion_inicial_eur
    assert subido.van_eur < base.van_eur
    assert any("se sube" in a for a in subido.avisos)
