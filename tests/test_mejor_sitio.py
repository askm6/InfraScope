import numpy as np
import pandas as pd
import pytest

from src.modelos import red_mercado
from src.modelos.mejor_sitio import (FACTORES, FACTORES_BASE, FACTORES_NUEVOS, aplicar_filtros, cargar_configuracion,
                                     comprobar_escala, excluidos_por_defecto, nota_global, pesos_del_perfil,
                                     pesos_desde_dict, por_que)


def notas(valores):
    """DataFrame con nota_<factor>; cada fila de `valores` tiene los factores en el orden de FACTORES
    (o solo los primeros: los que faltan quedan sin nota)."""
    filas = [list(v) + [np.nan] * (len(FACTORES) - len(v)) for v in valores]
    return pd.DataFrame(filas, columns=[f"nota_{f}" for f in FACTORES])


def fila(valor=50.0, **notas_de_factor):
    """Una fila de notas: todos los factores valen `valor` salvo los que se indiquen por nombre."""
    return [notas_de_factor.get(f, valor) for f in FACTORES]


def uniformes(sin=(), adicionales=None):
    return pesos_desde_dict({f: 1 for f in FACTORES_BASE}, sin, adicionales)


def test_pesos_suman_uno_y_sin_pone_a_cero():
    configuracion = cargar_configuracion()
    pesos = pesos_del_perfil(configuracion, "equilibrada")
    assert list(pesos.index) == FACTORES and pesos.sum() == pytest.approx(1)
    sin = pesos_del_perfil(configuracion, "refrigeracion", sin=["telecomunicaciones"])
    assert sin["telecomunicaciones"] == 0 and sin.sum() == pytest.approx(1)
    with pytest.raises(ValueError):
        pesos_del_perfil(configuracion, "no_existe")
    with pytest.raises(ValueError):
        pesos_del_perfil(configuracion, "equilibrada", sin=["inventado"])


def test_el_paro_pesa_cero_por_defecto_en_todos_los_perfiles():
    configuracion = cargar_configuracion()
    for perfil in ["equilibrada", "energia_verde", "conectividad", "refrigeracion", "bajo_riesgo"]:
        pesos = pesos_del_perfil(configuracion, perfil, excluidos_por_defecto(configuracion))
        assert pesos["paro"] == 0 and pesos["telecomunicaciones"] == 0
        assert pesos["mercado"] > 0 and "red_electrica" not in pesos.index and pesos.sum() == pytest.approx(1)


def test_peso_del_paro_se_reparte_con_suma_uno():
    configuracion = cargar_configuracion()
    sin = excluidos_por_defecto(configuracion)
    cero = pesos_del_perfil(configuracion, "equilibrada", sin)
    alto = pesos_del_perfil(configuracion, "equilibrada", sin, peso_paro=0.4)
    assert alto["paro"] == pytest.approx(0.4) and alto.sum() == pytest.approx(1)
    assert alto["mercado"] == pytest.approx(cero["mercado"])
    assert alto["energia"] < cero["energia"]                                                      # el resto se reduce
    with pytest.raises(ValueError):
        pesos_desde_dict({f: 1 for f in FACTORES_BASE}, adicionales={"mercado": 0.6, "paro": 0.5})


def test_nota_global_es_media_ponderada_y_renormaliza_si_falta_un_factor():
    pesos = pd.Series({f: 1 / len(FACTORES) for f in FACTORES})
    n = len(FACTORES)
    tabla = notas([[70] * n, [70] * (n - 1) + [np.nan], [np.nan] * n])
    resultado = nota_global(tabla, pesos)
    assert resultado.loc[0, "nota_global"] == pytest.approx(70)
    assert resultado.loc[1, "nota_global"] == pytest.approx(70)          # se promedia solo con lo que hay
    assert resultado.loc[1, "factores_sin_nota"] == FACTORES[-1]
    assert np.isnan(resultado.loc[2, "nota_global"])                    # sin ninguna nota: no se inventa
    aportes = resultado.loc[0, [f"aporte_{f}" for f in FACTORES]]
    assert aportes.sum() == pytest.approx(70)


