import geopandas as gpd
import pytest
from shapely.geometry import Point, Polygon, box

from src.suelo import leer_msi, tablas_candidatas


def capa_msi(geometria, provincia="8", municipio="19", id_area="a"):
    return gpd.GeoDataFrame(
        {"cpro": [provincia], "municipio": [municipio], "id": [id_area]},
        geometry=[geometria],
        crs=4326,
    )


def test_agrupa_capas_con_distinto_crs_y_conserva_puntos_interiores():
    exterior = box(2, 41, 2.01, 41.01)
    hueco = box(2.003, 41.003, 2.007, 41.007)
    poligono = Polygon(exterior.exterior.coords, [hueco.exterior.coords])
    otra = box(2.02, 41, 2.03, 41.01)
    capas = [capa_msi(poligono), capa_msi(otra, id_area="b").to_crs(25831)]
    areas, resumen = tablas_candidatas(capas, {"08019", "08020"})
    assert areas["codigo_ine"].tolist() == ["08019", "08019"]
    assert areas["id_area"].tolist() == ["a", "b"]
    assert 0 < areas.iloc[0].superficie_m2 < areas.iloc[1].superficie_m2
    for registro, geometria in zip(areas.itertuples(), (poligono, otra)):
        punto = Point(registro.lon_punto_interior, registro.lat_punto_interior)
        assert geometria.contains(punto)
    assert resumen["codigo_ine"].tolist() == ["08019"]
    assert resumen["n_areas_industriales"].tolist() == [2]
    assert resumen.iloc[0].superficie_industrial_ha == pytest.approx(
        areas["superficie_m2"].sum() / 10_000
    )


def test_rechaza_ids_duplicados_entre_capas():
    capa = capa_msi(box(2, 41, 2.01, 41.01))
    with pytest.raises(ValueError, match="duplicados"):
        tablas_candidatas([capa, capa], {"08019"})


def test_lee_id_de_canarias_como_fid(tmp_path):
    ruta = tmp_path / "canarias.gpkg"
    capa = capa_msi(box(2, 41, 2.01, 41.01)).drop(columns="id")
    capa.to_file(ruta, layer="MSI", engine="pyogrio", layer_options={"FID": "id"})
    assert leer_msi(ruta)["id"].tolist() == [1]


def test_registra_exclusiones_sin_convertirlas_en_ceros():
    capas = [
        capa_msi(box(2, 41, 2.01, 41.01)),
        capa_msi(box(2, 41, 2.01, 41.01), municipio="900", id_area="b"),
        capa_msi(Point(2, 41), id_area="c"),
    ]
    exclusiones = []
    areas, resumen = tablas_candidatas(capas, {"08019"}, exclusiones)
    assert areas["id_area"].tolist() == ["a"]
    assert resumen["n_areas_industriales"].tolist() == [1]
    assert exclusiones == [
        ("08900", "b", "codigo_fuera_del_ine"),
        ("08019", "c", "geometria_invalida"),
    ]


@pytest.mark.parametrize(
    ("geometria", "municipio", "error"),
    [
        (box(2, 41, 2.01, 41.01), "999", "catálogo INE"),
        (box(2, 41, 2.01, 41.01), "x", "inválido"),
        (Point(2, 41), "19", "no poligonal"),
    ],
)
def test_rechaza_datos_incompatibles(geometria, municipio, error):
    with pytest.raises(ValueError, match=error):
        tablas_candidatas(
            [capa_msi(geometria, municipio=municipio)], {"08019"}
        )
