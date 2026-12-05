# P10 · Verificación del modelo de Olalla: regresión logística (#87)

| | |
|---|---|
| Issue | #87 · Model: Olalla's ML model |
| Fecha | 2026-12-04 |
| Código verificado | Rama `87-model-olallas-ml-model` sobre `bc6975b` (cambios todavía sin commit) |
| Datos | `data/gold/tabla_integrada.parquet`, `data/processed/objetivo_cpd.csv` (los de P09) |
| Huella de los datos (sha256, 12 primeros caracteres) | `tabla_integrada.parquet` `156085ed7f2d` · `objetivo_cpd.csv` `98a1d49077c2` |
| Entorno | Windows 11 · Python 3.12.10 · scikit-learn 1.9.1 · pandas 3.1.1 |

Órdenes ejecutadas:

```powershell
python -m pytest tests/test_modelo_olalla.py
python -m src.modelos.modelo_olalla
python -m pytest
```

## Resumen

| # | Comprobación que pide la #87 | Resultado |
|---|---|---|
| 1 | La misma configuración y semilla reproducen los resultados (tolerancia 1e-9) | Cumple |
| 2 | Se usa la división común por provincias (20 % prueba + 5 pliegues), sin municipios repetidos | Cumple |
| 3 | Predictores que faltan o esquema incompatible dan errores claros | Cumple |
| 4 | Cero positivos predichos y conjuntos de una sola clase se tratan de forma explícita | Cumple |
| 5 | El preprocesado nunca se ajusta con los datos evaluados | Cumple |
| 6 | Comparación con las líneas base | No las mejora de forma fiable (ver 3) |

## 1. Elección del tipo de modelo (prueba previa, solo validación cruzada)

Misma división y semilla; AUC-PR media ± desviación en los 5 pliegues de validación. La
prueba no se miró para elegir.

| Modelo | Configuración | AUC-PR validación |
|---|---|---|
| `base_poblacion` | línea base | 0,353 ± 0,112 |
| Regresión logística | Pipeline de `modelo_olalla.py`, C = 1 | 0,355 ± 0,120 |
| Random Forest | imputar mediana + 500 árboles, `class_weight="balanced_subsample"`, `min_samples_leaf=5` | 0,245 ± 0,039 |
| Random Forest | igual con `min_samples_leaf=20` | 0,238 ± 0,076 |
| Gradient Boosting | `HistGradientBoostingClassifier(class_weight="balanced", max_depth=3, learning_rate=0.05, max_iter=200)` | 0,127 ± 0,070 |

Se eligió la regresión logística: es la única al nivel de la línea base, es explicable y,
con 41 positivos de entrenamiento, se sobreajusta menos que los árboles.

## 2. Elección de C (solo validación cruzada)

| C | AUC-PR media | Desv. | AUC-ROC media |
|---|---|---|---|
| 0,003 | 0,3735 | 0,0999 | 0,9626 |
| 0,01 | 0,3792 | 0,1181 | 0,9607 |
| **0,03** | **0,3931** | 0,1392 | 0,9572 |
| 0,1 | 0,3766 | 0,1296 | 0,9531 |
| 0,3 | 0,3663 | 0,1271 | 0,9509 |
| 1 | 0,3550 | 0,1197 | 0,9512 |

Las diferencias entre valores de C son menores que la desviación entre pliegues: C = 0,03 es
el mejor en media, pero cualquier valor entre 0,003 y 0,1 daría resultados parecidos.
También se probó la penalización L1 y quitar los pesos por clase; ninguna combinación pasó de
0,393.

## 3. Resultados frente a las líneas base

| Métrica | `base_proporcion` | `base_poblacion` | `logistica_olalla` |
|---|---|---|---|
| auc_pr validación | 0,0063 ± 0,0022 | 0,3531 ± 0,1118 | 0,3931 ± 0,1392 |
| auc_roc validación | 0,5000 ± 0,0000 | 0,9632 ± 0,0216 | 0,9572 ± 0,0328 |
| precision_en_k validación | 0,0000 ± 0,0000 | 0,3650 ± 0,0753 | 0,4173 ± 0,1718 |
| precision / exhaustividad / f1 validación | 0 / 0 / 0 | 0,014 / 1,000 / 0,027 | 0,051 / 0,846 / 0,096 |
| auc_pr prueba | 0,0061 | 0,7095 | 0,6006 |
| auc_roc prueba | 0,5000 | 0,9877 | 0,9903 |
| precision_en_k prueba | 0,0000 | 0,6000 | 0,6000 |
| precision / exhaustividad / f1 prueba | 0 / 0 / 0 | 0,0131 / 1,0000 / 0,0259 | 0,0592 / 1,0000 / 0,1117 |

