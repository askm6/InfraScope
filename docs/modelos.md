# Modelos de ML: objetivo y estrategia de validación

Issue #58. Código: `src/validacion_modelos.py`. Tests: `tests/test_validacion_modelos.py`.
Evidencias: `docs/evidencias/P09.md`.

El equipo ha decidido que cada miembro entrena su propio modelo (issue #59) y que al final
se elige el mejor. Este documento fija lo que **todos** tienen que usar igual para que la
comparación sea justa: la variable objetivo, el conjunto de datos, la división
entrenamiento / prueba, la validación cruzada y las métricas.

## Cómo se ejecuta

Desde la raíz del proyecto, con el entorno activado y los Parquet de `data/silver/` y
`data/gold/` generados (`python run_pipeline.py`):

```powershell
python -m src.validacion_modelos                 # crea data/processed/objetivo_cpd.csv y muestra el diagnóstico
python -m pytest tests/test_validacion_modelos.py
```

El primer comando lee los límites municipales del IGN (`data/raw/municipios/lineas_limite_gml.zip`),
así que tarda un poco. Muestra cómo se ha asignado cada CPD, el desbalance de clases, la
división por provincias y el resultado de las líneas base.

Para evaluar un modelo propio (issue #59):

```python
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline

from src.validacion_modelos import (cargar_conjunto, dividir, evaluar_modelo, leer_semilla,
                                    lineas_base, resumir_resultados)

datos = cargar_conjunto()                 # tabla integrada + objetivo, sin variables con fuga
division = dividir(datos)                 # la misma para todos (semilla de config.yaml)
semilla = leer_semilla()

mi_modelo = make_pipeline(
    SimpleImputer(strategy="median"),
    RandomForestClassifier(class_weight="balanced", random_state=semilla),
)
modelos = {**lineas_base(), "random_forest": mi_modelo}
resultados = pd.concat([evaluar_modelo(m, datos, nombre=n, division=division)
                        for n, m in modelos.items()])
print(resumir_resultados(resultados))
```

Reglas para que los resultados sean comparables:

- Usar siempre `cargar_conjunto()`, `dividir()` y `evaluar_modelo()`. No hacer divisiones propias.
- El modelo debe tener `predict_proba`. Si imputa, escala o selecciona variables, todo va
  dentro de un `Pipeline`: `evaluar_modelo` entrena una copia nueva en cada pliegue y así
  el preprocesado nunca ve los datos de validación ni de prueba.
- Fijar `random_state=leer_semilla()` en los modelos que lo tengan.
- Se pueden elegir los predictores con `columnas=[...]`, pero `separar_xy` da error si alguno
  tiene fuga o no existe.
- El conjunto de prueba se mira solo al final, para el modelo elegido de cada persona. Para
  ajustar hiperparámetros se usa la media de la validación cruzada.

## Variable objetivo

**`tiene_cpd`**: 1 si el municipio tiene al menos un CPD registrado; 0 si no tiene ninguno.
El modelo responde a: «¿se parece este municipio a los municipios donde hoy hay CPD?».
Su salida es una probabilidad que sirve para ordenar municipios (ranking).

### Fuentes de los CPD

| | |
|---|---|
| Archivos | `data/raw/telecomunicaciones/peeringdb_cpd_existentes_espana.csv` y `osm_cpd_espana.csv`, limpiados y agrupados por `src/cpd_existentes.py` en `cpd_existentes` (Silver) |
| Registros | Un emplazamiento por fila: los registros a menos de 250 m se unen (mismo CPD en las dos fuentes, campus o edificio compartido). 88 emplazamientos: 51 solo PeeringDB, 27 solo OSM, 10 en las dos |
| Fecha de la extracción | No consta en los archivos (los archivos son del 20 y el 23/11/2026) |
| Cobertura | Península, Baleares y Canarias. 3 emplazamientos sin coordenadas |

### Cómo se asigna cada CPD a su municipio

`cpd_existentes` no tiene código INE, solo coordenadas y, a veces, la ciudad. La ciudad no
sirve como municipio: PeeringDB pone «Madrid» o «Barcelona» a CPD que están en Alcobendas,
Coslada o L'Hospitalet. Con el municipio de centro más cercano también fallan muchos
(los municipios grandes tienen su centro lejos de los polígonos industriales). Por eso:

1. **`poligono_ign`**: se busca el término municipal (límites oficiales del IGN) que
   contiene las coordenadas del CPD (método del rayo, con los huecos de los enclaves).
2. **`centroide_mas_cercano`**: si las coordenadas no caen en ningún término (en la costa,
   por ejemplo), el municipio con el centro más cercano.
3. **`nombre_ciudad`**: si no hay coordenadas, el municipio cuyo nombre coincide con la
   ciudad (sin tildes ni mayúsculas), solo si hay uno.
4. **`sin_asignar`**: no cuenta para el objetivo. Se lista para revisarlo.

Varios CPD en el mismo municipio dan **una sola etiqueta 1** (`n_cpd` guarda cuántos hay,
pero no se usa como predictor). El resultado está en `data/processed/objetivo_cpd.csv`:
`codigo_ine`, `tiene_cpd`, `n_cpd`, `ids_cpd` (una fila por municipio de la lista maestra).

### Limitaciones de la etiqueta

- **Faltan CPD (etiquetas positivas incompletas).** PeeringDB solo recoge los CPD con
  interconexión (colocation) y OSM depende de lo que hayan mapeado voluntarios. Un 0
  significa «no hay ningún CPD registrado», no «no hay CPD». Por eso los falsos positivos
  del modelo no son siempre errores: pueden ser CPD que no están en las fuentes.
- **Presencia no es viabilidad.** Los CPD actuales están donde están por la demanda,
  los clientes y la historia (cerca de Madrid y Barcelona), no solo por las condiciones del
  territorio. El modelo aprende a parecerse a esa decisión, no la viabilidad técnica.
- **Muy pocos positivos y concentrados.** 51 municipios de 8.132 (0,63 %, 158 sin CPD por
  cada uno con CPD), en 23 de las 52 provincias. Solo Madrid tiene el 23,5 % de los
  positivos. Detalle en `docs/evidencias/P09.md`.
- **Fecha desconocida.** No se sabe cuándo se extrajeron los datos, así que no se puede
  hacer una validación temporal (entrenar con CPD antiguos y probar con los nuevos).

## Variables con fuga (excluidas)

Una variable tiene fuga cuando se calcula a partir de la respuesta: el modelo «haría
trampa» y la evaluación saldría mejor de lo que es. `preparar_conjunto` las quita y
`separar_xy` da error si alguien las pide:

| Variables | Por qué |
|---|---|
| `cpd_mas_cercano`, `dist_cpd_km`, `n_cpd_10km`, `n_cpd_50km`, `redes_max_10km`, `redes_max_50km`, `n_hiperescala_50km` | Se calculan con los mismos CPD del objetivo (`cpd_municipios`) |
| `n_cpd`, `ids_cpd`, `metodo_asignacion` | Son el propio objetivo |
| `nota`, `ranking`, `dim_*`, `aporte_*`, `estado_*` | La dimensión de telecomunicaciones de la nota usa `n_cpd_50km` y `redes_max_50km` (`src/cuadro_mandos/preparar_datos.py`) |
| Cualquier columna que contenga `cpd` o `hiperescala` | Regla general para columnas nuevas |

Además se quitan los identificadores (`codigo_ine`, `codigo_provincia`, `municipio`) y las
coordenadas (`latitud`, `longitud`): con ellas el modelo aprendería *dónde* están los CPD
actuales en vez de *qué condiciones* tienen esos municipios.

Hoy los predictores son las columnas numéricas de la tabla integrada (Gold): superficie,
renovables, autoabastecimiento, demanda, exportación neta, precio de la luz, coste del
agua, población, paro, movilidad laboral y área protegida. Si se añaden más a la tabla
integrada, entran solas mientras no tengan fuga.

## División de los datos

Los municipios vecinos se parecen (autocorrelación espacial) y los CPD están concentrados
en pocas provincias. Si un municipio de Madrid está en entrenamiento y su vecino en prueba,
el modelo acierta por cercanía y la evaluación es optimista. Por eso la división es **por
grupos (provincias)**: una provincia entera está en un solo conjunto.

| Conjunto | Cómo se forma |
|---|---|
| Prueba | Un pliegue de `StratifiedGroupKFold(5)` por provincias: alrededor del 20 % de las provincias. Se usa una sola vez al final |
| Entrenamiento | El resto de provincias |
| Validación cruzada | `StratifiedGroupKFold(5)` por provincias dentro del entrenamiento |

- **Estratificada**: intenta que cada conjunto tenga una proporción parecida de municipios
  con CPD.
- **Reproducible**: la semilla es `semilla` de `config/config.yaml` (42). Con la misma
  semilla y los mismos datos la división es siempre la misma.
- **Comprobaciones** (dan error, no aviso): ningún municipio ni provincia en dos conjuntos
  a la vez; cada conjunto tiene las dos clases y al menos `MIN_POR_CLASE = 5` municipios de
  cada una. Si no se cumple, el mensaje dice qué conjunto falla y por qué.

`MIN_POR_CLASE = 5` es una decisión del equipo para que las métricas no dependan de 1 o 2
municipios; se puede revisar.

## Métricas comunes

Con menos de un 1 % de positivos, la exactitud (accuracy) no sirve: decir «ningún
municipio tiene CPD» acierta más del 99 %. Se usan las métricas de la clase positiva:

| Métrica | Qué mide | Depende del umbral |
|---|---|---|
| `precision` | De los municipios marcados con CPD, cuántos lo tienen | Sí (0,5) |
| `exhaustividad` | De los municipios con CPD, cuántos encuentra (recall, sensibilidad) | Sí |
| `f1` | Media armónica de precisión y exhaustividad | Sí |
| `auc_pr` | Área bajo la curva precisión-exhaustividad (average precision). **Métrica principal** | No |
| `auc_roc` | Área bajo la curva ROC | No |
| `precision_en_k` | Precisión entre los k municipios con más probabilidad (k = municipios con CPD del conjunto) | No |

`auc_pr` es la principal porque el resultado se usa como ranking y porque con clases tan
desbalanceadas la curva ROC puede salir alta aunque el modelo marque muchos falsos
positivos. Un modelo al azar saca `auc_pr` = prevalencia y `auc_roc` = 0,5.

Casos especiales:

- Si el modelo no predice ningún positivo, `precision` y `f1` valen 0 y sale un aviso.
- Si un conjunto tiene una sola clase, `calcular_metricas` da error (las AUC no existen).

`resumir_resultados` da, por modelo, la media y la desviación de cada métrica en los 5
pliegues de validación y el valor en prueba.

## Líneas base

Cualquier modelo del equipo tiene que superar a estas dos (`lineas_base()`):

| Línea base | Qué hace |
|---|---|
| `base_proporcion` | `DummyClassifier(strategy="prior")`: da a todos la misma probabilidad (la proporción de positivos). Es el azar |
| `base_poblacion` | Más población = más probabilidad de CPD. Un modelo que no mejore a esta regla no aporta nada |

## Condiciones antes de entrenar (issue #59)

1. Ejecutar `python -m src.validacion_modelos` y revisar los CPD que no se asignan por
   polígono.
2. Comprobar que la división no da errores de clases con los datos reales (P09).
3. Que el equipo revise y acepte el objetivo y sus limitaciones.
4. Si la división no tuviera suficientes positivos en algún conjunto, no entrenar:
   documentarlo y acordar otra estrategia (por ejemplo, menos pliegues o agrupar por
   comunidad autónoma) u otro objetivo.
