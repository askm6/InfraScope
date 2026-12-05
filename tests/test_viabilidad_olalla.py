"""Pruebas de la viabilidad por municipio y provincia del modelo de Olalla (issues #56 y #87).

Usan tablas pequeñas inventadas para poder hacer las cuentas a mano; no necesitan data/.
"""
import math

import numpy as np
import pandas as pd
import pytest

from src.modelos.viabilidad_olalla import (
    CON_NOTA,
    DATOS_INSUFICIENTES,
    DESCARTADO,
    ESTIMADO,
    REAL,
    RUTA_CONFIG,
    SIN_DATOS,
    Configuracion,
    Indicador,
    calcular,
    cargar_configuracion,
    distancia_km,
    elegir_sitio,
    leyenda,
    normalizar,
    por_provincia,
    semaforo,
    transformar,
    validar_pesos,
    winsorizar,
)


def ejemplo(**cambios):
    """3 municipios y 2 dimensiones con un indicador cada una, sin recorte de extremos."""
    tabla = pd.DataFrame({
        "codigo_ine": ["01001", "01002", "02001"],
        "municipio": ["A", "B", "C"],
        "x": [0.0, 5.0, 10.0],          # dimensión a, suma
        "y": [2.0, 4.0, 6.0],           # dimensión b, resta
    })
    parametros = dict(indicadores={"a": [Indicador("x", "suma")], "b": [Indicador("y", "resta")]},
                      pesos={"a": 0.75, "b": 0.25}, recorte_percentiles=(0, 100))
    parametros.update(cambios)
    return tabla, Configuracion(**parametros)


def areas_ejemplo():
    """Polígonos industriales inventados: dos en el municipio 01002 y uno en 02001."""
    return pd.DataFrame({
        "id_area": ["1_1", "1_2", "2_1"],
        "codigo_ine": ["01002", "01002", "02001"],
        "entidad_poblacion": ["Lejos", "Cerca", "Único"],
        "superficie_m2": [500_000.0, 30_000.0, 50_000.0],
        "lat_punto_interior": [40.5, 40.01, 41.0],
        "lon_punto_interior": [-3.5, -3.0, -4.0],
    })


# ---------------- Ejemplo calculado a mano ----------------

def test_ejemplo_pequeno_coincide_con_el_calculo_a_mano():
    # x = 0, 5, 10 -> mín-máx 0; 0,5; 1 -> nota a = 1 + 9·v = 1; 5,5; 10
    # y = 2, 4, 6 resta -> 1 - (0; 0,5; 1) = 1; 0,5; 0 -> nota b = 10; 5,5; 1
    # nota = 0,75·a + 0,25·b = 3,25; 5,5; 7,75
    tabla, config = ejemplo()
    r = calcular(tabla, config).municipios
    assert r["dim_a"].tolist() == pytest.approx([1, 5.5, 10])
    assert r["dim_b"].tolist() == pytest.approx([10, 5.5, 1])
    assert r["nota"].tolist() == pytest.approx([3.25, 5.5, 7.75])
    assert r["ranking"].tolist() == [3, 2, 1]
    assert (r["estado"] == CON_NOTA).all()


def test_los_aportes_suman_la_nota_y_estan_entre_1_y_10():
    tabla, config = ejemplo()
    r = calcular(tabla, config).municipios
    assert r["aporte_a"].tolist() == pytest.approx([0.75, 4.125, 7.5])
    assert (r["aporte_a"] + r["aporte_b"]).tolist() == pytest.approx(r["nota"].tolist())
    assert r["nota"].between(1, 10).all()


# ---------------- Pesos ----------------

def test_los_pesos_se_normalizan_para_sumar_1():
    assert validar_pesos({"a": 3, "b": 1}, ["a", "b"]) == {"a": 0.75, "b": 0.25}


@pytest.mark.parametrize("pesos, mensaje", [({"a": -0.5, "b": 1.5}, "negativo"), ({"a": 0, "b": 0}, "suman 0"),
                                            ({"a": 1}, "Faltan"), ({"a": 1, "b": 1, "z": 1}, "desconocidas")])
