"""Creación y carga del almacén analítico de InfraScope (Data Warehouse en DuckDB).

Modelo en estrella (issue #36). Grano de cada tabla (qué representa una fila):

  Dimensiones
    dim_provincia               una fila por provincia (código INE de 2 cifras)
    dim_municipio               una fila por municipio (código INE de 5 cifras)
    dim_tiempo                  una fila por mes (id_tiempo = AAAAMM, por ejemplo 202401)
  Hechos
    fact_indicadores_municipio  una fila por municipio: indicadores de la tabla integrada (Gold)
    fact_series_mensuales       una fila por municipio y mes: consumo eléctrico (Silver, Datadis)
    fact_puntuacion             una fila por municipio: puntuación de viabilidad 0-100
    fact_prevision              una fila por municipio, año y variable: previsiones a 10 años

fact_puntuacion y fact_prevision se crean VACÍAS: las rellenarán los modelos
(src/modelos.py), que todavía no existen. No se inventan valores.

Uso (desde la raíz del proyecto):
    python src/warehouse.py                    # crea data/warehouse.duckdb
    python run_pipeline.py --solo warehouse    # lo mismo desde el pipeline
"""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

try:                                    # python -m src.warehouse / tests
    from src.lago import DIR_DATOS, Capa, ruta
    from src.territorio import PROVINCIAS
except ModuleNotFoundError as error:    # python src/warehouse.py
    if error.name != "src":
        raise
    from lago import DIR_DATOS, Capa, ruta
    from territorio import PROVINCIAS

# ---------------- Configuración ----------------
RUTA_WAREHOUSE = DIR_DATOS / "warehouse.duckdb"

# Parquet de origen (capas del Data Lake, ver docs/data_lake.md)
PARQUET_INDICADORES = ruta("tabla_integrada", Capa.GOLD)
PARQUET_SERIES = ruta("consumo_electrico_mensual", Capa.SILVER)

# Indicadores numéricos de la tabla integrada que se guardan en fact_indicadores_municipio,
# además de poblacion y superficie_km2. Si el Parquet no trae alguno, se queda vacío.
OTROS_INDICADORES = [
    "renovable_pct",
    "autoabastecimiento_pct",
    "demanda_mwh_estimada",
    "exportacion_neta_mwh_estimada",
    "precio_medio_eur_mwh",
    "coste_unitario_eur_m3",
    "tasa_paro_aprox",
    "porcentaje_trabaja_fuera_municipio",
    "area_protegida_10km_ha",
]

