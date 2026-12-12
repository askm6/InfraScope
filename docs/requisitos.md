# Requisitos de InfraScope

## Objetivo

Seguir los requisitos del enunciado (`P3 Enunciado.pdf`), su estado de implementación y las
pruebas necesarias para comprobarlos.

**Estado revisado:** rama `117-latest-improvements`, con los cambios sin confirmar (commit) de la
copia local, sobre el commit `718d6d8`. El estado se ha comprobado leyendo el código y la
documentación de `docs/`; no se han ejecutado las pruebas ni el pipeline para esta revisión, y
`data/` está fuera de Git y puede faltar. Por eso ningún requisito figura como «Verificado»: falta
dejar registrada la evidencia (ver `docs/evidencias/`).

## Definición de estados

- **Pendiente**: no se ha empezado.
- **Parcial**: existen algunas de las piezas necesarias.
- **Implementado**: el comportamiento existe en el código, pero falta verificarlo con los datos reales.
- **Verificado**: las comprobaciones de aceptación se han superado y hay evidencia registrada.

## Matriz de requisitos

| ID | Requisito | Estado actual | Comprobación de aceptación |
|---|---|---|---|
| R01 | Identificar y recopilar las fuentes de datos relevantes. | **Parcial.** Hay datasets de origen en `data/raw/` y scripts de descarga (AEMET, REE, Datadis y otros), y `docs/fuentes.md` documenta la red eléctrica y el suelo industrial. Falta un informe único con origen, fecha de descarga, licencia, cobertura y recuperación de **todas** las fuentes (D02). | Cada fuente tiene origen, fecha de obtención, licencia, cobertura geográfica y temporal, y un procedimiento reproducible de descarga o recuperación. |
| R02 | Diseñar procesos ETL para integrar datos heterogéneos. | **Implementado.** `run_pipeline.py` encadena descargas, un script de limpieza por fuente (`src/*.py`), `src/etl.py` (tabla única por municipio) y `src/convertir_parquet.py`. Falta verificarlo de principio a fin con todos los datos. | Ejecutar el pipeline con entradas documentadas y comprobar que se conservan las claves municipales, no hay filas duplicadas y se registran los datos ausentes o sin emparejar. |
| R03 | Limpiar, transformar y validar los datos. | **Implementado.** Cada fuente tiene su limpieza; `comprobar_datos.py` cuadra los datos con cifras oficiales y el catálogo de Parquet (`data/silver/catalogo.json`) valida columnas y tipos. Falta la verificación con el conjunto completo. | Revisar claves, tipos, unidades, duplicados, ausentes y rangos válidos; los registros inválidos se informan y los datasets resultantes siguen los formatos acordados. |
| R04 | Diseñar un Data Lake y un Data Warehouse. | **Implementado.** Lago con capas Bronze/Silver/Gold en Parquet (`src/lago.py`, `docs/data_lake.md`) y Warehouse en DuckDB con modelo en estrella (`src/warehouse.py`, `docs/almacenamiento.md`, `tests/test_warehouse.py`). Falta registrar la verificación de una consulta SQL contra sus datos de origen. | Reconstruir Lake y Warehouse, comprobar que una consulta SQL coincide con su origen y que cargar de nuevo no duplica registros. |
| R05 | Realizar análisis exploratorio de datos (EDA). | **Pendiente.** No hay un módulo ni un informe de EDA propios en el repositorio (resúmenes de ausentes, distribuciones y valores atípicos). Solo hay validaciones de calidad dentro de la limpieza. | Generar resúmenes y gráficos reproducibles de ausentes, distribuciones y observaciones inusuales, y documentar los hallazgos. |
| R06 | Analizar la relación entre las variables territoriales y la viabilidad. | **Pendiente.** No hay un análisis propio de correlaciones ni diagramas de dispersión. Los modelos solo calculan la importancia de variables (`docs/modelos.md`), que no sustituye al análisis. | Calcular correlaciones y gráficos de dispersión, registrar las observaciones usadas y explicar hallazgos y límites. |
| R07 | Construir y evaluar modelos de Machine Learning con un objetivo documentado. | **Implementado.** Objetivo `tiene_cpd` y validación común (`src/validacion_modelos.py`): partición por provincias, validación cruzada, métricas y líneas base. Modelos: regresión logística de Olalla, candidato gaussiano (Naive Bayes), 7 modelos por factor (`src/modelos/modelos_por_factor.py`, uno por energía, agua, clima, telecomunicaciones, suelo y riesgos, transporte y socioeconómico) y el modelo opcional del mejor sitio de 9 factores. `src/modelos.py` sigue vacío (los modelos viven en `src/modelos/`). Ver las limitaciones de la etiqueta en `docs/modelos.md`. | Entrenar una línea base y varios candidatos con datos de entrenamiento y evaluación separados, comparar métricas y documentar el modelo elegido y sus límites. |
| R08 | Simular escenarios de CPD y estimar impacto en recursos, costes operativos y rentabilidad. | **Implementado.** `src/simulador.py`: energía TI y total (PUE), agua (WUE), generación propia, emisiones indirectas, impacto local, costes anuales, **VAN, TIR, ROI y payback**, y análisis de sensibilidad. `src/componentes_cpd.py` añade el **desglose de componentes** (servidores, RAM, almacenamiento y racks) y la inversión efectiva. Hipótesis en `config/config.yaml` (`simulador`, `finanzas`, `componentes_cpd`). Con los precios de lista actuales, la inversión efectiva sube por encima de la de referencia y el VAN sale negativo (ver `docs/simulacion.md`). Varias hipótesis siguen siendo supuestos con fuente limitada (RAM por servidor, horas equivalentes de FV y eólica en `null`). | Ejecutar un escenario con entradas conocidas y comparar consumos, costes y rentabilidad con cálculos independientes; las entradas inválidas y los datos territoriales no disponibles dan mensajes claros. |
| R09 | Ofrecer un cuadro de mandos interactivo para comparar ubicaciones. | **Implementado.** Cuadro de mandos en Streamlit (`src/cuadro_mandos/`, arranque con `python iniciar.py`): mapa por provincias, ficha por municipio, ranking con descarga en CSV, menú «Tu proyecto» y modo Real con los 7 modelos por factor. Incluye el apartado «Componentes del CPD» y las previsiones. API local con FastAPI (`src/api.py`, `docs/api-local.md`): ampliación fuera del enunciado. Falta la prueba funcional completa con todos los datos. | Abrir la aplicación, configurar un escenario válido, comparar municipios y comprobar que lo mostrado y lo exportado coinciden; las entradas inválidas dan mensajes claros. |
| R10 | Prever la evolución de variables relevantes con series temporales. | **Implementado.** `src/previsiones.py`: series mensuales de demanda eléctrica, precio de la electricidad y llenado de embalses; modelos de referencia, Holt-Winters y SARIMA, con selección por error en un periodo de prueba cronológico (MAE, RMSE, MAPE) y proyección a 120 meses con intervalos (`data/gold/previsiones*.parquet`). La #60 sigue abierta a la espera de datos históricos verificados (`docs/previsiones.md`). | Comparar con una línea base usando periodos cronológicos de entrenamiento y prueba; obtener una proyección de demanda eléctrica a diez años y documentar errores, incertidumbre y límites. |

