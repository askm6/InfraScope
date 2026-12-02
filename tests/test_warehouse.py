import duckdb
import pandas as pd
import pytest

from src.warehouse import (
    cargar_indicadores,
    cargar_municipios,
    cargar_provincias,
    cargar_series,
    cargar_tiempo,
    construir_warehouse,
    crear_esquema,
)


@pytest.fixture
def conexion():
    with duckdb.connect(":memory:") as base:
        crear_esquema(base)

        base.execute("""
            INSERT INTO dim_provincia
            VALUES ('08', 'Barcelona', 'Cataluña')
        """)

        yield base


@pytest.fixture
def parquet_municipios(tmp_path):
    datos = pd.DataFrame(
        {
            "codigo_ine": ["08001", "08002", "08003"],
            "codigo_provincia": ["08", "08", "08"],
            "municipio": [
                "Municipio de prueba A",
                "Municipio de prueba B",
                "Municipio de prueba C",
            ],
            "latitud": [41.5, 41.6, None],
            "longitud": [2.4, 2.5, None],
            "poblacion": [10000, 20000, None],
            "superficie_km2": [10.0, 20.0, None],
        }
    )

    ruta = tmp_path / "municipios.parquet"
    datos.to_parquet(ruta, index=False)

    return ruta


def test_insertar_municipio_valido(conexion):
    conexion.execute("""
        INSERT INTO dim_municipio
        VALUES ('08001', '08', 'Municipio de prueba', 41.5, 2.4)
    """)

    resultado = conexion.execute("""
        SELECT codigo_ine, codigo_provincia, municipio
        FROM dim_municipio
    """).fetchall()

    assert resultado == [
        ("08001", "08", "Municipio de prueba")
    ]


def test_rechazar_municipio_con_provincia_inexistente(conexion):
    with pytest.raises(duckdb.ConstraintException):
        conexion.execute("""
            INSERT INTO dim_municipio
            VALUES ('28079', '28', 'Otro municipio', NULL, NULL)
        """)


def test_rechazar_codigo_municipal_duplicado(conexion):
    conexion.execute("""
        INSERT INTO dim_municipio
        VALUES ('08001', '08', 'Municipio de prueba', NULL, NULL)
    """)

    with pytest.raises(duckdb.ConstraintException):
        conexion.execute("""
            INSERT INTO dim_municipio
            VALUES ('08001', '08', 'Registro repetido', NULL, NULL)
        """)


