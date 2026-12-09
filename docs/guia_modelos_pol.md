# Modelos de Pol: guía para entenderlos y compararlos

Esta rama (`modelos-pol`) tiene la versión de Pol de los modelos de InfraScope y el cuadro de mandos con ellos
conectados. El equipo decidió que cada persona haga sus modelos y que al final se elija el mejor. Esta guía sirve
para eso: entender qué hace cada modelo de Pol, **por qué se hizo así**, qué resultados da y **cómo compararlo
con los de Olalla** (que están en `main`) para decidir cuál es mejor y justificarlo.

- Las palabras técnicas, explicadas con un ejemplo de InfraScope: [glosario_modelos.md](glosario_modelos.md).
- La función matemática de cada modelo: [formulas_modelos_pol.md](formulas_modelos_pol.md).
- El detalle de cada modelo y sus comprobaciones: los documentos y evidencias que se enlazan en cada apartado.

## En un minuto

La pregunta del proyecto es **dónde conviene construir un centro de datos (CPD)** en España, con lo que elige el
usuario: inversión, años, refrigeración y prioridad. Hay cinco piezas:

| Pieza | Qué es | Issue | Código |
|---|---|---|---|
| Nota de viabilidad de 1 a 10 | Un **índice** (una regla con pesos), no un modelo que aprende | #56 | `src/scoring.py` |
| Previsiones | **Series temporales**: precio de la luz, demanda eléctrica, renovables, embalses y coste del agua | #60 | `src/previsiones_pol.py` |
| Clasificador | **Machine Learning supervisado**: qué municipios se parecen a los que ya tienen un CPD | #58, #59 | `src/modelos_pol.py` |
| Consumos | Fórmulas de energía, agua, emisiones y empleo del CPD en cada municipio | #61 | `src/simulador_pol.py` |
| Rentabilidad | Flujos de caja, **VAN**, **TIR**, ROI y años para recuperar la inversión | #62 | `src/simulador_pol.py` |

Las dos piezas que aprenden (previsiones y clasificador) usan el reparto **60/20/20** (entrenar, validar para
elegir y probar para la nota final) y evitan la **fuga de información**. Todo se ve en el cuadro de mandos, en el
modo Real.

## Cómo probarlo

Los datos no se suben a GitHub: hace falta la carpeta `data/raw` con los datos de origen y haber ejecutado el
pipeline (`python run_pipeline.py`, ver el README). Después, desde la raíz del repositorio:

```powershell
git fetch origin
git switch modelos-pol
python -m src.cuadro_mandos.preparar_datos   # datos del cuadro de mandos (unos 12 s)
python -m src.scoring                        # nota con todos los perfiles -> data/gold/puntuacion.parquet
python -m src.previsiones_pol                # previsiones (1-2 min) -> data/gold/previsiones_pol*.parquet
python -m src.modelos_pol                    # clasificador (unos 20 s) -> data/modelos/clasificador_pol.* y data/gold/probabilidad_cpd_pol.parquet
pytest                                       # todos los tests
streamlit run src/dashboard.py               # círculo de perfil (arriba a la derecha) -> Datos: Real
```

En la app, la pantalla **Modelos** enseña los resultados de cada modelo y cómo leerlos, y **Previsiones** enseña
cada serie con su intervalo.

## Dónde está cada cosa

