# Glosario de modelos (palabras de clase y del enunciado)

Cada palabra que puede salir en las preguntas, con **qué es** en pocas palabras y **cómo la usamos en InfraScope**. Sale de las presentaciones de clase del profesor y del enunciado (`P3 Enunciado.pdf`). La explicación completa de los modelos de Pol y cómo compararlos con los de Olalla está en [la guía de los modelos](guia_modelos_pol.md), y sus fórmulas, en [las fórmulas](formulas_modelos_pol.md). Donde pone «*InfraScope:*» es la versión de Pol (rama `modelos-pol`).

> [!TIP]
> **Cómo estudiarlo.**
> Primero las secciones 1, 4 y 5 (proceso, validación y métricas): son las que más preguntan. Después la 2 (series temporales) y la 3 (modelos). La 9 (economía) es la del simulador.

---

## 1. El proceso y las ideas generales

- **Forecasting (previsión):** predecir el futuro a partir de los datos del pasado.
  *InfraScope:* el precio de la luz, la demanda eléctrica, las renovables y los embalses hasta 30 años.
- **Los pasos del profesor:** adquirir → ingerir → limpiar → visualizar → analizar → decidir (y volver a limpiar si hace falta) → elegir el modelo → entrenar → evaluar → poner en producción.
  *InfraScope:* el pipeline de datos, los modelos y el cuadro de mandos siguen ese orden.
- **Índice o regla («no matar moscas a cañonazos»):** a veces basta una fórmula clara en vez de un modelo complicado. El ejemplo de clase es el índice de pobreza (alquiler ÷ sueldo < 0,35).
  *InfraScope:* la **nota de viabilidad de 1 a 10** es un índice con pesos.
- **Machine Learning supervisado:** el modelo aprende de ejemplos con la respuesta conocida (la **etiqueta**).
  *InfraScope:* el clasificador aprende de los 51 municipios que ya tienen un CPD.
- **Regresión y clasificación:**
  - La regresión predice un **número** y se mide la distancia al valor real (por ejemplo, el precio de la luz).
  - La clasificación predice una **clase** (por ejemplo, tiene CPD sí o no; o, en el ejemplo de clase, Gryffindor o Slytherin).
- **Variable (feature) y objetivo (target):** las variables son los datos de entrada; el objetivo es lo que se predice.
  *InfraScope:* 22 variables por municipio; el objetivo es «tiene CPD».
- **Referencia (baseline):** el modelo más tonto posible, para saber si los demás aportan algo.
  *InfraScope:* el «estacional ingenuo» en las series y la «proporción de positivos» en el clasificador.
- **Sesgo (bias):** un error sistemático, de los datos o del modelo, que siempre tira hacia el mismo lado.
  *InfraScope:* el clasificador aprende dónde HAY CPD (sobre todo en ciudades), no dónde DEBERÍA haberlos.
- **Deriva (drift):** que los datos cambien con el tiempo y el modelo deje de valer.
  *InfraScope:* el precio de la luz cambió por completo con la crisis de 2021 y 2022.
- **Producción:** dejar el modelo funcionando para que lo use alguien.
  *InfraScope:* el modo Real del cuadro de mandos.

## 2. Series temporales

- **Serie temporal:** datos ordenados en el tiempo (mes a mes).
  *InfraScope:* 52 series mensuales de 2016 a 2026.
- **Tendencia:** hacia dónde va la serie a largo plazo (sube o baja).
- **Estacionalidad:** el patrón que se repite cada cierto periodo (cada 12 meses).
  *InfraScope:* la demanda eléctrica sube en invierno y en verano; los embalses bajan en verano.
- **Estacionariedad (señal estacionaria):** una serie cuya media y variación no cambian con el tiempo. Muchos modelos (ARIMA) la necesitan, y se consigue con **diferencias**.
- **Ruido:** la parte aleatoria que no se puede predecir.
- **Lags (retardos):** los valores de antes (el mes pasado, hace 12 meses). Para el profesor, «lo más importante al hacer forecasting».
  *InfraScope:* el gradient boosting de las series usa los lags 1, 2, 3 y 12.
