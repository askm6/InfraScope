# P11 (versión de Pol) · Verificación de las previsiones con validación año a año (#60)

| | |
|---|---|
| Issue | #60 · Evaluate and publish time-series forecasts (versión de Pol; la del grupo es [P11.md](P11.md)) |
| Fecha | 2026-12-03 |
| Código | `src/previsiones_pol.py`, rama local `modelos-pol` sobre `main` 0b0fd86, **sin commit** |
| Datos | `data/raw/energia` (REE) y `data/raw/agua` (embalses e INE), descargados para el proyecto |
| Salida | `data/gold/previsiones_pol.parquet` (`7a19d0a905cd`) y `previsiones_pol_metricas.parquet` (`a331de0f9afe`), sha256, 12 primeros caracteres |
| Entorno | Windows 11 · Python 3.12.10 · statsmodels 0.15.0 · scikit-learn 1.9.1 · las series se reparten entre los núcleos (joblib) |

```powershell
python -m src.previsiones_pol      # 2 minutos
pytest tests/test_previsiones_pol.py
```

## Cómo se valida

- **Prueba:** el 20 % más reciente de cada serie no se toca hasta el final.
- **Validación año a año** en el 80 % anterior: se entrena hasta un diciembre y se predice el año
  siguiente, con al menos 2 años detrás. Después se entrena un año más y se repite.
- **Elección:** gana el candidato con menos error medio (la media del MAE de cada año).
- **Nota final:** el elegido se entrena con todo el 80 % y predice la prueba.
- **Previsión:** al final se reentrena con toda la historia y prevé el futuro.

| Serie | Años de validación | Meses de prueba |
|---|---|---|
| Precio de la luz y embalses | 2018–2024 (7) | 26 |
| Demanda y renovables por comunidad | 2018–2024 (7) | 26 |
| Demanda de España | 2018–2023 (6) | 24 |

## Comprobaciones que pide la #60

| Caso | Esperado | Observado | Resultado |
|---|---|---|---|
| La referencia estacional repite el mismo mes del año anterior | Igual | Igual (también cuando se pide más de un año) | Cumple |
| Se detectan los meses que faltan antes de entrenar | Error con los meses | `SerieIncompleta` nombra el mes que falta (2018-03 en el test) | Cumple |
| Con poca historia, diagnóstico claro | Error claro | `HistoriaInsuficiente`: «solo tiene 30 meses: hacen falta al menos 36…» | Cumple |
| Con valores reales 0, el MAPE no sale infinito | Sin infinito | MAPE `None` y MAE normal | Cumple |
| Los porcentajes de los embalses respetan sus límites | Entre 0 y 100 | Valor e intervalo entre 0 y 100 en las 16 cuencas | Cumple |
| Los precios negativos no se tratan como un error | Se aceptan | Una serie con precios negativos se evalúa y se prevé | Cumple |
| Las divisiones por fechas no meten el futuro en el entrenamiento | Nunca | Cada año se entrena solo con lo anterior y la prueba no entra en la validación | Cumple |
| Cada serie con su comparación frente a la referencia | Tabla por candidato | 52 series × 11 candidatos, con el error de cada año (`mae_por_anio`) y sin ningún fallo | Cumple |
| Proyección de la demanda eléctrica a 10 años | Hecha y marcada | 243,5 TWh al año de 2027 a 2036; extrapolada desde enero de 2028 | Cumple |

Los 18 tests de `tests/test_previsiones_pol.py` pasan, incluidos los de las ventanas año a año y el de
la media de errores. Los de Olalla (`tests/test_previsiones.py`) siguen pasando.

## Precio de la luz: error de cada año (€/MWh) y de la prueba