def test_filtros_duros_excluyen_sin_energia_o_agua_y_espacio_protegido():
    configuracion = {"mejor_sitio": {"factores_obligatorios": ["energia", "agua"],
                                     "excluir_espacio_protegido": True}}
    tabla = notas([[50] * 9, [np.nan] + [50] * 8, [50, np.nan] + [50] * 7, [50] * 9])
    tabla["nota_global"] = [50.0, 50.0, 50.0, 50.0]
    tabla["descartado_espacio_protegido"] = [False, False, False, True]
    resultado = aplicar_filtros(tabla, configuracion)
    assert list(resultado["estado"]) == ["en ranking", "excluido", "excluido", "excluido"]
    assert resultado.loc[1, "motivo"] == "sin datos de energia"
    assert "espacio protegido" in resultado.loc[3, "motivo"]


def test_por_que_menciona_lo_mas_flojo_y_los_estimados():
    fila = pd.Series({**{f"nota_{f}": 50.0 for f in FACTORES}, **{f"aporte_{f}": 7.0 for f in FACTORES}})
    fila["nota_agua"], fila["aporte_energia"] = 10.0, 20.0
    fila["datos_estimados"], fila["factores_sin_nota"] = "clima", ""
    texto = por_que(fila)
    assert "lo más flojo: agua (10)" in texto and "energia" in texto and "estimado: clima" in texto


def test_telecomunicaciones_queda_fuera_por_defecto_y_la_nota_sigue_en_0_100():
    configuracion = cargar_configuracion()
    excluidos = excluidos_por_defecto(configuracion)
    assert excluidos == ["telecomunicaciones"]
    pesos = uniformes(excluidos, {"mercado": 0.10})
    assert pesos["telecomunicaciones"] == 0 and pesos.sum() == pytest.approx(1)
    base = [60, 40, 50, 0, 70, 30, 20, 50, 50]
    alta, baja = list(base), list(base)
    alta[3], baja[3] = 100, 0
    resultado = nota_global(notas([alta, baja, [100] * 9, [0] * 9]), pesos)
    assert resultado.loc[0, "nota_global"] == pytest.approx(resultado.loc[1, "nota_global"])   # la telec no cuenta
    assert resultado.loc[2, "nota_global"] == pytest.approx(100) and resultado.loc[3, "nota_global"] == pytest.approx(0)
    tabla = notas([base]).assign(nota_global=resultado.loc[0, "nota_global"])
    comprobar_escala(pesos, tabla)
    with pytest.raises(ValueError):
        comprobar_escala(pesos, tabla.assign(nota_global=120.0))
    with pytest.raises(ValueError):
        comprobar_escala(pesos * 2, tabla)


def test_peso_cero_del_paro_deja_la_nota_y_el_ranking_identicos():
    sin = ["telecomunicaciones"]
    adicionales = {"mercado": 0.10}
    tabla = notas([fila(60, paro=10), fila(50, paro=90), fila(40, paro=np.nan)])
    sin_paro = nota_global(tabla, uniformes(sin + ["paro"], adicionales))["nota_global"]
    con_cero = nota_global(tabla, uniformes(sin, {**adicionales, "paro": 0.0}))["nota_global"]
    assert list(con_cero) == list(sin_paro)                                  # exactamente iguales
    assert list(con_cero.rank(ascending=False)) == list(sin_paro.rank(ascending=False))


def test_un_peso_alto_del_paro_sube_a_los_municipios_con_mas_paro():
    sin = ["telecomunicaciones"]
    adicionales = {"mercado": 0.10}
    poco_paro = fila(60, telecomunicaciones=0, paro=5)       # algo mejor en todo, pero casi sin paro
    mucho_paro = fila(50, telecomunicaciones=0, paro=95)
    tabla = notas([poco_paro, mucho_paro])
    sin_peso = nota_global(tabla, uniformes(sin, {**adicionales, "paro": 0.0}))["nota_global"]
    con_peso = nota_global(tabla, uniformes(sin, {**adicionales, "paro": 0.4}))["nota_global"]
    assert sin_peso[0] > sin_peso[1]                         # sin paro gana el primero
    assert con_peso[1] > con_peso[0]                         # con paro gana el de más paro
    assert con_peso[1] > sin_peso[1] and con_peso[0] < sin_peso[0]
    assert con_peso.between(0, 100).all()


# ---------------- Factores nuevos (red_mercado.py) ----------------