- **Ventanas móviles (rolling):** la media, el máximo o el mínimo de los últimos N periodos; suavizan el ruido. Hay que desplazarlas (`shift`) para que no entre el dato actual: si no, hay fuga de información.
- **Diferencias:** restar a cada valor el anterior para quitar la tendencia.
  *InfraScope:* el SARIMA lo hace (la «d» y la «D»).
- **Eventos especiales:** marcar periodos raros, como una DANA o el Black Friday.
  *InfraScope:* la crisis de la luz de 2021 y 2022 se nota en los errores de esos años.
- **Horizonte:** cuánto tiempo hacia delante se predice.
  *InfraScope:* hasta 30 años, pero solo los 2 primeros están evaluados; el resto se marca como **extrapolado**.
- **Ventana temporal:** el trozo de historia con el que se entrena. Si está mal elegida, la previsión falla (lo dice la clase de métricas).
- **Partición temporal:** separar entrenamiento y prueba **por fechas, sin barajar** (en los deberes, 80/20 con `iloc`).
  *InfraScope:* 60/20/20 por fechas, con la validación año a año.
- **ARIMA:** autorregresivo (usa los valores anteriores), integrado (hace diferencias) y de media móvil (usa los errores anteriores).
- **SARIMA:** ARIMA con estacionalidad. Se escribe (p,d,q)(P,D,Q)12.
  *InfraScope:* el de Pol usa (1,1,1)(0,1,1)12; el de Olalla elige el orden con el **AIC**.
- **AIC:** un número para comparar modelos que premia el ajuste y castiga la complejidad. Cuanto más bajo, mejor.
- **Holt-Winters (suavizado exponencial):** promedia dando más peso a lo reciente y separa nivel, tendencia y estacionalidad. Con la **tendencia amortiguada**, la tendencia se va aplanando, que es más prudente a largo plazo.
  *InfraScope:* es la familia que más se elige: el de Pol en 12 series y el de Olalla en 8 (el modelo que más se elige solo es la regresión estacional, en 13).
- **ETS:** el nombre técnico de la familia del suavizado exponencial (error, tendencia, estacionalidad).
- **Theta:** quita las estaciones, mezcla una recta con un suavizado y las vuelve a poner. Ganó la competición de previsiones M3.
- **STL:** separa la serie en estaciones, tendencia y resto de forma robusta a los valores raros.
- **Combinación (ensemble de previsiones):** juntar varios modelos (aquí, la mediana de 5); los errores de unos compensan los de otros.
  *InfraScope:* es la más constante en la prueba (gana a la referencia en 41 de 52 series).
- **Estacional ingenuo:** cada mes repite el mismo mes del año anterior. Es la referencia de las series.
- **Prophet:** la librería de Meta para series (columnas `ds` e `y`), que salía en los deberes. No la usamos: no hacía falta y es pesada.
- **LSTM y TFT:** redes neuronales para series (las nombró el profesor). No las usamos: con 130 meses por serie hay muy pocos datos para una red.
- **Intervalo de predicción:** el rango donde probablemente caerá el valor real.
  *InfraScope:* un intervalo **aproximado** del 95 %: ±1,96 × el error de la prueba, que se abre con el tiempo. Supone que el modelo se equivocará como en la prueba; no se ha comprobado cuántas veces acierta.

## 3. Modelos de Machine Learning

- **Regresión lineal:** una recta (o un plano) que ajusta los datos.
  *InfraScope:* la «regresión estacional» de las series: tendencia más un efecto por mes.
- **Regresión logística:** una regresión que da una **probabilidad** entre 0 y 1, para clasificar.
  *InfraScope:* **es el clasificador elegido** (la versión «suave», con C = 0,1).
