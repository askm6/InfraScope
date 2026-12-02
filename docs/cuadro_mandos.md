# Cuadro de mandos

El cuadro de mandos es la aplicación web de InfraScope: enseña en un mapa de España **dónde
conviene construir un centro de datos (CPD)** según lo que quiera el usuario (cuánto invierte,
cuántos años, cómo lo enfría y qué le importa más). Está hecho con Streamlit y el mapa con
pydeck. Llegó con la PR #81 (issue #37) y lo completan las issues #38 (comparador, previsiones y
datos y modelos), #63 (mapa y controles del escenario), #64 (vistas de ranking, comparación y
modelos) y #79 (conectar los modelos).

La app **no limpia ni calcula datos de origen**: lee unas tablas ya preparadas a partir de la
capa Gold del Data Lake (ver [data_lake.md](data_lake.md)) y solo aplica lo que elige el usuario.

## Cómo se arranca

Desde la raíz del repositorio, con el entorno ya preparado (ver el README):

```powershell
python -m src.cuadro_mandos.preparar_datos
streamlit run src/dashboard.py
```

La primera orden solo hace falta una vez, o cuando cambien los datos de Gold: tarda unos 12
segundos. La segunda abre la app en el navegador (por defecto en `http://localhost:8501`). Si se
abre la app sin haber preparado los datos, en vez del mapa sale una tarjeta «Faltan los datos del
mapa» con esa orden y los archivos que no encuentra.

## De dónde salen los datos

`src/cuadro_mandos/preparar_datos.py` lee `data/gold/tabla_integrada.parquet` y otras tablas del
lago (aeropuertos, CPD existentes, espacios protegidos, socioeconomía, proyección de población,
suministro de agua, clima y riesgos), y los contornos oficiales del IGN que ya están en
`data/raw/municipios/lineas_limite_gml.zip`. Escribe en `data/gold/cuadro_mandos/` (no se sube a
GitHub):

| Archivo | Qué contiene |
|---|---|
| `municipios_puntuacion.parquet` | Una fila por municipio (8.132): código INE, provincia, comunidad, coordenadas, nota de cada dimensión (0-10), si es apto y por qué no, qué datos son estimados e indicadores de la ficha. |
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

1. **Indicadores.** Cada indicador se convierte en un percentil de 0 a 10 entre los 8.132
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

Los tramos son los de la issue #37: **de 7 a 10** muy recomendable, **de 5 a 7** con reservas y
**menos de 5** poco recomendable. En lugar de verde, naranja y rojo se usa ámbar, turquesa y lila,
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
  restablecer los valores de partida. En la barra solo quedan la inversión y los años.
- **Círculo de perfil**: los ajustes de **datos** (Vista previa o Real) y de **apariencia** (oscuro
  o claro). En modo Real el círculo lleva un punto ámbar.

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
- **tu centro de datos aquí**: potencia y coste de la luz y el agua en los años elegidos;
- los tres mejores sitios de la provincia.

### Ranking

Las 52 provincias de mejor a peor, con su nota, su mejor municipio, su punto de referencia y el coste
de luz y agua. Se pueden filtrar por comunidad autónoma, descargar en CSV y pulsar una fila para
verla en el mapa. El mapa y el ranking usan la **misma tabla** (`datos.provincias(proyecto)`), así
que siempre enseñan el mismo escenario.

## Costes estimados

Mientras no esté el modelo de consumos (#61), la app hace una estimación sencilla
(`contrato.estimar_costes`):

- **Potencia** = inversión ÷ 15 M€/MW (el CPD de referencia de `config.yaml`: 450 M€ para 30 MW).
- **Luz al año** = potencia × 0,7 (uso medio) × 8.760 h × PUE.
- **Agua al año** = potencia × 0,7 × 8.760 h × WUE.
- **Coste** = consumo × precio del municipio × años.

| Refrigeración | PUE | WUE (litros por kWh TI) |
|---|---|---|
| Aire | 1,50 | 0,20 |
| Evaporativa | 1,35 | 1,20 |
| Adiabática | 1,25 | 0,50 |
| Inmersión | 1,10 | 0,05 |

Son valores orientativos. El coste total, el VAN, la TIR y los años para recuperar la inversión
llegan con el simulador económico (#62).

## Vista previa y modo Real

- **Vista previa** (por defecto): la nota y los costes provisionales de arriba.
- **Real**: lo que den los modelos del proyecto. Se conectan en
  `src/cuadro_mandos/modelos_reales.py`, una función por modelo:

  | Modelo | Issue | Función | ¿Hace falta para el mapa? |
  |---|---|---|---|
  | Índice de viabilidad | #56 | `nota_viabilidad` | Sí |
  | Energía, agua e impacto del CPD | #61 | `consumos` | Sí |
  | Clasificador con los CPD existentes | #59 | `probabilidad_cpd` | No |
  | Simulador económico | #62 | `economia` | No |
  | Previsiones a 10 años | #60 | `previsiones` | No |

Mientras una función lleve el decorador `@pendiente`, la app sabe que ese modelo falta. Si falta
uno necesario, el modo Real enseña España en gris, sin notas, con la lista de modelos y su
issue, y un botón para volver a la vista previa: **no se inventa ningún dato**.

Para conectar un modelo hay que quitar `@pendiente` de su función y devolver lo que dice su
docstring. Cuando estén los dos necesarios, el mapa, las fichas y el ranking salen con los datos
reales sin tocar nada más. El test
`test_al_conectar_los_modelos_el_modo_real_da_las_mismas_tablas` comprueba ese contrato.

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
