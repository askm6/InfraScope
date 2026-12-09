# Previsiones · versión de Pol (60/20/20)

> Visión de conjunto de los modelos de Pol y cómo compararlos con los de Olalla: [guia_modelos_pol.md](guia_modelos_pol.md).

`src/previsiones_pol.py` es la versión de Pol de las previsiones de la issue #60. La del grupo que ya
está en `main` es `src/previsiones.py`, de Olalla ([previsiones.md](previsiones.md)). Las dos se pueden
comparar porque **los modelos de Olalla entran aquí como candidatos** y todos se miden con el mismo
reparto.

```powershell
python -m src.previsiones_pol
```

Escribe en `data/gold/`, en unos 2 minutos:
- `previsiones_pol.parquet`: la previsión mes a mes del modelo elegido en cada serie, con su intervalo;
- `previsiones_pol_metricas.parquet`: el error de cada candidato en validación y en prueba.

## Series

| Serie | Ámbito | Unidad | Datos usados |
|---|---|---|---|
| `precio_luz` | España | €/MWh | Media mensual del precio del mercado (spot) de REE, de enero de 2016 a octubre de 2026 |
| `demanda_electrica` | España | MWh | Demanda mensual de REE, de 2016 a 2025 |
| `demanda_electrica_ccaa` | 17 comunidades | MWh | Demanda mensual de REE, de 2016 a junio de 2026 |
| `renovable_pct` | 17 comunidades | % | Generación renovable entre generación total, de 2016 a junio de 2026 |
| `embalses_pct` | 16 cuencas | % | Agua embalsada entre capacidad (semanal pasado a mensual), de 2016 a octubre de 2026 |
| `coste_agua` | 17 comunidades | €/m³ | INE, cada dos años de 2016 a 2024 (solo 5 datos) |

**Limpieza antes de entrenar:**
- **El último mes a medias se quita.** El precio llega hasta el 22 de noviembre de 2026, y una cuenca
  con menos de 3 lecturas en un mes no cuenta ese mes.
- **Los datos rotos de REE se quitan.** Desde julio de 2026, la demanda y la generación por comunidad
  llegan a medias o con valores imposibles: Castilla-La Mancha sale al triple de lo normal y Cantabria
  en negativo. Se corta todas las comunidades en el último mes en que todas tienen dato y un valor
  plausible, entre la mitad y vez y media de la mediana de sus 12 meses anteriores: junio de 2026.
- Si a una serie le falta algún mes por en medio, no se entrena (`SerieIncompleta`). Con menos de
  36 meses tampoco (`HistoriaInsuficiente`).

## Cómo se aprende: 60/20/20 por fechas

| Parte | Qué es | Para qué sirve |
|---|---|---|
| Entrenamiento y validación (80 %, el 60 + 20) | Los meses más antiguos | Se valida **año a año** (ver abajo) y se elige el candidato con menos error |
| Prueba (20 %) | Los más recientes | La nota final del elegido. No se toca hasta el final |

**Validación año a año:** dentro del 80 %, cada candidato se entrena hasta un diciembre y predice el
año siguiente, que se compara con lo que pasó de verdad. Después se entrena un año más y se repite:

| Entrena con | Predice |
|---|---|
| 2016 y 2017 | 2018 |
| 2016 a 2018 | 2019 |
| … | … |
| 2016 a 2023 | 2024 (hasta donde empieza la prueba) |

El primer año que se predice tiene siempre dos años detrás, porque Holt-Winters necesita dos años para
ver las estaciones. El error de validación de un candidato es la **media del error (MAE) de cada año**,
y gana el que menos falla de media. Así se elige por cómo predice en muchos años, también en los raros
como la crisis de la luz de 2021 y 2022, y no por un solo corte.

Con el precio son 7 años de validación (de 2018 a agosto de 2024) y 26 meses de prueba (de septiembre
de 2024 a octubre de 2026). Para la prueba, el candidato se entrena con todo el 80 %. Nunca entra el
futuro.

En la primera versión se usaba un solo corte (entrenar hasta junio de 2022 y validar hasta agosto de
2024). Al cambiar a año a año, el elegido predice la prueba mejor que la referencia en 34 de 52 series,
frente a 30 con un solo corte.

## Candidatos

| Candidato | Autor | Qué hace |
|---|---|---|
| `estacional_ingenuo` | referencia | Cada mes repite el mismo mes del año anterior |
| `media_anual` | Pol | La media de los últimos 12 meses, plana |
| `holt_winters` | Pol | Suavizado exponencial con tendencia amortiguada y estaciones |
| `sarima` | Pol | SARIMA(1,1,1)(0,1,1)12 |
| `regresion_estacional` | Pol | Regresión lineal con tendencia y un efecto por mes |
| `gradient_boosting` | Pol | Árboles con los meses 1, 2, 3 y 12 anteriores y el mes del año |
| `theta` | Pol | Método Theta (ganó la competición M3): una recta y un suavizado, sin estaciones |
| `stl_ets` | Pol | STL (estaciones robustas a valores raros) y suavizado con tendencia amortiguada |
| `combinacion` | Pol | La mediana de cinco modelos: ingenuo, Holt-Winters, SARIMA, Theta y STL |
| `holt_winters_olalla` | Olalla | Su ETS(A,Ad,A) de `src/previsiones.py` |
| `sarima_olalla` | Olalla | Su SARIMA, con el orden elegido por AIC |