## Entradas del CPD

El simulador debe cubrir las entradas del CPD que enumera el enunciado. Los valores de referencia
están en la sección `cpd_referencia` de `config/config.yaml`, y la clase `CPD` (`src/cpd.py`) valida
los rangos de los parámetros. La columna «Uso previsto» indica para qué se usa cada entrada. Las
reglas de cálculo concretas siguen pendientes de revisión del equipo (ver Q04 y Q05).

| ID | Entrada | Unidad o formato | Validación | Uso previsto |
|---|---|---|---|---|
| IN01 | Superficie construida | m² | Valor positivo. | Describir la superficie del edificio y, donde haya datos, el suelo necesario. |
| IN02 | Salas técnicas | Entero | Entero positivo. | Describir la distribución del CPD. |
| IN03 | Racks | Entero | Entero positivo. | Describir la capacidad de equipos; entra en el desglose de componentes. |
| IN04 | Servidores | Entero | Entero positivo. | Describir la capacidad de equipos; entra en el desglose de componentes. |
| IN05 | Potencia TI instalada | MW | Valor positivo. | Calcular la energía TI con la utilización y las horas de operación. |
| IN06 | Capacidad de almacenamiento | PB | Valor no negativo. | Describir la capacidad; entra en el desglose de componentes. |
| IN07 | Capacidad de procesamiento | TFLOPS | Valor no negativo. | Describir la capacidad de procesamiento. |
| IN08 | Nivel de redundancia | Tier I–IV | Uno de los cuatro niveles. | Registrar el requisito de redundancia. Su efecto sobre costes e infraestructura sigue sin definir. |
| IN09 | Consumo anual previsto | MWh/año | No negativo. Se compara con el calculado (tolerancia en `simulador.tolerancia_consumo_pct`). | Describir o comprobar el consumo de la instalación. |
| IN10 | Potencia máxima demandada | MW | Valor positivo. | Comparar la punta con la capacidad de conexión disponible. |
| IN11 | PUE | Ratio | Mayor o igual que 1. | Calcular la energía total de la instalación a partir de la energía TI. |
| IN12 | Porcentaje de renovable exigido | % | Entre 0 y 100. | Calcular la energía renovable requerida y la que queda por contratar. |
| IN13 | Potencia fotovoltaica propia | MW | No negativo. | Estimar la generación solar (necesita horas equivalentes con fuente; hoy en `null`). |
| IN14 | Potencia eólica propia | MW | No negativo. | Estimar la generación eólica (necesita horas equivalentes con fuente; hoy en `null`). |
| IN15 | Consumo previsto de agua de refrigeración | L/día | No negativo. Se compara con el cálculo por WUE. | Describir o comprobar el consumo diario de agua. |
| IN16 | Tipo de refrigeración | Aire, evaporativa, adiabática o inmersión | Uno de los tipos admitidos. | Elegir las hipótesis de refrigeración del simulador y el filtro de agua. |
| IN17 | WUE | L/kWh de energía TI | No negativo. | Calcular el consumo de agua de refrigeración a partir de la energía TI. |
| IN18 | Tráfico medio previsto | Gbps | No negativo, no mayor que el de pico. | Registrar la demanda media de conectividad. |
| IN19 | Tráfico pico previsto | Gbps | Positivo, no menor que el medio. | Registrar la demanda máxima de conectividad. |
| IN20 | Operadores de red requeridos | Entero | Entero positivo. | Evaluar la diversidad de operadores donde haya datos. |
| IN21 | Latencia máxima aceptable | ms | Valor positivo. | Registrar el requisito; la evaluación necesita mediciones compatibles que no hay. |
| IN22 | Inversión inicial | EUR | Valor positivo. | Salida de caja inicial del VAN, la TIR y el payback; se compara con el desglose de componentes. |
| IN23 | Costes operativos previstos | EUR/año | No negativo. Se compara con los calculados. | Describir o comprobar los costes anuales. |
| IN24 | Vida útil prevista | Años | Entero positivo. | Definir la vida útil; su relación con el horizonte de 10 años está por decidir (Q05). |
| IN25 | Personal necesario | Personas | Entero no negativo. | Estimar el coste de personal con el coste de empresa del INE. |