def test_nota_de_paro_sube_con_el_paro_y_no_se_inventa_sin_dato():
    tabla = pd.DataFrame({"tasa_paro_aprox": [1.0, 4.0, 8.0, 12.0, np.nan]})
    nota = red_mercado.nota_de_factor(tabla, red_mercado.INDICADORES["paro"])
    assert nota.iloc[:4].is_monotonic_increasing and nota.iloc[:4].between(0, 100).all()
    assert np.isnan(nota.iloc[4])                                            # sin dato: nota ausente


def test_nota_de_conexion_premia_capacidad_y_cercania():
    tabla = pd.DataFrame({"nudo_con_capacidad_disp_rdt_demanda_mw": [10.0, 500.0, np.nan],
                          "nudo_con_capacidad_km": [80.0, 2.0, np.nan], "subestacion_osm_km": [60.0, 1.0, 5.0]})
    nota = red_mercado.nota_de_factor(tabla, red_mercado.INDICADORES["energia_conexion"])
    assert nota[1] > nota[0] and nota.between(0, 100).all()
    assert nota.notna().all()                                   # con solo un indicador con dato, se usa ese


def test_la_energia_fusiona_red_y_mix_con_el_peso_configurado_sin_inventar():
    conexion = pd.Series([80.0, 20.0, np.nan, np.nan])
    mix = pd.Series([40.0, 40.0, 40.0, np.nan])
    nota = red_mercado.fusionar_energia(conexion, mix, 0.2)
    assert nota[0] == pytest.approx(0.8 * 80 + 0.2 * 40) and nota[1] == pytest.approx(0.8 * 20 + 0.2 * 40)
    assert nota[2] == pytest.approx(40)                         # sin red se usa solo el mix
    assert np.isnan(nota[3])                                    # sin ninguno, vacía
    assert red_mercado.fusionar_energia(conexion, mix, 0)[0] == pytest.approx(80)
    assert red_mercado.fusionar_energia(conexion, mix, 1)[0] == pytest.approx(40)


def test_la_energia_municipal_manda_sobre_el_mix_regional():
    """Con el mismo mix regional (mismo valor para toda la comunidad), gana el municipio con mejor conexión."""
    configuracion = cargar_configuracion()
    peso = configuracion["mejor_sitio"]["energia"]["peso_mix_regional"]
    assert 0 <= peso < 0.5                                      # el mix es contexto, nunca el factor dominante
    mix = pd.Series([90.0, 90.0])
    nota = red_mercado.fusionar_energia(pd.Series([90.0, 10.0]), mix, peso)
    assert nota[0] > nota[1] and nota[0] - nota[1] == pytest.approx((1 - peso) * 80)


def test_contexto_mercado_cuenta_poblacion_cercana_y_distancia_a_la_ciudad_grande():
    tabla = pd.DataFrame({"latitud": [40.0, 40.1, 43.0], "longitud": [-3.0, -3.0, -8.0],
                          "poblacion": [150_000, 2_000, 5_000]})
    contexto = red_mercado.contexto_mercado(tabla)
    assert contexto.loc[0, "dist_ciudad_grande_km"] == 0                     # es una ciudad grande
    assert 10 < contexto.loc[1, "dist_ciudad_grande_km"] < 12                # 0,1 grados de latitud, unos 11 km
    assert contexto.loc[1, "poblacion_50km"] == 152_000                      # él y la ciudad
    assert contexto.loc[2, "poblacion_50km"] == 5_000 and contexto.loc[2, "dist_ciudad_grande_km"] > 300


# ---------------- Datos extra (factores_extra.py) ----------------

def test_distancia_minima_al_punto_mas_cercano_y_vacia_sin_posicion():
    from src import factores_extra
    municipios = pd.DataFrame({"latitud": [40.0, 41.0, np.nan], "longitud": [-3.0, -3.0, -3.0]})
    puntos = pd.DataFrame({"latitud": [40.0, 45.0], "longitud": [-3.0, -3.0]})
    distancia = factores_extra.distancia_minima_km(municipios, puntos)
    assert distancia[0] == 0 and 110 < distancia[1] < 112       # 1 grado de latitud son unos 111 km
    assert np.isnan(distancia[2])                               # sin posición no se inventa
    assert factores_extra.distancia_minima_km(municipios, puntos.iloc[0:0]).isna().all()


