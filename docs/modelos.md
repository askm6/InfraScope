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

## Modelo de Olalla: regresión logística (issue #87)

Código: `src/modelos/modelo_olalla.py`. Tests: `tests/test_modelo_olalla.py`.
Evidencias: `docs/evidencias/P10_olalla.md`.

```powershell
python -m src.modelos.modelo_olalla              # elección de C, resultados frente a las líneas base e importancia de variables
python -m pytest tests/test_modelo_olalla.py
```

Usa el objetivo, los predictores, la división (semilla 42) y las métricas comunes de arriba,
sin cambiar nada: se evalúa con `evaluar_modelo(crear_modelo(), datos)`.

### Por qué una regresión logística

- **Pocos positivos.** Con 41 municipios con CPD en el entrenamiento, un modelo sencillo
  (11 coeficientes más el término independiente) tiene menos riesgo de sobreajuste
  (overfitting) que un bosque de árboles con cientos de reglas.
- **Explicable.** Cada coeficiente dice en qué dirección y cuánto mueve una variable la
  probabilidad. Es lo que pide la #87 («explicar las variables más importantes»).
- **Probado frente a otros.** En una prueba previa con la misma validación cruzada (sin mirar
  la prueba), la logística fue la única que superó a la línea base de población en AUC-PR
  (detalle en P10_olalla). Random Forest (0,245) y Gradient Boosting (0,127) quedaron muy
  por debajo: con tan pocos positivos sus árboles se ajustan a municipios concretos. Esos
  tipos de modelo los pueden probar otros miembros del equipo con otros ajustes.

### El Pipeline (preprocesado + estimador)

Todo va dentro del `Pipeline`, así que en cada pliegue se ajusta **solo con el
entrenamiento** de ese pliegue (ni la validación ni la prueba influyen en medianas, medias
o desviaciones).

| Paso | Qué hace | Por qué |
|---|---|---|
| `comprobar` | Exige los mismos predictores del entrenamiento, numéricos | Un esquema distinto da error claro («Faltan predictores...») y no un resultado erróneo |
| `imputar` | Vacíos → mediana del entrenamiento, más una columna 0/1 `missingindicator_*` | La mediana no se deja arrastrar por los valores extremos; el indicador conserva la información de que faltaba |
| `quitar_constantes` | Quita columnas con varianza 0 | En la tabla integrada, `precio_medio_eur_mwh` es un único precio nacional de REE (media anual del mercado, `src/energia.py`): 65,28 €/MWh en todos los municipios, así que no los distingue. El precio real que paga un CPD sí varía (peajes según la tensión de conexión, contrato, sistemas de Baleares, Canarias, Ceuta y Melilla), pero ese dato no está por municipio |
| `log` | Transformación logarítmica con signo | Población y demanda son muy asimétricas (de 6 a 3,5 millones de habitantes) |
| `escalar` | Estandarización (z-score) | La regularización trata igual a todas las variables y los coeficientes se pueden comparar |
| `logistica` | Regresión logística L2, C = 0,03, `class_weight="balanced"` | Estimador; tratamiento del desbalance de clases |

### Fórmulas del modelo

**Transformación logarítmica con signo** (admite ceros y la exportación neta, que puede ser
negativa):

$$x' = \operatorname{signo}(x)\cdot \ln(1 + |x|)$$

**Estandarización**, con la media $\mu_j$ y la desviación típica $\sigma_j$ de la variable $j$
calculadas en el entrenamiento:

