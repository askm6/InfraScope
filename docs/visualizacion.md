# Visualización: las vistas del cuadro de mandos

Qué enseña cada vista del cuadro de mandos, con qué reglas y de dónde sale cada número. El manual de uso
(arranque, datos, nota y modo Real) está en [cuadro_mandos.md](cuadro_mandos.md); la verificación de estas
vistas, en [evidencias/P15.md](evidencias/P15.md) (issue #64).

## Reglas comunes

- **Un solo escenario.** Todas las vistas salen de la misma tabla, `datos.municipios(proyecto)`, con lo que se
  ha elegido en «Tu proyecto» (inversión, años, refrigeración y prioridad) y en Ajustes (vista previa o Real).
  El mapa, el ranking, la ficha, la comparación y los CSV enseñan siempre los mismos valores.
- **El escenario, siempre a la vista.** Arriba de cada pantalla hay una tira con lo que se está mirando: de
  dónde salen los datos, la inversión, los años, la refrigeración, la prioridad (y si sus pesos se han tocado
  a mano), la métrica por la que se ordena y los filtros activos.
- **Nada se cambia a escondidas.** Si algo de lo elegido no vale (por ejemplo, todos los pesos a 0), se usa
  otra cosa y la tira lo dice en ámbar. Si falta un modelo o un archivo, la vista dice qué falta y qué orden lo
  crea, en vez de enseñar algo vacío o inventado.
- **Mismas escalas y unidades.** Las notas, de 0 a 10 (las de dimensión también); el dinero, en millones de
  euros (M€); la TIR, en %; la recuperación, en años; las coordenadas, con 4 decimales (punto de referencia
  del municipio, no una parcela).
- **Calidad de los datos.** Cada municipio lleva `datos_suficientes`, `cobertura_pct`,
  `dimensiones_sin_datos` y `datos_estimados` (`contrato.calidad_datos`). Sin ningún dato de una dimensión
  crítica (`dimensiones_criticas` en `config.yaml`: energía, agua y clima) la nota no es fiable: pasa con Ceuta
  y Melilla (sin datos de energía de REE). El clima y el riesgo de casi todos los municipios son del municipio
  con dato más cercano, y se marcan como «estimado».
- **Colores.** La nota usa la paleta del mapa (morado, turquesa y amarillo, en degradado). Para distinguir
  municipios o series en los gráficos se usan colores Okabe-Ito (naranja, azul cielo y rosa), que distinguen
  bien las personas daltónicas y no se confunden con los de la nota. Todo funciona igual en modo oscuro y claro.

## Mapa

España con la nota de cada provincia (la de su mejor municipio apto). Al pulsar una provincia se ven sus
municipios y la ficha del recomendado (o del que se pulse). La ficha del mapa lleva dos botones nuevos:

- **Ficha completa**: abre la ficha completa del municipio (ver abajo).
- **Comparar**: lo lleva a la pantalla Comparar.

## Ranking

Las 52 provincias de la mejor a la peor, con:

| Columna | Qué es |
|---|---|
| # | Puesto (medallas para las 3 primeras) |
| Provincia | Con su comunidad |
| Nota | Barra y cifra de su mejor municipio |
| Mejor sitio | Municipio recomendado y su punto de referencia. ⓘ marca los que tienen algún dato estimado y ⚠ los que no tienen datos suficientes (al pasar el ratón dice cuáles) |
| Última columna | Vista previa: luz y agua en los años del proyecto (M€). Modo Real: VAN (M€), con la TIR y si se recupera la inversión |

- **Ordenar por** (modo Real): nota o rentabilidad (VAN). Con rentabilidad, el mejor sitio de cada provincia es
  el de más VAN.
- **Filtros**: comunidad autónoma y, en modo Real, «Solo con VAN positivo». Si los filtros no dejan ninguna
  provincia, se explica por qué y qué probar; con una sola, la tabla funciona igual.
- **Descargas**: «Ranking» (las provincias que se ven, con los filtros) y «Municipios» (los 8.132 del
  escenario). Ver [Exportación](#exportación).

## Comparar

De dos a tres municipios lado a lado. Se eligen escribiendo su nombre, con «Comparar» desde la ficha del mapa
o con los botones «Añadir rápido» (el mejor sitio de las mejores provincias que aún no están). Al entrar por
primera vez salen los sitios recomendados de las tres mejores provincias.

- **Una columna por municipio**: nota, avisos de calidad, y «Tu centro de datos aquí» (luz y agua, potencia y,
  en modo Real, VAN, TIR, recuperación y parecido con los CPD que ya existen). Botones para abrir su ficha
  completa o quitarlo.
- **Radar** con las 8 dimensiones, siempre de 0 a 10, para ver de un vistazo en qué gana cada uno.
- **Indicadores lado a lado**: nota, costes, rentabilidad, renovables, agua, clima, conectividad, aeropuerto,
  población y cobertura de datos, con su unidad. Lo mejor de cada fila va en color (si no empatan todos).
- **CSV** con los municipios comparados y el escenario.

Con uno solo, avisa de que falta otro; sin ninguno, explica cómo elegirlos.

## Ficha completa

Una ventana con todo lo que se sabe de un municipio en el escenario elegido:

- código INE, provincia, comunidad, puesto en España, nota y su tramo;
- avisos: si no es apto, si sus datos no bastan, qué dimensiones no tienen datos y cuáles son estimadas;
- «Tu centro de datos aquí» y «Por qué saca esta nota» (lo mismo que la ficha del mapa);
- **cada dato, con su fuente**: cada indicador agrupado por dimensión, con su valor y unidad, su fuente y su
  fecha, y la etiqueta «estimado» con el municipio del que sale;
- dónde está: coordenadas, cobertura de datos y el aeropuerto, el CPD y el espacio protegido más cercanos.

Las fuentes y fechas están en `ficha.INDICADORES`:

| Dimensión | Indicadores | Fuente | Fecha |
|---|---|---|---|
| Energía | % renovable, autoabastecimiento, precio de la luz | REE (por comunidad; mercado spot) | 2025 |
| Agua | Coste del agua, pérdidas de la red | INE, suministro y saneamiento del agua | 2024 |
| Clima | Temperatura media, días de más de 30 °C | AEMET, estación más cercana | Último resumen anual |
| Conectividad | CPD a 50 km, redes, CPD más cercano | PeeringDB y OpenStreetMap | 2026 |
| Suelo y riesgos | Índice de riesgo, superficie | IGN (NCSE-02, líneas límite) y MITECO (ARPSI) | NCSE-02 y episodios recientes; 2026 |
| Transporte | Accesibilidad aérea, aeropuerto más cercano | OurAirports | 2026 |
| Socioeconomía | Población, crecimiento a 10 años, renta, paro, trabajo fuera | INE (padrón, proyección, renta, censo) y SEPE | 2023-2026 según el dato |
| Medio ambiente | Puntuación ambiental, distancia y superficie protegida | MITECO, Red Natura 2000 | Diciembre de 2025 |

## Previsiones

Cada serie prevista hasta los años del proyecto: el precio de la luz, la demanda eléctrica (de España y por
comunidad), el % renovable por comunidad, el llenado de los embalses por cuenca y el coste del agua por
comunidad.

- **Gráfico**: lo que pasó (línea continua), lo previsto (discontinua) y un **intervalo aproximado del 95 %**
  (banda): ±1,96 veces el error de la prueba, que se abre con la raíz del tiempo. Supone que el modelo se
  equivocará como en la prueba; no se ha comprobado cuántas veces acierta. Pasado lo que dura la prueba, el
  modelo repite el perfil de su último año (línea de puntos).
- **Error**: el modelo elegido y su error en la prueba (el 20 % más reciente), comparado con repetir el año
  anterior. Si no lo mejora, se dice («Tómala con cuidado»).
- **Límites** de cada serie: la crisis de 2021-2022 en el precio de la luz, los datos rotos de REE por comunidad
  desde julio de 2026, la lluvia y el viento, y los 5 datos del coste del agua (tendencia lineal, sin intervalo).

Lee `previsiones_pol.parquet`, `previsiones_pol_metricas.parquet` y `previsiones_pol_historia.parquet` (los
escribe `python -m src.previsiones_pol`; la historia sola, sin volver a entrenar, con
`python -c "from src import previsiones_pol; previsiones_pol.guardar_historia()"`). Si faltan, lo dice.

## Modelos

Cómo de buenos son los modelos, con datos que no vieron al entrenarse, y cómo leerlo. Cuatro pestañas:

- **Nota de viabilidad**: cómo se reparte la nota en el escenario; si los municipios que ya tienen CPD sacan
  buena nota (separación AUC: 0,5 sería al azar), comparado con la prioridad «Conectividad»; y la correlación de
  Spearman entre las 8 dimensiones. La comprobación con los CPD **no es independiente**: la dimensión
  Conectividad cuenta los CPD que hay a menos de 50 km, así que favorece a los municipios que ya tienen uno, y la
  pantalla lo dice.
- **Clasificador**: los candidatos con su PR-AUC y ROC-AUC de validación, sus aciertos entre los 10 primeros y
  su ROC-AUC en la prueba; el elegido (el de más PR-AUC en la validación) resaltado; el reparto 60/20/20; la
  importancia de las variables por permutación; y cómo leer cada cosa.
- **Previsiones**: para cada tipo de serie, en cuántas el elegido mejora a la referencia en la prueba, el modelo
  más elegido y la mejora mediana.
- **Rentabilidad**: los supuestos económicos de `config.yaml` y, en modo Real, cuántos sitios tienen VAN
  positivo, el VAN, la TIR y la recuperación medianas, y qué los mueve.

La lectura de cada resultado sale de los números: si una comprobación sale floja (por ejemplo, la nota con la
prioridad «Equilibrada» apenas separa los sitios que ya tienen CPD), lo dice así.

## Exportación

Todos los CSV llevan delante una cabecera de líneas que empiezan por `#` y, debajo, la tabla con las mismas filas
y en el mismo orden que la pantalla (`escenario.csv`):

```text
# InfraScope · ranking de provincias (52 filas)
# exportado: 2026-12-04 17:28
# datos: Vista previa (nota y costes provisionales)
# inversion_meur: 20
# anios: 10
# refrigeracion: Evaporativa (PUE 1.35 y 1.2 L de agua por kWh)
# prioridad: Equilibrada (pesos del proyecto)
# pesos: energia=0.250; agua=0.150; ...
# metrica: nota
# filtro_comunidad: Todas las comunidades
# version_datos: data/gold/cuadro_mandos generado el 2026-12-02 (municipios_puntuacion.parquet sha256 fbf808701157)
# version_app: git 0b0fd86 ...
# version_config: config/config.yaml sha256 ...
# version_nota: ...
# unidades:
#   nota: nota de viabilidad (vista previa: de 0 a 10; real: de 1 a 10)
#   ...
posicion,codigo_provincia,provincia,...
```

- En modo Real, las versiones dicen además con qué modelos se calculó: `src/scoring.py`, `src/simulador_pol.py`,
  las previsiones del precio de la luz (hasta qué mes llegan sus datos, la huella del archivo y, si la previsión
  no llega a todos los años del proyecto, que los últimos repiten el último año previsto) y el clasificador
  elegido.
- Los valores estimados siguen marcados: `estimado_clima`, `fuente_clima`, `estimado_suelo_y_riesgos`,
  `fuente_suelo_y_riesgos`, `datos_estimados`, `dimensiones_sin_datos` y `datos_suficientes`.
- Se lee con pandas saltando la cabecera:

  ```python
  import pandas as pd
  tabla = pd.read_csv("infrascope_ranking_provincias_20261204.csv", comment="#")
  ```

| Descarga | Dónde | Filas |
|---|---|---|
| `infrascope_ranking_provincias_<fecha>.csv` | Ranking, botón «Ranking» | Las provincias que se ven (con los filtros) |
| `infrascope_municipios_escenario_<fecha>.csv` | Ranking, botón «Municipios» | Los 8.132 municipios del escenario |
| `infrascope_comparacion_municipios_<fecha>.csv` | Comparar, botón «CSV» | Los municipios comparados |

El CSV de los 8.132 municipios se genera al pulsar el botón (pesa varios MB), no en cada clic de la página.
