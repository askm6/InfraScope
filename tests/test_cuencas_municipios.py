"""Tests de la cuenca hidrográfica de cada municipio (src/cuencas_municipios.py) y de los embalses de la ficha.
Los primeros usan datos sintéticos; los últimos comprueban casos conocidos y se saltan si faltan los datos."""
import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from src import cuencas_municipios as cm
from src.cuadro_mandos import datos, modelos_reales
from src.cuadro_mandos.datos import c


def demarcaciones_falsas():
    """Dos demarcaciones cuadradas de 100 x 100 km, una junto a la otra (metros, EPSG:25830)."""
    return gpd.GeoDataFrame({"cod_demarcacion": ["31", "51"], "demarcacion": ["TAJO", "GUADALQUIVIR"]},
                            geometry=[box(0, 0, 100_000, 100_000), box(100_000, 0, 200_000, 100_000)],
                            crs=cm.CRS_AREAS)


def municipios_falsos():
    """A: dentro del Tajo. B: a caballo, con el 70 % en el Guadalquivir. C: dos trozos, uno grande en el Tajo
    y uno pequeño en el Guadalquivir. D: fuera de todas las demarcaciones."""
    trozos = {"A": [box(10_000, 10_000, 20_000, 20_000)],
              "B": [box(97_000, 10_000, 107_000, 20_000)],
              "C": [box(10_000, 50_000, 40_000, 60_000), box(110_000, 50_000, 115_000, 60_000)],
              "D": [box(500_000, 500_000, 510_000, 510_000)]}
    filas = [(codigo, trozo) for codigo, lista in trozos.items() for trozo in lista]
    return gpd.GeoDataFrame({"codigo_ine": [f[0] for f in filas]}, geometry=[f[1] for f in filas], crs=cm.CRS_AREAS)


def test_cada_municipio_va_a_la_demarcacion_con_la_que_mas_se_solapa():
    tabla = cm.asignar_demarcacion(municipios_falsos(), demarcaciones_falsas()).set_index("codigo_ine")

    assert tabla.loc["A", "demarcacion"] == "TAJO" and tabla.loc["A", "porcentaje_solape"] == pytest.approx(100)
    assert tabla.loc["B", "demarcacion"] == "GUADALQUIVIR"          # 7 de 10 km dentro del Guadalquivir
    assert tabla.loc["B", "porcentaje_solape"] == pytest.approx(70)
    assert tabla.loc["C", "demarcacion"] == "TAJO"                  # suma de trozos: 300 de 350 km²
    assert tabla.loc["C", "porcentaje_solape"] == pytest.approx(300 / 350 * 100, abs=0.01)


def test_un_municipio_fuera_de_las_demarcaciones_no_sale_en_la_tabla():
    tabla = cm.asignar_demarcacion(municipios_falsos(), demarcaciones_falsas())

    assert "D" not in set(tabla["codigo_ine"])


def test_la_cuenca_de_embalses_se_encuentra_aunque_la_capa_no_lleve_tildes():
    assert cm.cuenca_de_embalses("CANTABRICO ORIENTAL") == "Cantábrico Oriental"
    assert cm.cuenca_de_embalses("CUENCAS MEDITERRANEAS ANDALUZAS") == "Cuenca Mediterránea Andaluza"
    assert cm.cuenca_de_embalses("MIÑO-SIL") == "Miño - Sil"
    assert cm.cuenca_de_embalses("JUCAR") == "Júcar"


def test_canarias_baleares_ceuta_y_melilla_no_tienen_cuenca_de_embalses():
    for demarcacion in ("GRAN CANARIA", "TENERIFE", "ISLAS BALEARES", "CEUTA", "MELILLA"):
        assert cm.cuenca_de_embalses(demarcacion) == ""


def test_una_cuenca_que_no_esta_en_los_datos_de_embalses_queda_vacia():
    assert cm.cuenca_de_embalses("TAJO", cuencas_con_datos=["Duero"]) == ""
    assert cm.cuenca_de_embalses("TAJO", cuencas_con_datos=["Tajo"]) == "Tajo"


def test_cargar_cuencas_municipios_conserva_el_cero_inicial_y_la_cuenca_vacia(tmp_path):
    ruta = tmp_path / "cuencas.csv"
    pd.DataFrame({"codigo_ine": ["08019", "35001"], "cod_demarcacion": ["101", "121"],
                  "demarcacion": ["CUENCAS INTERNAS DE CATALUÑA", "GRAN CANARIA"],
                  "cuenca": ["Cuencas Internas de Cataluña", ""], "porcentaje_solape": [100.0, 99.0]}
                 ).to_csv(ruta, index=False)

    tabla = cm.cargar_cuencas_municipios(ruta)

    assert list(tabla["codigo_ine"]) == ["08019", "35001"]
    assert tabla["cuenca"].tolist() == ["Cuencas Internas de Cataluña", ""]


def test_sin_el_archivo_cargar_cuencas_municipios_devuelve_una_tabla_vacia(tmp_path):
    assert cm.cargar_cuencas_municipios(tmp_path / "no_existe.csv").empty


# ---------------- Embalses de la ficha ----------------

