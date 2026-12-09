# Simulador del CPD · versión de Pol

> Visión de conjunto de los modelos de Pol y cómo compararlos con los de Olalla: [guia_modelos_pol.md](guia_modelos_pol.md).

`src/simulador_pol.py` calcula **cuánta energía y agua gasta el CPD (#61)** y **si es rentable (#62)**
en cada uno de los 8.132 municipios, con lo que elige el usuario: inversión, años y refrigeración. La
versión del grupo irá en `src/simulador.py`, que ahora está vacío.

Todo va en **euros de hoy**, sin inflación, y con supuestos que se pueden cambiar en `config/config.yaml`
(secciones `simulador` y `economia`) sin tocar el código.

## Consumos (#61)

| Paso | Fórmula |
|---|---|
| Potencia TI | inversión ÷ 15 M€/MW (el CPD de referencia: 450 M€ para 30 MW) |
| Energía TI al año | potencia × utilización × 8.760 h |
| Energía total | energía TI × PUE |
| Generación propia | solar (5 MW por cada 30 MW de TI) × 8.760 h × 0,18 |
| Energía de la red | energía total − generación propia |
| Agua | energía TI × WUE (MWh × litros por kWh = m³) |
| Emisiones | energía de la red × 0,115 t de CO₂/MWh (REE, 2025) |
| Empleo | 4 personas por MW (120 para 30 MW en el CPD de referencia) |

**El clima cambia el consumo.** El PUE y el WUE de cada refrigeración valen a 15 °C de temperatura media.
Por cada grado de más, suben:

| Refrigeración | PUE a 15 °C | PUE por °C | WUE a 15 °C (l/kWh) | WUE por °C |
|---|---|---|---|---|
| Aire | 1,50 | +0,020 | 0,20 | 0 % |
| Evaporativa | 1,35 | +0,010 | 1,20 | +6 % |
| Adiabática | 1,25 | +0,012 | 0,50 | +5 % |
| Inmersión | 1,10 | +0,003 | 0,05 | 0 % |

El PUE nunca baja de 1,03. Es un supuesto sencillo y documentado: el aire es el que más depende del
calor y la inmersión, el que menos.

**Peso sobre la demanda local:** energía de la red del CPD ÷ demanda eléctrica estimada del municipio.
- Si esa demanda no se conoce o es 0, no se da porcentaje (queda vacío), para no engañar.
- La demanda municipal es una estimación a partir de la de su comunidad (REE), y se marca
  (`demanda_local_estimada`).

## Rentabilidad (#62)

Flujos de caja de cada año, en M€:

| Concepto | Cálculo |
|---|---|
| Año 0 | − inversión |
| Ingresos | potencia × 1.000 kW × ocupación × 300 €/kW al mes × 12 |
| Luz | energía de la red × (precio del mercado del año + 15 €/MWh de peajes) |
| Agua | agua × coste del agua del municipio (€/m³) |
| Personal | 4 personas por MW × 55.000 €, ajustado por la renta del municipio (entre ×0,8 y ×1,25 de la mediana) |
| Mantenimiento | 2 % de la inversión al año |

- **Ocupación:** 40 % el primer año, 65 % el segundo y 85 % desde el tercero. La energía TI sigue a la
  ocupación.
- **Precio de la luz:** entra como dato, un valor por año. Puede salir de la previsión de Pol
  (`previsiones_pol.precio_anual`), de la de Olalla o de un escenario fijo.

De los flujos salen:

| Indicador | Qué es | Cuándo no se puede dar |
|---|---|---|
| VAN | Valor actual neto con una tasa de descuento del 8 % real | Siempre se da |
| TIR | La tasa que hace el VAN 0 | Indefinida si los flujos no cambian de signo; ambigua si cambian más de una vez. Se avisa |
| ROI | (suma de los flujos − inversión) ÷ inversión, sin descontar | Si no hay inversión |
| Años para recuperar la inversión | Cuándo la suma acumulada pasa a positivo (con decimales) | «No se recupera en N años», con aviso |

**Errores claros:**
- años que no son un entero entre 1 y 50;
- falta de un precio válido para algún año;
- una tasa fuera de (−1, 1];
- una utilización fuera de (0, 1];
- un PUE menor que 1.

Si la inversión da menos de 1 MW o más de 300 MW, se avisa de que el presupuesto no cuadra con un CPD.

## Resultados con el CPD de referencia (450 M€, 30 MW, 20 años, evaporativa)

| Precio de la luz | VAN mediano | VAN del mejor y del peor municipio | TIR mediana | Municipios con VAN > 0 |
|---|---|---|---|---|
| Media de 2025 (65,3 €/MWh) | 12,6 M€ | 32,8 y −14,3 M€ | 8,3 % | 7.254 de 8.132 |
| Media de 2016 a 2025 (72,8 €/MWh) | −7,7 M€ | 13,0 y −35,1 M€ | 7,8 % | 1.483 |
| Previsión año a año (161 €/MWh en 2027 y 79 desde 2028) | −34,2 M€ | −12,8 y −62,4 M€ | 7,1 % (por debajo del 8 % pedido) | 0, pero todos recuperan la inversión en unos 10 años |

- **Los mejores sitios** son municipios frescos, con agua barata y sueldos más bajos (Cárdenas y
  Hormilleja, en La Rioja). **Los peores**, municipios calurosos con el agua cara (Bunyola y Es Migjorn
  Gran, en Baleares). El orden de los municipios es casi el mismo con cualquier precio: el precio sube o
  baja la rentabilidad de todos a la vez.
- **Lo que más pesa es el precio de la luz y la ocupación.** En Madrid, con la media de 2025:
  - un 30 % menos de precio da 65,7 M€ de VAN y un 30 % más, −40,2 M€;
  - un 30 % menos de ocupación da −170,2 M€.
- **La refrigeración también pesa.** En Madrid, con la media de 2025, el VAN es de −10,3 M€ con aire,
  12,8 M€ con evaporativa, 31,4 M€ con adiabática y 59,9 M€ con inmersión.
- **Un CPD de 30 MW consume más que casi cualquier municipio:** el peso mediano sobre la demanda local
  es de unas 80 veces la de todo el municipio. Solo las ciudades grandes lo absorben.

## Limitaciones

- Los ingresos (300 €/kW al mes) son un supuesto: el CPD de referencia incluye servidores, así que vende
  servicios de nube y alojamiento, no solo espacio. Hay que acordarlo en el equipo.
- El precio de la luz es el mismo en toda España: la diferencia entre municipios sale del clima, el agua
  y los sueldos. No hay datos de precio del suelo ni de coste de conexión a la red por municipio.
- El ajuste del PUE y el WUE por clima es lineal y aproximado.
- La previsión del precio es la parte menos fiable (ver [previsiones_pol.md](previsiones_pol.md)); por
  eso se dan escenarios y sensibilidad.

## Pruebas

`tests/test_simulador_pol.py` tiene 27 pruebas:
- **consumos:** 1 MW × 8.760 h = 8.760 MWh, PUE, agua, WUE 0, utilización y potencia no válidas,
  generación propia, clima, peso sobre la demanda local y columnas para el cuadro de mandos;
- **rentabilidad:** el ROI del 20 % del ejemplo de la issue, un VAN independiente, la TIR, los años para
  recuperar la inversión, «no se recupera», TIR indefinida y ambigua, tasa, horizonte y precios no
  válidos, sensibilidad, clima y agua, y presupuesto que no cuadra;
- **datos reales:** los 8.132 municipios.

Resultados en [evidencias/P12_pol.md](evidencias/P12_pol.md) y [evidencias/P13_pol.md](evidencias/P13_pol.md).
