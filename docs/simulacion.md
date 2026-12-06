# Simulador: energía, agua, impacto local, costes y rentabilidad del CPD

Issues #61 (energía, agua e impacto local) y #62 (costes, VAN, TIR, ROI y payback).
Código: `src/simulador.py`. Tests: `tests/test_simulador.py`.
Evidencias: `docs/evidencias/P12.md` (#61) y `docs/evidencias/P13.md` (#62).

El enunciado pide que el simulador responda a «¿Qué impacto tendrá el CPD sobre los
recursos locales?» y «¿Existe suficiente disponibilidad energética?». Este módulo calcula
el consumo anual de energía y agua de un CPD y lo compara con el consumo de cada
municipio. Con esos consumos, la sección de costes (issue #62, al final de este
documento) responde a «¿Cuál será el coste operativo esperado?» y «¿Cuál será el retorno
de inversión estimado?».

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

---

# Costes e indicadores financieros (issue #62)

## Cómo se usa

`python -m src.simulador` imprime, después del balance, el coste operativo medio, el VAN, la
TIR, el ROI y el payback. Si falta alguna hipótesis de la sección `finanzas` de
`config/config.yaml`, en lugar de los indicadores escribe **«No disponible: Faltan
hipótesis financieras…»** con la lista de lo que falta.

Desde Python:

```python
from src.cpd_config import cargar_cpd
from src.simulador import (calcular_balance, cargar_finanzas, cargar_hipotesis,
                           evaluar_inversion, ordenar_escenarios, sensibilidad)

cpd = cargar_cpd("config/config.yaml")
hipotesis = cargar_hipotesis("config/config.yaml")
finanzas = cargar_finanzas("config/config.yaml")
balance = calcular_balance(cpd, hipotesis)

resultado = evaluar_inversion(cpd, balance, finanzas)
resultado.van_eur, resultado.tir, resultado.roi, resultado.payback_anios
resultado.tabla_anual        # ingresos, cada coste y flujo neto por año
resultado.hipotesis          # hipótesis usadas (para el informe)
resultado.avisos             # avisos: TIR indefinida, sin payback, presupuesto…

tabla = sensibilidad(cpd, hipotesis, finanzas, precios_eur_mwh=[60, 90, 120],
                     utilizaciones=[0.5, 0.7, 0.9])
ranking = ordenar_escenarios({"Escenario A": resultado_a, "Escenario B": resultado_b})
```

## Hipótesis (sección `finanzas` de `config/config.yaml`)

| Parámetro | Valor | Unidad | Estado |
|---|---|---|---|
| `horizonte_anios` | 10 | años | Lo pide el enunciado (proyección a diez años). |
| `tasa_descuento` | `null` | fracción/año (real) | **Pendiente de fuente.** |
| `precio_electricidad_eur_mwh` | `null` | €/MWh | **Pendiente de fuente** (REE: precio spot medio o la previsión de la issue #60). Puede ser un número o una lista con un valor por año. |
| `precio_agua_eur_m3` | `null` | €/m³ | **Pendiente de fuente** (INE: `coste_unitario_eur_m3`, `src/agua_suministro.py`). |
| `coste_persona_eur_anio` | `null` | €/persona/año | **Pendiente de fuente** (p. ej. INE, encuesta de coste laboral). |
| `mantenimiento_pct_inversion` | `null` | % de la inversión/año | **Pendiente de fuente.** |
| `ocupacion` | `null` | fracción (0-1] de la potencia TI alquilada | **Pendiente de fuente.** |
| `precio_alquiler_eur_kw_mes` | `null` | €/kW/mes | **Pendiente de fuente.** |
| `rango_inversion_meur_mw` | `null` | [mín, máx] M€/MW | **Pendiente de fuente.** Con `null` solo se avisa. |

Del CPD (`cpd_referencia`) se usan la inversión inicial, la vida útil, el personal, la
potencia TI y, si está, `coste_operativo_previsto_eur_anio`. Del balance (#61) se usan la
energía comprada a la red y el agua de refrigeración.

Mientras haya `null`, **no se calcula ningún indicador del CPD de referencia**: el
programa dice qué falta. Así no se publica un VAN hecho con cifras inventadas. Para
rellenar un valor hay que poner una fuente publicada en el comentario de `config.yaml` y
en esta tabla, o marcarlo claramente como supuesto del equipo.

## Fórmulas

Costes e ingresos de cada año de operación (t = 1, …, N):

| Concepto | Fórmula | Unidad |
|---|---|---|
| Electricidad | energía de la red (MWh) × precio del año t (€/MWh) | €/año |
| Agua | agua de refrigeración (m³) × precio (€/m³) | €/año |
| Personal | personas × coste por persona y año | €/año |
| Mantenimiento | inversión inicial × % mantenimiento ÷ 100 | €/año |
| Coste operativo | electricidad + agua + personal + mantenimiento | €/año |
| Ingresos | potencia TI (MW) × 1.000 × ocupación × alquiler (€/kW/mes) × 12 | €/año |
| Flujo neto | ingresos − coste operativo | €/año |

Flujos de caja: F₀ = −inversión inicial; Fₜ = flujo neto del año t.

| Indicador | Fórmula | Qué significa |
|---|---|---|
| **VAN** (valor actual neto) | Σₜ₌₀ᴺ Fₜ / (1 + r)ᵗ | Lo que gana (o pierde) el proyecto en euros de hoy. > 0: rentable a la tasa r. |
| **TIR** (tasa interna de retorno) | la r que hace VAN = 0 | Rentabilidad anual del proyecto. Se compara con la tasa de descuento. |
| **ROI** (retorno de la inversión, sin descontar) | (Σₜ₌₁ᴺ Fₜ − inversión) ÷ inversión | Cuánto se gana por cada euro invertido en el horizonte. |
| **Payback** (plazo de recuperación, sin descontar) | primer año en que Σ Fₜ ≥ 0, interpolando dentro del año | Años hasta recuperar la inversión. |

## Decisiones

- **Precios constantes y tasa real.** Todo está en euros de hoy, así que la inflación no
  aparece en los flujos y la tasa de descuento debe ser **real**. Si la fuente da una tasa
  nominal, se pasa a real con la ecuación de Fisher: r_real = (1 + r_nominal) ÷ (1 +
  inflación) − 1 (función `tasa_real`). Mezclar flujos constantes con una tasa nominal
  daría un VAN demasiado bajo.
- **El precio de la electricidad puede variar por año** (lista en `config.yaml`) para usar
  la previsión de la issue #60. Puede ser negativo, igual que en el mercado.
- **Utilización y ocupación son cosas distintas.** La utilización (sección `simulador`) es
  la parte de la potencia TI que consume; la ocupación es la parte que está alquilada y
  cobra. La primera cambia los costes y la segunda los ingresos.
- **TIR indefinida o ambigua.** Se usa la regla de los signos de Descartes: si los flujos no
  cambian de signo, la TIR no existe; si cambian más de una vez, puede haber varias. En los
  dos casos `tir` es `None` y `motivo_tir` explica por qué. Con un solo cambio de signo se
  calcula por bisección (error < 10⁻¹⁰).
- **Sin payback.** Si no se recupera la inversión dentro del horizonte, `payback_anios` es
  `None` y `motivo_payback` dice cuánto falta.
- **Errores claros.** Horizonte no entero o ≤ 0, tasa ≤ −1 o no numérica, precio que falta,
  lista de precios con otra longitud y horizonte mayor que la vida útil lanzan
  `ValueError`/`TypeError` con el nombre del parámetro.
- **Presupuesto frente a capacidad.** Inversión por MW = inversión (M€) ÷ potencia TI (MW).
  Si sale del `rango_inversion_meur_mw`, o si el rango falta, se añade un aviso.
- **Coste operativo declarado.** Si el CPD trae `coste_operativo_previsto_eur_anio`, se
  compara con el coste medio calculado con la misma tolerancia que el consumo (5 %). Aquí es
  un **aviso** y no un error, porque las hipótesis de coste son inciertas.
- **Comparar escenarios.** La métrica es el **VAN a 10 años con la misma tasa de
  descuento**: `ordenar_escenarios` ordena de mayor a menor VAN y da error si los escenarios
  tienen distinto horizonte o tasa. El VAN se elige porque está en euros, siempre existe y
  no tiene el problema de varias TIR.
- **Sensibilidad.** `sensibilidad` repite el cálculo para varios precios de la electricidad
  y varias utilizaciones, y devuelve una tabla con el VAN, la TIR, el ROI y el payback de
  cada combinación.

## Límites

- No hay impuestos (impuesto de sociedades), financiación (préstamos) ni amortización
  fiscal: los flujos son antes de impuestos.
- No hay valor residual: con 10 años de horizonte y 20 de vida útil, el VAN es prudente
  (se avisa).
- La inversión se hace entera en el año 0 y no se reinvierte en equipos durante el
  horizonte.
- Todas las hipótesis económicas están pendientes de fuente: hasta que se rellenen, solo
  se pueden comprobar las fórmulas con los ejemplos de los tests.
- El cuadro de mandos sigue usando su estimación provisional (`AVISO_COSTES` en
  `src/cuadro_mandos/contrato.py`). Conectarlo con este módulo es de las issues #63 y #64.

## Qué falta para cerrar la issue #62

- Fuentes de las hipótesis económicas de la tabla de arriba.
- Integrar la previsión de precios de la issue #60 (lista de precios por año).
- Ejecutar los tests y anotar el resultado en `docs/evidencias/P13.md`.
