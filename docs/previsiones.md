# Previsiones a 10 años

Issue #60 (sustituye a la #42). Código: `src/previsiones.py`. Tests: `tests/test_previsiones.py`.

El enunciado pide proyectar la sostenibilidad del CPD a diez años y responder a «¿Cómo
evolucionará la demanda eléctrica en los próximos 10 años?» y «¿Existe riesgo hídrico?».
Este módulo prepara series mensuales de las tres variables que más afectan al CPD y deja
su previsión en la capa Gold para el simulador y el dashboard.

## Cómo se ejecuta

Desde la raíz del proyecto, con el entorno activado:

```powershell
python -m src.previsiones                     # todas las series
python -m src.previsiones --solo demanda      # solo una variable: demanda, precio o embalses
python run_pipeline.py --solo previsiones     # lo mismo, desde el pipeline
python -m pytest tests/test_previsiones.py    # tests del módulo
```

También se ejecuta al final de `python run_pipeline.py`. Solo lee datos de `data/raw/`, así
que no depende de los otros pasos.

## Series que se preparan

| Serie | Origen (`data/raw/`) | Unidad | Periodo | Cómo se pasa a mensual |
|---|---|---|---|---|
| `demanda_nacional` | `energia/ree_demanda_nacional_mensual.csv` | MWh | 2016-01 a 2025-12 | Ya es mensual |
| `demanda_ccaa_<comunidad>` (17) | `energia/ree_demanda_ccaa_mensual.csv` | MWh | 2016-01 a 2025-12 | Ya es mensual |
| `precio_spot` | `energia/ree_precios_horarios.csv` | €/MWh | desde 2016-01 | Media de todos los precios del mes |
| `precio_pvpc` | `energia/ree_precios_horarios.csv` | €/MWh | desde 2021-06 | Media de todos los precios del mes |
| `embalses_nacional` y `embalses_<cuenca>` (16) | `agua/embalses_semanal_2016_2026.csv` | % | desde 2016-01 | % semanal = reserva total / capacidad total; después, media del mes |

Decisiones al preparar los datos:

- **Corte de la demanda en 2025-12.** La serie nacional termina ahí. En el archivo por
  comunidad, los meses de 2026 son provisionales: la mayoría de comunidades acaban en
  2026-08, Canarias y Baleares llegan a 2026-11, que todavía no ha terminado, y Cantabria
  tiene valores negativos en julio y agosto de 2026. Para comparar todas las series igual se
  usan años completos.
- **Último mes incompleto.** En los precios y los embalses se descarta el último mes si los
  datos no llegan hasta su final. Por ejemplo, noviembre de 2026 solo tiene un dato semanal
  de embalses. Una media de medio mes estaría sesgada.
- **Precios.** Desde octubre de 2025, REE da el precio cada 15 minutos en vez de cada hora.
  La media mensual de todos los valores sirve en los dos casos. Las fechas se pasan a hora de
  España antes de agrupar por mes. Los **precios negativos son reales** (horas con mucha
  renovable y poca demanda) y se conservan.
- **Embalses.** Se usa el archivo bruto, porque `data/processed/embalses_semanal_limpio.csv`
  solo guarda las últimas semanas. Como en `agua.py`, se descartan las capacidades `<= 0` y
  las reservas negativas, y una reserva mayor que la capacidad se recorta. El % siempre
  queda entre 0 y 100.
- **No se rellenan huecos.** Antes de entrenar se comprueba que no falte ningún mes y que
  haya historia suficiente. Si algo falla, la serie no recibe previsión y queda una fila de
  diagnóstico explicando por qué. Una demanda `<= 0` se trata como mes faltante.

## Modelos

Siguiendo los apuntes (*Big Data Forecasting*: ARIMA, Holt-Winters, SARIMA), se comparan
tres modelos. Los dos estadísticos tienen que **superar a una referencia sencilla**; si no
lo hacen, no aportan nada.

1. **Referencia estacional** (*seasonal naive*): cada mes futuro repite el mismo mes del
   último año observado, ŷ(t) = y(t − 12). No da intervalo de confianza.
2. **Holt-Winters** aditivo con tendencia amortiguada, ETS(A,Ad,A) con m = 12. Separa la
   serie en nivel, tendencia y estacionalidad, y da más peso a los datos recientes. La
   tendencia **amortiguada** se aplana con el tiempo. A 10 años es más prudente que
   prolongar una recta para siempre. Es aditivo porque los precios pueden ser negativos.
