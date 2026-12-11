# Proyecto 3 · Sistema de Predicción de Viabilidad de un CPD

> **Nota sobre el alcance:** esta guía todavía cita `python -m pytest` y `pip install`,
> incluye instrucciones de despliegue en Render y enlaza documentación antigua. El archivo
> `src/modelos/modelo_olalla.py` permanece intacto.

Plataforma en Python que puntúa (0–100) la viabilidad de instalar un Centro de
Procesamiento de Datos en cada municipio español y proyecta su sostenibilidad a 10 años.
Usa datos públicos reales: AEMET, REE, Datadis, INE, MITMA, SEPE, PeeringDB, OpenStreetMap,
MITECO (Red Natura 2000), Natural Earth, entre otros.

## Estructura

```
config/
  config.yaml                 parámetros del proyecto (CPD de referencia, etc.)
data/                         no se sube a GitHub (ver "Conseguir los datos")
  raw/                        capa Bronze: datos de origen, una carpeta por fuente
  processed/                  zona de trabajo: CSV que dejan los scripts de limpieza
  silver/                     capa Silver: los datos limpios en Parquet, tipados y validados
  gold/                       capa Gold: tablas finales para modelos y dashboard (Parquet)
docs/                         informes y manuales (ver docs/data_lake.md)
src/
  *_descarga.py               descargan datos de una API a data/raw/
                              (aemet, ree_precios, ree_ccaa_mensual, datadis)
  aemet_limpieza.py, agua.py, energia.py, cobertura.py, ...
                              un script de limpieza por fuente: lee data/raw/
                              y escribe en data/processed/
  municipios_limites.py       superficie de cada municipio con los límites oficiales del IGN
  etl.py                      junta los datasets limpios en una tabla única por municipio
                              (tabla_integrada.csv, que acaba en la capa Gold)
  convertir_parquet.py        pasa los CSV de data/processed/ a Parquet (Silver y Gold)
  lago.py                     capas del Data Lake y leer("dataset") para cargar un Parquet
  territorio.py               códigos INE de provincias y comunidades
  movilidad_laboral.py        porcentaje de ocupados que trabaja fuera del municipio,
                              ver docs/movilidad_laboral.md
  warehouse.py                Data Warehouse en DuckDB con modelo en estrella
                              (data/warehouse.duckdb), ver docs/almacenamiento.md
  dashboard.py                la página del cuadro de mandos (se abre con `python iniciar.py`)
  cuadro_mandos/              el cuadro de mandos: mapa, tarjetas, menú del proyecto, ranking
                              y estilo; preparar_datos.py saca sus datos de la capa Gold y
                              modelos_reales.py es donde se conectan los modelos (issue #79)
  simulador.py                energía, agua, emisiones e impacto local del CPD (issue #61),
                              ver docs/simulacion.md
  red_electrica.py            nudos de la red de transporte de REE, su capacidad de acceso y
                              la distancia de cada municipio al más cercano (issue #71),
                              ver docs/fuentes.md
  validacion_modelos.py       objetivo, división y métricas comunes de los modelos de ML
                              (issue #58), ver docs/modelos.md
  modelos.py                  pendiente (todavía vacío, ver las issues)
  modelos/                    un modelo de ML por miembro del equipo (issue #59)
    modelo_olalla.py          regresión logística de Olalla (issue #87), ver docs/modelos.md
    viabilidad_olalla.py      nota 0-100, color y sitio recomendado por provincia (issues #56 y #87)
tests/                        tests automáticos (python -m pytest)
comprobar_datos.py            comprueba que los datos generados están completos y cuadran
run_pipeline.py               ejecuta descargas, limpiezas, la tabla única y el paso a Parquet
```

## Uso

### 1. Preparar el entorno (solo la primera vez)

La versión de Python probada para el dashboard es 3.13.7.
Ejecuta estos comandos desde la raíz del repositorio en Windows.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