@pytest.mark.parametrize(
    "codigo_ine, provincia, latitud, longitud",
    [
        ("8001", "08", 41.5, 2.4),
        ("28079", "08", 41.5, 2.4),
        ("08001", "08", 91, 2.4),
        ("08001", "08", 41.5, 181),
        (None, "08", 41.5, 2.4),
    ],
)
def test_rechazar_municipio_invalido(
    conexion, codigo_ine, provincia, latitud, longitud
):
    with pytest.raises(duckdb.ConstraintException):
        conexion.execute(
            """
            INSERT INTO dim_municipio
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                codigo_ine,
                provincia,
                "Municipio de prueba",
                latitud,
                longitud,
            ],
        )


def test_aceptar_coordenadas_desconocidas(conexion):
    conexion.execute("""
        INSERT INTO dim_municipio
        VALUES ('08001', '08', 'Municipio de prueba', NULL, NULL)
    """)

    resultado = conexion.execute("""
        SELECT latitud, longitud
        FROM dim_municipio
        WHERE codigo_ine = '08001'
    """).fetchone()

    assert resultado == (None, None)


def test_repetir_creacion_conserva_los_datos(conexion):
    crear_esquema(conexion)

    resultado = conexion.execute("""
        SELECT COUNT(*)
        FROM dim_provincia
    """).fetchone()

    assert resultado == (1,)


def test_cargar_municipios_desde_parquet(
    conexion, parquet_municipios
):
    cargar_municipios(conexion, parquet_municipios)

    resultado = conexion.execute("""
        SELECT codigo_ine, municipio
        FROM dim_municipio
        ORDER BY codigo_ine
    """).fetchall()

    assert resultado == [
        ("08001", "Municipio de prueba A"),
        ("08002", "Municipio de prueba B"),
        ("08003", "Municipio de prueba C"),
    ]

    coordenadas = conexion.execute("""
        SELECT latitud, longitud
        FROM dim_municipio
        WHERE codigo_ine = '08003'
    """).fetchone()

    assert coordenadas == (None, None)


def test_cargar_catalogo_de_provincias(conexion):
    cargar_provincias(conexion)

    resultado = conexion.execute("""
        SELECT codigo_provincia, provincia
        FROM dim_provincia
        WHERE codigo_provincia IN ('08', '51', '52')
        ORDER BY codigo_provincia
    """).fetchall()

    assert resultado == [
        ("08", "Barcelona"),
        ("51", "Ceuta"),
        ("52", "Melilla"),
    ]


def test_repetir_carga_provincias_sin_duplicados(conexion):
    cargar_provincias(conexion)
    cargar_provincias(conexion)

    resultado = conexion.execute("""
        SELECT COUNT(*)
        FROM dim_provincia
    """).fetchone()

    assert resultado == (52,)


def test_cargar_municipio_de_otra_provincia(conexion):
    cargar_provincias(conexion)

    conexion.execute("""
        INSERT INTO dim_municipio
        VALUES ('28079', '28', 'Municipio de prueba', NULL, NULL)
    """)

    resultado = conexion.execute("""
        SELECT codigo_provincia
        FROM dim_municipio
        WHERE codigo_ine = '28079'
    """).fetchone()

    assert resultado == ("28",)


def test_relacionar_municipio_con_indicadores(
    conexion, parquet_municipios
):
    cargar_municipios(conexion, parquet_municipios)

    conexion.execute("""
        INSERT INTO fact_indicadores_municipio
            (codigo_ine, poblacion, superficie_km2)
        VALUES ('08001', 10000, 10)
    """)

    resultado = conexion.execute("""
        SELECT
            m.municipio,
            i.poblacion,
            i.superficie_km2,
            i.poblacion / i.superficie_km2 AS densidad
        FROM dim_municipio AS m
        JOIN fact_indicadores_municipio AS i
            ON m.codigo_ine = i.codigo_ine
    """).fetchone()

    assert resultado == (
        "Municipio de prueba A",
        10000,
        10,
        1000,
    )


def test_rechazar_indicadores_de_municipio_inexistente(conexion):
    with pytest.raises(duckdb.ConstraintException):
        conexion.execute("""
            INSERT INTO fact_indicadores_municipio
                (codigo_ine, poblacion, superficie_km2)
            VALUES ('08001', 10000, 10)
        """)


def test_cargar_indicadores_desde_parquet(
    conexion, parquet_municipios
):
    cargar_municipios(conexion, parquet_municipios)
    cargar_indicadores(conexion, parquet_municipios)

    resultado = conexion.execute("""
        SELECT codigo_ine, poblacion, superficie_km2
        FROM fact_indicadores_municipio
        ORDER BY codigo_ine
    """).fetchall()

    assert resultado == [
        ("08001", 10000, 10.0),
        ("08002", 20000, 20.0),
        ("08003", None, None),
    ]


def test_rechazar_poblacion_decimal(
    conexion, parquet_municipios, tmp_path
):
    datos = pd.read_parquet(parquet_municipios)
    datos.loc[0, "poblacion"] = 10.5

    ruta = tmp_path / "poblacion_invalida.parquet"
    datos.to_parquet(ruta, index=False)

    cargar_municipios(conexion, parquet_municipios)

    with pytest.raises(ValueError, match="poblacion"):
        cargar_indicadores(conexion, ruta)

    resultado = conexion.execute("""
        SELECT COUNT(*)
        FROM fact_indicadores_municipio
    """).fetchone()

    assert resultado == (0,)


def test_reconstruir_warehouse_evitar_duplicados(
    parquet_municipios, tmp_path
):
    destino = tmp_path / "warehouse.duckdb"

    construir_warehouse(parquet_municipios, destino)
    construir_warehouse(parquet_municipios, destino)

    with duckdb.connect(str(destino)) as conexion:
        municipios = conexion.execute("""
            SELECT COUNT(*) FROM dim_municipio
        """).fetchone()

        indicadores = conexion.execute("""
            SELECT COUNT(*) FROM fact_indicadores_municipio
        """).fetchone()

    assert municipios == (3,)
    assert indicadores == (3,)


def test_carga_fallida_conserva_warehouse_anterior(
    parquet_municipios, tmp_path
):
    destino = tmp_path / "warehouse.duckdb"
    construir_warehouse(parquet_municipios, destino)

    datos = pd.read_parquet(parquet_municipios)
    datos.loc[0, "poblacion"] = -1

    entrada_invalida = tmp_path / "entrada_invalida.parquet"
    datos.to_parquet(entrada_invalida, index=False)

    with pytest.raises(ValueError, match="poblacion"):
        construir_warehouse(entrada_invalida, destino)

    with duckdb.connect(str(destino)) as conexion:
        resultado = conexion.execute("""
            SELECT poblacion
            FROM fact_indicadores_municipio
            WHERE codigo_ine = '08001'
        """).fetchone()

    assert resultado == (10000,)


# ---------------- Series mensuales y tablas de los modelos (issue #36) ----------------

@pytest.fixture
def parquet_series(tmp_path):
    datos = pd.DataFrame(
        {
            "codigo_ine": ["08001", "08001", "08002"],
            "anio": [2024, 2024, 2024],
            "mes": [1, 3, 3],
            "total_kwh": [100.0, 120.0, 50.0],
            "residencial": [60.0, 70.0, None],
            "industria": [20.0, 25.0, None],
            "servicios": [20.0, 25.0, None],
            "no_especificado": [0.0, 0.0, None],
            "contratos": [10.0, 10.0, 5.0],
            "estado": ["ok", "ok", "sin_dato"],
        }
    )

    ruta = tmp_path / "series.parquet"
    datos.to_parquet(ruta, index=False)

    return ruta


def test_dim_tiempo_rellena_los_meses_sin_dato(conexion, parquet_series):
    cargar_tiempo(conexion, parquet_series)

    resultado = conexion.execute("""
        SELECT id_tiempo, trimestre, nombre_mes
        FROM dim_tiempo
        ORDER BY id_tiempo
    """).fetchall()

    assert resultado == [
        (202401, 1, "enero"),
        (202402, 1, "febrero"),
        (202403, 1, "marzo"),
    ]


def test_cargar_series_mensuales(
    conexion, parquet_municipios, parquet_series
):
    cargar_municipios(conexion, parquet_municipios)
    cargar_tiempo(conexion, parquet_series)
    cargar_series(conexion, parquet_series)

    resultado = conexion.execute("""
        SELECT s.codigo_ine, t.mes, s.consumo_total_kwh
        FROM fact_series_mensuales AS s
        JOIN dim_tiempo AS t USING (id_tiempo)
        ORDER BY s.codigo_ine, t.mes
    """).fetchall()

    assert resultado == [
        ("08001", 1, 100.0),
        ("08001", 3, 120.0),
        ("08002", 3, 50.0),
    ]


def test_rechazar_serie_de_mes_inexistente(conexion, parquet_municipios):
    cargar_municipios(conexion, parquet_municipios)

    with pytest.raises(duckdb.ConstraintException):
        conexion.execute("""
            INSERT INTO fact_series_mensuales (codigo_ine, id_tiempo)
            VALUES ('08001', 202401)
        """)


def test_rechazar_puntuacion_fuera_de_rango(conexion, parquet_municipios):
    cargar_municipios(conexion, parquet_municipios)

    with pytest.raises(duckdb.ConstraintException):
        conexion.execute("""
            INSERT INTO fact_puntuacion (codigo_ine, puntuacion)
            VALUES ('08001', 120)
        """)


def test_reconstruir_con_series_sin_duplicados(
    parquet_municipios, parquet_series, tmp_path
):
    destino = tmp_path / "warehouse.duckdb"

    construir_warehouse(parquet_municipios, destino, parquet_series)
    construir_warehouse(parquet_municipios, destino, parquet_series)

    with duckdb.connect(str(destino)) as conexion:
        series = conexion.execute("""
            SELECT COUNT(*) FROM fact_series_mensuales
        """).fetchone()

        meses = conexion.execute("""
            SELECT COUNT(*) FROM dim_tiempo
        """).fetchone()

    assert series == (3,)
    assert meses == (3,)