def test_las_notas_nuevas_premian_lo_bueno_y_no_rellenan_huecos():
    tabla = pd.DataFrame({"indice_accesibilidad_aerea": [0.9, 0.1], "autopista_km": [1.0, 90.0], "puerto_km": [20.0, 300.0],
                          "cob_ftth": [99.0, 10.0], "cob_1gbps": [98.0, 5.0], "cob_5g": [100.0, 40.0],
                          "pct_superior": [45.0, np.nan], "pct_mayores_65": [15.0, 40.0]})
    for factor in ("transporte", "cobertura_digital", "capital_humano"):
        nota = red_mercado.nota_de_factor(tabla, red_mercado.INDICADORES[factor])
        assert nota[0] > nota[1] and nota.between(0, 100).all()
    assert red_mercado.nota_de_factor(tabla[["pct_superior", "pct_mayores_65"]].assign(pct_superior=np.nan, pct_mayores_65=np.nan),
                                      red_mercado.INDICADORES["capital_humano"]).isna().all()


# ---------------- Filtro «cabe el CPD de referencia» ----------------

def test_requisitos_del_cpd_salen_del_simulador_y_escalan_con_la_potencia():
    from src.modelos import mejor_sitio
    referencia = mejor_sitio.requisitos_cpd()
    assert referencia["potencia_red_mw"] == pytest.approx(referencia["potencia_ti_mw"] * referencia["pue"])
    assert referencia["agua_m3_anio"] == pytest.approx(220_752)         # 30 MW × 0,7 × 8760 h × 1,2 L/kWh
    doble = mejor_sitio.requisitos_cpd(2 * referencia["potencia_ti_mw"])
    assert doble["potencia_red_mw"] == pytest.approx(2 * referencia["potencia_red_mw"])
    assert doble["agua_m3_anio"] == pytest.approx(2 * referencia["agua_m3_anio"])
    with pytest.raises(ValueError):
        mejor_sitio.requisitos_cpd(0)


def test_el_filtro_descarta_lo_que_no_cabe_y_no_inventa_lo_que_falta(monkeypatch):
    from src.modelos import mejor_sitio
    # municipio:        cabe, poca potencia, nudo lejos, poca agua, sin nudo, sin agua
    datos = pd.DataFrame({"nudo_con_capacidad_disp_rdt_demanda_mw": [100.0, 16.0, 100.0, 100.0, np.nan, 100.0],
                          "nudo_con_capacidad_km": [10.0, 10.0, 80.0, 10.0, np.nan, 10.0],
                          "km_nudo_suficiente": [10.0, 80.0, 80.0, 10.0, np.nan, 10.0],
                          "nudo_suficiente": ["A"] * 6, "mw_nudo_suficiente": [100.0] * 6,
                          "subestacion_osm_km": [1.0] * 6,
                          "agua_municipio_m3": [5e6, 5e6, 5e6, 1e5, 5e6, np.nan]}, index=range(6))
    monkeypatch.setattr(mejor_sitio, "datos_para_el_cpd", lambda codigos, mw: datos)
    configuracion = mejor_sitio.cargar_configuracion()
    tabla = pd.DataFrame({"estado": ["en ranking"] * 6, "motivo": [""] * 6}, index=range(6))
    codigos = pd.Series([f"0100{i}" for i in range(6)], index=range(6))

    resultado = mejor_sitio.aplicar_viabilidad_cpd(tabla, codigos, configuracion)

    assert list(resultado["viabilidad_cpd"]) == ["cumple", "no cumple: energía", "no cumple: energía", "no cumple: agua",
                                                 "sin dato de energía", "sin dato de agua"]
    assert list(resultado["estado"]) == ["en ranking", "excluido", "excluido", "excluido", "en ranking", "en ranking"]
    assert "MW libres" in resultado.loc[1, "motivo"] and "agua" in resultado.loc[3, "motivo"]
    assert resultado.loc[[0, 4, 5], "motivo"].eq("").all()               # sin dato no se descarta en silencio
    # apagado: no cambia nada y lo dice
    apagado = mejor_sitio.aplicar_viabilidad_cpd(tabla, codigos, configuracion, activo=False)
    assert apagado["viabilidad_cpd"].eq("no comprobado").all() and apagado["estado"].eq("en ranking").all()
    resumen = mejor_sitio.resumen_viabilidad_cpd(resultado)
    assert resumen["no cumple: energía"] == 2 and resumen["cumple"] == 1