- **Árbol de decisión:** preguntas sí/no encadenadas. El profesor dice que el índice de pobreza «recuerda a un árbol de decisión».
- **Random Forest:** muchos árboles, cada uno con una parte de los datos y de las variables, que votan.
  *InfraScope:* dos candidatos del clasificador; fue el elegido en la primera versión.
- **Gradient Boosting (XGBoost, HistGradientBoosting):** árboles que se hacen uno detrás de otro, y cada uno corrige los errores del anterior.
  *InfraScope:* dos candidatos del clasificador y uno de las series (el elegido para el precio de la luz).
- **Hiperparámetros:** los ajustes que se fijan antes de entrenar (número de árboles, profundidad, C…).
  *InfraScope:* se prueban varias versiones de cada modelo y gana la mejor en validación.
- **Regularización:** frenar al modelo para que no se aprenda los datos de memoria. En la regresión logística, un C más bajo significa más regularización.
- **Desequilibrio de clases:** cuando una clase es rarísima.
  *InfraScope:* solo el 0,6 % de los municipios tiene CPD. Se usa `class_weight="balanced"`, que da a los pocos positivos tanto peso como a todos los negativos juntos.
- **PCA (análisis de componentes principales):** junta muchas variables en unas pocas que resumen casi toda la información. El profesor lo llamó «nuestro nuevo amigo». No hace falta en los modelos (con 22 variables va bien), pero sirve para el análisis exploratorio (#57).
- **Spark y MLlib:** para datos enormes repartidos entre varias máquinas. No lo usamos: 8.132 municipios y unos 20 MB caben en pandas y DuckDB.

## 4. Entrenar, validar y probar

- **Entrenamiento, validación y prueba (train / validation / test):** con el entrenamiento se aprende, con la validación se elige el modelo y sus ajustes, y la prueba es la nota final, que no se toca hasta el final.
  *InfraScope:* **60/20/20**.
- **Validación año a año (walk-forward o backtesting):** entrenar hasta un año, predecir el siguiente, compararlo con lo que pasó y repetirlo con un año más.
  *InfraScope:* en las series, de 2018 a 2024. Fue idea de Pol.
- **Validación cruzada (k-fold) estratificada:** partir los datos en k trozos y predecir cada uno con un modelo entrenado con el resto. «Estratificada» significa que cada trozo tiene la misma proporción de positivos.
  *InfraScope:* el clasificador, con 5 trozos y 41 positivos.
- **Validación por grupos (provincias):** que todos los municipios de una provincia estén en el mismo conjunto (entrenamiento o prueba), nunca repartidos (`StratifiedGroupKFold`).
  *InfraScope:* es la división común del equipo en `main` (`src/validacion_modelos.py`). El clasificador de Pol usa un reparto al azar estratificado, así que sus cifras no se pueden comparar directamente con las de esa evaluación.
- **Autocorrelación espacial:** los sitios cercanos se parecen. Si un municipio está en entrenamiento y su vecino en prueba, el modelo acierta «por cercanía» y la evaluación sale optimista. Por eso la validación por grupos es más exigente.
- **Sobreajuste a la validación (la maldición del ganador):** con muchos candidatos, alguno gana la validación por suerte y luego no lo mantiene en la prueba.
  *InfraScope:* en las previsiones, los candidatos de Pol (8) ganan la validación en 42 de 52 series, pero en la prueba los de Olalla (2) aciertan más en 32.
- **Línea base de población (`base_poblacion`):** la regla «más población, más CPD». Para el equipo, un clasificador que no la mejore no aporta.
  *InfraScope:* el de Olalla no la mejora de forma fiable; el de Pol aún no se ha medido contra ella.
- **Fuga de información (data leakage):** usar algo que no tendrías al predecir. Hace que el modelo parezca mejor de lo que es. Es una de las causas de fallo de la clase de métricas.
  *InfraScope:*
  - fuera las variables que salen de los propios CPD y las coordenadas;
  - no se baraja el tiempo;
  - el preprocesado se aprende solo del entrenamiento.
- **Sobreajuste (overfitting):** el modelo se aprende el entrenamiento de memoria y falla con datos nuevos. Se detecta porque va muy bien en entrenamiento y mal en validación.
- **Subajuste (underfitting):** el modelo es demasiado simple y falla en todo.
- **Data snooping (hacer trampa con la prueba):** elegir o cambiar el modelo después de ver la prueba. Infla el acierto.
  *InfraScope:* la combinación sale mejor en la prueba, pero no se cambia la regla por eso.
- **Semilla (reproducibilidad):** un número fijo para que el azar dé siempre lo mismo.
  *InfraScope:* `semilla: 42`, en `config.yaml`.
- **Preprocesado ajustado solo con el entrenamiento:** las medianas para rellenar huecos y el escalado se calculan solo con los datos de entrenamiento (un *Pipeline* de scikit-learn).

## 5. Métricas

### De regresión (predecir números)

| Métrica | Qué mide | Pros y contras (tabla del profesor) | En InfraScope |
|---|---|---|---|
| **MAE** | Error medio en las unidades de la serie | Fácil de entender y robusta a outliers, pero castiga poco los errores grandes | Es la que **elige** el modelo en las series (precio: 26 €/MWh la referencia en la prueba) |
| **MSE** | Error medio al cuadrado | Castiga mucho los errores grandes, pero las unidades van al cuadrado | No se usa directamente |
| **RMSE** | Raíz del MSE, en las unidades originales | Castiga los errores grandes; sensible a outliers | Ancho del intervalo de predicción |
| **MAPE** | Error medio en % | Sirve para comparar series distintas, pero no se calcula si un valor real es 0 | Demanda 4,4 %, renovables 17 %, embalses 19 % y precio 154 % |
| **R²** | % de variación explicada | Engaña con modelos no lineales o con sesgo | No se usa |

### De clasificación (predecir clases)

- **Matriz de confusión:**
  - **TP** (verdadero positivo): dice que tiene CPD y lo tiene.
  - **TN** (verdadero negativo): dice que no y no lo tiene.
  - **FP** (falso positivo): dice que sí y no lo tiene.
  - **FN** (falso negativo): dice que no y sí lo tiene.
- **Accuracy (exactitud):** aciertos entre el total.
- **Paradoja de la accuracy:** con clases desequilibradas engaña. El ejemplo del profesor es un detector de spam con un 99 % de accuracy y 1 spam entre 100 correos.
  *InfraScope:* decir «nadie tiene CPD» da un 99,4 % y no sirve. Por eso no se usa.
- **Precisión:** TP / (TP + FP); de los que señalo, cuántos aciertan.
  *InfraScope:* un 14 % en la prueba, con el umbral elegido.
- **Recall, sensibilidad o TPR:** TP / (TP + FN); de los que hay, cuántos encuentro.
- **FPR:** FP / (FP + TN); de los negativos, cuántos marco por error.
- **F1 (F-score):** la media armónica de la precisión y el recall. Sirve para elegir el **umbral**.
- **Umbral:** a partir de qué probabilidad se dice «sí».
  *InfraScope:* el que da mejor F1 en validación.
- **Curva ROC y ROC-AUC:** la ROC dibuja el TPR frente al FPR con todos los umbrales; el AUC es el área bajo ella (0,5 = azar, 1 = perfecto). Para el profesor es **«la que siempre hay que mirar»**: dice si el modelo separa de verdad y sirve para elegir umbrales.
  *InfraScope:* **0,957 en la prueba**.
- **PR-AUC (average precision):** el área bajo la curva de precisión y recall. Es la buena con muy pocos positivos; el azar da la proporción de positivos.
  *InfraScope:* 0,165 en la prueba, frente al 0,006 del azar (27 veces más); 0,411 en la validación cruzada.
- **Log-loss:** castiga mucho las probabilidades muy seguras que fallan. Mide si las probabilidades son buenas, no solo el orden.
- **Aciertos entre los K primeros (precision@k):** de los K municipios con más probabilidad, cuántos tienen CPD. Es la más fácil de explicar.
  *InfraScope:* 8 de 10 en la validación cruzada.
- **Calibración (corrección de la probabilidad):** que un «70 %» signifique de verdad un 70 %.
  *InfraScope:* entrenar «equilibrado» infla las probabilidades, y se corrigen a la proporción real (0,6 %).
- **Importancia de las variables (por permutación):** cuánto empeora el modelo si se desordena una variable.
  *InfraScope:* lo que más pesa es la población, la densidad y el riesgo.

## 6. Ingeniería de variables (feature engineering)

- **Feature engineering:** transformar las variables para que el modelo «entienda» mejor. El profesor insiste en que los modelos no piensan: las tendencias y las relaciones hay que dárselas.
- **Escalado min-max:** pasar a una escala de 0 a 1.
- **Z-score (estandarización, StandardScaler):** restar la media y dividir por la desviación típica.
  *InfraScope:* en la regresión logística.
- **Normalizar:** poner las variables en la misma escala para comparar «patatas con patatas».
- **Transformación logarítmica (`log1p`):** comprime los valores enormes (la población, por ejemplo).
  *InfraScope:* en la regresión logística, con el logaritmo con signo.
- **Winsorizing:** recortar los valores extremos a un percentil (por ejemplo, el 1 % y el 99 %).
- **Variables polinómicas:** el cuadrado, el producto de dos variables…
- **One-hot encoding:** convertir una categoría en columnas de 0 y 1 (Barcelona → [1,0,0]).
  *InfraScope:* el mes del año en la regresión estacional.
- **Frequency encoding:** cambiar cada categoría por lo frecuente que es (Barcelona 0,5; Sabadell 0,25…).
- **Target encoding:** cambiar cada categoría por la media del objetivo en esa categoría. Hay riesgo de fuga de información.
- **Embeddings:** vectores aprendidos que representan categorías («súper ultra avanzado», según el profesor).
- **Variables semánticas o derivadas del dominio:** las que salen de saber del tema.
  *InfraScope:*
  - **población a menos de 50 km** y **distancia a una ciudad grande**, porque los CPD van donde hay área metropolitana;
  - la nota por percentiles;
  - el PUE ajustado por el clima.

## 7. Limpieza de datos

- **Valores ausentes:** primero hay que entender por qué faltan. Se puede borrar o **imputar** (rellenar).
- **Imputar con la media, la mediana o la moda.**
  *InfraScope:* el clasificador rellena con la mediana del entrenamiento.
- **Interpolación:** rellenar un hueco con los valores de alrededor (lineal, polinómica, spline o por tiempo).
- **Imputación por vecinos (KNN) y MICE (imputación iterativa):** rellenar con los parecidos, o modelando cada variable con las demás.
  *InfraScope:* el clima y los riesgos (solo 29 municipios con dato) se rellenan con el **municipio más cercano** con dato, y se marca como estimado.
- **Outliers (valores atípicos):** valores muy raros. Se ven con el **boxplot**.
  *InfraScope:* los meses rotos de REE (comunidades al triple o en negativo) se cortan.
- **Duplicados:** registros repetidos.
  *InfraScope:* los CPD de PeeringDB y OSM se unieron sin duplicados.
- **Métricas de calidad:** % de nulos, % de outliers y % de duplicados.
  *InfraScope:* la **cobertura** de la nota y los avisos de «datos insuficientes».

## 8. Correlación y visualización

- **Correlación:** cuánto se mueven juntas dos variables (de −1 a 1).
- **Pearson:** relación lineal; sensible a outliers.
- **Spearman:** relación monótona, por puestos (rangos).
  *InfraScope:* para comparar el orden de los perfiles de la nota (0,34 a 0,90).
- **Kendall:** también por puestos; más robusta con pocos datos.
- **Cuarteto de Anscombe:** cuatro conjuntos de datos con la misma media y la misma correlación pero muy distintos al dibujarlos. Siempre hay que mirar el gráfico.
- **Correlación no implica causalidad:** que dos cosas vayan juntas no quiere decir que una cause la otra.
  *InfraScope:* el clasificador encuentra que los CPD están donde hay población, pero eso no prueba que la población «cause» un CPD.
- **Gráficos de clase:**
  - de líneas para las series;
  - de dispersión (*scatter*) para la correlación;
  - de cajas (*boxplot*) para los outliers;
  - mapa de calor (*heatmap*) para la matriz de correlación;
  - *pairplot*.

## 9. Simulador y economía (vocabulario del enunciado)

- **Potencia TI (MW):** lo que consumen los equipos informáticos. **MW** es potencia (al instante) y **MWh** es energía (durante un tiempo): 1 MW durante 8.760 h son 8.760 MWh.
- **PUE (Power Usage Effectiveness):** la energía total del CPD entre la de los equipos (1,35 = un 35 % más para refrigerar y lo demás). Cuanto más cerca de 1, mejor.
  *InfraScope:* aire 1,50, evaporativa 1,35, adiabática 1,25 e inmersión 1,10, y sube con el calor.
- **WUE (Water Usage Effectiveness):** los litros de agua por kWh de los equipos.
  *InfraScope:* la evaporativa es la que más agua gasta (1,2 l/kWh).
- **Tier I a IV:** el nivel de redundancia del CPD (el IV es el más seguro).
- **Factor de capacidad:** qué parte del año produce una planta como si estuviera al máximo (la solar, un 18 %).
- **Huella de carbono y emisiones:** el CO₂ por la electricidad consumida.
  *InfraScope:* 0,115 t de CO₂ por MWh (REE, 2025).
- **Flujo de caja:** el dinero que entra menos el que sale cada año.
- **VAN (valor actual neto):** la suma de los flujos traídos al valor de hoy con la tasa de descuento. Si es mayor que 0, es rentable.
- **TIR (tasa interna de rentabilidad):** la tasa a la que el VAN es 0. Si es mayor que la tasa exigida, compensa.
  *InfraScope:* 7,1 % con el precio previsto, frente al 8 % exigido.
- **ROI (retorno de la inversión):** lo que se gana sobre lo invertido, sin descontar.
- **Payback (años para recuperar la inversión):** cuándo la suma de los flujos pasa a ser positiva.
- **Tasa de descuento:** lo que se pide ganar al año (8 %). El dinero de hoy vale más que el de mañana.
- **Términos reales:** en euros de hoy, sin inflación.
- **Escenarios y sensibilidad:** repetir el cálculo cambiando una cosa (el precio de la luz, la ocupación…) para ver cuánto pesa.
  *InfraScope:* el precio y la ocupación son lo que más pesa.

## 10. Datos e ingeniería de datos (por si preguntan)

- **ETL:** extraer, transformar y cargar.
- **Data Lake Bronze, Silver y Gold:**
  - Bronze, los datos tal cual llegan;
  - Silver, los datos limpios y con tipos;
  - Gold, listos para usar.

  *InfraScope:* `data/raw` → `data/silver` → `data/gold`.
- **Data Warehouse y modelo en estrella:** tablas de **hechos** (las medidas) y de **dimensiones** (el contexto: dónde y cuándo).
  *InfraScope:* DuckDB, en `data/warehouse.duckdb`.
- **Parquet:** formato por columnas, comprimido y con tipos. Mejor que CSV para analítica.
- **DuckDB:** SQL analítico dentro de Python, sin servidor.
- **OLTP y OLAP:** OLTP es para operaciones del día a día («¿cuál es este pedido?»); OLAP, para análisis («¿cómo evolucionan las ventas?»).
- **Batch y streaming:** procesar por lotes o continuamente. *InfraScope:* por lotes, porque los datos públicos se actualizan como mucho cada mes.
- **Regla del profesor:** «el dashboard nunca hace ingeniería de datos», solo lee datos ya preparados.
  *InfraScope:* el cuadro de mandos lee Gold y los resultados de los modelos.
