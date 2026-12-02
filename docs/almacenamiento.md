# Data Warehouse en DuckDB (modelo en estrella)

El Data Warehouse guarda los datos ya preparados del Data Lake (ver
[data_lake.md](data_lake.md)) en una base de datos DuckDB, `data/warehouse.duckdb`, para que
el análisis, los modelos y el cuadro de mandos puedan consultarlos con SQL sin cargar todos
los Parquet en memoria. Lo crea `src/warehouse.py`: la base (provincias, municipios,
población y superficie, y la reconstrucción segura) llegó con la PR #78 (issue #54) y la
issue #36 añade el resto de indicadores, la dimensión de tiempo, las series mensuales, las
tablas de los modelos, el paso en el pipeline y esta documentación.

DuckDB es una base de datos **analítica** (guarda los datos por columnas, como Parquet) que
funciona dentro de Python, sin servidor, y se guarda en un único archivo. Lee los Parquet
directamente con `read_parquet`.

## Modelo en estrella

En un modelo en estrella hay dos tipos de tablas:

- **Tablas de hechos** (`fact_*`): las medidas numéricas que se analizan (población, consumo,
  puntuación…).
- **Dimensiones** (`dim_*`): describen el contexto de cada hecho y sirven para filtrar y
  agrupar: *dónde* (municipio, provincia) y *cuándo* (mes).

Cada hecho apunta a sus dimensiones con una **clave foránea**. Así los nombres de los
municipios o de las provincias se guardan una sola vez y no se repiten en cada tabla.

```mermaid
erDiagram
    dim_provincia ||--o{ dim_municipio : "tiene"
    dim_municipio ||--|| fact_indicadores_municipio : "1 fila por municipio"
    dim_municipio ||--o{ fact_series_mensuales : "1 fila por municipio y mes"
    dim_tiempo    ||--o{ fact_series_mensuales : ""
    dim_municipio ||--o| fact_puntuacion : "1 fila por municipio"
    dim_municipio ||--o{ fact_prevision : "1 fila por municipio, año y variable"

    dim_provincia {
        VARCHAR codigo_provincia PK
        VARCHAR provincia
        VARCHAR comunidad_autonoma
    }
    dim_municipio {
        VARCHAR codigo_ine PK
        VARCHAR municipio
        VARCHAR codigo_provincia FK
        DOUBLE latitud
        DOUBLE longitud
    }
    dim_tiempo {
        INTEGER id_tiempo PK "AAAAMM"
        INTEGER anio
        INTEGER mes
        INTEGER trimestre
        VARCHAR nombre_mes
    }
    fact_indicadores_municipio {
        VARCHAR codigo_ine PK,FK
        BIGINT poblacion
        DOUBLE superficie_km2
        DOUBLE renovable_pct
        DOUBLE autoabastecimiento_pct
        DOUBLE demanda_mwh_estimada
        DOUBLE exportacion_neta_mwh_estimada
        DOUBLE precio_medio_eur_mwh
        DOUBLE coste_unitario_eur_m3
        DOUBLE tasa_paro_aprox
        DOUBLE porcentaje_trabaja_fuera_municipio
        DOUBLE area_protegida_10km_ha
    }
    fact_series_mensuales {
        VARCHAR codigo_ine PK,FK
        INTEGER id_tiempo PK,FK
        DOUBLE consumo_total_kwh
        DOUBLE consumo_residencial_kwh
        DOUBLE consumo_industria_kwh
        DOUBLE consumo_servicios_kwh
        DOUBLE consumo_no_especificado_kwh
        DOUBLE contratos
        VARCHAR estado
    }
    fact_puntuacion {
        VARCHAR codigo_ine PK,FK
        DOUBLE puntuacion "0-100"
        DATE fecha_calculo
    }
    fact_prevision {
        VARCHAR codigo_ine PK,FK
        INTEGER anio PK
        VARCHAR variable PK
        DOUBLE valor_previsto
        DOUBLE limite_inferior
        DOUBLE limite_superior
        VARCHAR modelo
    }
```

GitHub y VS Code (con la extensión de Mermaid) dibujan este diagrama automáticamente.

## Tablas y grano

El **grano** de una tabla es lo que representa cada fila. Definirlo evita mezclar datos de
distinto nivel (por ejemplo, un dato anual con uno mensual) y garantiza que la clave primaria
no se repita.

