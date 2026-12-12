# Cuadro de mandos

El cuadro de mandos es la aplicación web de InfraScope: enseña en un mapa de España **dónde
conviene construir un centro de datos (CPD)** según lo que quiera el usuario (cuánto invierte,
en cuántos años quiere recuperar la inversión, cómo lo enfría y qué le importa más). Está hecho con Streamlit y el mapa con
pydeck. Llegó con la PR #81 (issue #37) y lo completan las issues #38 (comparador, previsiones y
datos y modelos), #63 (mapa y controles del escenario), #64 (vistas de ranking, comparación y
modelos) y #79 (conectar los modelos).

La app **no limpia ni calcula datos de origen**: lee unas tablas ya preparadas a partir de la
capa Gold del Data Lake (ver [data_lake.md](data_lake.md)) y solo aplica lo que elige el usuario.

## Cómo se arranca

Sigue el [arranque integrado](api-local.md) para instalar el paquete
versionado y abrir la aplicación en `http://127.0.0.1:8504/`.
Si faltan datos, el comprobador identifica los recursos ausentes.
La regeneración con `src.cuadro_mandos.preparar_datos` se reserva al desarrollo.

## De dónde salen los datos

`src/cuadro_mandos/preparar_datos.py` lee `data/gold/tabla_integrada.parquet` y otras tablas del
lago (aeropuertos, CPD existentes, espacios protegidos, socioeconomía, proyección de población,
suministro de agua, clima y riesgos), y los contornos oficiales del IGN que ya están en
`data/raw/municipios/lineas_limite_gml.zip`. Escribe en `data/gold/cuadro_mandos/` (no se sube a
GitHub):

| Archivo | Qué contiene |
|---|---|
| `municipios_puntuacion.parquet` | Una fila por municipio (8.132): código INE, provincia, comunidad, coordenadas, nota de cada dimensión (0-100), si es apto y por qué no, qué datos son estimados e indicadores de la ficha. |
| `provincias.geojson` | Contorno simplificado (unos 400 m) de las 52 provincias. `feature.id` es el código de provincia (`"01"` … `"52"`). |
| `municipios_geometria.parquet` | Contorno simplificado (unos 100 m) de cada municipio, para dibujar una provincia por dentro. |
| `metadatos.json` | Fecha de generación, qué indicadores forman cada dimensión y avisos sobre los datos. |
| `cpd_existentes.parquet`, `aeropuertos.parquet` | Copias para capas del mapa; la versión actual no las dibuja. |

La app lee estos archivos solo a través de `src/cuadro_mandos/contrato.py`.

Las coordenadas de cada municipio son las de Wikidata (`src/municipios.py`), redondeadas a 4
decimales: son un **punto de referencia del municipio** (normalmente su núcleo principal), no
una parcela concreta. La app las enseña con esos mismos 4 decimales y lo dice debajo («Punto de
referencia del municipio, no una parcela concreta»).

## Cómo se calcula la nota (vista previa)