En Linux, crea el entorno con `python3.13 -m venv .venv` y ejecuta
`.venv/bin/python -m pip install -r requirements.txt`. Activa el entorno
antes de seguir los ejemplos de esta guía (`.\.venv\Scripts\Activate.ps1`
en PowerShell o `source .venv/bin/activate` en Linux).

### 2. Conseguir los datos (solo la primera vez)

Los datasets no se suben a GitHub: todo lo que hay dentro de `data/` está en el
`.gitignore`. Por eso, al clonar el repositorio, `data/raw/` y `data/processed/` están vacías.

1. Recupera los datos de origen del historial de Git. El commit `c276ce6` es el último que
   los tenía:

   ```powershell
   git restore --source=c276ce6 data/raw
   ```

   Los archivos se guardan en tu ordenador, pero Git los sigue ignorando y no se vuelven a
   subir. También sirve si al hacer `git pull` se te han borrado los datos.

2. Copia `municipios.csv`, la lista maestra de municipios (`codigo_ine, municipio, provincia,
   latitud, longitud`), en `data/processed/`. No está en el repositorio y ningún script la
   genera, así que pídesela a alguien del equipo. Sin ella el proceso no arranca.

### 3. Ejecutar todo el proceso con una sola orden

Desde la raíz del proyecto:

```powershell
python run_pipeline.py
```

Ejecuta, uno detrás de otro, todos los scripts de limpieza de `src/`. Cada uno lee sus
datos de `data/raw/` y guarda el resultado en `data/processed/`. Después, `etl` junta lo
principal en una tabla única por municipio (`tabla_integrada.csv`) y el último paso,
`convertir_parquet`, lo pasa todo a Parquet en `data/silver/` y `data/gold/` (ver
[docs/data_lake.md](docs/data_lake.md)). Al final aparece un resumen con los scripts que han
ido bien y los que han fallado. Al final de todo se ejecuta el simulador del CPD de
referencia (ver el apartado 7) y los pasos de los **7 modelos por factor** (objetivo «ya tiene
CPD», notas por factor, modelo de Olalla y tablas del cuadro de mandos). Esos pasos se saltan si
sus archivos ya están al día. Al terminar imprime el **Top 3 de sitios de España** para colocar
un CPD, con la nota de los 7 modelos (`src/top_sitios.py`). `python run_pipeline.py` **no abre la
web**: para eso está `python iniciar.py` (apartado del cuadro de mandos).

Para comprobar que los datos generados están completos y cuadran con cifras oficiales
(población, paro, superficie de España):

```powershell
python comprobar_datos.py
```

Otras opciones:

| Orden | Qué hace |
|---|---|
| `python run_pipeline.py --lista` | Muestra todos los scripts que se pueden ejecutar |
| `python run_pipeline.py --solo agua energia` | Ejecuta solo los scripts indicados |
| `python run_pipeline.py --descargar` | Vuelve a descargar los datos de AEMET y REE y después limpia todo |
| `python run_pipeline.py --solo convertir_parquet` | Solo pasa a Parquet los CSV que han cambiado |
| `python run_pipeline.py --sin-descargas` | No usa internet: solo trabaja con lo que ya hay en `data/` y omite los pasos a los que les falten datos |
| `python run_pipeline.py --desde red_mercado` | Ejecuta ese paso y todos los siguientes (los nombres salen de `--lista`) |
| `python run_pipeline.py --forzar` | Rehace también los pasos de los modelos que ya estaban al día |
| `python run_pipeline.py --ranking` | Muestra el Top de sitios con los 7 modelos por factor (`--top 10` para más), sin ejecutar ningún paso |
| `python run_pipeline.py --mejor-sitio` | Añade los pasos del modelo del mejor sitio de 9 factores (`factores_extra`, `clima_altitud`, `nudos_coordenadas`, `red_mercado`, `mejor_sitio` y su estabilidad); por defecto no se ejecutan. Con `--ranking`, imprime el ranking de ese modelo |