AUC-PR por conjunto:

| Conjunto | `base_poblacion` | `logistica_olalla` |
|---|---|---|
| validacion_1 | 0,3332 | 0,2691 |
| validacion_2 | 0,4376 | 0,4589 |
| validacion_3 | 0,1661 | 0,2344 |
| validacion_4 | 0,4193 | 0,5687 |
| validacion_5 | 0,4091 | 0,4344 |
| prueba | 0,7095 | 0,6006 |

- Supera muy claramente al azar (`base_proporcion`).
- Frente a la población: mejor en 4 de 5 pliegues de validación, pero peor en prueba. La
  mejora media en validación (+0,04) es menor que la desviación (0,14). **No se puede decir
  que mejore a la línea base de población.**
- Precisión y F1 al umbral 0,5 son mejores que las de la población, pero siguen siendo muy
  bajas: el umbral 0,5 no sirve con estos pesos por clase (ver docs/modelos.md).

## 4. Importancia de variables

Coeficientes de las variables estandarizadas, entrenando en cada uno de los 5 pliegues:

| Variable | Media | Desv. | Signo estable | Odds ratio |
|---|---|---|---|---|
| demanda_mwh_estimada | 1,395 | 0,076 | Sí | 4,037 |
| poblacion | 1,008 | 0,125 | Sí | 2,739 |
| autoabastecimiento_pct | −0,643 | 0,327 | Sí | 0,525 |
| porcentaje_trabaja_fuera_municipio | 0,369 | 0,386 | No | 1,446 |
| renovable_pct | 0,313 | 0,401 | No | 1,367 |
| exportacion_neta_mwh_estimada | −0,203 | 0,201 | No | 0,816 |
| coste_unitario_eur_m3 | 0,184 | 0,257 | No | 1,202 |
| tasa_paro_aprox | −0,114 | 0,233 | No | 0,892 |
| area_protegida_10km_ha | −0,092 | 0,119 | No | 0,912 |
| superficie_km2 | 0,088 | 0,204 | No | 1,093 |
| missingindicator_* (6 columnas) | entre −0,032 y −0,011 | | Sí | ≈ 0,97-0,99 |

`precio_medio_eur_mwh` no aparece: en la tabla integrada es un único precio nacional de REE
(65,28 €/MWh en todos los municipios) y el paso `quitar_constantes` la elimina. No quiere
decir que el precio real sea igual en toda España, sino que el dato que tenemos no varía
por municipio.

## 5. Tests

`python -m pytest tests/test_modelo_olalla.py`: **13 superados**. Cubren:

- Pipeline con los 6 pasos, `class_weight="balanced"` y semilla 42 de `config.yaml`.
- Reproducibilidad: dos evaluaciones con la misma semilla difieren como mucho 1e-9.
- División común: 5 pliegues + prueba, sin municipios ni provincias repetidos.
- Errores claros: falta un predictor, predictor no numérico, entrada sin nombres de columna.
- Preprocesado: las medianas y medias del Pipeline son las del entrenamiento, no las de
  todos los datos.
- Una sola clase en el entrenamiento da error; un umbral al que no llega ninguna
  probabilidad da el aviso común y precision = f1 = 0 sin fallar.
- Coeficientes con nombres, sin la columna constante, y estabilidad por pliegue.

Todo el repositorio (`python -m pytest`): **282 superados y 32 omitidos** (los 269 de P09 más
los 13 nuevos).

## 6. Viabilidad por provincia

