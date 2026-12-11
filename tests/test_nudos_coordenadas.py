"""Tests de las coordenadas extra de los nudos de REE (src/nudos_coordenadas.py)."""
import pandas as pd
import pytest

from src import nudos_coordenadas as nc

hay_datos = nc.RUTA_OSM_BASE.exists() and nc.RUTA_OSM_OVERPASS.exists()


def test_sin_archivo_de_salida_no_hay_coordenadas_extra(monkeypatch, tmp_path):
    monkeypatch.setattr(nc, "RUTA_SALIDA", tmp_path / "no_existe.csv")
    assert nc.leer_extra().empty


def test_si_faltan_las_subestaciones_de_osm_el_error_dice_como_bajarlas(monkeypatch, tmp_path):
    monkeypatch.setattr(nc, "RUTA_OSM_OVERPASS", tmp_path / "falta.csv")
    with pytest.raises(FileNotFoundError, match="run_pipeline.py"):
        nc.completar_coordenadas()


@pytest.mark.skipif(not hay_datos, reason="faltan las subestaciones de OSM en data/raw/energia")
def test_los_nudos_completados_son_exactos_estan_en_espana_y_no_tenian_posicion():
    from src import lago
    nuevos = nc.completar_coordenadas()
    assert (nuevos["estado_emparejamiento"] == "exacto").all()          # los aproximados no se adivinan
    assert nuevos["latitud"].between(27, 44).all() and nuevos["longitud"].between(-19, 5).all()
    previos = lago.leer("red_electrica_nudos", ["nudo", "latitud"]).set_index("nudo")["latitud"]
    assert previos.loc[nuevos["nudo"]].isna().all()
    assert not nuevos["nudo"].duplicated().any()