NOMBRES_MES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
               "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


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

    # Resto de indicadores municipales (se añaden al final para no cambiar el orden de
    # las columnas anteriores)
    for columna in OTROS_INDICADORES:
        conexion.execute(f"""
            ALTER TABLE fact_indicadores_municipio
            ADD COLUMN IF NOT EXISTS {columna} DOUBLE
        """)

    conexion.execute("""
        CREATE TABLE IF NOT EXISTS dim_tiempo (
            id_tiempo INTEGER PRIMARY KEY,      -- AAAAMM, por ejemplo 202401
            anio INTEGER NOT NULL,
            mes INTEGER NOT NULL,
            trimestre INTEGER NOT NULL,
            nombre_mes VARCHAR NOT NULL,
            UNIQUE (anio, mes),
            CHECK (mes BETWEEN 1 AND 12),
            CHECK (trimestre BETWEEN 1 AND 4),
            CHECK (id_tiempo = anio * 100 + mes)
        )
    """)

    conexion.execute("""
        CREATE TABLE IF NOT EXISTS fact_series_mensuales (
            codigo_ine VARCHAR NOT NULL,
            id_tiempo INTEGER NOT NULL,
            consumo_total_kwh DOUBLE,
            consumo_residencial_kwh DOUBLE,
            consumo_industria_kwh DOUBLE,
            consumo_servicios_kwh DOUBLE,
            consumo_no_especificado_kwh DOUBLE,
            contratos DOUBLE,
            estado VARCHAR,                     -- ok / anomalo / sin_dato (limpieza de Datadis)
            PRIMARY KEY (codigo_ine, id_tiempo),
            FOREIGN KEY (codigo_ine)
                REFERENCES dim_municipio(codigo_ine),
            FOREIGN KEY (id_tiempo)
                REFERENCES dim_tiempo(id_tiempo)
        )
    """)

    conexion.execute("""
        CREATE TABLE IF NOT EXISTS fact_puntuacion (
            codigo_ine VARCHAR PRIMARY KEY,
            puntuacion DOUBLE NOT NULL,
            fecha_calculo DATE,
            FOREIGN KEY (codigo_ine)
                REFERENCES dim_municipio(codigo_ine),
            CHECK (puntuacion BETWEEN 0 AND 100)
        )
    """)

    conexion.execute("""
        CREATE TABLE IF NOT EXISTS fact_prevision (
            codigo_ine VARCHAR NOT NULL,
            anio INTEGER NOT NULL,
            variable VARCHAR NOT NULL,          -- por ejemplo: demanda_mwh, precio_eur_mwh
            valor_previsto DOUBLE,
            limite_inferior DOUBLE,
            limite_superior DOUBLE,
            modelo VARCHAR,
            PRIMARY KEY (codigo_ine, anio, variable),
            FOREIGN KEY (codigo_ine)
                REFERENCES dim_municipio(codigo_ine)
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
    """Carga los indicadores del snapshot municipal.

    Siempre se cargan poblacion y superficie_km2; de OTROS_INDICADORES, solo los que
    existan en el Parquet (los que falten se quedan vacíos).
    """

    disponibles = {
        fila[0]
        for fila in conexion.execute(
            "DESCRIBE SELECT * FROM read_parquet(?)",
            [str(ruta_parquet)],
        ).fetchall()
    }
    columnas = ", ".join(
        ["codigo_ine", "poblacion", "superficie_km2"]
        + [c for c in OTROS_INDICADORES if c in disponibles]
    )

    conexion.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE entrada_indicadores AS
        SELECT {columnas}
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

    conexion.execute(f"""
        INSERT INTO fact_indicadores_municipio ({columnas})
        SELECT {columnas}
        FROM entrada_indicadores
    """)


def cargar_tiempo(
    conexion: duckdb.DuckDBPyConnection,
    ruta_series: str | Path,
) -> None:
    """dim_tiempo: todos los meses entre el primero y el último de las series."""

    conexion.execute(
        """
        INSERT INTO dim_tiempo
        WITH limites AS (
            SELECT
                min(make_date(anio::INTEGER, mes::INTEGER, 1)) AS desde,
                max(make_date(anio::INTEGER, mes::INTEGER, 1)) AS hasta
            FROM read_parquet(?)
        ),
        meses AS (
            SELECT unnest(
                generate_series(desde, hasta, INTERVAL 1 MONTH)
            )::DATE AS fecha
            FROM limites
        )
        SELECT
            year(fecha) * 100 + month(fecha),
            year(fecha),
            month(fecha),
            quarter(fecha),
            list_extract(?::VARCHAR[], month(fecha))  -- las listas empiezan en 1
        FROM meses
        ORDER BY 1
        ON CONFLICT DO NOTHING
        """,
        [str(ruta_series), NOMBRES_MES],
    )


def cargar_series(
    conexion: duckdb.DuckDBPyConnection,
    ruta_series: str | Path,
) -> None:
    """fact_series_mensuales: consumo eléctrico mensual por municipio (Datadis)."""

    conexion.execute(
        """
        INSERT INTO fact_series_mensuales
        SELECT
            codigo_ine,
            anio * 100 + mes,
            total_kwh,
            residencial,
            industria,
            servicios,
            no_especificado,
            contratos,
            estado
        FROM read_parquet(?)
        """,
        [str(ruta_series)],
    )


def comprobar_filas(
    conexion: duckdb.DuckDBPyConnection,
    tabla: str,
    ruta_parquet: str | Path,
) -> None:
    """Comprueba que no se ha perdido ni duplicado ninguna fila respecto al Parquet."""

    en_tabla = conexion.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]
    en_origen = conexion.execute(
        "SELECT COUNT(*) FROM read_parquet(?)",
        [str(ruta_parquet)],
    ).fetchone()[0]

    if en_tabla != en_origen:
        raise ValueError(
            f"{tabla} tiene {en_tabla} filas, "
            f"pero el Parquet de origen tiene {en_origen}."
        )


def construir_warehouse(
    ruta_parquet: str | Path,
    ruta_salida: str | Path,
    ruta_series: str | Path | None = None,
) -> Path:
    """Construye el Warehouse y publica el archivo al terminar.

    Con ruta_series también se cargan dim_tiempo y fact_series_mensuales.
    """

    origen = Path(ruta_parquet).resolve()
    destino = Path(ruta_salida).resolve()

    if origen == destino:
        raise ValueError("Source and destination must be different.")

    if not origen.is_file():
        raise FileNotFoundError(f"Missing source Parquet: {origen}")

    if ruta_series is not None and not Path(ruta_series).is_file():
        raise FileNotFoundError(f"Falta el Parquet de series: {ruta_series}")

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
            comprobar_filas(conexion, "dim_municipio", origen)
            comprobar_filas(conexion, "fact_indicadores_municipio", origen)

            if ruta_series is not None:
                cargar_tiempo(conexion, ruta_series)
                cargar_series(conexion, ruta_series)
                comprobar_filas(conexion, "fact_series_mensuales", ruta_series)

        temporal.replace(destino)

    return destino


CONSULTA_EJEMPLO = """
    SELECT m.municipio, p.provincia, p.comunidad_autonoma, f.poblacion
    FROM fact_indicadores_municipio AS f
    JOIN dim_municipio AS m USING (codigo_ine)
    JOIN dim_provincia AS p USING (codigo_provincia)
    ORDER BY f.poblacion DESC
    LIMIT 10
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Crea el Data Warehouse en DuckDB (modelo en estrella)"
    )
    parser.add_argument(
        "--destino",
        type=Path,
        default=RUTA_WAREHOUSE,
        help="archivo DuckDB de salida (por defecto data/warehouse.duckdb)",
    )
    args = parser.parse_args(argv)

    try:
        destino = construir_warehouse(
            PARQUET_INDICADORES, args.destino, PARQUET_SERIES
        )
    except Exception as error:
        print(
            "ERROR: no se ha podido crear el almacén. "
            f"Se mantiene el anterior (si existía).\n{error}\n"
            "Si faltan los Parquet: python run_pipeline.py --solo etl convertir_parquet"
        )
        return 1

    print(f"Almacén creado en {destino}")

    with duckdb.connect(str(destino), read_only=True) as conexion:
        tablas = conexion.execute("""
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'main'
            ORDER BY table_name
        """).fetchall()

        for (tabla,) in tablas:
            filas = conexion.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]
            print(f"  {tabla:<28} {filas:>7} filas")

        print("\nConsulta de ejemplo: los 10 municipios con más población")
        print(conexion.execute(CONSULTA_EJEMPLO).df().to_string(index=False))

    return 0


if __name__ == "__main__":
    sys.exit(main())