La nota actual es **provisional**: la definitiva llega con el índice de viabilidad (#56).

1. **Indicadores.** Cada indicador se convierte en un percentil de 0 a 100 entre los 8.132
   municipios (en los que «más es peor», al revés).
2. **Dimensiones.** La nota de una dimensión es la media de sus indicadores. Si a un municipio le
   faltan todos los indicadores de una dimensión, esa dimensión vale 5 (ni a favor ni en contra) y
   la ficha lo avisa. Pasa con la energía de Ceuta y Melilla, que no tienen datos de REE.

   | Dimensión | Indicadores |
   |---|---|
   | Energía | % renovable y % de autoabastecimiento (por comunidad autónoma, REE) |
   | Agua | Coste del agua (€/m³) y pérdidas reales de la red |
   | Clima | Temperatura media y días de más de 30 °C |
   | Conectividad | CPD y redes a menos de 50 km |
   | Suelo y riesgos | Índice de riesgo y superficie |
   | Transporte | Accesibilidad a aeropuertos |
   | Socioeconomía | Población y crecimiento previsto a 10 años |
   | Medio ambiente | Distancia a espacios protegidos |

3. **Prioridad.** La nota del municipio es la media de las dimensiones con los pesos de la
   prioridad elegida. «Equilibrada» usa los pesos del proyecto (`pesos_score` en
   `config/config.yaml`):

   | Dimensión | Equilibrada | Renovable | Conectividad | Agua y clima | Bajo riesgo |
   |---|---|---|---|---|---|
   | Energía | 0,25 | 0,40 | 0,15 | 0,15 | 0,15 |
   | Agua | 0,15 | 0,10 | 0,05 | 0,30 | 0,15 |
   | Clima | 0,15 | 0,15 | 0,05 | 0,30 | 0,10 |
   | Conectividad | 0,15 | 0,10 | 0,40 | 0,10 | 0,10 |
   | Suelo y riesgos | 0,10 | 0,05 | 0,05 | 0,05 | 0,35 |
   | Transporte | 0,05 | 0,05 | 0,15 | 0 | 0 |
   | Socioeconomía | 0,10 | 0,05 | 0,15 | 0,05 | 0,05 |
   | Medio ambiente | 0,05 | 0,10 | 0 | 0,05 | 0,10 |

4. **Escala.** El resultado se reescala para que el peor municipio de España saque 0 y el mejor
   10, y se redondea a 2 decimales.

**Municipios descartados.** Si el punto de referencia del municipio cae dentro de un espacio
Red Natura 2000, el municipio no es apto (783 de 8.132): se dibuja rayado («Protegido») y nunca se
recomienda.

**Datos estimados.** El clima y el índice de riesgo solo existen para 29 municipios: los demás
toman el valor del municipio con dato más cercano. La ficha lo avisa («dato estimado a partir de
…»). La energía es un dato por comunidad autónoma y el precio de la luz es el mismo en toda España.

### Nota de cada provincia

El CPD se construye en un solo sitio, así que **la nota de una provincia es la de su mejor
municipio apto**, y ese municipio es su punto recomendado. Hacer la media penalizaría a las
provincias grandes, que tienen muchos municipios poco adecuados aunque tengan sitios muy buenos.

**Empates.** La nota va redondeada a 2 decimales y a veces dos municipios empatan. Entonces gana el
de código INE más bajo, y entre provincias con la misma nota va antes la de código más bajo
(`contrato.ordenar_por_nota`). Así la recomendación es siempre la misma, lleguen los datos en el
orden que lleguen.

### Colores

La leyenda «Municipios» de la vista de provincia cuenta los municipios por tramo de nota (muy recomendable, con reservas y
poco recomendable) y separa los que no tienen nota: **Protegido** (centro dentro de Red Natura 2000, o sin motivo) y, solo si hay
alguno, **No cumple el CPD** (cualquier otro motivo de descarte); ambos se pintan rayados y cada entrada tiene una ayuda con su
significado. Añade los 3 mejores sitios y los pueblos. Las cuentas suman todos los municipios de la provincia.

Los tramos son los de la issue #37: **de 67 a 100** muy recomendable, **de 44 a 67** con reservas y
**menos de 44** poco recomendable. En lugar de verde, naranja y rojo se usa ámbar, turquesa y lila,
con un degradado dentro de cada tramo (cuanto mejor la nota, más fuerte el color) y el n.º 1 de
España en el ámbar más intenso. Los colores son los mismos en modo claro y oscuro. La columna
`semaforo` del CSV conserva los nombres de los tramos (`VERDE`, `NARANJA`, `ROJO`).

## Qué se ve

### Barra superior

- **Mapa / Ranking**: cambia de pantalla.
- **Tu proyecto**: abre un asistente de cuatro pasos y un resumen:
  1. Inversión: de 5 a 1.000 M€ (por defecto, 20 M€).
  2. Años de funcionamiento: de 5 a 30 (por defecto, 10).
  3. Refrigeración: aire, evaporativa (por defecto), adiabática o inmersión, con lo que gasta
     cada una de luz y de agua.
  4. Prioridad: equilibrada (por defecto), renovable, conectividad, agua y clima o bajo riesgo,
     con los tres criterios que más pesan.

  El resumen enseña el mejor sitio con lo elegido y permite volver a cualquier paso o
  restablecer los valores de partida. En la barra solo quedan la inversión y el plazo de recuperación.
- **Círculo de perfil**: cuántos modelos del proyecto están conectados y la **apariencia** (oscuro
  o claro). La app usa siempre los modelos (modo Real): la vista previa ya no se puede elegir (#91).

### Mapa de España

Las 52 provincias con su nombre y su nota; Canarias va en un recuadro abajo a la derecha (solo
en el dibujo: las coordenadas que se enseñan son siempre las reales). A la izquierda, una tarjeta
con el **mejor sitio de España**, **cómo leer el mapa** (cuántas provincias hay en cada tramo) y
las **10 mejores provincias**. Al pulsar una provincia, en el mapa o en la lista, se abre.

### Provincia

La cámara vuela a la provincia y se ven sus municipios con el color de su nota, los tres mejores
sitios numerados, los municipios protegidos rayados y los pueblos más grandes. A la derecha, la
ficha del municipio recomendado (o del que se pulse en el mapa):

- puesto de la provincia y del municipio en España;
- coordenadas del punto de referencia (un clic las selecciona para copiarlas) y botón para
  abrirlas en Google Maps;
- avisos: por qué no es apto, qué dimensiones no tienen datos y qué datos son estimados;
- **por qué saca esta nota**: lo que aporta cada dimensión con los pesos elegidos;
- **tu centro de datos aquí**: potencia, coste de la luz y el agua durante la vida útil del CPD y al año, y
  empleo directo;
- **cuánto pesa sobre el municipio**, **red eléctrica y agua**, **entorno** y **demanda de luz** de
  su comunidad (ver abajo);
- los tres mejores sitios de la provincia.

#### Las preguntas del enunciado, en la ficha

El enunciado pide que el simulador responda a unas preguntas. La ficha no las escribe, pero cada
bloque contesta a una (`modelos_reales.ficha_del_municipio` y `tarjetas._tu_cpd`):

| Pregunta del enunciado | Bloque de la ficha | De dónde sale |
|---|---|---|
| ¿Qué impacto tendría el CPD sobre el consumo de energía y agua del municipio? | Cuánto pesa sobre el municipio | balance del simulador ÷ `demanda_mwh_estimada`; agua ÷ (`suministro_total_l_hab_dia` × población × 365) |
| ¿Hay capacidad en la red eléctrica? | Red eléctrica y agua | MW de TI × PUE frente a los MW libres del nudo de REE con capacidad más cercano (`red_electrica_municipios`) |
| ¿Hay agua suficiente y a qué precio? | Red eléctrica y agua | coste del m³ y pérdidas de la red (`agua_suministro_municipios`) |
| ¿Cuánto costaría operar? | Tu centro de datos aquí | coste de luz y agua durante la vida útil del CPD, en total y al año |
| ¿Cuánta agua necesita para refrigerarse? | Tu centro de datos aquí | agua del balance del simulador (WUE de la refrigeración elegida), en m³ al año y al día, comparada con lo que gastan los habitantes del municipio y con la refrigeración que menos agua usa |
| ¿Qué impacto ambiental tendría? | Entorno | % renovable de la comunidad, CO₂ de la luz comprada (factor de emisión del simulador), riesgo ambiental y espacio protegido más cercano |
| ¿Cómo evolucionará la demanda? | Demanda de luz en la comunidad | previsión anual del modelo elegido en `data/gold/previsiones.parquet`; tramo continuo = comprobado con datos reales, discontinuo = extrapolado |
| ¿Es rentable? | Tu centro de datos aquí (VAN, TIR, recuperación) | `modelos_reales.economia`: fórmulas de `src/simulador.py` con la luz y el agua al precio del municipio y las demás hipótesis de la sección `finanzas`. Se calculan sobre toda la vida útil del CPD (`vida_util_anios` de `config/config.yaml`); el plazo que elige el usuario no cambia ningún cálculo, solo es su objetivo: la ficha dice si los años de recuperación quedan dentro o fuera de él. Sale «pendiente» mientras falte alguna hipótesis |
| ¿Se parece a donde ya hay CPD? | Tu centro de datos aquí (similitud con CPD reales) | `modelos_reales.probabilidad_cpd`: percentil (0-100 %) de la regresión logística de `parecido_cpd` (`src/modelos/viabilidad_olalla.py`, #87). Solo en modo Real |

Cada bloque lleva debajo del título una línea que dice **qué mide** y, al final, una frase con una
bombilla que explica **qué significa** el dato en lenguaje llano (`modelos_reales.explicaciones`). Para
el peso sobre el municipio se usan unos umbrales orientativos (`PESO_POCO` = 10 % y `PESO_MUCHO` = 50 %):
son un **supuesto** para leer la cifra, no salen de ninguna norma.

Lo que todavía no sale, mientras falten las hipótesis de `finanzas`, es la rentabilidad. Si falta un archivo del lago,
su bloque dice «sin datos» en vez de inventarse la cifra.

#### Embalses de su cuenca (#93)

Sección plegable (cerrada al abrir la ficha) con el llenado de los embalses de la cuenca hidrográfica del
municipio: % de llenado, hm³ de reserva sobre hm³ de capacidad, fecha del dato y comparación con la media de
esa misma semana en los años anteriores (`modelos_reales.embalses_de_cuenca`). Sin cuenca o sin datos de
embalses dice «Sin datos de embalses para este municipio» y no se inventa ninguna cifra.

- **Qué cuenca tiene cada municipio**: `src/cuencas_municipios.py` cruza los contornos de
  `data/gold/cuadro_mandos/municipios_geometria.parquet` con la capa oficial «Demarcaciones hidrográficas»
  (ámbito terrestre) y asigna a cada municipio la demarcación con la que **más área comparte** (ambos
  reproyectados a EPSG:25830). Salida: `data/processed/cuencas_municipios.csv` (`codigo_ine`, `cod_demarcacion`,
  `demarcacion`, `cuenca`, `porcentaje_solape`). Para generar esta tabla o ejecutar sus pruebas,
  instala GeoPandas con `python -m pip install geopandas` en el entorno de preparación
  y ejecuta `src/cuencas_municipios.py` (todavía no es un paso de `python run_pipeline.py`). El dashboard puede leer el CSV ya generado
  con las dependencias de `requirements.txt`.
- **Fuente**: © Ministerio para la Transición Ecológica y el Reto Demográfico, licencia CC BY 4.0. La descarga
  (https://gis.miteco.gob.es/descargas/app/DescargaFichero?f=demarcaciones_a_terrestres.zip) pide pasar un
  captcha, así que hay que hacerla a mano y extraer el ZIP en `data/raw/agua/demarcaciones_hidrograficas/`
  (`data/` no se sube a Git).
- **Nombres**: la demarcación de la capa se enlaza con la cuenca de `cuencas_semanal.csv` con el diccionario
  `CUENCA_DE_DEMARCACION` (por ejemplo `JUCAR` → «Júcar», `CUENCAS MEDITERRANEAS ANDALUZAS` → «Cuenca Mediterránea Andaluza»).
- **Sin datos de embalses**: Canarias, Baleares, Ceuta y Melilla (157 municipios) quedan con la cuenca vacía.
  La cuenca «Cuencas Internas del País Vasco» de los datos de embalses no se usa: la capa oficial no la trae como
  demarcación y sus municipios caen en «Cantábrico Oriental».
- **Lo habitual en esa semana**: `cuencas_semanal.csv` solo guarda las últimas semanas, así que la media de la misma
  semana de años anteriores se calcula con la serie completa `data/raw/agua/embalses_semanal_2016_2026.csv`
  (con las funciones de `src/agua.py`). Si falta, la comparación se omite.
- **Límite**: el municipio se asigna a una sola demarcación aunque cruce una frontera entre cuencas
  (`porcentaje_solape` dice qué parte de su superficie cae dentro).
- Tests: `tests/test_cuencas_municipios.py` (datos sintéticos y casos conocidos: Madrid, Toledo e Illescas → Tajo,
  Sevilla → Guadalquivir, Zaragoza → Ebro, Barcelona → Cuencas Internas de Cataluña; los reales se saltan si falta el CSV).

### Ranking

Las 52 provincias de mejor a peor, con su nota, su mejor municipio, su punto de referencia y el coste
de luz y agua (en modo Real con el simulador económico, también el VAN y los años de recuperación; el
CSV lleva además la TIR). Se pueden filtrar por comunidad autónoma, descargar en CSV y pulsar una fila para
verla en el mapa. El mapa y el ranking usan la **misma tabla** (`datos.provincias(proyecto)`), así
que siempre enseñan el mismo escenario.

## Costes estimados

Mientras no esté el modelo de consumos (#61), la app hace una estimación sencilla
(`contrato.estimar_costes`):

- **Potencia** = inversión ÷ 9 M€/MW (`contrato.MEUR_POR_MW`). SUPUESTO a partir de KPMG (2026): construir y
  equipar 1 MW de un CPD de alquiler en España cuesta unos 6,7 + 3,5 M$ (≈ 8,8 M€), sin servidores. No se usan
  los 15 M€/MW del CPD de referencia (450 M€ / 30 MW) porque incluyen los servidores, y los ingresos del
  simulador económico son solo el alquiler de la potencia.
- **Luz al año** = potencia × 0,7 (uso medio) × 8.760 h × PUE.
- **Agua al año** = potencia × 0,7 × 8.760 h × WUE.
- **Coste** = consumo × precio del municipio × vida útil del CPD (años).

| Refrigeración | PUE | WUE (litros por kWh TI) |
|---|---|---|
| Aire | 1,50 | 0,20 |
| Evaporativa | 1,35 | 1,20 |
| Adiabática | 1,25 | 0,50 |
| Inmersión | 1,10 | 0,05 |

Son valores orientativos. El coste total, el VAN, la TIR y los años para recuperar la inversión
llegan con el simulador económico (#62).

## Vista previa y modo Real

- **Real** (siempre, desde #91): lo que den los modelos del proyecto. Se conectan en
  `src/cuadro_mandos/modelos_reales.py`, una función por modelo:

  | Modelo | Issue | Función | ¿Hace falta para el mapa? | Estado |
  |---|---|---|---|---|
  | Índice de viabilidad | #56 | `nota_viabilidad` | Sí | **Conectado**: media de los 7 modelos por factor (`modelos_reales.nota_viabilidad`, notas de `data/gold/notas_factores.csv`); los descartes, los motivos y el suelo industrial siguen saliendo de `src/modelos/viabilidad_olalla.py` |
  | Energía, agua e impacto del CPD | #61 | `consumos` | Sí | **Conectado**: `calcular_balance` de `src/simulador.py` |
  | Clasificador con los CPD existentes | #59 | `probabilidad_cpd` | No | **Conectado**: `parecido_cpd` de `src/modelos/viabilidad_olalla.py` (regresión logística de #87) |
  | Simulador económico | #62 | `economia` | No | **Enchufado**: cuenta como conectado cuando la sección `finanzas` de `config.yaml` no tiene ningún `null` |
  | Previsiones a 10 años | #60 | `previsiones` | No | Pendiente |

Mientras una función lleve el decorador `@pendiente`, la app sabe que ese modelo falta. Si falta
uno necesario, el modo Real enseña España en gris, sin notas, con la lista de modelos y su
issue: **no se inventa ningún dato**. La **vista previa** (nota del modelo de Olalla con costes
provisionales, `Fuente.PREVIA`) ya no se puede elegir en la app; el código se queda porque lo usan los
tests que comparan las dos vistas.

Para conectar un modelo hay que quitar `@pendiente` de su función y devolver lo que dice su
docstring. Cuando estén los dos necesarios, el mapa, las fichas y el ranking salen con los datos
reales sin tocar nada más. El test
`test_al_conectar_los_modelos_el_modo_real_da_las_mismas_tablas` comprueba ese contrato.

### Nota del modo Real: los 7 modelos por factor

En el modo Real (el que usa la app) la nota de 0 a 100 sale de `modelos_reales.nota_viabilidad`: es la **media ponderada de las
notas de los 7 modelos por factor** (issue #115: energía, agua, clima, telecomunicaciones, suelo y riesgos, transporte y
socioeconómico), que se leen de `data/gold/notas_factores.csv` (columnas `nota_<factor>`, generadas por
`python run_pipeline.py --solo modelos_por_factor`; ver `docs/modelos.md`). Los pesos son los del usuario (los mismos de
`nota_del_modelo`). Para cada municipio solo cuentan los factores que tienen nota y sus pesos se renormalizan entre ellos. La dimensión
**medio ambiente** no tiene modelo por factor y no entra en la media: la ficha conserva la del modelo de Olalla. Del modelo de
Olalla (`src/modelos/viabilidad_olalla.py`) se mantienen el estado, el motivo y el suelo industrial: un municipio descartado
(espacio protegido) o sin datos por ese modelo sigue sin nota. El ranking de provincias y el punto recomendado siguen la regla de
abajo (mejor nota con suelo industrial), con esta nota.

Necesita `data/gold/notas_factores.csv`; si falta, `python iniciar.py` lo dice y remite a `python run_pipeline.py`. El Top 3 de
sitios de España con esta misma nota lo imprimen `python run_pipeline.py` (al terminar), `python iniciar.py` (antes de abrir la
web) y `python run_pipeline.py --ranking` (`src/top_sitios.py`, que reutiliza `modelos_reales.municipios` y `ranking_provincias`).

El modelo del mejor sitio de 9 factores (`src/modelos/mejor_sitio.py`, con mercado, cobertura digital, paro y el filtro «cabe el CPD
de referencia») es **opcional** (`python run_pipeline.py --mejor-sitio`) y **no alimenta la web**: ni su nota ni el deslizador del paro
ni sus descartes por red o agua salen en el cuadro de mandos. Está descrito en `docs/modelos.md`. Lo que sigue
(descripción de `con_nota_del_modelo`) es la vista previa y los descartes.

### La nota del mapa: el modelo de Olalla

Las **dos vistas** (Vista previa y Real) ponen la nota y el ranking con el modelo de Olalla,
igual que `python run_pipeline.py --solo viabilidad_olalla`. Antes, la vista previa usaba una nota
provisional del prototipo (percentiles, huecos con un 5, pesos de `pesos_score` y el mejor
municipio apto de cada provincia), que daba otro ranking (Burgos el primero). Esa nota ya no
se usa en la app: `contrato.calcular_nota` solo queda para los tests de desempates.

Lo único que cambia entre las dos vistas son los **costes**: provisionales en la vista previa
(`contrato.estimar_costes`) y del simulador en el modo Real (`modelos_reales.consumos`).

Cómo se usa el modelo (`modelos_reales.con_nota_del_modelo` y `modelos_reales.ranking_provincias`):

- **Nota**: `viabilidad_olalla.calcular` (logaritmo, winsorización, escala mín-máx y nota de 0 a
  100). Si se deja la prioridad «Equilibrada», se usan los pesos del modelo (sección
  `viabilidad_olalla.pesos` de `config.yaml`), no `pesos_score`. Los demás perfiles son iguales
  en los dos sitios.
- **Municipios sin nota** («datos insuficientes» o «descartado»): quedan como no aptos, en gris
  y fuera del ranking, con el motivo del modelo en la tarjeta. El mapa necesita un número, así
  que su nota se guarda como 0, pero no es una nota.
- **Dimensiones sin datos**: no cuentan en la nota (su peso se reparte entre las demás). La
  tarjeta lo dice y su barra sale con «—».
- **Provincia**: el municipio recomendado es el de mejor nota **con suelo industrial**; si no hay
  ninguno, el de mejor nota (`modelos_reales.ranking_provincias`, la misma regla que
  `viabilidad_olalla.por_provincia`).
- **Consumos**: la energía y el agua salen de `calcular_balance` (issue #61) con la potencia que
  da la inversión y el PUE y WUE de la refrigeración elegida. El coste usa el precio medio de la
  luz y del agua de cada municipio.

Las dos vistas necesitan los datos del modelo (`data/gold/tabla_integrada.parquet` y las tablas de
`data/silver/` que lee `viabilidad_olalla.cargar_tabla`). La primera vez tarda unos segundos.

Tests: `tests/test_modelos_reales.py`. El último comprueba que la provincia n.º 1 del modo Real es la del municipio con
más nota con las notas por factor, y se salta si faltan los datos. `tests/test_run_pipeline.py` cubre el Top 3.

## Organización del código

| Archivo | Qué hace |
|---|---|
| `src/dashboard.py` | Arranque: añade la raíz del repo a la ruta y llama a `app.main()`. |
| `src/cuadro_mandos/app.py` | Monta la página: barra, mapa, tarjetas o ranking. |
| `src/cuadro_mandos/contrato.py` | Única puerta a los datos: carga con caché, dimensiones, prioridades, refrigeración, nota, nota de las provincias, desglose y costes. |
| `src/cuadro_mandos/datos.py` | Aplica el proyecto del usuario (`Proyecto`, `Fuente`) y prepara las tablas del mapa. |
| `src/cuadro_mandos/modelos_reales.py` | Enganche de los modelos del modo Real. |
| `src/cuadro_mandos/barra.py` | Barra superior, asistente «Tu proyecto» y menú de perfil. |
| `src/cuadro_mandos/mapa.py` | Capas de pydeck y encuadre del mapa (España y cada provincia). |
| `src/cuadro_mandos/tarjetas.py` | Tarjetas sobre el mapa: España, ficha de la provincia, leyenda, modelos pendientes y aviso de que faltan los datos. |
| `src/cuadro_mandos/ranking.py` | Pantalla de ranking con filtro y CSV. |
| `src/cuadro_mandos/componentes.py` | Piezas de HTML reutilizables (filas, métricas, barras). |
| `src/cuadro_mandos/estado.py` | Estado de la sesión: pantalla, provincia y municipio elegidos, clics en el mapa. |
| `src/cuadro_mandos/pantalla.py` | Mide la ventana del navegador para que España quepa entera. |
| `src/cuadro_mandos/estilo.py` | Colores de las notas y CSS de los modos oscuro y claro. |
| `src/cuadro_mandos/preparar_datos.py` | Genera `data/gold/cuadro_mandos/` desde Gold. |
| `.streamlit/config.toml` | Tema base de Streamlit. |

## Pruebas

`tests/test_dashboard.py` tiene 32 pruebas, casi todas con `AppTest` de Streamlit (sin
navegador):
- la app carga sin errores y se abren y cierran provincias;
- la prioridad cambia el orden;
- el ranking y su CSV;
- el asistente «Tu proyecto»;
- el modo Real, con y sin modelos;
- los colores y el encuadre en distintas pantallas;
- los empates, el aviso cuando faltan datos y las coordenadas.

Se saltan solas si no están los datos de `data/gold/cuadro_mandos/`.

```powershell
pytest tests/test_dashboard.py
```

Las comprobaciones de la issue #63, con sus resultados, están en
[evidencias/P14.md](evidencias/P14.md).

## Limitaciones conocidas

- La nota y los costes son provisionales hasta que se conecten los modelos (#56, #61 y #79).
- La pantalla principal no dice que la nota es provisional (solo el menú de perfil y la ficha,
  para los costes), y la app no usa todavía la validación compartida del CPD de `src/cpd.py`. Ver
  [evidencias/P14.md](evidencias/P14.md).
- Quedan por hacer el comparador, las previsiones y la pestaña de datos y modelos (#38 y #64).

## Plazo de recuperación

El control de la barra es **«¿En cuántos años quieres recuperar la inversión?»** (`Proyecto.anios`). No es los años
que funcionará el CPD: ese horizonte es la vida útil de `config/config.yaml` (hoy 20 años). Solo se ofrecen plazos
razonables (`barra._plazos_posibles`): no menos que el payback más corto del simulador entre las refrigeraciones,
redondeado hacia arriba (`modelos_reales.plazo_minimo_anios`; con la config actual, unos 8 años), ni más que la
vida útil. El payback casi no depende de la inversión, porque ingresos y costes crecen con la potencia.

## Componentes del CPD y cálculo económico

En la ficha de cada municipio, el apartado **«Componentes del CPD»** muestra siempre la recomendación de
cantidades (servidores, RAM, almacenamiento y racks) para la potencia elegida, con su precio y coste. En
la barra «Tu proyecto», en el paso del plazo de recuperación, el control **«Precio de los componentes en el
cálculo»** elige si ese coste entra en la inversión del VAN, la TIR, la recuperación y el plazo mínimo que
avisa en rojo:

- **Sin incluir** (por defecto): se calculan con la inversión elegida, como siempre.
- **Incluyendo**: la inversión es la mayor entre la elegida y el coste de los componentes con precio
  (no se suman: los equipos ya estaban dentro de la inversión).

El apartado marca con ✓ la opción activa y compara el VAN, la TIR y la recuperación de las dos. Detalle y
fuentes de los precios: `docs/simulacion.md`, sección «Desglose de componentes del CPD».