| Candidato | Autor | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024* | Media (validación) | Prueba |
|---|---|---|---|---|---|---|---|---|---|---|
| estacional_ingenuo | referencia | 9,3 | 14,3 | 15,1 | 78,7 | 107,6 | 80,2 | 41,4 | 49,5 | 26,2 |
| media_anual | Pol | 9,0 | 10,4 | 13,8 | 78,3 | 58,7 | 80,2 | 38,6 | 41,3 | 28,7 |
| holt_winters | Pol | 9,2 | 10,4 | 8,5 | 75,9 | 242,9 | 42,5 | 24,5 | 59,1 | 57,7 |
| sarima | Pol | 11,9 | 16,3 | 7,0 | 73,1 | 417,1 | 17,7 | 24,5 | 81,1 | 31,9 |
| regresion_estacional | Pol | 8,7 | 19,7 | 22,6 | 71,9 | 83,7 | 53,9 | 78,1 | 48,4 | 47,9 |
| **gradient_boosting** (elegido) | Pol | 9,0 | 16,4 | 17,1 | 74,1 | 53,7 | 29,9 | 27,3 | **32,5** | 65,4 |
| theta | Pol | — | — | — | — | — | — | — | 33,4 | 32,7 |
| stl_ets | Pol | — | — | — | — | — | — | — | 51,2 | 31,0 |
| combinacion | Pol | — | — | — | — | — | — | — | 47,1 | 31,6 |
| holt_winters_olalla | Olalla | 9,2 | 11,0 | 8,5 | 75,9 | 232,7 | 36,8 | 27,3 | 57,3 | 80,9 |
| sarima_olalla | Olalla | 13,7 | 14,3 | 4,6 | 74,7 | 205,2 | 18,0 | 24,4 | 50,7 | 31,5 |

\* De enero a agosto de 2024; después empieza la prueba.

**Previsión del elegido:** 166,3 €/MWh de media en lo que queda de 2026, 160,8 en 2027 y 78,8 desde 2028
(extrapolado). La crisis de 2021 y 2022 hace que ningún candidato prediga bien el precio: es la serie
menos fiable.

## Un solo corte frente a año a año

| Medida | Un solo corte | Año a año |
|---|---|---|
| Series en las que el elegido mejora a la referencia en la prueba | 30 de 52 | **34 de 52** |
| Mejora mediana en las renovables | −1,4 % | **+21,5 %** (con Theta, STL y la combinación) |
| Mejora mediana en los embalses | +8,1 % | +7,8 % |
| Mejora mediana en la demanda por comunidad | +9,7 % | +7,2 % |
| Error del elegido en el precio (prueba) | 80,9 €/MWh | 65,4 €/MWh |

## Pol contra Olalla (año a año)

Cada uno elige su mejor candidato con la validación año a año, y se comparan en la prueba:

| Serie | Gana Pol | Gana Olalla |
|---|---|---|
| Demanda de España | 0 | 1 |
| Demanda por comunidad (17) | 5 | 12 |
| Renovables por comunidad (17) | 9 | 8 |
| Embalses por cuenca (16) | 6 | 10 |
| Precio de la luz | 0 | 1 |
| **Total** | **20** | **32** |

Elegidos en el conjunto, sin importar el autor:
- 40 series con un candidato de Pol;
- 10 con uno de Olalla;
- 2 con la referencia.

Los de Pol validan mejor más veces, pero los de Olalla aciertan más en la prueba.

## Candidatos añadidos para acertar más (2026-12-03)

Se añadieron Theta, STL + suavizado y la combinación (mediana de cinco modelos). La elección sigue
siendo solo con la validación año a año.

| Candidato | Elegido en | Mejor que la referencia en la prueba |
|---|---|---|
| combinacion | 6 series | **41 de 52** |
| theta | 1 | 33 de 52 |
| stl_ets | 0 | 32 de 52 |

- **El elegido mejora a la referencia en la prueba en 34 de 52 series**, igual que antes de añadirlos.
- **Respecto a la versión sin estos candidatos:** 3 series mejoran, 4 empeoran y 45 quedan igual.
- **La combinación es la más constante en la prueba**, pero cambiar la regla ahora, viendo la prueba,
  sería trampa. Hay que confirmarlo con meses nuevos.
- Theta queda a 0,9 €/MWh de ganar en el precio de la luz en la validación (33,4 frente a 32,5).
- La previsión del precio no cambia: 160,8 €/MWh en 2027 y 78,8 desde 2028.

**Aviso:** la prueba se había mirado en las versiones anteriores, así que ya no es del todo «a ciegas».