def test_pesos_incorrectos_dan_error_claro(pesos, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        validar_pesos(pesos, ["a", "b"])


@pytest.mark.parametrize("peso", [math.nan, math.inf, True, "0.5", None])
def test_un_peso_que_no_es_un_numero_da_error(peso):
    with pytest.raises(ValueError, match="número finito"):
        validar_pesos({"a": peso, "b": 1}, ["a", "b"])


def test_perfil_desconocido_da_error():
    tabla, config = ejemplo()
    with pytest.raises(ValueError, match="Perfil desconocido"):
        calcular(tabla, config, "no_existe")


# ---------------- Transformaciones ----------------

def test_winsorizar_recorta_los_extremos():
    recortada = winsorizar(pd.Series(np.arange(101, dtype=float)), 1, 99)
    assert recortada.min() == pytest.approx(1)
    assert recortada.max() == pytest.approx(99)


def test_log_usa_log1p_y_rechaza_negativos():
    assert transformar(pd.Series([0.0, math.e - 1]), "log").tolist() == pytest.approx([0, 1])
    with pytest.raises(ValueError, match=">= 0"):
        transformar(pd.Series([-5.0, 1.0], name="exportacion"), "log")


def test_un_indicador_constante_se_excluye_y_se_avisa():
    assert normalizar(pd.Series([65.28, 65.28, 65.28])) is None
    tabla, config = ejemplo(indicadores={"a": [Indicador("x"), Indicador("precio")],
                                         "b": [Indicador("y", "resta")]})
    tabla["precio"] = 65.28                                   # igual en todos: no diferencia a nadie
    p = calcular(tabla, config)
    assert p.municipios["nota"].tolist() == pytest.approx([3.25, 5.5, 7.75])
    assert any("precio" in aviso and "constante" in aviso for aviso in p.avisos)


# ---------------- Datos que faltan, estimados y filtros ----------------

def test_una_dimension_sin_datos_reparte_su_peso_entre_las_demas():
    tabla, config = ejemplo()
    tabla.loc[1, "y"] = np.nan
    b = calcular(tabla, config).municipios.iloc[1]
    assert b["estado_b"] == SIN_DATOS
    assert b["nota"] == pytest.approx(b["dim_a"])
    assert b["cobertura_sin_datos_pct"] == pytest.approx(25)
    assert b["aporte_a"] + b["aporte_b"] == pytest.approx(b["nota"])


def test_sin_dimension_critica_salen_datos_insuficientes():
    tabla, config = ejemplo(criticas=("b",))
    tabla.loc[0, "y"] = np.nan
    r = calcular(tabla, config).municipios
    assert r.iloc[0]["estado"] == DATOS_INSUFICIENTES
    assert pd.isna(r.iloc[0]["nota"]) and "b" in r.iloc[0]["motivo"]
    assert r["ranking"].iloc[1:].tolist() == [2, 1]


def test_filtro_eliminatorio_descarta_con_motivo():
    tabla, config = ejemplo(filtros={"en_red_natura": "Dentro de Red Natura 2000"})
    tabla["en_red_natura"] = [False, False, True]
    c = calcular(tabla, config).municipios.iloc[2]
    assert c["estado"] == DESCARTADO and c["motivo"] == "Dentro de Red Natura 2000"
    assert pd.isna(c["nota"])


def test_dato_de_otro_municipio_queda_marcado_como_estimado():
    tabla, config = ejemplo()
    tabla["estimado_y"] = [False, True, True]
    r = calcular(tabla, config).municipios
    assert r["estado_b"].tolist() == [REAL, ESTIMADO, ESTIMADO]
    assert r["cobertura_estimada_pct"].tolist() == pytest.approx([0, 25, 25])


# ---------------- Repetible ----------------

def test_mismos_datos_dan_el_mismo_resultado_sin_importar_el_orden():
    tabla, config = ejemplo()
    normal = calcular(tabla, config).municipios.set_index("codigo_ine")
    al_reves = calcular(tabla.iloc[::-1].reset_index(drop=True), config).municipios.set_index("codigo_ine")
    pd.testing.assert_frame_equal(normal, al_reves.loc[normal.index])


# ---------------- Semáforo y leyenda ----------------

@pytest.mark.parametrize("nota, esperado", [(10, "verde"), (7, "verde"), (6.99, "naranja"), (5, "naranja"),
                                            (4.99, "rojo"), (1, "rojo"), (np.nan, "sin nota")])
def test_semaforo(nota, esperado):
    assert semaforo(nota)[0] == esperado


def test_la_leyenda_tiene_los_rangos_y_el_gris():
    tabla = leyenda().set_index("color")
    assert tabla.loc["verde", "rango"] == "de 7 a 10"
    assert tabla.loc["naranja", "rango"] == "de 5 a menos de 7"
    assert tabla.loc["rojo", "rango"] == "de 1 a menos de 5"
    assert tabla.loc["sin nota", "hex"] == "#bdbdbd"


# ---------------- Sitio recomendado ----------------

def test_distancia_haversine_de_un_grado_de_latitud():
    assert distancia_km(40.0, -3.0, 41.0, -3.0) == pytest.approx(111.19, abs=0.01)


def test_el_sitio_es_el_poligono_mas_cercano_al_nudo():
    areas = areas_ejemplo()[lambda a: a["codigo_ine"] == "01002"]
    sitio = elegir_sitio(areas, 40.0, -3.0)
    assert sitio["id_area"] == "1_2"
    assert sitio["km_al_nudo"] == pytest.approx(1.11, abs=0.01)


def test_los_poligonos_mas_pequenos_que_el_cpd_no_se_eligen_si_hay_otros():
    areas = areas_ejemplo()[lambda a: a["codigo_ine"] == "01002"]
    assert elegir_sitio(areas, 40.0, -3.0, superficie_minima_m2=100_000)["id_area"] == "1_1"
    assert elegir_sitio(areas, 40.0, -3.0, superficie_minima_m2=10_000_000)["id_area"] == "1_2"   # ninguno llega


def test_sin_nudo_el_sitio_es_el_poligono_mas_grande_y_sin_poligonos_none():
    areas = areas_ejemplo()[lambda a: a["codigo_ine"] == "01002"]
    assert elegir_sitio(areas)["id_area"] == "1_1"
    assert elegir_sitio(areas.iloc[0:0], 40.0, -3.0) is None


# ---------------- Provincias ----------------

def test_cada_provincia_tiene_la_nota_de_su_mejor_municipio_y_su_color():
    tabla, config = ejemplo()
    r = calcular(tabla, config).municipios                    # notas 3,25 (01) · 5,5 (01) · 7,75 (02)
    provincias = por_provincia(r, nombres={"01": "Uno", "02": "Dos"}).set_index("codigo_provincia")
    assert provincias.loc["01", "nota"] == pytest.approx(5.5)
    assert provincias.loc["01", "municipio_recomendado"] == "B"
    assert provincias.loc["01", "semaforo"] == "naranja"
    assert provincias.loc["01", "nota_media"] == pytest.approx((3.25 + 5.5) / 2)
    assert provincias.loc["02", "semaforo"] == "verde"
    assert provincias["posicion"].to_dict() == {"02": 1, "01": 2}


def test_se_prefiere_el_mejor_municipio_con_suelo_industrial():
    tabla, config = ejemplo()
    tabla["superficie_industrial_ha"] = [12.0, 0.0, 5.0]     # B (mejor de 01) no tiene suelo
    r = calcular(tabla, config).municipios
    provincias = por_provincia(r, tabla, nombres={}).set_index("codigo_provincia")
    assert provincias.loc["01", "municipio_recomendado"] == "A"
    assert provincias.loc["01", "nota"] == pytest.approx(3.25)
    assert provincias.loc["01", "semaforo"] == "rojo"
    assert provincias.loc["01", "municipio_nota_maxima"] == "B"


def test_la_provincia_trae_sitio_mapa_y_explicacion():
    tabla, config = ejemplo()
    tabla["superficie_industrial_ha"] = [0.0, 53.0, 5.0]
    tabla["nudo_con_capacidad_cercano"] = ["N1", "N1", "N2"]
    tabla["nudo_con_capacidad_disp_rdt_demanda_mw"] = [100.0, 100.0, 20.0]
    tabla["nudo_con_capacidad_km"] = [3.0, 2.0, 8.0]
    nudos = pd.DataFrame({"nudo": ["N1", "N2"], "latitud": [40.0, 41.0], "longitud": [-3.0, -4.0]})
    r = calcular(tabla, config).municipios
    p = por_provincia(r, tabla, areas_ejemplo(), nudos, nombres={}).set_index("codigo_provincia").loc["01"]
    assert p["sitio_recomendado"] == "polígono industrial 1_2 (Cerca), coordenadas 40.01000, -3.00000"
    assert p["sitio_hectareas"] == pytest.approx(3.0)
    assert p["sitio_mapa"].startswith("https://www.google.com/maps?q=40.01000,-3.00000")
    assert "nudo N1 con 100 MW libres a 2.0 km" in p["por_que"]


def test_provincia_sin_ningun_municipio_con_nota_sale_en_gris():
    tabla, config = ejemplo(criticas=("b",))
    tabla.loc[2, "y"] = np.nan
    provincias = por_provincia(calcular(tabla, config).municipios, nombres={}).set_index("codigo_provincia")
    assert provincias.loc["02", "semaforo"] == "sin nota"
    assert pd.isna(provincias.loc["02", "nota"])
    assert provincias.loc["02", "n_datos_insuficientes"] == 1


# ---------------- config.yaml ----------------

def test_config_yaml_tiene_perfiles_validos_para_las_8_dimensiones():
    config = cargar_configuracion(RUTA_CONFIG)
    assert set(config.indicadores) == set(config.pesos)
    for perfil in ["equilibrada", *config.perfiles]:
        assert sum(validar_pesos(config.pesos_de(perfil), config.indicadores).values()) == pytest.approx(1)
