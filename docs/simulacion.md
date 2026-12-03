# Simulador: energía, agua e impacto local del CPD

Issue #61. Código: `src/simulador.py`. Tests: `tests/test_simulador.py`.
Evidencias: `docs/evidencias/P12.md`.

El enunciado pide que el simulador responda a «¿Qué impacto tendrá el CPD sobre los
recursos locales?» y «¿Existe suficiente disponibilidad energética?». Este módulo calcula
el consumo anual de energía y agua de un CPD y lo compara con el consumo de cada
municipio. El coste, el VAN y el ROI se calculan en la issue #62 a partir de estos
resultados.

## Cómo se ejecuta

Desde la raíz del proyecto, con el entorno activado:

```powershell
python -m src.simulador                      # balance del CPD de referencia e impacto por municipio
python run_pipeline.py --solo simulador      # lo mismo, desde el pipeline
python -m pytest tests/test_simulador.py     # tests del módulo
```

También se ejecuta al final de `python run_pipeline.py`, después de las previsiones.
El balance solo necesita `config/config.yaml`. El impacto local necesita los Parquet de
`data/silver/` (los genera `python run_pipeline.py`). Si faltan, el programa lo dice y
no inventa nada.

Desde Python:

```python
from src.cpd_config import cargar_cpd
from src.simulador import calcular_balance, cargar_hipotesis, cargar_indicadores, impacto_local

cpd = cargar_cpd("config/config.yaml")
hipotesis = cargar_hipotesis("config/config.yaml")
balance = calcular_balance(cpd, hipotesis)
impacto = impacto_local(balance, cargar_indicadores())    # una fila por municipio
```

## Entradas

- **El CPD** (`src/cpd.py`): potencia TI, PUE, WUE, % de renovable requerida, MW de
  fotovoltaica y eólica propias, personal y, opcionalmente, el consumo anual y el agua
  diaria declarados.
- **Las hipótesis** (sección `simulador` de `config/config.yaml`):

| Parámetro | Valor | Unidad | Estado |
|---|---|---|---|
| `utilizacion` | 0,7 | fracción de la potencia TI | **Pendiente de fuente.** Es el mismo valor provisional que usa `src/cuadro_mandos/contrato.py`. |
| `horas_equivalentes_fv` | `null` | h/año | **Pendiente de fuente** (REE). |
| `horas_equivalentes_eolica` | `null` | h/año | **Pendiente de fuente** (REE). |
| `tolerancia_consumo_pct` | 5 | % | Regla del equipo, no es un dato. |

Las horas equivalentes son las horas al año que una instalación tendría que funcionar a
plena potencia para producir lo que produce de verdad. Mientras valgan `null`, la
producción propia sale como **no determinable** y se supone que toda la energía viene
de la red. Esto evita inventar una cifra. Para rellenarlas hay que usar un dato
publicado (por ejemplo, la producción anual de REE entre la potencia instalada media
del año) y citar su fuente aquí.

El PUE y el WUE se toman del CPD. El tipo de refrigeración no cambia el cálculo: el
usuario elige un PUE y un WUE coherentes con ella.

## Fórmulas

| Resultado | Fórmula | Unidad |
|---|---|---|
| Energía TI | potencia TI × utilización × 8.760 h | MWh/año |
| Energía total | energía TI × PUE | MWh/año |
| Agua de refrigeración | energía TI (kWh) × WUE (L/kWh) ÷ 1.000 | m³/año |
| Agua diaria | agua (m³/año) × 1.000 ÷ 365 | L/día |
| Producción propia | MW FV × horas eq. FV + MW eólica × horas eq. eólica | MWh/año |
| Energía de la red | energía total − mín(producción propia, energía total) | MWh/año |
| Excedente propio | producción propia − la parte que se usa | MWh/año |
| Renovable requerida | energía total × % renovable ÷ 100 | MWh/año |
| Renovable a contratar | máx(renovable requerida − producción propia usada, 0) | MWh/año |
| Emisiones indirectas | energía de la red × factor de emisión | tCO₂/año |
| Impacto local | consumo del CPD ÷ consumo del municipio × 100 | % |

Decisiones:

- **PUE** (*Power Usage Effectiveness*) = energía total de la instalación ÷ energía de los
  equipos TI. Por eso la energía total es la energía TI × PUE.
- **WUE** (*Water Usage Effectiveness*, de The Green Grid) = litros de agua ÷ kWh **de
  los equipos TI**, no de la instalación entera. Por eso el agua se calcula con la
  energía TI. Atajo de unidades: MWh × L/kWh = m³, porque 1 MWh son 1.000 kWh y
  1 m³ son 1.000 L.
- **Año de 8.760 horas** (365 días). Un año bisiesto tendría 8.784.
- **Consumo declarado frente a calculado.** Si el CPD trae `consumo_anual_previsto_mwh`
  o `agua_refrigeracion_l_dia`, se comparan con el cálculo. Si la diferencia supera la
  tolerancia, se lanza un error que dice los dos valores. Si cuadran, **manda el
  calculado**: el declarado solo sirve para detectar entradas incoherentes.
- **El impacto eléctrico usa la energía de la red**, no la total, porque la producción
  propia no sale de la red del municipio.
- **Emisiones de alcance 2 según la ubicación.** El factor es la media nacional del último
  año completo: emisiones de CO₂ de REE (`ree_emisiones_co2_mensual.csv`) ÷ demanda
  nacional (`ree_demanda_nacional_mensual.csv`). Es una aproximación: REE da las
  emisiones de la generación, y se dividen entre la demanda (la diferencia son pérdidas
  y saldo exterior). No se descuenta la renovable contratada (eso sería el método «según
  el mercado»).
- **Empleo.** Solo el directo (`personal` del CPD). El indirecto queda vacío: no tenemos
  un multiplicador con fuente.

## Indicadores territoriales

| Indicador | Archivo | Columna | Año | Estado |
|---|---|---|---|---|
| Demanda eléctrica del municipio | `data/silver/energia_municipios.parquet` | `demanda_mwh_estimada` | 2025 | Estimación regional: demanda de REE de la comunidad × población del municipio ÷ población de la comunidad (`src/energia.py`). |
| Agua suministrada | `data/silver/agua_suministro_municipios.parquet` | `suministro_total_l_hab_dia` | 2024 | Estimación regional: dato del INE por comunidad, igual en todos sus municipios (`src/agua_suministro.py`). |
| Población | `data/silver/poblacion_municipios.parquet` | `poblacion` | 2025 | Padrón del INE. |

Agua del municipio (m³/año) = L/hab/día × población × 365 ÷ 1.000.

Cada fila del resultado lleva el estado (`estimación regional` o `no disponible`), el
motivo si falta, el año y la fuente. Así, en el cuadro de mandos o en un informe se ve
siempre que **no es un consumo medido del municipio**.

## Límites conocidos

- **Denominador desconocido o cero.** Si falta el consumo del municipio o vale 0, el
  porcentaje queda vacío con estado `no disponible` y su motivo. Nunca sale un
  porcentaje infinito o engañoso. Con los datos actuales le pasa a Ceuta y Melilla en
  la energía (su `demanda_mwh_estimada` está vacía).
- **Capacidad de suministro eléctrico: no determinable.** Los datos de capacidad de
  acceso de REE (`capacidad_acceso_nudos`) solo dicen la comunidad, no el municipio. Se
  podrá calcular cuando la issue #71 relacione los nudos con los municipios.
- **Porcentajes muy grandes.** En municipios pequeños el CPD consume muchas veces lo
  que consume todo el municipio (más del 100 %). No es un error: significa que el CPD
  cambiaría por completo el consumo local.
- **Años distintos.** El agua es de 2024 y la población y la energía de 2025. Se guarda el
  año de cada uno para que se vea.
- **Utilización y horas equivalentes** pendientes de fuente (ver arriba).
- El Data Warehouse (`fact_indicadores_municipio`) no guarda el agua por habitante. Por
  eso se lee de `data/silver/`.

## Qué falta para cerrar la issue

- Fuente de la utilización y de las horas equivalentes de FV y eólica.
- Ejecutar los tests y anotar el resultado en `docs/evidencias/P12.md`.
- Que el equipo revise la tolerancia del 5 %.