| Tabla | Grano (una fila es…) | Clave primaria | Origen |
|---|---|---|---|
| `dim_provincia` | una provincia | `codigo_provincia` | `src/territorio.py` (52 provincias) |
| `dim_municipio` | un municipio | `codigo_ine` | Gold: `tabla_integrada` |
| `dim_tiempo` | un mes | `id_tiempo` (AAAAMM) | meses entre el primero y el último de las series |
| `fact_indicadores_municipio` | un municipio (foto actual de sus indicadores) | `codigo_ine` | Gold: `tabla_integrada` |
| `fact_series_mensuales` | un municipio en un mes | `codigo_ine`, `id_tiempo` | Silver: `consumo_electrico_mensual` (Datadis) |
| `fact_puntuacion` | un municipio | `codigo_ine` | **vacía**: la rellenarán los modelos |
| `fact_prevision` | un municipio, un año y una variable prevista | `codigo_ine`, `anio`, `variable` | **vacía**: la rellenarán los modelos |

Notas:

- Los indicadores municipales (una foto por municipio) y las series mensuales están en tablas
  separadas porque tienen grano distinto.
- `fact_series_mensuales` solo tiene los municipios con datos de Datadis (de momento 29
  municipios y 957 filas, desde enero de 2024). No es un error: Datadis no se descarga para
  todos los municipios (ver README).
- `fact_puntuacion` y `fact_prevision` se crean vacías porque `src/modelos.py` todavía no
  existe. No se inventan valores.
- Las unidades son las de los datasets de origen: consumo en kWh, energía en MWh, precio en
  €/MWh, agua en €/m³, superficie en km² y área protegida en hectáreas.

## Reglas que se comprueban al cargar

DuckDB comprueba estas reglas al insertar cada fila. Si alguna falla, la carga se detiene:

- Las claves primarias no se pueden repetir ni estar vacías.
- Las claves foráneas tienen que existir en su dimensión (por ejemplo, no puede haber una
  serie mensual de un municipio que no esté en `dim_municipio`).
- `codigo_ine` tiene 5 cifras, `codigo_provincia` 2 y coinciden (`28079` es de la provincia `28`).
- Latitud y longitud están en rangos válidos, el mes entre 1 y 12, la población no es
  negativa y la puntuación está entre 0 y 100.

Además, antes de publicar el almacén se comprueba que el número de filas de
`dim_municipio`, `fact_indicadores_municipio` y `fact_series_mensuales` coincide con el de su
Parquet de origen, y que la población es un número entero no negativo.

## Procedimiento de carga

1. Se crea una base de datos **temporal** en una carpeta temporal dentro de `data/`.
2. Se crean las tablas y se cargan en orden: primero las dimensiones y después los hechos
   (los hechos necesitan que sus dimensiones ya existan).
3. Se hacen las comprobaciones del apartado anterior.
4. Si todo va bien, el temporal **sustituye** a `data/warehouse.duckdb`. Si algo falla, se
   borra el temporal, se mantiene el almacén anterior y el script termina con error.

El almacén se crea siempre **desde cero**, así que se puede ejecutar varias veces seguidas sin
que se dupliquen filas.

## Cómo usarlo

Necesita que existan los Parquet de Gold y Silver (`python run_pipeline.py --solo etl
convertir_parquet`). Después:

```powershell
python src/warehouse.py                    # crea data/warehouse.duckdb
python run_pipeline.py --solo warehouse    # lo mismo desde el pipeline
```

`python run_pipeline.py` lo ejecuta automáticamente como último paso. Los tests están en
`tests/test_warehouse.py` (`python -m pytest tests/test_warehouse.py`). Al terminar, el script
muestra las filas de cada tabla y la consulta de ejemplo de los 10 municipios con más
población.

Desde Python (abre el archivo en modo solo lectura para no bloquearlo):

```python
import duckdb

con = duckdb.connect("data/warehouse.duckdb", read_only=True)
df = con.sql("SELECT * FROM dim_municipio LIMIT 5").df()   # .df() lo pasa a pandas
```

## Consultas de ejemplo

Los 10 municipios con más población:

```sql
SELECT m.municipio, p.provincia, p.comunidad_autonoma, f.poblacion
FROM fact_indicadores_municipio f
JOIN dim_municipio m USING (codigo_ine)
JOIN dim_provincia p USING (codigo_provincia)
ORDER BY f.poblacion DESC
LIMIT 10;
```

Población y porcentaje medio de renovables por comunidad autónoma:

```sql
SELECT p.comunidad_autonoma,
       sum(f.poblacion)              AS poblacion,
       round(avg(f.renovable_pct), 1) AS renovable_pct_medio
FROM fact_indicadores_municipio f
JOIN dim_municipio m USING (codigo_ine)
JOIN dim_provincia p USING (codigo_provincia)
GROUP BY p.comunidad_autonoma
ORDER BY poblacion DESC;
```

Consumo eléctrico total por trimestre en los municipios con datos de Datadis:

```sql
SELECT t.anio, t.trimestre, round(sum(s.consumo_total_kwh) / 1000) AS consumo_mwh
FROM fact_series_mensuales s
JOIN dim_tiempo t USING (id_tiempo)
WHERE s.estado = 'ok'
GROUP BY t.anio, t.trimestre
ORDER BY t.anio, t.trimestre;
```