3. **SARIMA**(p,d,q)(P,D,Q)₁₂. Se prueban cuatro órdenes candidatos (ver
   `CANDIDATOS_SARIMA`) y se elige el de menor **AIC** (criterio de información de Akaike,
   que premia el buen ajuste y castiga los parámetros de más) usando solo el entrenamiento.

Los dos modelos estadísticos dan un **intervalo de confianza del 95 %**.

## Evaluación

- **Partición cronológica.** Los **24 últimos meses** son la prueba. Los modelos se
  entrenan solo con los meses anteriores, así no hay **fuga de información** (uno de los
  fallos típicos de los apuntes de *METRICS*). Se exigen al menos 36 meses de entrenamiento,
  es decir, 60 meses en total.
- **Métricas** (apuntes de *METRICS*, métricas de regresión):
  - **MAE**, error absoluto medio: media de |real − previsión|, en las unidades de la serie.
  - **RMSE**, raíz del error cuadrático medio: castiga más los errores grandes.
  - **MAPE**, error porcentual absoluto medio: media de |real − previsión| / real × 100. Solo
    se calcula si **todos** los valores reales son positivos. Con un cero saldría infinito,
    y con precios cercanos a cero o negativos el porcentaje no tiene sentido. En esos casos
    queda vacío (NaN).
- **Selección.** Gana el modelo con **menor RMSE** en la prueba. Después se vuelve a entrenar
  con toda la serie, con el mismo orden SARIMA si es el elegido, y se proyectan **120
  meses**.

## Salidas (`data/gold/`)

**`previsiones.parquet`**: una fila por serie, modelo y mes futuro. Se guardan los tres
modelos para poder compararlos en el dashboard. El simulador debe usar
`seleccionado == True`.

| Columna | Significado |
|---|---|
| `serie`, `variable`, `ambito`, `unidad` | Qué se predice, dónde y en qué unidad |
| `modelo`, `seleccionado` | Modelo y si es el elegido para la serie |
| `fin_entrenamiento` | Último mes con datos reales usado para entrenar (fecha de corte) |
| `fecha`, `horizonte_meses` | Mes previsto y meses de distancia al corte (1 a 120) |
| `prevision`, `limite_inferior`, `limite_superior`, `nivel_confianza` | Previsión e intervalo |
| `dentro_horizonte_evaluado` | `True` en los 24 primeros meses, los que se han podido evaluar |

**`previsiones_evaluacion.parquet`**: una fila por serie y modelo, con `parametros`,
`n_entrenamiento`, `n_prueba`, `fin_entrenamiento`, `inicio_prueba`, `fin_prueba`, `mae`,
`rmse`, `mape`, `seleccionado`, `estado` (`ok`, `error` o `sin_prevision`) y `mensaje`
(diagnóstico o avisos del ajuste).

**`previsiones_series.parquet`**: las series mensuales históricas usadas, en formato largo,
para dibujar el histórico junto a la previsión.

Los límites físicos se respetan: el % de embalses entre 0 y 100 y la demanda `>= 0`. El
precio no se recorta.

## Límites de las previsiones

- **Solo se han evaluado 24 meses.** Los meses 25 a 120 son una extrapolación del patrón
  pasado y no se han podido comparar con datos reales. Por eso existe la columna
  `dentro_horizonte_evaluado`, y el dashboard debería mostrarlos de otra forma.
- **El intervalo se ensancha con el horizonte**, y aun así solo recoge la incertidumbre del
  modelo, no los cambios de contexto: nuevas renovables, electrificación, centros de datos,
  cambios regulatorios o sequías fuera de lo visto entre 2016 y 2026.
- **Precio de la electricidad.** Depende del gas, del CO₂ y de la regulación, que el modelo no
  ve. La crisis de 2021-2022 dentro del histórico hace que cualquier modelo univariante sea
  poco fiable a largo plazo. Para el coste del CPD es más honesto usar la previsión como
  escenario central y el intervalo como rango.
- **Embalses.** El % se calcula con los embalses que informan cada semana. Si cambia el
  conjunto de embalses, el % puede moverse aunque no cambie el agua.
- **Demanda por comunidad.** Se predice cada comunidad por separado, así que la suma de las 17
  no tiene por qué coincidir exactamente con la previsión nacional.
- **SARIMA con diferencias (d = 1 y D = 1)** puede prolongar la tendencia reciente sin
  amortiguarla y dar valores poco realistas a 10 años. Es una de las razones para comparar
  modelos y no fiarse de uno solo.

## Pendiente para cerrar la issue

La #60 pide datos históricos verificados y el análisis de calidad de la #57 (todavía
abierta) antes de darla por terminada. Cuando estén, hay que volver a ejecutar el módulo y
anotar los resultados en `docs/evidencias/P11.md`.