Solo los datos de AEMET y REE tienen script de descarga. Si falta algún archivo de REE en
`data/raw/`, el proceso lo descarga antes de limpiar. Los de AEMET nunca se descargan solos
(tardan mucho): si faltan, el proceso avisa y hay que recuperarlos como en el apartado 2 o
usar `--descargar`. `espacios_protegidos` descarga por su cuenta, si no están en
`data/raw/medioambiente/`, la capa de la Red Natura 2000 del MITECO (unos 200 MB) y el
mapa de tierra de Natural Earth. Al terminar, la descarga de AEMET borra los `mensuales_*.json`
intermedios y solo deja los CSV y `estaciones.json`. El resto de datos de origen se
descargó a mano y solo se puede recuperar como se explica en el apartado 2. Usa `--descargar` si quieres
actualizar los de AEMET y REE: tarda varios minutos y la descarga de AEMET necesita la API
key en el archivo `.env` de la raíz del proyecto:

```
AEMET_API_KEY=tu_clave
```

La clave se pide gratis en <https://opendata.aemet.es/centrodedescargas/altaUsuario>. El
`.env` está en el `.gitignore`: no lo subas nunca.

#### Consumo eléctrico de Datadis

La descarga de Datadis no forma parte del pipeline porque es muy lenta (una consulta por
mes y municipio, de 10 a 30 s cada una). Se lanza a mano, y si se corta, al relanzarla
sigue donde se quedó:

```powershell
python src/datadis_descarga.py                          # desde 2022-01 hasta el mes pasado
python src/datadis_descarga.py --desde 2025-01 --hasta 2025-12
```

Después se limpia con:

```powershell
python src/consumo_electrico.py
```

#### Desplazamientos al trabajo fuera del municipio

`src/movilidad_laboral.py` calcula qué porcentaje de las personas ocupadas residentes en cada municipio trabaja en otro municipio, usando la matriz residencia-trabajo del Censo Anual del INE (2023). Consulta [documentación](docs/movilidad_laboral.md) para descargar la matriz y generar `data/processed/movilidad_laboral_municipios.csv`.
#### Si algo falla

- *Falta la lista maestra de municipios*: copia `municipios.csv` en `data/processed/`
  (apartado 2).
- *FileNotFoundError en `data/raw/...`*: faltan datos de origen. Recupéralos con el
  `git restore` del apartado 2.
- *Error en `aemet_descarga`*: revisa que el `.env` tenga la `AEMET_API_KEY` y que sea
  válida.
- Para repetir solo lo que ha fallado, usa `--solo` con los nombres que aparecen en el
  resumen final.

### 4. Leer los datos en Parquet

Los modelos, los notebooks y el cuadro de mandos leen los datos de Silver y Gold, no los CSV:

```python
from src.lago import leer

paro = leer("paro_municipios")                                     # tabla completa
energia = leer("energia_municipios", ["codigo_ine", "renovable_pct"])  # solo esas columnas
```

En Parquet, `codigo_ine` ya es texto de 5 cifras (`01001`) y los años son números enteros.
Qué columnas, tipos y huecos tiene cada dataset está en `data/silver/catalogo.json`.
Por qué Parquet, qué es cada capa (Bronze, Silver, Gold) y cómo se valida cada tabla:
[docs/data_lake.md](docs/data_lake.md).

Tests: `python -m pytest`

### 5. Consultar el Data Warehouse (DuckDB)

`python run_pipeline.py` lo crea al final, o a mano con `python src/warehouse.py`. Después:

```python
import duckdb

con = duckdb.connect("data/warehouse.duckdb", read_only=True)
con.sql("SELECT * FROM fact_indicadores_municipio LIMIT 5").df()
```

Las tablas, el grano de cada una y consultas de ejemplo están en
[docs/almacenamiento.md](docs/almacenamiento.md).

### 6. Cuadro de mandos

