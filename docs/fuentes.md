# Fuentes de datos

Inventario de las fuentes que usa el proyecto: de dónde sale cada dato, qué columnas se
usan, en qué unidad, de qué fecha y con qué ámbito geográfico. Por ahora recoge las
fuentes de la red eléctrica (issue #71). Las demás fuentes se pueden ir añadiendo con el
mismo formato.

Los archivos de `data/` están fuera de Git: hay que tenerlos en local para ejecutar los
scripts.

---

## Red eléctrica (issue #71) · `src/red_electrica.py`

### 1. Capacidad de acceso de demanda por nudo (REE)

| Campo | Valor |
|---|---|
| Archivo | `data/raw/energia/ree_capacidad_acceso_demanda_nudos_2026_11_03.xlsx` |
| Publicado por | Red Eléctrica (REE), como gestor de la red de transporte |
| Fecha | 03/11/2026 (se lee del nombre del archivo y se guarda en `fecha_publicacion`) |
| Hojas | `Ficha Capacidades` (datos), `Leyenda` (definiciones), `Zonas` (zonas de capacidad compartida) |
| Ámbito | Un **nudo de la red de transporte** por fila (937 nudos). Trae la comunidad autónoma, pero **no las coordenadas ni el municipio** |
| Unidad | **MW**. La ficha no indica la unidad: se toma de la hoja `Zonas` («Capacidad zonal (MW)») y se guarda en `unidad_capacidad` y `origen_unidad`. Si un archivo nuevo no la trae en ninguna hoja, el script se para con un error |
| URL de descarga | Pendiente de anotar (no consta en el repositorio) |

**Cabecera.** La ficha tiene 4 filas de cabecera con celdas combinadas (bloque,
subbloque, columna y E/P). El script las une en una «ruta» por columna, por ejemplo
`CAPACIDAD DE ACCESO DISPONIBLE PARA SOLICITUDES CRITERIO GENERAL RDT | DEMANDA | NO CEP`,
y elige cada columna por esa ruta, no por su posición. Si REE cambia el formato y una
columna no aparece (o aparece dos veces), el script da un error que dice cuál.

**Siglas de REE** (de la hoja `Leyenda`):

- **RdT**: red de transporte (conexión directa a 220 o 400 kV, o a 66 y 132 kV en las islas).
- **RdD**: red de distribución (la conexión se hace a través de la distribuidora).
- **CEP**: instalación con electrónica de potencia. **CH / SH**: con o sin cumplimiento
  del hueco de tensión.
- **MPE / MGES**: módulos de almacenamiento (baterías y similares). **No son demanda**.
- **Valor de referencia**: capacidad de consumo en la RdD acordada con la distribuidora.

**Columnas que se usan** (todas en MW salvo las de texto):

| Columna de salida | Ruta en la ficha de REE | Qué es |
|---|---|---|
| `nudo`, `nombre_base`, `tension_kv` | Nombre y tensión del nudo | «ABADES 400» → «ABADES» y 400 kV |
| `codigo_subestacion` | Código de subestación | Código de activo regulado (Circular 1/2025). El de 220 y el de 400 kV de una misma subestación coinciden |
| `ccaa_ree`, `ccaa` | Comunidad Autónoma | Nombre de REE y nombre del INE (para cruzar con los municipios) |
| `disp_rdt_demanda_cep_ch_mw` | Disponible … RDT \| DEMANDA \| CEP \| CH | Capacidad disponible para nuevas solicitudes de demanda en la RdT |
| `disp_rdt_demanda_cep_sh_mw` | Disponible … RDT \| DEMANDA \| CEP \| SH | Ídem, CEP sin hueco de tensión |
| `disp_rdt_demanda_no_cep_mw` | Disponible … RDT \| DEMANDA \| NO CEP | Ídem, instalación sin electrónica de potencia |
| `disp_rdt_almacenamiento_mpe_mw`, `..._mges_mw` | Disponible … RDT \| ALMACENAMIENTO | Almacenamiento, **separado** de la demanda |
| `disp_rdd_demanda_dentro_ref_…`, `disp_rdd_demanda_fuera_ref_…` | Disponible … RDD \| DEMANDA (NO) SE PUEDE ATENDER CON VALOR DE REFERENCIA | Demanda por la red de distribución, dentro o fuera del valor de referencia |
| `en_curso_rdt_demanda_mw` | Situación nudo … en curso \| … demanda RdT | Solicitudes de demanda aún sin resolver |
| `limitante_rdt_demanda_cep_ch`, `limitante_rdt_demanda_no_cep` | Criterio limitante RDT \| DEMANDA | Criterio que limita la capacidad (p. ej. `WSCR_Nudo`, `Est_Dem_Nudo`, `Din1_Zona`) |
| `motivo_no_otorgable_rdt` | Motivo capacidad no otorgable en RdT | P. ej. «Nudo de concurso» |
| `nudo_concurso` | Nudo de concurso | `True` si la capacidad se adjudica por concurso |

**Columnas calculadas:**

- `disp_rdt_demanda_max_mw` = la mayor de las tres capacidades de demanda en la RdT
  (CEP CH, CEP SH, no CEP). Es la capacidad para el tipo de instalación más favorable,
  así que es un **máximo orientativo**, no la capacidad que tendría un CPD concreto.
- `estado_capacidad_rdt`: `con capacidad` (> 0 MW), `sin capacidad (0 MW)` o
  `desconocida` (celda vacía en REE). **Un vacío nunca se convierte en 0.**

### 2. Umbrales WSCR por nudo (REE)

| Campo | Valor |
|---|---|
| Archivo | `data/raw/energia/ree_umbrales_wscr_nudos.xlsx`, hoja `Nudos RdT` |
| Columnas | `Nudo`, `Tensión (kV)`, `Umbral WSCR Nodal`, `Umbral WSCR Zonal` |
| Unidad | Adimensional (cociente de potencia de cortocircuito) |
| Fecha | No consta en el archivo |
| Unión | Por nombre reducido y tensión con la ficha de capacidad. Los nombres no siempre coinciden (p. ej. «ABANILLAS» frente a «ABANILLA»): esos nudos quedan con el umbral vacío y el script avisa |

Se guardan solo como información (`umbral_wscr_nodal`, `umbral_wscr_zonal`). No se usan en
ningún cálculo.

### 3. Subestaciones de 220 y 400 kV (OpenStreetMap)

| Campo | Valor |
|---|---|
| Archivo | `data/raw/energia/osm_subestaciones_220_400kv_espana.csv` (1.036 subestaciones) |
| Columnas | `osm_id`, `nombre`, `operador`, `voltaje_v` (V, separadas por «;»), `voltaje_max_kv`, `tipo`, `latitud`, `longitud` (grados WGS84) |
| Fecha de la extracción | No consta en el archivo |
| Consulta usada | Pendiente de anotar |
| Limitaciones | 108 sin nombre; etiquetas de tensión a veces incompletas; solo subestaciones con alguna tensión de 220 kV o más (no están las de 66 y 132 kV de las islas) |

No se usan como candidatas las de tipo `generation`, `traction` e `industrial`, porque no
son subestaciones de la red de transporte ni de distribución.

### 4. Coordenadas de los municipios

`data/processed/municipios.csv` (`codigo_ine`, `municipio`, `latitud`, `longitud`), generado
por `src/municipios.py`. Las distancias se miden desde esas coordenadas, en línea recta.

---

## Cómo se relacionan los nudos con los municipios

1. **Nudo de REE → subestación de OSM** (`estado_emparejamiento`):
   - `exacto`: mismo nombre reducido (sin tildes, sin «Subestación», «de», paréntesis…) y
     OSM incluye la tensión del nudo. Si hay varias, se queda la de la misma comunidad.
     Si quedan varias a menos de 1 km entre sí, se considera la misma subestación y se
     elige la de menor `osm_id`.
   - `aproximado`: dentro de la misma comunidad, mismo nombre pero OSM no recoge esa
     tensión, o nombre parecido (similitud ≥ 0,87 con `difflib`). Conviene revisarlos.
   - `ambiguo`: varias candidatas en sitios distintos, o una sola de otra comunidad. **Se
     dejan sin coordenadas**, con las candidatas en `nota_emparejamiento`.
   - `sin pareja`: ninguna candidata. Sin coordenadas.

   La comunidad de cada subestación de OSM se toma del municipio más cercano. Por eso en
   las fronteras entre comunidades puede salir mal y el nudo queda como `ambiguo`.

2. **Municipio → nudo más cercano**. Solo se usan los nudos `exacto` o `aproximado` del
   mismo **sistema eléctrico** que el municipio (peninsular, Baleares, Canarias, Ceuta o
   Melilla). Distancia con la fórmula del semiverseno (radio 6.371 km), en km.
   - **Empates**: si varios nudos están a menos de 1 m de diferencia (lo normal cuando una
     subestación tiene nudos de 400 y de 220 kV), se elige el de **mayor tensión** y,
     después, por orden alfabético del nombre. Todos los empatados se guardan en
     `nudo_cercano_empatados`.

### Salidas

- `data/processed/red_electrica_nudos.csv`: un nudo por fila, con su capacidad, su
  subestación de OSM, sus coordenadas (si las tiene) y el estado del emparejamiento.
- `data/processed/red_electrica_municipios.csv`: un municipio por fila (`codigo_ine` de 5
  cifras, como el resto de tablas), con el nudo más cercano, el más cercano con capacidad
  publicada, la subestación de OSM más cercana, `evaluacion_conexion`, la unidad y la fecha.

### Qué permite afirmar y qué no

| Se puede decir | No se puede decir |
|---|---|
| A qué distancia en línea recta está el nudo de REE localizado más cercano | Que el CPD tendrá suministro: la capacidad publicada es orientativa y otros pueden pedirla antes |
| Qué capacidad de demanda publicó REE en ese nudo el 03/11/2026, y qué criterio la limita | Cuánto costaría la conexión o por dónde iría la línea (la distancia no sigue el trazado real) |
| Que un nudo tiene 0 MW o que su capacidad es desconocida, por separado | Nada sobre los nudos `ambiguo` o `sin pareja`, salvo su capacidad (no tienen ubicación) |
| — | La capacidad de la red de distribución en el municipio: REE solo da la del nudo de transporte |

Por eso `evaluacion_conexion` nunca dice «suministro garantizado». Los datos regionales de
energía de `src/energia.py` (demanda, producción y renovables por comunidad repartidos
por población) siguen siendo **estimaciones regionales** y no se mezclan con estos.

## Suelo industrial candidato (MSI 2020)

**Obra derivada de MSI 2020 CC-BY 4.0 ign.es.** Usa los dos GeoPackage del
[CNIG](https://centrodedescargas.cnig.es/CentroDescargas/mapa-suelo-industrial),
uno de Canarias y otro de Península, Baleares, Ceuta y Melilla. Conserva los
originales y su SHA-256 fuera de Git. Con Python 3.13 y un entorno aislado
activado, instala las dependencias de preparación y prueba:

```sh
python -m pip install -r requirements-suelo.txt
python -m pytest -q tests/test_suelo.py
```

GeoPandas lee MSI mediante Pyogrio, PyProj calcula superficies geodésicas,
Shapely obtiene puntos interiores y PyArrow escribe Parquet. Estas
dependencias adicionales no se instalan para servir el dashboard.

Desde la raíz, con ambos GeoPackage y el catálogo municipal en las rutas
del ejemplo, ejecuta:

```sh
python -m src.suelo --geopackage data/candidatos/Canarias.gpkg --geopackage data/candidatos/Peninsula_IslasBaleares_Ceuta_Melilla.gpkg --municipios data/processed/municipios.csv --salida data/candidatos/msi-2020-v1 --registrar-exclusiones
```

La salida debe ser nueva. Se usan el municipio y el identificador de
origen, con comprobación frente al catálogo INE. Se suma el área geodésica
de los polígonos incluidos, sin corregir geometrías, disolver solapes ni
reasignar áreas que crucen límites. La opción de prueba registra los
códigos fuera del catálogo y las geometrías inválidas en
`exclusiones.csv`; sin ella, el productor rechaza esas entradas.
Los municipios sin polígonos aceptados quedan ausentes. Las tablas son
candidatas y su equivalencia con las del equipo queda pendiente.