## Preguntas funcionales

| ID | Pregunta | Resultado esperado | Estado actual | Comprobación de aceptación |
|---|---|---|---|---|
| F01 | ¿Qué municipios son más adecuados para el CPD? | Comparación ordenada con nota de viabilidad (0–100), desglose por dimensión y avisos de calidad. | **Implementado.** Ranking de provincias y municipios en el cuadro de mandos; Top 3 con `python iniciar.py` y `python run_pipeline.py --ranking`. | El ranking sigue los criterios elegidos y mapa, ficha y exportación coinciden. |
| F02 | ¿Qué impacto tendría el CPD sobre los recursos locales? | Consumo adicional de energía y agua, y su peso relativo donde haya datos territoriales. | **Implementado.** `impacto_local` en `src/simulador.py` (energía y agua frente al consumo del municipio). Los municipios sin denominador salen como no disponibles. | Comparar con un ejemplo calculado de forma independiente; un denominador ausente o cero da un resultado «no disponible» explícito. |
| F03 | ¿Hay suministro eléctrico suficiente? | Evaluación condicionada con la potencia del CPD y la capacidad de conexión fechada. | **Parcial.** `src/red_electrica.py` da la capacidad de acceso de REE y la distancia al nudo más cercano (orientativa, no garantiza suministro). Hay nudos con capacidad desconocida. | Unidades y alcance de red compatibles; la capacidad desconocida se mantiene como desconocida. |
| F04 | ¿Existe riesgo hídrico? | Evaluación con indicadores de agua, refrigeración y límites documentados. | **Parcial.** Hay datos de embalses por cuenca y de suministro (`src/agua.py`, `src/agua_suministro.py`, `src/cuencas_municipios.py`) y la previsión del llenado de embalses. Faltan la calidad del agua y evidencia del suministro local real. | Comparar escenarios con distinta necesidad de agua; los datos de suministro ausentes siguen visibles. |
| F05 | ¿Cómo evolucionará la demanda eléctrica en los próximos diez años? | Proyección fechada con ámbito geográfico, evaluación e incertidumbre. | **Implementado.** `src/previsiones.py` (referencia, Holt-Winters y SARIMA) y su vista en la ficha. Pendiente de verificación con datos históricos validados (issue #60). | Comparar con observaciones históricas reservadas; la proyección cubre diez años desde su origen. |
| F06 | ¿Qué costes operativos se esperan? | Desglose de electricidad, agua, personal y mantenimiento, con supuestos y unidades. | **Implementado.** `costes_ingresos_anuales` en `src/simulador.py` (electricidad, agua, personal y mantenimiento) y tarjetas de costes en el cuadro de mandos. Los precios son supuestos con fuente (ver `config.yaml`). | Comparar con costes calculados a mano; el desglose suma el total. |
| F07 | ¿Qué rentabilidad se estima? | Flujos de caja, ROI y payback, y VAN y TIR cuando tengan sentido, con periodo y supuestos. | **Implementado.** `van`, `tir`, `roi`, `payback`, `evaluar_inversion` y `sensibilidad`; informan de los casos en que no se recupera la inversión o el indicador no está definido. Con los precios actuales el VAN a 10 años sale negativo. | Comprobar un ejemplo de flujos conocido e informar de los casos sin recuperación o sin TIR. |
| F08 | ¿Qué zonas presentan menor riesgo regulatorio o ambiental? | Comparación de indicadores ambientales y de suelo, con su alcance espacial y comprobaciones pendientes. | **Parcial.** Hay riesgos de inundación y sísmico (`src/riesgos.py`), espacios protegidos de la Red Natura 2000 (`src/espacios_protegidos.py`) y suelo industrial candidato (`src/suelo.py`). Faltan la calificación urbanística y la ocupación del suelo. | Verificar con ejemplos conocidos y mantener los avisos de datos ausentes; distinguir el cribado territorial de una licencia sobre una parcela concreta. |

## Entregables

| ID | Entregable | Estado actual | Comprobación de aceptación |
|---|---|---|---|
| D01 | Especificación del proyecto. | **Parcial.** Este documento recoge requisitos y estados; falta cerrar las decisiones Q01–Q07. | Describe alcance, requisitos funcionales y no funcionales, supuestos y criterios de aceptación. |
| D02 | Informe de origen de datos. | **Pendiente.** Solo existe `docs/fuentes.md` (red eléctrica y suelo industrial); no cubre todas las fuentes. | Identifica cada fuente, fecha de obtención, licencia, cobertura y limitaciones. |
| D03 | Informe del cuadro de mandos. | **Parcial.** `docs/cuadro_mandos.md` describe vistas, controles y organización del código, pero su apartado de limitaciones puede estar desactualizado (dice que los modelos aún no se conectan, y ya hay modo Real) y no hay un informe de entrega. | Explica las vistas, controles y flujo de decisión con la aplicación implementada. |
| D04 | Informe de análisis de datos. | **Pendiente.** Depende de R05 y R06. | Presenta un análisis reproducible, hallazgos y límites ligados a los datasets revisados. |
| D05 | Informe de visualización de datos. | **Pendiente.** | Justifica los gráficos elegidos e incluye figuras legibles con fuentes, unidades y periodos. |
| D06 | Documentación de gestión y almacenamiento de datos. | **Implementado.** `docs/data_lake.md`, `docs/almacenamiento.md` y `docs/contratos.md`. | Describe Lake, Warehouse, esquemas, flujo de datos y recuperación. |
| D07 | Prototipo funcional y código fuente versionado. | **Implementado.** Código en `src/`, 25 archivos de tests en `tests/` y documentación por módulo en `docs/` (docstrings y comentarios en español). Falta ejecutar la batería completa para dejar evidencia. | Soporta los escenarios de aceptación e incluye comentarios o docstrings en las funciones principales. |
| D08 | Vídeo de demostración funcional. | **Parcial.** Solo existe el vídeo promocional (`video/InfraScope_promo_v12.mp4`); falta el vídeo con casos de uso reales. | Es accesible y muestra varios casos de prueba relevantes con una versión identificada del proyecto. |
| D09 | Manual de instalación y despliegue. | **Parcial.** El `README.md` explica el entorno, los datos, el pipeline, el arranque y la API integrada; falta un manual propio y la repetición de la instalación desde cero. | Otra persona del equipo reproduce la instalación y ejecuta la aplicación con los recursos documentados. |
| D10 | Manual de usuario. | **Pendiente.** Hay documentación técnica del cuadro de mandos, pero no un manual para quien lo usa. | Explica la configuración de escenarios, las vistas, la interpretación, las exportaciones y las limitaciones. |

## Variables territoriales

Los grupos vienen del enunciado. Cada variable elegida debe vincularse a una fuente, unidad, periodo,
ámbito geográfico y estado de calidad. Los datos no disponibles y las aproximaciones propuestas
deben documentarse. El estado se ha deducido de los scripts de `src/` y de `docs/`; no se han
abierto los datos.

| ID | Grupo | Variables | Estado actual | Verificación |
|---|---|---|---|---|
| T01 | Demografía | Población, densidad, tendencias, envejecimiento, paro y nivel educativo. | **Parcial.** Población, superficie, proyección de población y paro (`src/poblacion.py`, `src/municipios_limites.py`, `src/proyeccion_poblacion.py`, `src/paro.py`). Nivel educativo: sin script propio (puede entrar en `factores_extra`, por comprobar). | Comprobar definiciones, unidades, periodos y códigos de municipio. |
| T02 | Energía | Generación eléctrica disponible, consumo municipal, capacidad de red, subestaciones cercanas, capacidad de transporte y porcentaje renovable. | **Parcial.** Consumo (Datadis, `src/consumo_electrico.py`), renovables (`src/energia.py`), capacidad de acceso y distancia a nudos (`src/red_electrica.py`). | Conservar fechas y alcance de red; distinguir consumo medido de estimado y capacidad publicada de proximidad física. |
| T03 | Agua | Disponibilidad, consumo municipal, embalses cercanos, estrés hídrico, sequías históricas y calidad del agua. | **Parcial.** Embalses por cuenca y suministro (`src/agua.py`, `src/agua_suministro.py`, `src/cuencas_municipios.py`). **Falta la calidad del agua** (sin datos municipales fiables, según `docs/modelos.md`). | Comprobar unidades, periodos y ámbito; documentar el vínculo entre embalses y municipios. |
| T04 | Clima | Temperatura media anual, máxima histórica, humedad relativa, días de calor extremo y viento medio. | **Parcial.** Datos de AEMET de unas 29 estaciones con clima corregido por altitud (`src/aemet_limpieza.py`, `src/clima_altitud.py`). Humedad, viento y máxima histórica cubren pocas estaciones; el resto es estimación. | Registrar estación, periodo, unidades, ausentes y método de asignación a municipios. |
| T05 | Telecomunicaciones | Cobertura de fibra, redes troncales, puntos de intercambio, distancia a nodos y cobertura 5G. | **Parcial.** Cobertura (`src/cobertura.py`) y nodos de Internet (PeeringDB, `factores_extra`). Los cables submarinos no tienen datos municipales fiables. | Comprobar fechas, cobertura y método de distancia; documentar qué respalda cada dato. |
| T06 | Transporte y logística | Distancia a autovías, puertos y aeropuertos, y accesibilidad logística. | **Parcial.** Aeropuertos (`src/aeropuertos.py`) y modelo de transporte por factor. Comprobar la cobertura de autovías y puertos. | Registrar el punto de referencia y el método (línea recta o ruta). |
| T07 | Suelo | Precio del suelo industrial, parcelas disponibles, calificación urbanística y riesgos de inundación y sísmico. | **Parcial.** Suelo industrial candidato (`src/suelo.py`) y riesgos (`src/riesgos.py`). **Faltan el precio y la disponibilidad de parcelas y la calificación urbanística.** | Registrar ámbito y fecha; distinguir indicadores municipales de evidencia de parcela. |
| T08 | Impacto socioeconómico | Empleos creados, inversión inducida, PIB municipal y atracción de empresas. | **Parcial.** Empleo directo (personal del CPD) y datos socioeconómicos municipales (`src/socioeconomico.py`). **El empleo indirecto/inducido no se calcula: no hay un multiplicador con fuente** (`empleo_indirecto = None`). | Distinguir datos observados de impactos estimados; documentar métodos, unidades y supuestos. |
| T09 | Impacto ambiental | Consumo local adicional de energía y agua, huella de carbono, emisiones indirectas y ocupación del suelo. | **Parcial.** Consumo adicional y emisiones indirectas con factor de REE (`src/simulador.py`). **Falta la ocupación del suelo.** | Comprobar unidades, ámbito y límites del cálculo; evitar contar dos veces el mismo consumo o emisión. |

## Requisitos no funcionales propuestos

Son condiciones de aceptación propuestas para revisión del equipo. Apoyan los entregables del
enunciado y no deben presentarse como requisitos explícitos del profesor.

| ID | Requisito | Estado actual | Comprobación de aceptación |
|---|---|---|---|
| NF01 | Instalación reproducible. | **Parcial.** `requirements.txt`, `comprobar_runtime.py` e `instalar_runtime.py`; falta repetir la instalación desde cero. | Otra persona instala y ejecuta con el manual y los recursos documentados. |
| NF02 | Resultados trazables. | **Parcial.** Catálogos y marcas de fecha en `data/`, semilla común y avisos en los resultados; no hay versión de modelo por resultado. | Un resultado se puede ligar a sus entradas, la versión de datos, la configuración y el modelo. |
| NF03 | Gestión clara de errores. | **Implementado.** Validación de `CPD` y de hipótesis; los datos ausentes se avisan (por ejemplo, `iniciar.py` y el simulador) en lugar de inventarse. | Las entradas inválidas y los recursos ausentes dan mensajes útiles y un estado de fallo identificable. |
| NF04 | Resultados coherentes entre vistas. | **Implementado**, pendiente de prueba completa con datos. | Mapa, ranking, detalle y exportación usan el mismo escenario y muestran valores coincidentes. |
| NF05 | Implementación mantenible. | **Implementado.** Pruebas en `tests/` y docstrings en español. | Las funciones principales tienen responsabilidades documentadas, pruebas y comentarios. |
| NF06 | Manejo seguro de credenciales. | **Implementado.** `.env` fuera de Git; la clave de AEMET se explica en el README. | Las credenciales necesarias se documentan con ejemplos y no aparecen en archivos versionados. |

## Decisiones pendientes de revisión

| ID | Decisión | Quién debe revisarla |
|---|---|---|
| Q01 | Acordar las dimensiones de viabilidad, los pesos, los perfiles de prioridad y los umbrales de color. | Equipo. |
| Q02 | Definir qué indicadores ausentes impiden una evaluación y cuáles admiten una estimación documentada. | Equipo. Consultar con el profesor si limita la cobertura del enunciado. |
| Q03 | Confirmar el objetivo del modelo de ML y si los registros disponibles permiten una evaluación significativa. | Equipo. |
| Q04 | Definir qué entrada prevalece cuando el consumo o los costes previstos difieren de los calculados. | Equipo. |
| Q05 | Acordar ingresos, ocupación, tasa de descuento e inflación, y la relación entre vida útil y periodo de evaluación. Además, revisar la inversión de referencia (450 M€) frente al coste de los equipos con precios de lista. | Equipo. |
| Q06 | Definir la precisión geográfica de las recomendaciones y cómo comunicar las comprobaciones pendientes de parcela, urbanismo y suministro. | Equipo. Consultar con el profesor si la precisión propuesta no basta. |
| Q07 | Confirmar la fecha de entrega, los formatos, el canal y la duración del vídeo o la defensa. | Profesor o instrucciones oficiales del curso. |

## Pendiente de cerrar (resumen)

- EDA y correlaciones propias reproducibles dentro del repositorio (R05, R06, D04, D05).
- Informe de origen de datos completo (R01, D02).
- Manual de usuario, manual de instalación propio y vídeo de casos de uso (D08, D09, D10).
- Variables sin fuente clara: calidad del agua, calificación urbanística, ocupación del suelo y empleo
  indirecto (sin multiplicador).
- Verificar con datos reales y registrar la evidencia de ETL, almacén, modelos, simulador y cuadro
  de mandos.

## Revisión

Borrador para revisión del equipo.

- [ ] Comprobar el documento con el enunciado y la rúbrica.
- [x] Confirmar los estados de implementación con el código revisado (rama `117-latest-improvements`).
- [ ] Revisar las reglas de validación y los requisitos no funcionales propuestos.
- [ ] Resolver o mantener de forma explícita las decisiones pendientes.
- [ ] Registrar el commit revisado, la fecha de revisión y el acuerdo del equipo.