Para añadir los de otra persona basta con meterlos en la lista `CANDIDATOS` con su autor: el mismo
reparto decide.

**Métricas:** MAE, RMSE y MAPE. El MAPE solo cuando ningún valor real es 0, porque con ceros saldría
infinito.

## El futuro

- El elegido se vuelve a entrenar con **toda la historia** y prevé los años que se pidan: por defecto
  30, lo máximo del cuadro de mandos.
- **Hasta donde se ha evaluado** (lo que dura la prueba, unos 2 años), la previsión es la del modelo.
- **Más allá, se repite el perfil de su último año**, con la marca `extrapolado = True`. Es lo prudente:
  ningún modelo se ha probado a 10 o 30 años vista.
- **Intervalo:** ±1,96 × el RMSE de la prueba, que se abre con la raíz del tiempo que pasa de lo
  evaluado. Es aproximado.
- Los porcentajes no bajan de 0 ni pasan de 100, y la demanda no es negativa. **El precio sí puede
  ser negativo**: no se trata como un error.
- **El coste del agua** solo tiene 5 datos, que no dan para un reparto 60/20/20. Se prevé con su
  tendencia lineal y la marca «historia insuficiente».

## Resultados con la validación año a año (2 de diciembre de 2026)

| Serie | Series | MAPE del elegido en prueba (mediana) | Mejora sobre la referencia en prueba (mediana), un solo corte → año a año |
|---|---|---|---|
| Demanda por comunidad | 17 | 4,4 % | +9,7 % → +7,2 % |
| Demanda de España | 1 | 3,9 % | −42,3 % → −42,3 % |
| Renovables por comunidad | 17 | 17,1 % | −1,4 % → **+21,5 %** |
| Embalses por cuenca | 16 | 19,1 % | +8,1 % → +7,8 % |
| Precio de la luz | 1 | 154 % | −209 % → −150 % |

- **El elegido predice la prueba mejor que la referencia en 34 de 52 series** (antes, 30).
- **Candidatos elegidos** (con Theta, STL y la combinación ya añadidos):
  - regresión estacional en 13 series;
  - Holt-Winters de Pol en 12;
  - Holt-Winters de Olalla en 8;
  - gradient boosting en 7;
  - combinación en 6;
  - SARIMA de Olalla en 2;
  - la referencia en 2;
  - media anual en 1;
  - Theta en 1.

  En total, 40 de Pol, 10 de Olalla y 2 de la referencia.

**Pol contra Olalla.** Cada uno elige su mejor candidato con la validación año a año, y se comparan en
la prueba. **Olalla gana en 32 series y Pol en 20.** Los candidatos de Pol validan mejor más veces,
pero los de Olalla aciertan más en la prueba. (Con un solo corte, salía 28 a 24 para Pol.)

| Serie | Pol | Olalla |
|---|---|---|
| Demanda de España | 0 | 1 |
| Demanda por comunidad | 5 | 12 |
| Renovables por comunidad | 9 | 8 |
| Embalses por cuenca | 6 | 10 |
| Precio de la luz | 0 | 1 |

**La combinación es la más constante:** en la prueba gana a la referencia en **41 de 52 series** (Theta,
en 33; STL, en 32), pero la validación solo la elige en 6. El error medio año a año pesa mucho los años
de la crisis (2021 y 2022). Elegirla siempre a partir de ahora sería decidir mirando la prueba, que es
trampa. Lo correcto es confirmarlo con meses nuevos (los que vayan llegando desde noviembre de 2026)
antes de cambiar la regla.

El detalle está en [evidencias/P11_pol.md](evidencias/P11_pol.md).

## Limitaciones (importante para la rentabilidad)

- **El precio de la luz no se puede prever bien con su propia historia.**
  - Año a año, todos los candidatos fallan mucho en 2021 y 2022, los años de la crisis: entre 54 y
    417 €/MWh de error medio en 2022.
  - El elegido (`gradient_boosting`, el que menos falla de media, 32,5 €/MWh) se equivoca en la prueba
    en 65 €/MWh. La referencia ingenua, en 26.
  - Su previsión es de 161 €/MWh en 2027 y 79 €/MWh desde 2028, extrapolado.
  - No se ha cambiado nada después de ver la prueba. Por eso la rentabilidad calcula también otros
    escenarios de precio.
- **La demanda de España sale casi plana,** en unos 243,5 TWh al año (MAPE del 3,9 % en la prueba).
- **Más allá de 2 años, todo es extrapolado.**
