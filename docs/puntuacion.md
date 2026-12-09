# Nota de viabilidad de 1 a 10

> Visión de conjunto de los modelos de Pol y cómo compararlos con los de Olalla: [guia_modelos_pol.md](guia_modelos_pol.md).

`src/scoring.py` calcula la **nota de viabilidad** de cada uno de los 8.132 municipios: un número de 1
a 10 que resume lo adecuado que es para un centro de datos (CPD). Es la issue #56 y es una pieza común
del grupo: la usan el cuadro de mandos (modo Real) y la rentabilidad.

Junto a la nota da **cuánto se puede fiar de ella**: la cobertura de datos, qué dimensiones no tienen
datos, cuáles son estimadas y si el resultado es suficiente.

```powershell
python -m src.scoring
```

Escribe `data/gold/puntuacion.parquet`, con una fila por municipio y perfil de prioridad, y enseña cuánto
se parece el orden de cada perfil al de «equilibrada».

## Cómo se calcula

1. **Indicador → de 0 a 1.** Cada indicador se convierte en su puesto entre los municipios con dato:
   0 el peor y 1 el mejor (en los que «más es peor», al revés). Los empates comparten el puesto medio.
   Se usa el puesto y no el valor para que un valor extremo, como la población de Madrid, no aplaste
   a todos los demás.
2. **Dimensión → media de sus indicadores con dato.**
3. **Nota = 1 + 9 × media ponderada de las dimensiones**, con los pesos del perfil elegido. Los pesos se
   normalizan para que sumen 1.

La nota **no se estira**: si ningún municipio es el mejor en todo, nadie saca un 10. Con el perfil
«equilibrada» va de 3,31 a 7,81 (media 5,50).

| Dimensión | Indicadores | ¿Más es mejor? |
|---|---|---|
| Energía | `renovable_pct`, `autoabastecimiento_pct` | Sí, sí |
| Agua | `coste_unitario_eur_m3`, `pct_perdidas_reales` | No, no |
| Clima | `tm_media`, `dias_calor_30` | No, no |
| Conectividad | `n_cpd_50km`, `redes_max_50km` | Sí, sí |
| Suelo y riesgos | `indice_riesgo`, `superficie_km2` | No, sí |
| Transporte | `indice_accesibilidad_aerea` | Sí |
| Socioeconomía | `poblacion`, `crec_10a_pct` | Sí, sí |
| Medio ambiente | `puntuacion_ambiental` | Sí |

Los datos son los mismos que usa el cuadro de mandos: `tabla_integrada` de Gold y las tablas de Silver,
con el clima y el riesgo rellenados desde el municipio con dato más cercano
(`src/cuadro_mandos/preparar_datos.py`).

## Perfiles de prioridad

Los pesos están en `config/config.yaml`: «equilibrada» son los `pesos_score` del proyecto, y en
`perfiles_prioridad` están los otros cuatro, que dan más peso a una cosa.

| Perfil | Correlación de su orden con «equilibrada» | Los 3 mejores |
|---|---|---|
| equilibrada | 1,00 | Valle de Tobalina, Briviesca, Miranda de Ebro |
| energia_verde | 0,88 | Valle de Tobalina, Galbarros, Junta de Villalba de Losa |
| refrigeracion | 0,90 | Valle de Tobalina, Briviesca, Galbarros |
| bajo_riesgo | 0,87 | Merindad de Río Ubierna, Valle de Tobalina, Quintana Redonda |
| conectividad | 0,34 | Guadalajara, El Casar, Azuqueca de Henares |

«Conectividad» es el que más cambia el orden: premia estar cerca de los CPD y las redes que ya
existen, que se concentran en Madrid y su corredor.

## Datos que faltan y calidad

| Caso | Qué pasa |
|---|---|
| Un indicador sin dato | La dimensión usa los indicadores que sí tiene. |
| Una dimensión sin ningún dato | Vale 0,5 (ni a favor ni en contra) y sale en `dimensiones_sin_datos`. |
| Sin datos de una **dimensión crítica** (energía, agua o clima, en `dimensiones_criticas`) | `suficiente = False` y `motivo` dice cuál: el resultado es de **datos insuficientes**. Pasa con Ceuta y Melilla (sin datos de energía de REE). |
| Un indicador con el mismo valor en todos | Vale 0,5 para todos: no distingue a nadie. |
| Dato estimado desde otro municipio | Sale en `dimensiones_estimadas`. El clima y el índice de riesgo solo existen para 29 municipios, así que en 8.103 municipios ambas dimensiones son estimadas. |
| Pesos negativos, que sumen 0 o de una dimensión desconocida | Error claro (`ValueError`). |

`cobertura_pct` es el porcentaje de indicadores con dato: 100 % en 8.130 municipios y 85,7 % en Ceuta y
Melilla.

## Limitaciones

- **Es una criba, no un estudio de parcela.** Mide el municipio entero con indicadores municipales,
  provinciales o de comunidad (la energía es de REE por comunidad autónoma). No sabe si hay suelo
  disponible ni capacidad de conexión en un punto concreto.
- **Medio ambiente** solo mira la distancia a espacios protegidos (Red Natura 2000). El cuadro de
  mandos descarta aparte los municipios cuyo punto de referencia cae dentro de uno.
- **Clima y riesgos** se estiman desde 29 estaciones y municipios: dos municipios vecinos suelen tener
  el mismo valor.
- **Conectividad** premia lo que ya existe (CPD y redes cercanas), así que favorece a las zonas donde
  ya hay CPD.
- Los pesos son una decisión del equipo, no un resultado de los datos. Por eso hay varios perfiles y
  se compara cómo cambian el orden.

## Pruebas

`tests/test_scoring.py`: un ejemplo calculado a mano, notas siempre entre 1 y 10, errores de pesos,
indicador constante, dimensión sin datos, dimensión crítica, datos estimados, el mismo resultado al
repetir y con las filas en otro orden, los perfiles y, con los datos reales, los 8.132 municipios,
Ceuta y Melilla y la comparación de perfiles. Resultados en [evidencias/P07.md](evidencias/P07.md).