$$z_j = \frac{x'_j - \mu_j}{\sigma_j}$$

**Regresión logística.** Combina las variables de forma lineal (el *logit* o log-odds) y lo
pasa por la función sigmoide, que da un número entre 0 y 1:

$$\text{logit} = \ln\frac{p}{1-p} = \beta_0 + \sum_{j} \beta_j z_j \qquad
p = P(\texttt{tiene\_cpd}=1 \mid z) = \sigma(\text{logit}) = \frac{1}{1 + e^{-\text{logit}}}$$

**Función de pérdida** que minimiza scikit-learn: entropía cruzada binaria (log-loss)
ponderada por clase, más la penalización L2 (Ridge) sobre los coeficientes:

$$\min_{\beta}\; \frac{1}{2}\sum_{j}\beta_j^2 \;+\; C\sum_{i=1}^{n} w_{y_i}\Big[-y_i\ln p_i - (1-y_i)\ln(1-p_i)\Big]$$

- $C$ es la **inversa** de la fuerza de la regularización: un $C$ pequeño encoge más los
  coeficientes hacia 0 y reduce el sobreajuste. Se eligió $C = 0{,}03$ con la media de AUC-PR
  de la validación cruzada entre $\{0{,}003;\ 0{,}01;\ 0{,}03;\ 0{,}1;\ 0{,}3;\ 1\}$ (nunca con la prueba).
- **Pesos por clase** (`class_weight="balanced"`), con $n$ municipios y $n_c$ de la clase $c$:

  $$w_c = \frac{n}{2\, n_c}$$

  En el entrenamiento completo (6.480 municipios, 41 con CPD): $w_1 = 6480/(2\cdot 41) \approx 79{,}0$
  y $w_0 = 6480/(2\cdot 6439) \approx 0{,}50$. Equivocarse con un municipio con CPD cuesta unas
  158 veces más que con uno sin CPD, así que el modelo no puede ignorar la clase minoritaria.

**Cómo leer un coeficiente.** Si $\beta_j$ es el coeficiente de la variable $j$
estandarizada, al subir esa variable una desviación típica (en escala logarítmica) con las
demás fijas, las odds $p/(1-p)$ se multiplican por la **razón de odds** (odds ratio):

$$OR_j = e^{\beta_j}$$

$OR > 1$ sube la probabilidad de CPD; $OR < 1$ la baja.

### Fórmulas de las métricas

Con VP (verdaderos positivos), FP (falsos positivos) y FN (falsos negativos) al umbral 0,5:

$$\text{precisión} = \frac{VP}{VP + FP} \qquad \text{exhaustividad} = \frac{VP}{VP + FN} \qquad
F_1 = 2\cdot\frac{\text{precisión}\cdot\text{exhaustividad}}{\text{precisión}+\text{exhaustividad}}$$

**AUC-PR** (average precision, la principal). Se ordenan los municipios por probabilidad y,
para cada umbral $n$, se calcula la precisión $P_n$ y la exhaustividad $R_n$:

$$AP = \sum_{n} (R_n - R_{n-1})\, P_n$$

Un modelo al azar saca la prevalencia (0,006). **AUC-ROC**: área bajo la curva de la tasa de
verdaderos positivos $VP/(VP+FN)$ frente a la de falsos positivos $FP/(FP+VN)$; es la
probabilidad de que un municipio con CPD elegido al azar tenga más probabilidad que uno sin
CPD (al azar = 0,5). **Precisión en k**, con $k$ = número de municipios con CPD del conjunto:

$$\text{precisión@}k = \frac{\#\{\text{municipios con CPD entre los } k \text{ de mayor } p\}}{k}$$

### Resultados (semilla 42)

| Métrica | `base_poblacion` | `logistica_olalla` |
|---|---|---|
| AUC-PR validación (media ± desv.) | 0,353 ± 0,112 | **0,393 ± 0,139** |
| AUC-ROC validación | 0,963 ± 0,022 | 0,957 ± 0,033 |
| Precisión en k validación | 0,365 ± 0,075 | **0,417 ± 0,172** |
| AUC-PR prueba | **0,710** | 0,601 |
| AUC-ROC prueba | 0,988 | **0,990** |
| Precisión en k prueba | 0,600 | 0,600 |
| Precisión / exhaustividad / F1 prueba (umbral 0,5) | 0,013 / 1,000 / 0,026 | 0,059 / 1,000 / 0,112 |

- En validación supera a la población en AUC-PR en 4 de los 5 pliegues, pero la mejora
  (+0,04) es **menor que la desviación entre pliegues** (0,14): no es una mejora clara.
- En prueba es **peor** que la población en AUC-PR (0,60 frente a 0,71) e igual en precisión
  en k (6 de los 10 municipios con CPD entre los 10 primeros).
- **Conclusión:** el modelo no mejora de forma fiable a la regla «más población, más CPD».
  Con los predictores actuales, lo que mejor separa a los municipios con CPD es su tamaño.

### Importancia de variables

Coeficientes medios de los 5 pliegues (detalle en P10_olalla):

| Variable | Coeficiente medio | Odds ratio | ¿Mismo signo en los 5 pliegues? |
|---|---|---|---|
| `demanda_mwh_estimada` | +1,40 | 4,04 | Sí |
| `poblacion` | +1,01 | 2,74 | Sí |
| `autoabastecimiento_pct` | −0,64 | 0,53 | Sí |
| `porcentaje_trabaja_fuera_municipio` | +0,37 | 1,45 | No |
| `renovable_pct` | +0,31 | 1,37 | No |
| resto | entre −0,2 y +0,2 | | No |

- **Demanda eléctrica y población** son las más importantes y siempre suben la probabilidad.
  Están muy relacionadas entre sí (colinealidad), así que el reparto del peso entre las dos
  no es interpretable: juntas significan «municipio grande».
- **Autoabastecimiento** baja la probabilidad: los municipios que generan menos energía de
  la que consumen (ciudades) tienen más CPD.
- Las demás cambian de signo según el pliegue: **no se puede afirmar** que influyan.

### Qué significan las predicciones y sus límites

- La salida es una **puntuación para ordenar** municipios por parecido a los que hoy tienen
  CPD, no la viabilidad técnica (ver «Limitaciones de la etiqueta»).
- **No es una probabilidad calibrada.** Los pesos por clase inflan las probabilidades: con el
  umbral 0,5 marca unos 170 municipios de prueba para 10 reales. Para decidir, usar el ranking
  (los k primeros), no el umbral.
- Un falso positivo puede ser un municipio parecido a los que tienen CPD donde no hay ninguno
  registrado (o no está en PeeringDB/OSM).
- Con 6-13 positivos por pliegue, los resultados dependen mucho de qué provincias caen en
  cada conjunto.
- Para mejorar habría que añadir predictores que no dependan solo del tamaño (conectividad,
  suelo industrial, capacidad de la red eléctrica, riesgos) a la tabla integrada.

## Viabilidad por provincia del modelo de Olalla (issues #56 y #87)

Código: `src/modelos/viabilidad_olalla.py` · configuración: sección `viabilidad_olalla` de
`config/config.yaml` · tests: `tests/test_viabilidad_olalla.py` · evidencias:
[P10_olalla.md](evidencias/P10_olalla.md#6-viabilidad-por-provincia).

La regresión logística de arriba responde a «¿qué municipios se parecen a los que ya tienen un
CPD?». Esta parte responde a otra pregunta, la del enunciado: **«¿dónde es adecuado instalar
un CPD?»**, con criterios explícitos y pesos que se pueden discutir y cambiar. Da:

- una **nota de 0 a 100** por municipio y por provincia,
- un **color** (semáforo) según la nota,
- el **municipio y el polígono industrial** recomendados en cada provincia, con el porqué,
- qué datos son **reales, estimados o faltan** en cada caso.

```powershell
python -m src.modelos.viabilidad_olalla                       # perfil equilibrado
python -m src.modelos.viabilidad_olalla --perfil bajo_riesgo   # otros pesos (ver config.yaml)
python -m pytest tests/test_viabilidad_olalla.py
```

Salidas (en `data/gold/`, se regeneran cada vez): `viabilidad_olalla_municipios.parquet` (una
fila por municipio) y `viabilidad_olalla_provincias.parquet` / `.csv` (una fila por provincia;
el CSV se abre en Excel). **Para actualizar** cuando cambien los datos basta con volver a
ejecutar el comando; para cambiar pesos, indicadores o cortes del semáforo, se edita
`config.yaml` sin tocar el código.

### Criterios, datos y pesos

| Criterio (dimensión) | Peso | Indicadores (sentido) | Fuente (Silver/Gold) |
|---|---|---|---|
| Disponibilidad eléctrica | 25 % | MW libres de demanda en el nudo de REE con capacidad más cercano (+, log); km a ese nudo (−, log); % renovable (+); % autoabastecimiento (+, log) | `red_electrica_municipios` (#71), `tabla_integrada` |
| Agua | 15 % | coste del agua €/m³ (−); % de pérdidas reales de la red (−) | `tabla_integrada`, `agua_suministro_municipios` |
| Clima (refrigeración) | 10 % | temperatura media (−); días > 30 °C (−) | `clima` (**estimado**) |
| Conectividad | 15 % | CPD a menos de 50 km (+, log); máx. de redes en un CPD a 50 km (+, log) | `cpd_municipios` |
| Suelo y riesgos | 15 % | hectáreas de suelo industrial (+, log); índice de riesgo de inundación/sismo (−) | `suelo_industrial_municipios`, `riesgos_municipios` (**estimado**) |
| Accesibilidad | 5 % | índice de accesibilidad aérea (+) | `aeropuertos_municipios` |
| Cercanía a clientes y empleo | 10 % | población (+, log); crecimiento a 10 años (+); % que trabaja fuera del municipio (+); tasa de paro (+, mano de obra disponible) | `tabla_integrada`, `proyeccion_poblacion_municipios` |
| Medioambiente | 5 % | puntuación ambiental (+) | `espacios_protegidos_municipios` |

(+) más es mejor · (−) más es peor · log = se aplica log(1 + x) porque la variable está muy
sesgada. Los pesos dan más importancia a lo que más limita un CPD (potencia eléctrica) y son
una decisión de diseño, no un dato: por eso hay **perfiles** alternativos (`energia_verde`,
`conectividad`, `refrigeracion`, `bajo_riesgo`, los mismos del cuadro de mandos) para ver
cuánto cambia el resultado.

**Filtro eliminatorio:** si el centro del municipio está dentro de Red Natura 2000, el municipio
queda *descartado* (sin nota). **Criterios críticos:** sin ningún dato de energía o agua sale
*datos insuficientes* (sin nota). En ambos casos se guarda el motivo.

### Fórmulas

1. **Transformación** (solo indicadores con `log`): $x' = \ln(1 + x)$.
2. **Winsorización** (recorte de extremos): $x'' = \min(\max(x',\,P_1),\,P_{99})$, con $P_1$ y
   $P_{99}$ los percentiles 1 y 99 de ese indicador en toda España.
3. **Escala mín-máx** de 0 a 1 (1 = mejor):
   $v = \dfrac{x'' - \min}{\max - \min}$ si el indicador suma; $v = 1 - \dfrac{x'' - \min}{\max - \min}$ si resta.
   Un indicador constante ($\max = \min$, por ejemplo el precio de la luz, igual en toda la
   península) no diferencia a nadie y se excluye con un aviso.
4. **Nota de cada criterio** $d$ del municipio $m$, de 0 a 100, con los $n_d$ indicadores que
   tienen dato: $N_{m,d} = 100 \cdot \dfrac{1}{n_d}\sum_{i} v_{m,i}$.
5. **Nota del municipio**, repartiendo el peso solo entre los criterios con dato ($D_m$):
   $$N_m = \sum_{d \in D_m} \frac{w_d}{\sum_{k \in D_m} w_k}\, N_{m,d}$$
   Cada sumando es el **aporte** del criterio; los aportes suman la nota, así se ve qué la
   sube o la baja. Como cada $N_{m,d}$ está entre 1 y 10 y los pesos suman 1, $N_m$ también.
6. **Datos estimados** (clima y riesgo solo existen para 29 municipios): cada municipio toma el
   valor del municipio con dato más cercano (vecino más cercano, $k = 1$, distancia del
   haversine). Se marca `estimado_<columna>` y se guarda de qué municipio viene y a cuántos km.
   La columna `cobertura_estimada_pct` dice qué % del peso de la nota es estimado.
7. **Provincia:** municipio recomendado $m^*$ = el de mayor $N_m$ entre los que tienen suelo
   industrial registrado (si ninguno, el de mayor $N_m$). **Nota de la provincia** $= N_{m^*}$,
   porque el CPD se construye en un solo sitio; se da también la nota media de la provincia
   para comparar el conjunto. A igual nota gana el código INE más bajo (resultado estable).
8. **Sitio dentro del municipio:** entre sus polígonos de suelo industrial de al menos
   20.000 m² (la superficie del CPD de referencia, `cpd_referencia.superficie_m2`), el más
   cercano al nudo de REE con capacidad. Distancia (haversine, $R = 6371$ km):
   $$d = 2R \arcsin\sqrt{\sin^2\tfrac{\Delta\varphi}{2} + \cos\varphi_1 \cos\varphi_2 \sin^2\tfrac{\Delta\lambda}{2}}$$
   Si ningún polígono llega a 20.000 m² se miran todos; sin coordenadas del nudo, el más grande.
9. **Color:** verde si $N \ge 7$, naranja si $5 \le N < 7$, rojo si $N < 5$, gris sin nota.

### Leyenda

| Color | Rango de la nota | Significado | Código |
|---|---|---|---|
| 🟢 verde | de 67 a 100 | probabilidad alta de ser adecuada | `#1a9850` |
| 🟠 naranja | de 44 a menos de 67 | probabilidad media | `#f39c12` |
| 🔴 rojo | de 0 a menos de 44 | probabilidad baja | `#d73027` |
| ⚪ gris | — | no se puede puntuar (faltan datos) | `#bdbdbd` |

Son los mismos cortes y colores que el mapa del cuadro de mandos. «Probabilidad» se usa en
sentido coloquial: la nota es un **índice ponderado**, no una probabilidad estadística
calibrada.

### Resultados (perfil equilibrado)

> **Pendiente de regenerar:** las cifras de esta sección se calcularon con la escala antigua de 1 a 10 y los cortes 7 y 5. Con la escala de 0 a 100 y los cortes 67 y 44 hay que volver a ejecutar el módulo para actualizar notas, recuentos y colores.

- Municipios: 7.347 con nota (18 verdes, 4.072 naranjas, 3.257 rojos), 783 descartados por
  Red Natura y 2 con datos insuficientes. Notas entre 2,95 y 7,30 (mediana 5,11).
- Provincias (nota del municipio recomendado): **3 verdes** (Toledo · Illescas 7,3; Madrid ·
  Leganés 7,3; Guadalajara 7,2), **47 naranjas** y **2 grises** (Ceuta y Melilla, sin datos
  eléctricos de REE). Ninguna sale roja porque todas tienen al menos un municipio de 5 o más;
  por **nota media**, 28 son naranjas y 22 rojas.
- La tabla completa (52 filas, con municipio, polígono, hectáreas, coordenadas, enlace a Google
  Maps, por qué y datos estimados) está en `data/gold/viabilidad_olalla_provincias.csv` y
  resumida en las evidencias.
- Columna informativa `parecido_cpd` (0-100): parecido del municipio con los que ya tienen CPD
  según la regresión logística (predicción fuera de pliegue, sin ver su provincia). **No entra
  en la nota.** Correlación de Spearman con la nota provincial: 0,22 (no significativa): las
  dos partes del modelo miden cosas distintas.

### Datos que faltan y supuestos

No se inventa ninguna cifra: estos criterios del enunciado **no tienen datos** o los tienen
incompletos, y así se refleja.

| Criterio | Situación | Qué se hace | Qué habría que conseguir |
|---|---|---|---|
| Riesgo de incendio forestal | no hay fuente en el proyecto | no se puntúa | estadística de incendios forestales del MITECO por municipio |
| Carreteras | no hay red viaria | la accesibilidad solo mide aeropuertos | distancia a autovías (Red de Carreteras del Estado / OSM) |
| Fibra óptica | cobertura solo de 29 municipios grandes (~100 %) | no se usa: estimarla exageraría la fibra rural | cobertura de banda ancha por municipio (Ministerio para la Transformación Digital) |
| Inundación y sismo | datos reales de 29 municipios | valor del municipio más cercano, marcado *estimado* | zonas inundables (SNCZI) e IGN para todos los municipios |
| Clima | datos reales de 29 municipios | valor del municipio más cercano, marcado *estimado* | series de AEMET de más estaciones |
| Ceuta y Melilla | sin datos de red eléctrica de REE | *datos insuficientes*, gris | datos de sus sistemas eléctricos aislados |

En 45 de las 50 provincias con nota, el municipio recomendado tiene clima y riesgo estimados.
El polígono se elige por cercanía al nudo con capacidad, pero **no se sabe si tiene parcelas
libres** ni su precio: habría que comprobarlo en el catastro o con el ayuntamiento. La
capacidad del nudo es la publicada por REE para demanda y puede cambiar.

## Candidato gaussiano (Refs #59)

`python -m src.modelos.modelo_gaussiano --objetivo data/processed/objetivo_cpd.csv`
compara el candidato, la regresión logística de Olalla y las dos líneas base.
Requiere `data/gold/tabla_integrada.parquet` del mismo snapshot. Para esta
ejecución se usó el paquete local candidato `msi-2020-v2` con el objetivo
PeeringDB + OSM del contrato original, sin incorporar la variante solo OSM.

El pipeline imputa la mediana, retira columnas constantes, estandariza y
estima distribuciones gaussianas por clase. Todo se ajusta dentro del
entrenamiento de cada pliegue. Los priors iguales compensan el desbalance,
pero la salida no debe interpretarse como probabilidad calibrada de
viabilidad. El modelo supone independencia condicional entre predictores.

La semilla 42 separó 42 provincias en entrenamiento (6.480 municipios,
41 positivos) y 10 en prueba (1.652 municipios, 10 positivos). Se usaron
cinco pliegues provinciales dentro del entrenamiento y umbral 0,5.

| Modelo | PR-AUC validación (media ± DE) | PR-AUC prueba | ROC-AUC prueba | Precisión / recall / F1 prueba | Precisión@k prueba |
|---|---:|---:|---:|---:|---:|
| Proporción | 0,0063 ± 0,0022 | 0,0061 | 0,5000 | 0 / 0 / 0 | 0 |
| Población | 0,3531 ± 0,1118 | 0,7095 | 0,9877 | 0,0131 / 1 / 0,0259 | 0,6000 |
| Logística de Olalla | 0,3931 ± 0,1392 | 0,6006 | 0,9903 | 0,0592 / 1 / 0,1117 | 0,6000 |
| Candidato gaussiano | 0,2076 ± 0,0525 | 0,5456 | 0,9657 | 0,3810 / 0,8000 / 0,5161 | 0,6000 |

El candidato mejora F1 al umbral fijado frente a la logística, pero
queda por debajo de la logística y de población en PR-AUC de validación.
La prueba reúne solo diez positivos. Se conserva el modelo actual de
la aplicación. Quedan pendientes el tercer modelo individual y la
selección final acordada por el equipo.

### Reproducción e interpretación

La comparación llama directamente a `crear_modelo` de Olalla con su
configuración publicada (regresión logística L2, C = 0,03, clases
balanceadas y semilla 42). Ese C se eligió por validación cruzada.
Se reutiliza un único objeto `Division` para los cuatro estimadores.
El candidato usa priors iguales y el umbral común, sin ajuste con prueba.

En estas tablas, PR-AUC es **average precision (AP)**, calculada con
`average_precision_score` de scikit-learn como suma de precisiones
ponderadas por los incrementos de recall. No usa integración trapezoidal.

Matriz de confusión en prueba al umbral 0,5. Las filas de la matriz
son la clase real (0, 1) y las columnas la predicha (0, 1).

| Modelo | VN | FP | FN | VP | Precisión | Recall |
|---|---:|---:|---:|---:|---:|---:|
| Proporción | 1.642 | 0 | 10 | 0 | 0,0000 | 0,0000 |
| Población | 889 | 753 | 0 | 10 | 0,0131 | 1,0000 |
| Logística de Olalla | 1.483 | 159 | 0 | 10 | 0,0592 | 1,0000 |
| Candidato gaussiano | 1.629 | 13 | 2 | 8 | 0,3810 | 0,8000 |

Población puntúa por percentil respecto al entrenamiento. En prueba
situó cinco positivos entre los seis primeros puestos y nueve entre
los 29 primeros. La AP recompensa esas posiciones tempranas, mientras
que el corte 0,5 del percentil genera 753 falsos positivos. En la
validación provincial, la AP media de población (0,3531) fue inferior
a la de la logística (0,3931). Estos resultados describen particiones
distintas. Con diez positivos en prueba, unos pocos cambios de posición
afectan mucho a la AP y no justifican una conclusión general.

Huellas SHA-256 de las entradas de `msi-2020-v2` utilizadas:

- `data/gold/tabla_integrada.parquet`: `f7ae8402a51ae5ea6e73bd7e4c2f4ba071414d8c23b9c3be17dfb540c762c864`.
- `data/processed/objetivo_cpd.csv`: `98a1d49077c25546a60c148b39639beb679fef13af0843027f7465dff6425fa9`.

### Incorporar el modelo de Pol (pendiente)

El tercer candidato debe exponer un estimador clonable de scikit-learn
con `predict_proba` y la clase positiva `1`. Si requiere imputación,
selección o escalado, se incluye dentro de su pipeline. Acordar la
configuración definitiva con validación cruzada antes de abrir prueba.

1. Usar el mismo commit base, configuración y las dos huellas de
   `msi-2020-v2` ya publicadas en esta sección. No usar la etiqueta solo OSM.
2. Cargar `datos = cargar_conjunto(ruta_objetivo)` y construir
   `division = dividir(datos)`. Comprobar semilla 42, cinco pliegues
   provinciales y 10 positivos en la prueba de 1.652 municipios.
3. Ejecutar `evaluar_modelo(modelo_pol, datos, nombre="modelo_pol",
   division=division)` con el umbral común 0,5. Obtener la misma tabla
   usando `resumir_resultados`. A partir de cada fila de prueba,
   `VP = round(exhaustividad * con_cpd)`,
   `FP = predichos_con_cpd - VP`,
   `FN = con_cpd - VP` y `VN = municipios - VP - FP - FN`.
4. Añadir la fila a la comparación existente. Conservar los resultados
   publicados de los otros candidatos si coinciden entradas, partición,
   configuración y versiones del entorno. Usar la AP media de validación
   como criterio principal y consignar por separado prueba y limitaciones.

El candidato gaussiano estima parecido a municipios con un CPD registrado.
La presencia registrada no mide la viabilidad de construir otro CPD.
Su F1 de prueba mejora frente a la logística al corte acordado, pero
su AP de validación es menor. El modelo del dashboard sigue siendo el
publicado por Olalla.