def test_con_refrigeracion_sin_agua_no_se_aplica_el_criterio_del_agua(monkeypatch):
    from src.modelos import mejor_sitio
    datos = pd.DataFrame({"nudo_con_capacidad_disp_rdt_demanda_mw": [100.0, 100.0], "nudo_con_capacidad_km": [10.0, 10.0],
                          "km_nudo_suficiente": [10.0, 10.0], "nudo_suficiente": ["A", "A"], "mw_nudo_suficiente": [100.0, 100.0],
                          "subestacion_osm_km": [1.0, 1.0], "agua_municipio_m3": [1e5, np.nan]}, index=range(2))
    monkeypatch.setattr(mejor_sitio, "datos_para_el_cpd", lambda codigos, mw: datos)
    configuracion = mejor_sitio.cargar_configuracion()
    tabla = pd.DataFrame({"estado": ["en ranking"] * 2, "motivo": [""] * 2}, index=range(2))
    codigos = pd.Series(["01001", "01002"], index=range(2))
    con_agua = mejor_sitio.aplicar_viabilidad_cpd(tabla, codigos, configuracion)
    assert list(con_agua["viabilidad_cpd"]) == ["no cumple: agua", "sin dato de agua"]
    sin_agua = mejor_sitio.aplicar_viabilidad_cpd(tabla, codigos, configuracion, refrigeracion="aire")
    assert sin_agua["viabilidad_cpd"].eq("cumple").all() and sin_agua["estado"].eq("en ranking").all()
    assert mejor_sitio.requisitos_cpd(refrigeracion="inmersion")["agua_aplica"] is False
    with pytest.raises(ValueError):
        mejor_sitio.requisitos_cpd(refrigeracion="nitrogeno")


def test_la_sensibilidad_del_filtro_pasa_mas_municipios_al_relajar_los_umbrales(monkeypatch):
    from src.modelos import mejor_sitio
    datos = pd.DataFrame({"nudo_con_capacidad_disp_rdt_demanda_mw": [100.0] * 3, "nudo_con_capacidad_km": [10.0] * 3,
                          "km_nudo_suficiente": [20.0, 40.0, 90.0], "nudo_suficiente": ["A"] * 3,
                          "mw_nudo_suficiente": [100.0] * 3, "subestacion_osm_km": [1.0] * 3,
                          "agua_municipio_m3": [1e7, 3e5, 1.5e5]}, index=range(3))
    monkeypatch.setattr(mejor_sitio, "datos_para_el_cpd", lambda codigos, mw: datos)
    tabla = pd.DataFrame({"codigo_ine": ["01001", "01002", "01003"], "estado": ["en ranking"] * 3, "motivo": [""] * 3}, index=range(3))
    s = mejor_sitio.sensibilidad_filtro_cpd(tabla, mejor_sitio.cargar_configuracion())
    assert s.loc["nudo ≤ 25 km", "agua ≤ 50 %"] == 1 and s.loc["nudo ≤ 100 km", "agua ≤ 200 %"] == 3
    assert (s.diff(axis=0).dropna() >= 0).all().all() and (s.diff(axis=1).dropna(axis=1) >= 0).all().all()


def test_la_estabilidad_da_100_por_cien_al_claramente_mejor_y_es_reproducible():
    from src.modelos import mejor_sitio
    n = 12
    notas = {f"nota_{f}": np.linspace(20, 60, n) for f in mejor_sitio.FACTORES}
    notas["nota_energia"] = np.linspace(20, 60, n)[::-1] * 0.0 + np.linspace(20, 60, n)      # el último municipio es el mejor
    tabla = pd.DataFrame({"codigo_ine": [f"0100{i:02d}" for i in range(n)], "municipio": [f"M{i}" for i in range(n)],
                          "codigo_provincia": ["01"] * 6 + ["02"] * 6, "estado": "en ranking", **notas})
    pesos = mejor_sitio.pesos_del_perfil(mejor_sitio.cargar_configuracion(), "equilibrada", ["telecomunicaciones"])
    m1, p1 = mejor_sitio.estabilidad(tabla, pesos, sorteos=200, semilla=1)
    m2, _ = mejor_sitio.estabilidad(tabla, pesos, sorteos=200, semilla=1)
    assert m1.iloc[0]["municipio"] == "M11" and m1.iloc[0]["pct_top5"] == 100
    assert m1.equals(m2)
    assert p1.iloc[0]["codigo_provincia"] == "02" and p1.iloc[0]["pct_top5"] == 100
    assert (m1["pct_top5"] <= m1["pct_top10"]).all()
