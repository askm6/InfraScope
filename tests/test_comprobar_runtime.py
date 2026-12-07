import csv
import json
import shutil
from pathlib import Path

import pyarrow as pa
import pytest
from pyarrow import parquet

import comprobar_runtime as runtime
from src.cuadro_mandos import contrato


def _parquet(ruta, columnas):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    parquet.write_table(pa.table({columna: [1] for columna in sorted(columnas)}), ruta)


@pytest.fixture
def paquete(tmp_path):
    raiz = contrato.RAIZ
    ruta_config = contrato.CONFIG.relative_to(raiz)
    (tmp_path / ruta_config).parent.mkdir()
    shutil.copyfile(raiz / ruta_config, tmp_path / ruta_config)

    carpeta = tmp_path / "data/gold/cuadro_mandos"
    for nombre, columnas in runtime.MAPA.items():
        if columnas is not None:
            _parquet(carpeta / nombre, columnas)
    (carpeta / "metadatos.json").write_text(
        json.dumps({"generado": "2026-01-01", "dimensiones": {}}), encoding="utf-8"
    )
    (carpeta / "provincias.geojson").write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [{"id": "28", "geometry": {
            "type": "MultiPolygon",
            "coordinates": [[[[0, 0], [1, 0], [0, 1], [0, 0]]]],
        }}],
    }), encoding="utf-8")

    integrada = {
        *runtime.IDENTIFICACION, *runtime.COSTES, "renovable_pct", "autoabastecimiento_pct",
        "poblacion", "porcentaje_trabaja_fuera_municipio", "tasa_paro_aprox",
    }
    prediccion = {"seleccionado", "variable", "ambito", "fecha", "prevision", "dentro_horizonte_evaluado"}
    _parquet(carpeta.parent / "tabla_integrada.parquet", integrada)
    _parquet(carpeta.parent / "previsiones.parquet", prediccion)
    (carpeta.parent / "catalogo.json").write_text(
        json.dumps({"tabla_integrada": {}, "previsiones": {}}), encoding="utf-8"
    )
    silver = tmp_path / "data/silver"
    for nombre, columnas in runtime.TABLAS_REALES.items():
        _parquet(silver / f"{nombre}.parquet", {"codigo_ine", *columnas})
    _parquet(silver / "red_electrica_nudos.parquet", {"nudo", "latitud", "longitud"})
    (silver / "catalogo.json").write_text(json.dumps({
        nombre: {} for nombre in (*runtime.TABLAS_REALES, "red_electrica_nudos")
    }), encoding="utf-8")
    for ruta, columnas in runtime.CSV_OPCIONALES.items():
        archivo = tmp_path / ruta
        archivo.parent.mkdir(parents=True, exist_ok=True)
        with archivo.open("w", encoding="utf-8", newline="") as salida:
            csv.writer(salida).writerow(sorted(columnas))
    return tmp_path


def test_paquete_valido(paquete):
    assert set(runtime.MAPA) == set(contrato.ARCHIVOS_NECESARIOS)
    assert runtime.comprobar(paquete) == ([], [])
    assert runtime.main(["--raiz", str(paquete)]) == 0


def test_falta_archivo_obligatorio(paquete, capsys):
    (paquete / "data/gold/cuadro_mandos/provincias.geojson").unlink()
    assert runtime.main(["--raiz", str(paquete)]) == 1
    assert "provincias.geojson: archivo ausente" in capsys.readouterr().out


def test_esquema_incompatible_en_la_capa_preferida(paquete):
    _parquet(paquete / "data/gold/red_electrica_nudos.parquet", {"nudo", "latitud"})
    errores, _ = runtime.comprobar(paquete)
    assert errores == ["data/gold/red_electrica_nudos.parquet: faltan columnas longitud"]


def test_recurso_opcional_ausente(paquete, capsys):
    (paquete / Path(runtime.agua.RUTA_ENTRADA)).unlink()
    assert runtime.main(["--raiz", str(paquete)]) == 0
    assert "AVISO: " in capsys.readouterr().out


def test_config_ausente(paquete):
    (paquete / "config/config.yaml").unlink()
    errores, avisos = runtime.comprobar(paquete)
    assert len(errores) == 1
    assert errores[0].startswith("config/config.yaml: configuración ausente")
    assert avisos == []


def test_datos_desactualizados(paquete):
    (paquete / "data/gold/catalogo.json").write_text(json.dumps({
        "tabla_integrada": {"desactualizado": True},
        "previsiones": {"desactualizado": True},
    }), encoding="utf-8")
    errores, avisos = runtime.comprobar(paquete)
    assert len(errores) == len(avisos) == 1
    assert "tabla_integrada.parquet: datos desactualizados" in errores[0]
    assert "previsiones.parquet: datos desactualizados" in avisos[0]
