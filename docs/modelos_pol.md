# Clasificador · versión de Pol

> Visión de conjunto de los modelos de Pol y cómo compararlos con los de Olalla: [guia_modelos_pol.md](guia_modelos_pol.md).

`src/modelos_pol.py` aprende **qué municipios se parecen a los que ya tienen un CPD** (issues #58 y #59).
Da a cada municipio una probabilidad de 0 a 1: es un indicio de «aquí ya ha encajado un CPD antes», no
una garantía. La versión del grupo irá en `src/modelos.py`, que ahora está vacío.

```powershell
python -m src.modelos_pol
```

En unos 40 segundos escribe:
- `data/modelos/clasificador_pol.joblib`: el modelo elegido;
- `data/modelos/clasificador_pol.json`: las variables, la semilla, el reparto, la huella de los datos,
  las métricas y la importancia de cada variable;
- `data/gold/probabilidad_cpd_pol.parquet`: la probabilidad de cada municipio.

## #58 · Qué se predice

- **Etiqueta:** 1 si el municipio tiene algún CPD de los 88 que hay en España (PeeringDB + OSM), 0 si no.
  Varios CPD en el mismo municipio cuentan como una sola etiqueta.
- **Cada CPD va al municipio cuyo contorno lo contiene** (IGN), que no siempre es el de su campo
  `ciudad`. Por ejemplo, «Equinix MD6, Madrid» está en Alcobendas y «Equinix BA2, Barcelona», en
  L'Hospitalet:
  - 85 CPD se asignan por el contorno;
  - 2 no tienen coordenadas y van por el nombre de su ciudad (Arganda del Rey y Barcelona);
  - 1 no se puede ubicar («Hereña»: sin coordenadas y sin ningún municipio con ese nombre).
- **El resultado son 51 municipios con CPD de 8.132** (un 0,6 %): muy desequilibrado.
- **Variables:** 22 sobre población, renta, empleo, energía, agua, clima, riesgos, aeropuertos y medio
  ambiente, más dos del **área metropolitana**, calculadas solo con la población y la posición de los
  municipios:
  - `poblacion_50km`: la gente que vive a menos de 50 km;
  - `dist_ciudad_grande_km`: la distancia a la ciudad de más de 100.000 habitantes más cercana.
- **Fuera, porque darían la respuesta:** las que salen de los propios CPD (`n_cpd_*`, `dist_cpd_km`,
  `redes_*`, `cpd_mas_cercano`, `n_hiperescala_*`) y las coordenadas.

**Reparto 60/20/20** al azar pero estratificado, sin municipios repetidos:

| Parte | Municipios | Con CPD | Para qué |
|---|---|---|---|
| Entrenamiento (60 %) | 4.879 | 31 | Juntos (80 %): **validación cruzada en 5 partes** para elegir el modelo y el umbral |
| Validación (20 %) | 1.626 | 10 | (incluido arriba) |
| Prueba (20 %) | 1.627 | 10 | La nota final, sin tocar |

**Validación cruzada:** el 80 % se parte en 5 trozos con la misma proporción de municipios con CPD.
Cada trozo lo predice un modelo entrenado con los otros 4. Así cada municipio se predice una vez sin
haberlo visto, y se elige con los 41 municipios con CPD del 80 %, no con los 10 de una sola validación.
Gana el de mejor PR-AUC, y el umbral es el de mejor F1.

Con menos de 5 positivos, o si una parte se queda con una sola clase, se para con un error claro.

## #59 · Candidatos y resultados

| Candidato | Autor | Qué es |
|---|---|---|
| `referencia` | referencia | Da a todos la proporción de municipios con CPD: lo que sale sin aprender nada |
| `regresion_logistica` | Pol | Logaritmo y escalado, con las clases equilibradas |
| `regresion_logistica_suave` | Pol | Igual, con más regularización (C = 0,1): menos sobreajuste |
| `random_forest` | Pol | 500 árboles, hojas de al menos 2 municipios |
| `random_forest_hojas_5` | Pol | 500 árboles, hojas de al menos 5 y la mitad de las variables en cada corte |
| `gradient_boosting` | Pol | Gradient boosting de histogramas (profundidad 3) |
| `gradient_boosting_lento` | Pol | Profundidad 2, más lento y con más iteraciones |

En todos, los huecos se rellenan con la mediana **de lo que se entrena**: el preprocesado nunca aprende
de lo que luego se predice.

| Candidato | PR-AUC validación (5 partes) | CPD entre sus 10 primeros (validación) | PR-AUC prueba | ROC-AUC prueba | F1 prueba | CPD entre sus 10 primeros (prueba) |
|---|---|---|---|---|---|---|
| referencia | 0,006 | 0 | 0,006 | 0,500 | 0,012 | 0 |
| regresion_logistica | 0,351 | 6 | 0,156 | 0,954 | 0,222 | 2 |
| **regresion_logistica_suave** (elegido) | **0,411** | **8** | 0,165 | **0,957** | 0,118 | 3 |
| random_forest | 0,344 | 5 | 0,152 | 0,915 | 0,182 | 1 |
| random_forest_hojas_5 | 0,338 | 6 | 0,135 | 0,911 | 0,261 | 1 |
| gradient_boosting | 0,287 | 5 | 0,174 | 0,975 | 0,273 | 2 |
| gradient_boosting_lento | 0,359 | 6 | 0,181 | 0,973 | 0,211 | 3 |

- **Elegido: la regresión logística suavizada.** En validación, de sus 10 municipios más probables 8
  tienen CPD de verdad, y de los 50 primeros, 22 (de 41). Al azar saldrían 0.
- **En la prueba:** ROC-AUC de 0,957, frente a 0,920 de la primera versión. 3 de sus 10 primeros tienen
  CPD (de los 10 que hay en la prueba).
- **Los datos del área metropolitana ayudan.** Sin ellos, el PR-AUC de validación del elegido era de
  0,394, y el del gradient boosting lento, de 0,309, frente a 0,359.
- **Probabilidad creíble.** Los candidatos se entrenan con las clases equilibradas, como si la mitad de
  los municipios tuviera CPD, y eso infla la probabilidad. La probabilidad final se devuelve a la
  proporción real (0,6 %) con la corrección de la probabilidad a priori. No cambia el orden ni el PR-AUC.
- **Importancia de las variables** (permutación en validación): población (0,34), densidad (0,23),
  riesgo (0,23), superficie (0,14), accesibilidad aérea (0,12) y crecimiento de la población (0,11).
- **Los que más se parecen sin tener CPD registrado:** Zaragoza (0,98), Vitoria-Gasteiz (0,98), Bilbao
  (0,97), Alicante (0,94), Cartagena (0,93), Girona (0,89), Torrejón de Ardoz (0,85) y Marbella (0,81).

## Lo que se ha probado para acertar más

| Cambio | Efecto |
|---|---|
| Validación cruzada en 5 partes en vez de una sola validación | Se elige con 41 positivos en vez de 10: la elección depende mucho menos de la suerte |
| Dos variables del área metropolitana | El PR-AUC de validación sube en los mejores candidatos |
| Versiones con distintos ajustes de cada modelo | Gana una versión más regularizada |
| Corrección de la probabilidad | Los porcentajes de la app se pueden creer |

**Aviso de honestidad:** la prueba ya se había mirado en la primera versión, así que no es del todo «a
ciegas». Aun así, el modelo se elige solo con la validación cruzada, nunca con la prueba.

## Limitaciones

- **Solo 51 positivos**, y 10 en la prueba: las métricas de prueba cambian mucho con un municipio más o
  menos. La validación cruzada (41 positivos) es más fiable.
- **La etiqueta mide dónde HAY un CPD registrado, no dónde DEBERÍA haberlo.** Las grandes ciudades sin
  CPD en PeeringDB u OSM salen como las más parecidas: son buenas candidatas o huecos de los datos.
- La probabilidad final sale de entrenar el elegido con todos los municipios. Por eso, en los que ya
  tienen CPD, es lo esperado, no una predicción.
- Las diferencias por zona no se pueden medir con 10 positivos en la prueba. Los positivos se
  concentran en Madrid, Barcelona, Valencia y Bilbao.

## Pruebas

`tests/test_modelos_pol.py` tiene 18 pruebas:
- **asignación:** punto dentro del contorno con huecos, asignación por contorno, cercanía y nombre, sin
  ubicación y una sola etiqueta con varios CPD;
- **variables y reparto:** sin fugas, las variables del área metropolitana, 60/20/20 sin repetidos y
  con las dos clases, y diagnóstico con pocos positivos;
- **validación y métricas:** la validación cruzada predice cada municipio una vez, el preprocesado solo
  con lo que se entrena, error si faltan variables, elección por validación, la misma semilla da lo
  mismo, sin positivos previstos no falla, los aciertos entre los primeros y la corrección de la
  probabilidad;
- **datos reales:** los 51 municipios y el entrenamiento completo.

Resultados en [evidencias/P09_pol.md](evidencias/P09_pol.md) y [evidencias/P10_pol.md](evidencias/P10_pol.md).