| Pieza | Tests | Documentación | Verificación (evidencia) |
|---|---|---|---|
| Nota (#56) | `tests/test_scoring.py` (16) | [puntuacion.md](puntuacion.md) | [P07](evidencias/P07.md) |
| Previsiones (#60) | `tests/test_previsiones_pol.py` (19) | [previsiones_pol.md](previsiones_pol.md) | [P11_pol](evidencias/P11_pol.md) |
| Clasificador (#58, #59) | `tests/test_modelos_pol.py` (18) | [modelos_pol.md](modelos_pol.md) | [P09_pol](evidencias/P09_pol.md), [P10_pol](evidencias/P10_pol.md) |
| Consumos y rentabilidad (#61, #62) | `tests/test_simulador_pol.py` (27) | [simulacion_pol.md](simulacion_pol.md) | [P12_pol](evidencias/P12_pol.md), [P13_pol](evidencias/P13_pol.md) |
| Cuadro de mandos (#79, #64) | `tests/test_dashboard.py` (33), `tests/test_dashboard_vistas.py` (32) | [cuadro_mandos.md](cuadro_mandos.md), [visualizacion.md](visualizacion.md) | [P15](evidencias/P15.md) |

Los supuestos que se pueden cambiar están en `config/config.yaml`: pesos y perfiles de la nota
(`pesos_score`, `perfiles_prioridad`, `dimensiones_criticas`), el simulador (`simulador`) y la economía
(`economia`).

---

## 1. Nota de viabilidad de 1 a 10 (#56)

**Qué responde:** «¿Qué municipios son los más adecuados para un CPD?».

**Por qué es un índice y no Machine Learning.** No existe una «nota correcta» con la que entrenar: nadie sabe la
viabilidad real de cada municipio. Por eso es una **regla transparente con pesos**, que se puede explicar y
discutir. Es lo que se recomienda en clase: primero reglas sencillas o índices («no matar moscas a cañonazos»).

**Cómo se calcula:**
1. **14 indicadores en 8 dimensiones:** energía (% renovable y autoabastecimiento), agua (coste y pérdidas de la
   red), clima (temperatura media y días de calor), conectividad (CPD y redes a menos de 50 km), suelo y riesgos,
   transporte (aeropuertos), socioeconomía (población y crecimiento) y medio ambiente.
2. **Cada indicador pasa a su puesto (percentil) de 0 a 1** entre los 8.132 municipios. Si «más es peor», como en
   el coste del agua, se da la vuelta. Se usa el puesto y no el valor para que un valor enorme, como la población
   de Madrid, no aplaste a los demás.
3. **Cada dimensión es la media de sus indicadores con dato.**
4. **Nota = 1 + 9 × la media ponderada de las dimensiones**, con los pesos del **perfil de prioridad**
   (equilibrada, energía verde, conectividad, refrigeración o bajo riesgo).

**Calidad de los datos:** la nota da su **cobertura** (% de indicadores con dato), qué dimensiones son
**estimadas** (el clima y el riesgo solo existen en 29 municipios; los demás toman el del municipio con dato más
cercano) y marca **«datos insuficientes»** si falta del todo una dimensión crítica (energía, agua o clima): le pasa
a Ceuta y Melilla.

**Resultados (perfil equilibrado):**
- La nota va de **3,31 a 7,81** (media 5,50). No se estira a 0-10: si nadie es el mejor en todo, nadie saca un 10.
- El mejor municipio es **Valle de Tobalina (Burgos)**.
- Cuánto cambia el orden con cada perfil (correlación de **Spearman** con el equilibrado): energía verde 0,88,
  refrigeración 0,90, bajo riesgo 0,87 y conectividad 0,34. Conectividad es el que más lo cambia.

**Límites:** los pesos son una decisión de diseño, no un dato (por eso hay perfiles). La dimensión de
conectividad cuenta los CPD que hay a menos de 50 km, así que comparar la nota con los CPD que ya existen **no es
una prueba independiente** (ver [Hallazgos](#8-hallazgos-y-límites)).

## 2. Previsiones (#60)

**Qué responde:** «¿Cómo evolucionará la demanda eléctrica?», «¿Cuánto costará la luz?» y «¿Hay riesgo hídrico?».

**Las 52 series** (mensuales, de 2016 a 2026): precio de la luz (1), demanda eléctrica de España (1) y de cada
comunidad (17), % renovable de cada comunidad (17) y llenado de los embalses de cada cuenca (16). El coste del
agua solo tiene 5 datos (uno cada dos años): no da para aprender, así que es una tendencia lineal y se avisa.

**Limpieza antes de entrenar:** se quita el último mes a medias; los datos de REE por comunidad están rotos desde
julio de 2026 (alguna comunidad al triple, Cantabria en negativo), así que esas series se cortan en junio de 2026;
y si falta un mes por en medio, la serie no se entrena (error claro).

**Cómo se aprende (y por qué):**
1. **Prueba: el 20 % más reciente** (de 2024 a 2026). No se toca hasta el final: es la nota de verdad.
2. **Validación año a año** (*walk-forward*) en el 80 % anterior: se entrena hasta cada diciembre y se predice el
   año siguiente, de 2018 a 2024. El error de cada candidato es la **media de su MAE de cada año**. Así se elige
   por cómo predice en muchos años, también en los raros (la crisis de la luz de 2021 y 2022), y no por un solo
   corte, que depende de la suerte.
3. **Se elige el candidato con menos error de validación** y su nota final es su error en la prueba.
4. **El elegido se reentrena con toda la historia** y prevé hasta 30 años. Pasado lo que dura la prueba, repite el
   perfil de su último año (se marca como **extrapolado**) y el intervalo se abre.

**Los candidatos** (cada uno con su autor, para comparar con los de otras personas con las mismas reglas):

| Candidato | Autor | Idea |
|---|---|---|
| Estacional ingenuo | referencia | Repite el mismo mes del año anterior (*baseline*) |
| Media anual, Holt-Winters, SARIMA, regresión estacional, gradient boosting con *lags*, Theta, STL, combinación | Pol | Ver [formulas_modelos_pol.md](formulas_modelos_pol.md#2-previsiones--srcprevisiones_polpy) |
| Holt-Winters y SARIMA | Olalla | Los de su `src/previsiones.py` (en `main` desde la PR #83), sin cambiarlos |

**Métricas:** MAE (error medio en las unidades de la serie; es la que elige), RMSE (castiga los errores grandes;
da el ancho del intervalo) y MAPE (error en %, para comparar series distintas).

**Resultados en la prueba:**

| Serie | Error del elegido (MAPE mediano) | Mejora mediana frente a la referencia |
|---|---|---|
| Demanda por comunidad | 4,4 % | +7 % |
| Demanda de España | 3,9 % | −42 % |
| % renovable | 17,1 % | **+21 %** |
| Embalses | 19,1 % | +8 % |
| Precio de la luz | 154 % | −150 % |

- El elegido gana a la referencia en la prueba en **34 de 52 series**.
- **El precio de la luz no se puede prever con su propia historia:** depende del gas y del mercado, que no están en
  los datos. La previsión (161 €/MWh en 2027 y unos 79 desde 2028) es un escenario, no un pronóstico.
- **La combinación** (mediana de 5 modelos) es la más constante en la prueba (gana a la referencia en 41 de 52),
  pero la validación solo la elige en 6. No se cambia la regla después de mirar la prueba: eso sería **data
  snooping** (hacer trampa con la prueba). Hay que confirmarlo con meses nuevos.

## 3. Clasificador (#58, #59)

**Qué responde:** «¿Qué municipios se parecen a los que ya tienen un CPD?». Es el modelo de **Machine Learning
supervisado (clasificación)** que pide el enunciado.

**#58 · El objetivo (la etiqueta):** 1 si el municipio tiene al menos un CPD de los 88 registrados (PeeringDB y
OpenStreetMap), 0 si no.
- Cada CPD se asigna al municipio cuyo **contorno oficial del IGN** lo contiene (regla del rayo,
  *point-in-polygon*). La ciudad del registro no basta: «Equinix MD6, Madrid» está en Alcobendas.
- Resultado: **51 municipios con CPD de 8.132 (0,6 %)**, un **desequilibrio de clases** muy fuerte.

**Las variables (22), sin fuga de información:** población, densidad, crecimiento, renta, paro, movilidad
laboral, renovables, autoabastecimiento, exportación de energía, coste y pérdidas del agua, temperatura, días de
calor, riesgo, aeropuertos, espacios protegidos y **dos del área metropolitana** (población a menos de 50 km y
distancia a una ciudad de más de 100.000 habitantes). Fuera todo lo que sale de los propios CPD (cuántos hay
cerca, distancias, redes) y la nota (que los cuenta), y las coordenadas.

**#59 · Cómo se entrena (y por qué):**
1. **Reparto 60/20/20 estratificado** (las tres partes con la misma proporción de municipios con CPD): 31, 10 y 10
   positivos.
2. **Validación cruzada en 5 partes** dentro del 80 % (41 positivos): cada parte la predice un modelo entrenado
   con las otras 4. Con tan pocos positivos, elegir con una sola validación de 10 dependería de la suerte.
3. **7 candidatos** con distintos **hiperparámetros**: la referencia, dos regresiones logísticas, dos Random
   Forest y dos gradient boosting, todos con **clases equilibradas** (`class_weight="balanced"`) y el
   preprocesado dentro de un *Pipeline* (se ajusta solo con lo que se entrena).
4. **Se elige por PR-AUC** (la buena métrica con tan pocos positivos) y el umbral, por el mejor F1.
5. **La probabilidad se corrige a la proporción real (0,6 %):** entrenar equilibrado la infla. No cambia el orden,
   solo hace creíble el porcentaje (**calibración**).

**Resultados:**
- Gana la **regresión logística suavizada** (C = 0,1, más regularización): PR-AUC de **0,411** en la validación y 8
  de sus 10 municipios más probables tienen CPD de verdad (22 de los 50 primeros).
- En la prueba: **ROC-AUC 0,957** y PR-AUC 0,165 (el azar da 0,006); 3 de sus 10 primeros tienen CPD.
- Lo que más pesa (importancia por permutación): población, densidad, riesgo, superficie, accesibilidad aérea y
  crecimiento.
- Los más parecidos sin CPD registrado: Zaragoza, Vitoria-Gasteiz, Bilbao, Alicante, Cartagena, Girona, Torrejón de
  Ardoz y Marbella (buenos candidatos, o CPD que faltan en las fuentes).

**Por qué no la accuracy:** decir «nadie tiene CPD» acierta el 99,4 % y no sirve (**paradoja de la accuracy**).

**Límites:** aprende dónde **hay** CPD, no dónde **debería** haberlos; con 10 positivos en la prueba, las métricas
bailan mucho.

## 4. Consumos de energía y agua (#61)

**Qué responde:** «¿Qué impacto tendrá el CPD sobre los recursos locales?».

| Cálculo | Cómo |
|---|---|
| Potencia TI | inversión ÷ 15 M€ por MW (el CPD de referencia: 450 M€ para 30 MW) |
| Energía total | potencia × utilización (0,7) × 8.760 h × **PUE** |
| Agua | energía TI × **WUE** (MWh × litros por kWh = m³) |
| Emisiones | energía de la red × 0,115 t de CO₂/MWh (REE, 2025) |
| Empleo | 4 personas por MW |

**Lo propio de esta versión:** el PUE y el WUE de cada refrigeración **suben con la temperatura media del
municipio** (el aire es el que más depende del calor; la inmersión, el que menos). Con 450 M€ y evaporativa: PUE
de 1,333 a 1,407 según el clima, de 245 a 259 GWh y de 198.000 a 296.000 m³ al año, y 120 empleos. Un CPD así
consume unas 80 veces lo de un municipio mediano: solo las ciudades grandes lo absorben.

## 5. Rentabilidad (#62)

**Qué responde:** «¿Cuál será el coste operativo?» y «¿Cuál será el retorno de la inversión?».

**Flujos de caja:** el año 0, menos la inversión; cada año, ingresos (kW ocupados × 300 € al mes) menos la luz (con
el **precio previsto de cada año** + 15 €/MWh de peajes), el agua, el personal (según la renta del municipio) y el
mantenimiento (2 % de la inversión). Ocupación del 40, 65 y 85 % los tres primeros años. En euros de hoy, con una
**tasa de descuento del 8 % real**.

**Indicadores:** **VAN** (lo que vale hoy todo lo que gana el proyecto: positivo = rentable), **TIR** (la tasa a la
que el VAN es 0), **ROI** y **años para recuperar la inversión** (*payback*). Avisa si la TIR no existe o es
ambigua y si la inversión no se recupera.

**Resultados (450 M€, 20 años, evaporativa):**

| Precio de la luz | VAN mediano | TIR mediana | Municipios con VAN > 0 |
|---|---|---|---|
| 65,3 €/MWh (media de 2025) | +12,6 M€ | 8,3 % | 7.254 |
| 72,8 €/MWh (media de 2016 a 2025) | −7,7 M€ | 7,8 % | 1.483 |
| Previsión año a año | −34,2 M€ | 7,1 % | 0 (todos recuperan la inversión en unos 10 años) |

- **Sensibilidad:** lo que más pesa es el precio de la luz y la ocupación (en Madrid, la luz un 30 % más cara da
  −40,2 M€ y un 30 % menos de ocupación, −170,2 M€). La refrigeración también: con aire, −10,3 M€.
- La diferencia entre municipios sale del clima, el agua y los sueldos, porque la luz cuesta lo mismo en toda
  España.

**Límites:** los supuestos (ingresos, ocupación, sueldos) son del equipo y hay que acordarlos; el resultado
depende mucho de ellos y del precio de la luz, que no se puede prever bien.

## 6. El cuadro de mandos (#79, #64)

En el círculo de perfil, «Datos: Real» usa estos modelos (`src/cuadro_mandos/modelos_reales.py`). Hay cinco
pantallas: Mapa, Ranking (ordenable por rentabilidad), Comparar (2 o 3 municipios), Previsiones y Modelos, una
ficha completa de cada municipio con la fuente y la fecha de cada dato, y descargas en CSV con los parámetros y las
versiones de los datos y de los modelos. Detalle en [visualizacion.md](visualizacion.md).

---

## 7. Cómo compararlos con los de Olalla

### Qué se puede comparar ya y qué no

| Pieza | Pol (esta rama) | Olalla (en `main`) | ¿Se puede comparar hoy? |
|---|---|---|---|
| Previsiones | `src/previsiones_pol.py` | `src/previsiones.py` | **Sí**: los de Olalla son candidatos dentro de la misma evaluación |
| Clasificador | Regresión logística (C = 0,1), 22 variables, reparto al azar estratificado | Regresión logística (C = 0,03), predictores de la tabla integrada, **reparto por provincias** (`src/validacion_modelos.py`) | **No todavía**: cada uno se midió con un reparto distinto |
| Nota de viabilidad | `src/scoring.py` | `src/modelos/viabilidad_olalla.py` | Son índices: se comparan sus **criterios**, no un acierto |
| Simulador | `src/simulador_pol.py` | `src/simulador.py` | Se comparan sus **supuestos** y con el ejemplo de la issue |

### Previsiones: ya comparadas

Cada persona elige su mejor candidato por validación (como dicen las reglas) y se comparan en la prueba, con las
mismas 52 series, el mismo reparto y la misma métrica (MAE):

| | Pol | Olalla |
|---|---|---|
| Series en las que su candidato valida mejor | **42** | 10 |
| Series en las que su candidato acierta más en la prueba | 20 | **32** |
| Por serie (prueba) | gana en % renovable (9 a 8) | gana en demanda por comunidad (12 a 5), embalses (10 a 6), demanda de España y precio de la luz |

**Cómo leerlo:** los modelos de Pol ganan casi siempre la validación, pero los de Olalla aciertan más en la prueba.
Pol tiene 8 candidatos y Olalla 2: con más candidatos es más fácil que alguno gane la validación por suerte y luego
no lo mantenga en la prueba (**sobreajuste a la validación**). La regla del equipo es elegir con la validación, y
con ella se quedan sobre todo los de Pol (40 series frente a 10). Pero la prueba, que es la nota de verdad, apunta
a los de Olalla. Lo honesto es decirlo así y, si hay meses nuevos, confirmar cuál aguanta mejor.

### Clasificador: qué hace falta para compararlos bien

Los dos son regresiones logísticas con pesos equilibrados, logaritmo con signo y escalado z-score. Se diferencian en:

| | Pol | Olalla |
|---|---|---|
| Reparto | 60/20/20 al azar, estratificado | Por **provincias** (`StratifiedGroupKFold`): una provincia entera está en un solo conjunto |
| Variables | 22, con clima, riesgos, aeropuertos, medio ambiente y dos del área metropolitana | Las numéricas de la tabla integrada (el precio de la luz se quita porque vale lo mismo en todas) y marcas de datos que faltan |
| Regularización | C = 0,1 | C = 0,03 |
| Probabilidad | Corregida a la proporción real | Sin corregir (sirve para ordenar) |
| Validación | PR-AUC 0,411 | AUC-PR 0,393 ± 0,139 |
| Prueba | PR-AUC 0,165 · ROC-AUC 0,957 | AUC-PR 0,601 · ROC-AUC 0,990 |

**Estas cifras no se pueden comparar entre sí.** Cada prueba tiene 10 municipios con CPD distintos: la diferencia
de PR-AUC en la prueba (0,165 frente a 0,601) dice más de qué municipios cayeron en cada prueba que de los modelos.
Además, el reparto por provincias es más exigente (un municipio no se puede apoyar en su vecino de la misma
provincia, que se le parece: **autocorrelación espacial**).

**Para compararlos de forma justa** hay que pasar el modelo de Pol por la evaluación común de `main`
(`cargar_conjunto()`, `dividir()` y `evaluar_modelo()`, ver `docs/modelos.md` en `main`), con la misma división y
semilla, y mirar:
1. **AUC-PR media en la validación cruzada** (la métrica principal acordada) y su desviación entre pliegues.
2. Si **mejora a las dos líneas base**: el azar (`base_proporcion`) y, sobre todo, «más población, más CPD»
   (`base_poblacion`). El modelo de Olalla no la mejora de forma fiable; el de Pol todavía no se ha medido contra ella.
3. Dos versiones del de Pol: con los mismos predictores que el de Olalla (así solo cambia el modelo) y con sus 22
   variables (las dos del área metropolitana no tienen fuga: se calculan sin los CPD).
4. **Regla para decidir:** gana el de más AUC-PR en validación; si la diferencia es menor que la desviación entre
   pliegues, es un empate y se elige el más sencillo y explicable. La prueba solo se mira al final, para el elegido.

### Nota de viabilidad y simulador: comparar criterios y supuestos

Las notas no se pueden «puntuar» porque no hay una viabilidad real con la que compararlas. Se comparan:
- **Qué datos usa cada una y si son reales o estimados.** La de Olalla añade la capacidad de la red eléctrica
  (nudos de REE) y el suelo industrial, y recomienda un polígono; la de Pol usa 14 indicadores en 8 dimensiones con
  percentiles y da la cobertura de datos y «datos insuficientes».
- **Si es explicable** (se puede decir por qué un municipio saca su nota) y **cuánto cambia con los pesos**
  (correlación de Spearman entre perfiles).
- **Si responde a las preguntas del enunciado.**

En el simulador, los dos calculan lo mismo (VAN, TIR, ROI y *payback*) y deberían dar lo mismo con los mismos
números: el ejemplo de la issue (inversión 100, flujos de 60 y 60, tasa del 10 %) da un VAN de 4,13 y se recupera
en 1,67 años. Se diferencian en los supuestos: en el de Pol, el PUE y el WUE cambian con el clima de cada municipio
y los supuestos económicos tienen valores (para acordar); en el de Olalla, el usuario da el PUE y el WUE, y los
supuestos financieros están pendientes de fuente (`docs/simulacion.md` en `main`).

### Criterios para justificar la elección (palabras clave)

| Criterio | Qué pregunta | Dónde mirarlo |
|---|---|---|
| Misma evaluación | ¿Se midieron con el mismo reparto, la misma semilla y la misma métrica? | Si no, no se pueden comparar |
| Referencia (*baseline*) | ¿Gana a algo sencillo (repetir el año anterior, «más población, más CPD»)? | Si no la gana, no aporta |
| Validación frente a prueba | ¿Se eligió sin mirar la prueba (**data snooping**)? ¿Mantiene en la prueba lo que ganó en la validación? | Validación para elegir, prueba para la nota |
| Estabilidad | ¿La ventaja es mayor que la **desviación entre pliegues**? | Si no, es un empate |
| Fuga de información | ¿Usa algo que no tendría al predecir? | Variables, tiempo, preprocesado |
| Explicabilidad | ¿Se puede contar por qué da cada resultado? | Coeficientes, importancia de variables, desglose de la nota |
| Sencillez | Con resultados parecidos, ¿cuál es más simple? | «No matar moscas a cañonazos» |
| Reproducibilidad | ¿Da lo mismo cada vez (**semilla**, datos con huella)? | Evidencias con sha256 |

## 8. Hallazgos y límites

- **Precio de la luz:** con su propia historia no se puede prever (crisis de 2021 y 2022). Con la previsión, ningún
  municipio llega a la rentabilidad pedida; con la media de 2025, sí la mayoría. La rentabilidad depende más de este
  supuesto que del municipio.
- **Comprobar la nota con los CPD reales no es independiente.** La dimensión de conectividad cuenta los CPD a menos
  de 50 km. Con la prioridad «Conectividad», los municipios con CPD salen arriba casi por construcción (separación
  AUC 0,91); con «Equilibrada» apenas se separan (0,58) y con «Energía renovable» quedan por debajo del resto (0,37):
  los CPD actuales no están donde hay más renovables o mejor clima.
- **El clasificador aprende lo que hay, no lo que debería haber**, y con 51 positivos las métricas bailan.
- **Los datos de clima y riesgo** solo existen en 29 municipios; los demás son estimados y se marcan así.

## 9. Preguntas que os pueden hacer (y respuesta corta)

- **¿Por qué la nota no es Machine Learning?** Porque no hay una nota real con la que entrenar. Un índice con pesos
  es explicable y es lo que se recomienda primero.
- **¿Qué es el 60/20/20?** Entrenar con el 60 %, elegir el modelo con el 20 % (validación) y dar la nota con el 20 %
  que no se ha tocado (prueba). Si se eligiera con la prueba, la nota estaría inflada.
- **¿Por qué en las series no se baraja?** Porque el futuro no puede entrar en el entrenamiento (fuga de
  información). El reparto es por fechas y la validación, año a año.
- **¿Qué es la validación año a año?** Entrenar hasta un año, predecir el siguiente, compararlo con lo que pasó y
  repetirlo con un año más.
- **¿Y la validación cruzada?** Partir los datos en 5 trozos y predecir cada uno con un modelo entrenado con los
  otros 4. Con 51 positivos es más fiable que una sola validación.
- **¿Por qué no la accuracy?** Por la paradoja de la accuracy: con un 0,6 % de positivos, decir «ninguno» da un
  99,4 %. Se usan ROC-AUC y PR-AUC.
- **¿Por qué el ROC-AUC es alto y el PR-AUC bajo?** El ROC-AUC mide si ordena a los que tienen CPD por delante; el
  PR-AUC, la precisión entre los que señala, y con tan pocos positivos cualquier fallo pesa mucho. Aun así, es unas
  27 veces mejor que el azar.
- **¿Qué es el sobreajuste y cómo se controla?** Aprenderse el entrenamiento de memoria. Con validación, prueba
  separada, regularización y comparando con una referencia sencilla.
- **¿Por qué los modelos de Pol ganan la validación y los de Olalla la prueba?** Con más candidatos es más fácil
  ganar la validación por suerte. La prueba es la nota de verdad, y por eso se dice.
- **¿Qué son el VAN y la TIR?** El VAN es lo que vale hoy todo el dinero que entra y sale, descontado al 8 %; la TIR,
  la rentabilidad anual del proyecto. Si la TIR supera el 8 %, el VAN es positivo.
- **¿Qué son el PUE y el WUE?** El PUE es la energía total entre la de los equipos (1,35 = un 35 % más para
  refrigerar); el WUE, los litros de agua por kWh de los equipos.
- **¿Cómo se comparan los modelos de cada persona?** Con el mismo reparto, la misma semilla y las mismas métricas;
  gana el que menos falla en validación y la prueba da la nota final.

## 10. Palabras clave

Todas están explicadas, con su ejemplo en InfraScope, en [glosario_modelos.md](glosario_modelos.md). Las más
importantes para defender la elección: **reparto 60/20/20**, **validación año a año** (*walk-forward*),
**validación cruzada estratificada**, **validación por grupos** (provincias), **fuga de información**, **referencia**
(*baseline*), **sobreajuste**, **data snooping**, **desequilibrio de clases**, **PR-AUC**, **ROC-AUC**, **paradoja de la
accuracy**, **calibración**, **importancia por permutación**, **MAE**, **intervalo de predicción**, **extrapolado**,
**PUE**, **WUE**, **VAN**, **TIR** y **sensibilidad**.