def semanal(filas):
    tabla = pd.DataFrame(filas, columns=["fecha", "anio", "semana", "cuenca", "capacidad_hm3", "reserva_hm3",
                                         "llenado_pct"])
    tabla["fecha"] = pd.to_datetime(tabla["fecha"])
    return tabla


def test_embalses_de_cuenca_da_lo_mas_reciente_y_lo_habitual_de_esa_semana():
    actual = semanal([("2026-10-27", 2026, 44, "Tajo", 11056, 5728, 51.8),
                      ("2026-11-03", 2026, 45, "Tajo", 11056, 5630, 50.9)])
    historico = semanal([("2024-11-05", 2024, 45, "Tajo", 11000, 4400, 40.0),
                         ("2025-11-04", 2025, 45, "Tajo", 11000, 5500, 50.0),
                         ("2025-10-28", 2025, 44, "Tajo", 11000, 9900, 90.0),          # otra semana: no cuenta
                         ("2026-11-03", 2026, 45, "Tajo", 11056, 5630, 50.9),          # mismo año: no cuenta
                         ("2025-11-04", 2025, 45, "Duero", 7500, 7500, 100.0)])        # otra cuenca: no cuenta

    r = modelos_reales.embalses_de_cuenca(actual, historico, "Tajo")

    assert r["llenado_pct"] == pytest.approx(50.9) and r["fecha_embalses"] == "2026-11-03"
    assert r["reserva_hm3"] == pytest.approx(5630) and r["capacidad_hm3"] == pytest.approx(11056)
    assert r["llenado_habitual_pct"] == pytest.approx(45.0)


def test_sin_cuenca_o_sin_datos_de_esa_cuenca_no_se_inventa_nada():
    actual = semanal([("2026-11-03", 2026, 45, "Tajo", 11056, 5630, 50.9)])

    assert modelos_reales.embalses_de_cuenca(actual, None, "") is None
    assert modelos_reales.embalses_de_cuenca(actual, None, "Duero") is None
    assert modelos_reales.embalses_de_cuenca(None, None, "Tajo") is None


def test_sin_historico_lo_habitual_queda_en_none():
    actual = semanal([("2026-11-03", 2026, 45, "Tajo", 11056, 5630, 50.9)])

    r = modelos_reales.embalses_de_cuenca(actual, None, "Tajo")

    assert r["llenado_pct"] == pytest.approx(50.9) and r["llenado_habitual_pct"] is None


def test_la_ficha_lleva_los_embalses_solo_si_el_municipio_tiene_cuenca_con_datos():
    from types import SimpleNamespace
    fila = pd.Series({"demanda_mwh_estimada": 200_000.0, "poblacion": 10_000, "coste_operativo_meur": 50.0})
    balance = SimpleNamespace(energia_red_mwh=100_000.0, agua_m3_anio=73_000.0, empleo_directo=50)
    proyecto = datos.Proyecto(450, 10, c.Refrigeracion.EVAPORATIVA, datos.pesos_como_tupla(c.Prioridad.EQUILIBRADA.pesos),
                              fuente=datos.Fuente.REAL)
    con = pd.Series({"cuenca": "Tajo", "llenado_pct": 50.9, "reserva_hm3": 5630.0, "capacidad_hm3": 11056.0,
                     "fecha_embalses": "2026-11-03", "llenado_habitual_pct": 45.0})
    sin = pd.Series({"cuenca": float("nan"), "llenado_pct": float("nan")})

    assert modelos_reales.ficha(fila, con, balance, proyecto)["embalses"]["habitual_pct"] == pytest.approx(45.0)
    assert modelos_reales.ficha(fila, sin, balance, proyecto)["embalses"] is None
    assert modelos_reales.ficha(fila, None, balance, proyecto)["embalses"] is None


# ---------------- Casos conocidos con los datos reales ----------------

@pytest.fixture(scope="module")
def tabla_real():
    if not cm.RUTA_SALIDA.exists():
        pytest.skip("Falta data/processed/cuencas_municipios.csv (python -m src.cuencas_municipios)")
    return cm.cargar_cuencas_municipios().set_index("codigo_ine")


@pytest.mark.parametrize("codigo, cuenca", [("28079", "Tajo"),          # Madrid
                                            ("45168", "Tajo"),          # Toledo
                                            ("45095", "Tajo"),          # Illescas
                                            ("41091", "Guadalquivir"),  # Sevilla
                                            ("50297", "Ebro"),          # Zaragoza
                                            ("08019", "Cuencas Internas de Cataluña")])   # Barcelona
def test_municipios_conocidos_en_su_cuenca(tabla_real, codigo, cuenca):
    assert tabla_real.loc[codigo, "cuenca"] == cuenca


def test_las_islas_y_las_ciudades_autonomas_no_tienen_cuenca_de_embalses(tabla_real):
    islas = tabla_real[tabla_real["cod_demarcacion"].isin(["111", "121", "122", "123", "124", "125", "126", "127",
                                                          "150", "160"])]
    assert len(islas) > 0 and (islas["cuenca"] == "").all()


def test_los_municipios_no_se_repiten(tabla_real):
    assert tabla_real.index.is_unique
