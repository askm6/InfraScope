"""Creación y carga del almacén analítico de InfraScope."""

from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from src.territorio import PROVINCIAS


def crear_esquema(conexion: duckdb.DuckDBPyConnection) -> None:
    """Crea las dimensiones geográficas del Warehouse."""

    conexion.execute("""
        CREATE TABLE IF NOT EXISTS dim_provincia (
            codigo_provincia VARCHAR PRIMARY KEY,
            provincia VARCHAR NOT NULL,
            comunidad_autonoma VARCHAR NOT NULL,
            CHECK (
                regexp_full_match(codigo_provincia, '[0-9]{2}')
            )
        )
    """)

    conexion.execute("""
        CREATE TABLE IF NOT EXISTS dim_municipio (
            codigo_ine VARCHAR PRIMARY KEY,
            codigo_provincia VARCHAR NOT NULL,
            municipio VARCHAR NOT NULL,
            latitud DOUBLE,
            longitud DOUBLE,
            FOREIGN KEY (codigo_provincia)
                REFERENCES dim_provincia(codigo_provincia),
            CHECK (
                regexp_full_match(codigo_ine, '[0-9]{5}')
            ),
            CHECK (
                codigo_provincia = substring(codigo_ine, 1, 2)
            ),
            CHECK (latitud BETWEEN -90 AND 90),
            CHECK (longitud BETWEEN -180 AND 180)
        )
    """)

    conexion.execute("""
        CREATE TABLE IF NOT EXISTS fact_indicadores_municipio (
            codigo_ine VARCHAR PRIMARY KEY,
            poblacion BIGINT,
            superficie_km2 DOUBLE,
            FOREIGN KEY (codigo_ine)
                REFERENCES dim_municipio(codigo_ine),
            CHECK (poblacion >= 0),
            CHECK (
                isfinite(superficie_km2) AND superficie_km2 > 0
            )
        )
    """)


def cargar_municipios(
    conexion: duckdb.DuckDBPyConnection,
    ruta_parquet: str | Path,
) -> None:
    """Carga municipios. Sus provincias deben existir previamente."""

    conexion.execute(
        """
        INSERT INTO dim_municipio (
            codigo_ine,
            codigo_provincia,
            municipio,
            latitud,
            longitud
        )
        SELECT
            codigo_ine,
            codigo_provincia,
            municipio,
            latitud,
            longitud
        FROM read_parquet(?)
        """,
        [str(ruta_parquet)],
    )


def cargar_provincias(
    conexion: duckdb.DuckDBPyConnection,
) -> None:
    """Carga el catálogo geográfico definido en territorio.py."""

    filas = []

    for codigo, (provincia, comunidad) in PROVINCIAS.items():
        filas.append((codigo, provincia, comunidad))

    conexion.executemany(
        """
        INSERT INTO dim_provincia (
            codigo_provincia,
            provincia,
            comunidad_autonoma
        )
        VALUES (?, ?, ?)
        ON CONFLICT (codigo_provincia) DO NOTHING
        """,
        filas,
    )


def cargar_indicadores(
    conexion: duckdb.DuckDBPyConnection,
    ruta_parquet: str | Path,
) -> None:
    """Carga los indicadores del snapshot municipal."""

    conexion.execute(
        """
        CREATE OR REPLACE TEMP TABLE entrada_indicadores AS
        SELECT codigo_ine, poblacion, superficie_km2
        FROM read_parquet(?)
        """,
        [str(ruta_parquet)],
    )

    invalidas = conexion.execute("""
        SELECT COUNT(*)
        FROM entrada_indicadores
        WHERE poblacion IS NOT NULL
          AND (
              NOT isfinite(poblacion)
              OR poblacion < 0
              OR poblacion != trunc(poblacion)
          )
    """).fetchone()

    if invalidas is None:
        raise RuntimeError(
            "Could not read the population validation result."
        )

    if invalidas[0] > 0:
        raise ValueError(
            "poblacion must contain non-negative integers."
        )

    conexion.execute("""
        INSERT INTO fact_indicadores_municipio (
            codigo_ine,
            poblacion,
            superficie_km2
        )
        SELECT codigo_ine, poblacion, superficie_km2
        FROM entrada_indicadores
    """)


def construir_warehouse(
    ruta_parquet: str | Path,
    ruta_salida: str | Path,
) -> Path:
    """Construye el Warehouse y publica el archivo al terminar."""

    origen = Path(ruta_parquet).resolve()
    destino = Path(ruta_salida).resolve()

    if origen == destino:
        raise ValueError("Source and destination must be different.")

    if not origen.is_file():
        raise FileNotFoundError(f"Missing source Parquet: {origen}")

    destino.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(
        prefix="infrascope-",
        dir=destino.parent,
    ) as carpeta:
        temporal = Path(carpeta) / "warehouse.duckdb"

        with duckdb.connect(str(temporal)) as conexion:
            crear_esquema(conexion)
            cargar_provincias(conexion)
            cargar_municipios(conexion, origen)
            cargar_indicadores(conexion, origen)

        temporal.replace(destino)

    return destino