`python -m src.modelos.viabilidad_olalla` (perfil equilibrado, mismos datos que arriba más las
tablas Silver de red eléctrica, suelo industrial, clima, riesgos, CPD, aeropuertos, espacios
protegidos, proyección de población y agua). Método y fórmulas en
[modelos.md](../modelos.md#viabilidad-por-provincia-del-modelo-de-olalla-issues-56-y-87).

- Municipios: 7.347 con nota, 783 descartados (Red Natura 2000), 2 con datos insuficientes
  (Ceuta y Melilla). Notas de 2,95 a 7,30, mediana 5,11.
- Provincias: 3 verdes, 47 naranjas, 0 rojas, 2 sin nota.
- Comprobaciones: ningún sitio elegido tiene menos de 2 ha (superficie del CPD de referencia);
  todas las provincias con nota tienen un polígono recomendado.
- Correlación de Spearman entre la nota provincial y `parecido_cpd` (regresión logística):
  0,22 (p = 0,12).
- Perfiles (Spearman de la nota municipal con la equilibrada): energía verde 0,87,
  refrigeración 0,83, bajo riesgo 0,91, conectividad 0,55. El nº 1 cambia con el perfil, así
  que el resultado depende de los pesos elegidos.

| # | Provincia | Nota | Color | Municipio | Sitio recomendado | ha |
|---|---|---|---|---|---|---|
| 1 | Toledo | 7,3 | 🟢 verde | Illescas | polígono industrial 45_344 (Illescas), coordenadas 40.11198, -3.85957 | 79,5 |
| 2 | Madrid | 7,3 | 🟢 verde | Leganés | polígono industrial 28_290 (Leganés), coordenadas 40.30754, -3.80179 | 37,1 |
| 3 | Guadalajara | 7,2 | 🟢 verde | Guadalajara | polígono industrial 19_70 (sin nombre), coordenadas 40.66702, -3.15369 | 10,4 |
| 4 | Coruña, A | 6,8 | 🟠 naranja | Santiago de Compostela | polígono industrial 15_139 (sin nombre), coordenadas 42.90783, -8.50142 | 398,2 |
| 5 | Pontevedra | 6,8 | 🟠 naranja | Vigo | polígono industrial 36_144 (sin nombre), coordenadas 42.26019, -8.68444 | 25,5 |
| 6 | Burgos | 6,7 | 🟠 naranja | Burgos | polígono industrial 9_166 (Villayuda o la Ventilla), coordenadas 42.35383, -3.64985 | 340,1 |
| 7 | Ourense | 6,6 | 🟠 naranja | San Cibrao das Viñas | polígono industrial 32_70 (Polígono Industrial de San Cibrao das Viñas "David Ferrer Garrido"), coordenadas 42.29172, -7.81187 | 333,8 |
| 8 | León | 6,6 | 🟠 naranja | Cubillos del Sil | polígono industrial 24_145 (Cubillos del Sil), coordenadas 42.61262, -6.57164 | 7,4 |
| 9 | Gipuzkoa | 6,5 | 🟠 naranja | Bergara | polígono industrial 20_252 (Osintxu), coordenadas 43.15282, -2.40997 | 3,1 |
| 10 | Navarra | 6,5 | 🟠 naranja | Viana | polígono industrial 31_202 (Poligono Industrial la Peña), coordenadas 42.47133, -2.32579 | 20,7 |
| 11 | Barcelona | 6,4 | 🟠 naranja | Vilanova del Camí | polígono industrial 8_509 (Vilanova del Camí), coordenadas 41.56806, 1.65346 | 41,8 |
| 12 | Lugo | 6,4 | 🟠 naranja | Lugo | polígono industrial 27_133 (sin nombre), coordenadas 43.06409, -7.53952 | 2,7 |
| 13 | Valladolid | 6,4 | 🟠 naranja | Valladolid | polígono industrial 47_199 (Valladolid), coordenadas 41.60553, -4.70948 | 429,0 |
| 14 | Málaga | 6,4 | 🟠 naranja | Alhaurín de la Torre | polígono industrial 29_135 (Pol. Ind. La Moraga), coordenadas 36.67305, -4.57806 | 11,5 |
| 15 | Rioja, La | 6,3 | 🟠 naranja | Logroño | polígono industrial 26_124 (Logroño), coordenadas 42.45525, -2.40381 | 160,7 |
| 16 | Asturias | 6,3 | 🟠 naranja | Siero | polígono industrial 33_202 (Colloto/Cualloto), coordenadas 43.38483, -5.75659 | 253,4 |
| 17 | Soria | 6,3 | 🟠 naranja | Soria | polígono industrial 42_57 (Soria), coordenadas 41.77197, -2.46235 | 11,9 |
| 18 | Sevilla | 6,2 | 🟠 naranja | Alcalá de Guadaíra | polígono industrial 41_201 (sin nombre), coordenadas 37.24567, -5.84317 | 14,1 |
| 19 | Zaragoza | 6,2 | 🟠 naranja | La Muela | polígono industrial 50_62 (La Muela), coordenadas 41.58887, -1.10592 | 4,4 |
| 20 | Salamanca | 6,2 | 🟠 naranja | Ciudad Rodrigo | polígono industrial 37_6 (Ciudad Rodrigo), coordenadas 40.61016, -6.52852 | 37,5 |
| 21 | Cantabria | 6,1 | 🟠 naranja | Castro-Urdiales | polígono industrial 39_24 (Ontón), coordenadas 43.35600, -3.17217 | 15,6 |
| 22 | Bizkaia | 6,1 | 🟠 naranja | Basauri | polígono industrial 48_37 (Elkartegi industrialdea / Polígono industrial Elkartegi), coordenadas 43.24258, -2.88000 | 13,4 |
| 23 | Segovia | 6,1 | 🟠 naranja | Ayllón | polígono industrial 40_79 (Ayllón), coordenadas 41.41466, -3.39061 | 44,8 |
| 24 | Palencia | 6,1 | 🟠 naranja | Palencia | polígono industrial 34_105 (sin nombre), coordenadas 42.03393, -4.52351 | 19,7 |
| 25 | Tarragona | 6,0 | 🟠 naranja | L'Arboç | polígono industrial 43_95 (Polígon Industrial El Foix), coordenadas 41.28227, 1.62244 | 43,2 |
| 26 | Araba/Álava | 6,0 | 🟠 naranja | Vitoria-Gasteiz | polígono industrial 1_102 (Betoño), coordenadas 42.86633, -2.65693 | 380,9 |
| 27 | Valencia/València | 6,0 | 🟠 naranja | Paterna | polígono industrial 46_233 (Paterna), coordenadas 39.50621, -0.45816 | 2,0 |
| 28 | Huesca | 6,0 | 🟠 naranja | Huesca | polígono industrial 22_138 (sin nombre), coordenadas 42.23339, -0.40806 | 2,2 |
| 29 | Ciudad Real | 6,0 | 🟠 naranja | Manzanares | polígono industrial 13_101 (sin nombre), coordenadas 39.01469, -3.36396 | 195,3 |
| 30 | Zamora | 5,9 | 🟠 naranja | Bermillo de Sayago | polígono industrial 49_68 (sin nombre), coordenadas 41.41343, -6.14551 | 93,5 |
| 31 | Ávila | 5,8 | 🟠 naranja | Arévalo | polígono industrial 5_23 (Arévalo), coordenadas 41.07563, -4.73181 | 139,7 |
| 32 | Murcia | 5,7 | 🟠 naranja | Alcantarilla | polígono industrial 30_667 (Alcantarilla), coordenadas 37.95723, -1.20261 | 144,1 |
| 33 | Cádiz | 5,7 | 🟠 naranja | San José del Valle | polígono industrial 11_166 (sin nombre), coordenadas 36.66179, -5.84096 | 480,3 |
| 34 | Córdoba | 5,7 | 🟠 naranja | Lucena | polígono industrial 14_93 (sin nombre), coordenadas 37.43944, -4.46670 | 2,5 |
| 35 | Cuenca | 5,6 | 🟠 naranja | Tarancón | polígono industrial 16_68 (sin nombre), coordenadas 39.99474, -3.05699 | 22,3 |
| 36 | Girona | 5,5 | 🟠 naranja | Riells i Viabrea | polígono industrial 17_56 (sin nombre), coordenadas 41.72331, 2.55955 | 20,4 |
| 37 | Teruel | 5,5 | 🟠 naranja | Andorra | polígono industrial 44_59 (Andorra), coordenadas 40.98697, -0.44928 | 85,5 |
| 38 | Albacete | 5,5 | 🟠 naranja | Villarrobledo | polígono industrial 2_195 (sin nombre), coordenadas 39.22137, -2.68269 | 8,5 |
| 39 | Granada | 5,5 | 🟠 naranja | Pinos Puente | polígono industrial 18_112 (sin nombre), coordenadas 37.24212, -3.73620 | 18,1 |
| 40 | Huelva | 5,4 | 🟠 naranja | Escacena del Campo | polígono industrial 21_34 (sin nombre), coordenadas 37.39486, -6.39371 | 8,3 |
| 41 | Almería | 5,4 | 🟠 naranja | Macael | polígono industrial 4_242 (sin nombre), coordenadas 37.31060, -2.28812 | 94,5 |
| 42 | Alicante/Alacant | 5,4 | 🟠 naranja | Alacant/Alicante | polígono industrial 3_317 (Polígono Industrial Les Talaies), coordenadas 38.34034, -0.56838 | 117,0 |
| 43 | Palmas, Las | 5,2 | 🟠 naranja | Telde | polígono industrial CN_64 (Valle de Jinámar), coordenadas 28.02412, -15.42180 | 45,2 |
| 44 | Santa Cruz de Tenerife | 5,2 | 🟠 naranja | Granadilla de Abona | polígono industrial CN_118 (Polígono Industrial de Granadilla), coordenadas 28.07907, -16.51192 | 613,0 |
| 45 | Balears, Illes | 5,2 | 🟠 naranja | Palma | polígono industrial 7_61 (Son Ferriol), coordenadas 39.58013, 2.71442 | 3,2 |
| 46 | Cáceres | 5,2 | 🟠 naranja | Majadas | polígono industrial 10_17 (sin nombre), coordenadas 39.93884, -5.74992 | 2,3 |
| 47 | Badajoz | 5,1 | 🟠 naranja | Usagre | polígono industrial 6_45 (sin nombre), coordenadas 38.43384, -6.20837 | 179,4 |
| 48 | Castellón/Castelló | 5,1 | 🟠 naranja | la Vall d'Uixó | polígono industrial 12_35 (sin nombre), coordenadas 39.78144, -0.27031 | 3,2 |
| 49 | Lleida | 5,1 | 🟠 naranja | Les Borges Blanques | polígono industrial 25_235 (sin nombre), coordenadas 41.52572, 0.89016 | 3,9 |
| 50 | Jaén | 5,1 | 🟠 naranja | Jaén | polígono industrial 23_208 (sin nombre), coordenadas 37.79804, -3.79765 | 27,3 |
| 51 | Ceuta | — | ⚪ sin nota | — | — | — |
| 52 | Melilla | — | ⚪ sin nota | — | — | — |

Ceuta y Melilla: sin datos de red eléctrica de REE (sistemas aislados), por eso no tienen nota.
La explicación de cada provincia, sus coordenadas y el enlace a Google Maps están en
`data/gold/viabilidad_olalla_provincias.csv`.

### Tests de la viabilidad

`python -m pytest tests/test_viabilidad_olalla.py`: **38 superados**. Cubren el ejemplo de 3
municipios calculado a mano, que los aportes suman la nota, pesos incorrectos con error claro,
winsorización, log1p, indicadores constantes, criterios sin datos, datos insuficientes, filtro
de Red Natura, datos estimados, que el orden de las filas no cambia nada, semáforo y leyenda,
distancia del haversine, elección del polígono (más cercano al nudo, mínimo 2 ha, sin nudo o
sin polígonos), preferencia por municipios con suelo industrial, explicación y enlace al mapa,
provincia en gris y los perfiles de `config.yaml`.

Todo el repositorio (`python -m pytest`): **320 superados y 32 omitidos**.

## Conclusión

El modelo se evalúa con la estrategia común de la #58 y supera claramente al azar, pero no
mejora de forma fiable a la línea base de población (mejor en validación, peor en prueba).
Sus coeficientes muestran que aprende sobre todo el tamaño del municipio (demanda eléctrica
y población). Queda como candidato para la comparación final; para mejorarlo harían falta
predictores que no dependan del tamaño.