Mapa de España por provincias con la nota de su mejor municipio, la ficha de cada provincia con
sus municipios, el ranking de las 52 provincias (con descarga en CSV) y el menú «Tu proyecto» para
elegir la inversión, los años, la refrigeración y la prioridad.

Primero se preparan sus datos desde la capa Gold (una vez, o cuando cambien los datos):

```powershell
python -m src.cuadro_mandos.preparar_datos
```

Y se abre con:

```powershell
python iniciar.py
```

`iniciar.py` comprueba primero que existen los datos que necesita la web (las notas de los 7
modelos por factor, el modelo de Olalla, el objetivo «ya tiene CPD» y los datos del cuadro de
mandos). Si falta alguno, lo dice y te pide ejecutar antes `python run_pipeline.py`; no se
inventa ningún dato. Si todo está, imprime el Top 3 de sitios de España y arranca la web en el puerto 8501 (o el siguiente libre) y la abre en Chrome; si Chrome
no está instalado, usa el navegador por defecto. Con `python iniciar.py --puerto 8600`
eliges otro puerto, y con Ctrl+C se para.

> **Qué nota usa la web.** La nota que se ve en la web, el Top 3 de `python iniciar.py` y el de
> `python run_pipeline.py` son la media ponderada de las notas de los 7 modelos por factor
> (issue #115, `src/modelos/modelos_por_factor.py`). El modelo del «mejor sitio» de 9 factores
> (`src/modelos/mejor_sitio.py`, con filtros de red y agua para el CPD) sigue en el código, pero solo
> se ejecuta con `python run_pipeline.py --mejor-sitio`.

La aplicación utiliza los modelos en modo **Real**. El círculo de perfil permite cambiar el tema.

#### Verificar el paquete antes de arrancar

En un clon con las dependencias de `requirements.txt`, copia el snapshot de datos
del equipo conservando sus rutas relativas. Ejecuta `python comprobar_runtime.py`
antes de `python iniciar.py`. Puedes inspeccionar otro clon con
`python comprobar_runtime.py --raiz <directorio>`.

El comprobador devuelve `0` si supera los controles y `1` si hay errores.
Comprueba archivos, cabeceras de CSV, columnas de Parquet y la marca
`desactualizado` del catálogo de la capa que usa el dashboard. Los recursos
opcionales ausentes se indican como avisos. Un esquema incompatible en un
archivo presente se indica como error porque el dashboard puede intentar leerlo.
Los avisos de catálogo indican cuándo falta evidencia sobre la vigencia.

| Recurso de ejecución | Procedencia o recuperación |
|---|---|
| `config/config.yaml`, `.streamlit/config.toml` y activos de interfaz | Versionados con el código. Los cargadores existentes validan la configuración del CPD, simulación y viabilidad. |
| `data/gold/cuadro_mandos/`: puntuación municipal, límites de provincias, geometría municipal y metadatos | `python -m src.cuadro_mandos.preparar_datos` sobre el lago y límites reales. `metadatos.json` registra la fecha de generación. |
| `tabla_integrada.parquet`, tablas complementarias y catálogos de `data/gold/` y `data/silver/` | `src/etl.py`, los productores por dominio y `src/convertir_parquet.py`. Para `suelo_industrial_municipios.parquet` y `suelo_industrial_areas.parquet`, conserva las copias del equipo mientras se identifica el productor original. El comprobador enumera los Parquet requeridos y aplica la precedencia Gold sobre Silver. Conserva los catálogos del mismo snapshot para poder contrastar origen, fecha y huella. |
| `previsiones.parquet` y `data/processed/objetivo_cpd.csv` | Opcionales. Los producen `src/previsiones.py` y `src/validacion_modelos.py`. |
| `data/processed/cuencas_municipios.csv` y `cuencas_semanal.csv` | Opcionales. Los producen `src/cuencas_municipios.py` y `src/agua.py`. |
| Histórico `data/raw/agua/embalses_semanal_2016_2026.csv`, emisiones y demanda nacional de `data/raw/energia/` | Opcionales para embalses e impacto de CO₂. Hay copias históricas de MITECO y REE en `c276ce6`. Conserva las versiones del snapshot del equipo cuando estén disponibles. |

El arranque del dashboard no ejecuta el pipeline ni escribe Parquet o CSV en el
lago. La descarga del ranking se construye en memoria. Si está disponible
`objetivo_cpd.csv`, la primera ejecución sin caché del clasificador ajusta cinco
modelos de similitud. La ficha consulta las previsiones ya calculadas.

En la copia limpia de `6f65f44` solo estaban los `.gitkeep` del lago. Los archivos
reales quedan pendientes de recuperar, por lo que todavía faltan sus tamaños y
versiones de snapshot, la prueba funcional con datos y la medición de memoria
con mapa, ficha y clasificador. Con Python 3.13.7, Streamlit 1.68.0 y
PyArrow 26.0.1, dos ejecuciones nuevas del script del dashboard con AppTest
mostraron la tarjeta de datos ausentes en 8,94 s y 18,08 s. El servidor local
mostró la misma tarjeta en el navegador y su proceso Python alcanzó 141,1 MiB
de memoria residente. Son medidas del camino sin datos, insuficientes para
decidir si el plan gratuito de Render admite la aplicación.

En `c9d5aa9` se comprobó que las 19 dependencias declaradas estaban
instaladas y satisfacían `requirements.txt` en un entorno existente.
Queda pendiente repetir la instalación desde cero. El arranque local con
Streamlit devolvió HTTP 200 en `/_stcore/health`. La prueba funcional del
dashboard con todos los datos sigue pendiente.

Las pruebas de cuencas y simulación (`tests/test_cuencas_municipios.py` y
`tests/test_simulador.py`) dieron 72 aprobadas y 8 omitidas por falta de
`data/processed/cuencas_municipios.csv`. GeoPandas se instaló en el entorno
de pruebas para ejecutar las comprobaciones del productor de cuencas.

#### Instalar un paquete versionado

En una copia limpia con las dependencias de `requirements.txt`, instala el
ZIP autorizado desde la raíz. Debe contener los datos bajo `data/` y
`data/runtime.json` con `version`, `tipo` y `procedencia`. Obtén la huella
esperada del registro de publicación aprobado por el equipo, mediante un
canal de confianza independiente del ZIP.

```sh
python instalar_runtime.py /ruta/runtime.zip --sha256 "$RUNTIME_SHA256"
```

El instalador valida el contenido y conserva cualquier dato existente. El
tipo predeterminado es `definitivo`. Usa `--tipo candidato` exclusivamente
en una revisión aislada. Conserva el ZIP y sus credenciales de acceso
fuera de Git.

#### Preparación automática y arranque

Desde la raíz de un clon limpio, con Python 3.13:

```sh
python -m pip install -r requirements-api.txt
python -m src.servir_local
```

El arranque comprueba los datos instalados y los reutiliza si son
compatibles. En un clon sin datos prioriza `runtime/infrascope-runtime.zip`
y su fichero `infrascope-runtime.sha256`. Si no hay paquete incluido,
el mantenedor puede versionar `runtime/fuente.json` con las claves `url`
y `sha256` de la versión exacta. La URL debe ser HTTPS y no contener
credenciales. Para configurar una fuente por entorno, usa conjuntamente
`INFRASCOPE_RUNTIME_URL` e `INFRASCOPE_RUNTIME_SHA256`.
El instalador verifica la huella y el inventario del manifiesto antes de
instalar. Si los datos locales están incompletos o son incompatibles,
informa del problema y conserva la copia existente. Abre
`http://127.0.0.1:8504/`.

#### Render

El Blueprint [render.yaml](render.yaml) define un único servicio
Python Free. Durante la compilación instala `requirements-api.txt` y
ejecuta `python instalar_runtime.py`, que aplica la misma preparación.
Si la fuente autorizada se configura por entorno, proporciona ambas
variables del paquete en el servicio antes de compilar. El comando
`python -m src.servir_local --render` reutiliza los datos preparados y
`/api/live` comprueba el proceso. Usa el
[contrato de la API](docs/api-local.md) para comprobar disponibilidad y
resultados. Para redesplegar, conserva el paquete incluido o la fuente
versionada disponible. Este Blueprint requiere un paquete distribuible.
[Documentación de Render sobre el plan gratuito](https://render.com/docs/free).


#### Servidor del centro

Desde fuera del centro, «Infraestructura-5» indica conectarse primero a la
VPN y después por Escritorio remoto (RDP). Confirma con el administrador
la terminal disponible, el intérprete de Python, la dirección de escucha,
el puerto permitido y desde qué red se podrá acceder. Desde la raíz del
proyecto, ejecuta el comprobador con el intérprete del entorno y continúa
solo si devuelve cero. Con ese mismo intérprete, ejecuta el módulo
`streamlit` con `run src/dashboard.py`, pasando los valores aprobados
en `--server.address` y `--server.port`. Comprueba el acceso desde la red
autorizada por el centro.

Cómo funciona por dentro (de dónde salen los datos, cómo se calcula la nota, qué enseña cada
pantalla y cómo se conectan los modelos): [docs/cuadro_mandos.md](docs/cuadro_mandos.md).

### 7. Simulador: energía, agua e impacto local del CPD

Calcula, para el CPD de referencia de `config/config.yaml` (sección `cpd_referencia`), el
consumo anual de energía (TI y total con el PUE), el agua de refrigeración (con el WUE), las
emisiones indirectas y el peso de ese consumo sobre la luz y el agua de cada municipio.
`python run_pipeline.py` lo ejecuta al final, o a mano con:

```powershell
python -m src.simulador                      # o: python run_pipeline.py --solo simulador
python -m pytest tests/test_simulador.py     # tests del simulador
```

Las hipótesis que no son del CPD (utilización, horas equivalentes de la fotovoltaica y la
eólica propias y tolerancia entre consumo declarado y calculado) están en la sección
`simulador` de `config/config.yaml`. El impacto por municipio necesita los Parquet de
`data/silver/`; si faltan, el simulador lo avisa y solo muestra el balance.

Fórmulas, fuentes y límites: [docs/simulacion.md](docs/simulacion.md). Comprobaciones a mano:
[docs/evidencias/P12.md](docs/evidencias/P12.md).

Cómo comprobar que funciona:

| Orden | Qué tiene que salir |
|---|---|
| `python -m src.simulador` | Con el CPD de referencia: 183.960 MWh de energía TI, 248.346 MWh de energía total, 220.752 m³/año de agua (604.800 L/día) y unas 28.615 tCO2, sin avisos. Debajo, los municipios donde el CPD pesa menos y 2 sin dato de luz (Ceuta y Melilla) |
| `python -W error -m src.simulador` | Lo mismo, pero cualquier aviso se convierte en error: si termina sin `Traceback`, no hay avisos |
| `python run_pipeline.py --solo simulador` | Al final, `<<< simulador: OK` y `Resumen: 1/1 scripts correctos` |
| `python -m pytest tests/test_simulador.py -v` | Todos los tests en `PASSED` |

Los números se pueden comprobar a mano con los valores de `config.yaml`: energía TI = 30 MW ×
0,7 × 8.760 h; energía total = energía TI × 1,35 (PUE); agua = energía TI × 1,2 (WUE).

### 8. Red eléctrica: nudos de REE y distancia por municipio

Lee la ficha de capacidad de acceso de demanda de REE (publicada el 03/11/2026), empareja cada
nudo de la red de transporte con su subestación de OpenStreetMap para saber dónde está y calcula,
para cada municipio, la distancia en línea recta al nudo más cercano y al más cercano con
capacidad publicada. Distingue 0 MW (REE dice que no hay capacidad) de capacidad desconocida
(celda vacía), y nunca da el suministro por garantizado: la capacidad publicada es orientativa.
`python run_pipeline.py` lo ejecuta después de `energia`, o a mano con:

```powershell
python -m src.red_electrica                  # o: python run_pipeline.py --solo red_electrica
python -m pytest tests/test_red_electrica.py # tests de la red eléctrica
```

Necesita `data/raw/energia/ree_capacidad_acceso_demanda_nudos_2026_11_03.xlsx`,
`ree_umbrales_wscr_nudos.xlsx`, `osm_subestaciones_220_400kv_espana.csv` y
`data/processed/municipios.csv`. Deja `data/processed/red_electrica_nudos.csv` (un nudo por fila,
con su capacidad y el estado del emparejamiento: exacto, aproximado, ambiguo o sin pareja) y
`data/processed/red_electrica_municipios.csv` (un municipio por fila).

Fuentes, columnas, unidades y qué se puede afirmar con estos datos:
[docs/fuentes.md](docs/fuentes.md). Comprobaciones y límites conocidos:
[docs/evidencias/P22.md](docs/evidencias/P22.md).

Cómo comprobar que funciona:

| Orden | Qué tiene que salir |
|---|---|
| `python -m src.red_electrica` | Dos avisos (la ficha no indica la unidad y se toma «MW» de la hoja `Zonas`; 3 nudos sin umbral WSCR). Emparejamiento: 457 exacto, 432 sin pareja, 37 aproximado, 11 ambiguo. Capacidad: 374 con capacidad, 293 con 0 MW, 270 desconocida. Al final, `937 nudos` y `8132 municipios` guardados |
| `python run_pipeline.py --solo red_electrica` | Al final, `<<< red_electrica: OK` y `Resumen: 1/1 scripts correctos` |
| `python -m pytest tests/test_red_electrica.py -v` | Los 11 tests en `PASSED` |

Ejemplo para comprobar a mano: Madrid (28079) tiene el nudo PALAFOX 220 a 1,56 km, pero con
0 MW publicados; el nudo con capacidad más cercano es TORRIJOS 220 (84 MW), a 66,82 km.

### 9. Modelos de ML: objetivo y validación común

Base común para que todos los modelos del equipo (issue #59) se comparen igual: variable
objetivo `tiene_cpd` (el municipio tiene al menos un CPD registrado), variables con fuga
excluidas, división entrenamiento / prueba por provincias con la semilla de `config.yaml`,
validación cruzada, métricas comunes y líneas base. Se ejecuta a mano con:

```powershell
python -m src.validacion_modelos                 # crea data/processed/objetivo_cpd.csv y muestra el diagnóstico
python -m pytest tests/test_validacion_modelos.py # tests del objetivo y la validación
```

Necesita los Parquet de `data/silver/` y `data/gold/` (`python run_pipeline.py`) y
`data/raw/municipios/lineas_limite_gml.zip` (límites del IGN, por eso tarda un poco).
Cómo evaluar un modelo propio con `evaluar_modelo`, el objetivo y sus limitaciones:
[docs/modelos.md](docs/modelos.md). Comprobaciones: [docs/evidencias/P09.md](docs/evidencias/P09.md).

### 10. Modelo de Olalla: regresión logística

Regresión logística con penalización L2 y pesos por clase (desbalance), dentro de un
`Pipeline` de scikit-learn con su preprocesado (imputación, logaritmo y estandarización).
Se evalúa con la validación común del apartado 9 y se compara con sus líneas base:

```powershell
python -m src.modelos.modelo_olalla              # elección de C, resultados frente a las líneas base e importancia de variables
python -m pytest tests/test_modelo_olalla.py     # tests del modelo
```

Necesita `data/gold/tabla_integrada.parquet` y `data/processed/objetivo_cpd.csv` (se crea con
`python -m src.validacion_modelos`). Tarda unos segundos. Fórmulas, resultados e importancia
de variables: [docs/modelos.md](docs/modelos.md#modelo-de-olalla-regresión-logística-issue-87).

El modelo de Olalla incluye también la **viabilidad por provincia**: nota de 0 a 100 por
municipio y provincia, color (verde ≥ 67, naranja ≥ 44, rojo < 44), municipio y polígono
industrial recomendados con el porqué, y qué datos son estimados o faltan:

```powershell
python -m src.modelos.viabilidad_olalla                       # perfil equilibrado
python -m src.modelos.viabilidad_olalla --perfil bajo_riesgo   # otros pesos (ver config.yaml)
python -m pytest tests/test_viabilidad_olalla.py               # tests
```

Además de lo anterior necesita en Silver `red_electrica_municipios`, `red_electrica_nudos`,
`suelo_industrial_municipios`, `suelo_industrial_areas`, `clima`, `riesgos_municipios`,
`cpd_municipios`, `aeropuertos_municipios`, `espacios_protegidos_municipios`,
`proyeccion_poblacion_municipios` y `agua_suministro_municipios` (si alguno está solo en CSV:
`python -m src.convertir_parquet --solo <nombre>`). Escribe
`data/gold/viabilidad_olalla_provincias.csv` (se abre en Excel) y los Parquet de municipios y
provincias. Pesos, indicadores y colores se cambian en `config/config.yaml`
(`viabilidad_olalla`). Fórmulas, leyenda y datos que faltan:
[docs/modelos.md](docs/modelos.md#viabilidad-por-provincia-del-modelo-de-olalla-issues-56-y-87).
Comprobaciones: [docs/evidencias/P10_olalla.md](docs/evidencias/P10_olalla.md).

## Cómo trabajamos (issues, ramas y pull requests)

Todo el trabajo se organiza en GitHub, en
[issues](https://github.com/askm6/InfraScope/issues) agrupadas en 4 fases (milestones):
Fase 1 · Datos, Fase 2 · Frontend, Fase 3 · Modelos y Fase 4 · Entrega. Cada issue lleva una
etiqueta (`datos`, `frontend`, `modelos`, `documentation`, `testing`) y una persona asignada.

Nadie trabaja directamente en `main`. Para cada issue:

1. **Crear la rama desde la issue** (botón *Create a branch* de la issue o con `gh`). La rama
   se llama como la issue, por ejemplo `35-pasar-los-datasets-a-parquet`:

   ```powershell
   git checkout main
   git pull
   gh issue develop 35 --checkout
   ```

2. **Trabajar y guardar los cambios** con commits pequeños que expliquen qué se ha hecho:

   ```powershell
   git add src/mi_script.py tests/test_mi_script.py
   git commit -m "feat: descripción corta de lo que se ha hecho"
   git push -u origin 35-pasar-los-datasets-a-parquet
   ```

   Antes de subir, ejecuta los tests: `python -m pytest`.

3. **Abrir una pull request (PR) a `main`** que explique qué hace, por qué y cómo probarlo.
   Escribe `Closes #35` en la descripción para que la issue se cierre sola al hacer merge.

4. **Revisión:** otra persona del equipo revisa la PR y deja comentarios si hace falta.

5. **Subir a `main` (merge):** cuando la PR está revisada, se hace *Merge pull request* en
   GitHub (o `gh pr merge <número de la PR> --merge --delete-branch`; ojo, el número de la
   PR no es el de la issue). Los cambios pasan a `main`, la rama se borra y la issue se cierra.

6. **Actualizar tu copia local** para empezar la siguiente issue desde lo último:

   ```powershell
   git checkout main
   git pull
   ```

La primera vez en un ordenador nuevo, configura tu nombre para los commits. Usa el correo
privado que da GitHub (*Settings → Emails*) si no quieres que se vea el tuyo:

```powershell
git config --global user.name "Tu Nombre"
git config --global user.email "ID+usuario@users.noreply.github.com"
```
