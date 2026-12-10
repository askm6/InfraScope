"""Pantalla «Cómo funciona»: las ideas y fórmulas de InfraScope en lenguaje sencillo.

Pocas palabras técnicas y fáciles: de cada una, qué es, su fórmula, qué significa cada letra y dónde se
ve en la app o en el proyecto. Es texto fijo: no lee datos ni calcula nada (el cuadro de mandos nunca
hace ingeniería de datos). El detalle completo está en la documentación del proyecto.
"""
from dataclasses import dataclass

import streamlit as st

from src.cuadro_mandos import componentes as ui
from src.cuadro_mandos.idioma import traducir as tr


@dataclass(frozen=True)
class Concepto:
    """Una idea del proyecto. `formula` es HTML sencillo (variables en cursiva, subíndices y potencias):
    st.markdown no dibuja LaTeX dentro del HTML propio de la app."""
    clave: str
    icono: str
    nombre: str
    que_es: str
    formula: str
    letras: str
    donde: str


CONCEPTOS = (
    Concepto(
        "nota", "grade", "Nota de viabilidad",
        "Cada dato del municipio se pasa a una escala de 0 a 100 (0 = el peor de España, 100 = el mejor). "
        "Con esos datos se puntúa cada criterio (energía, agua, clima…) y se hace una media ponderada: "
        "cada criterio cuenta según lo que pesa en tu prioridad.",
        "nota = <i>w</i><sub>1</sub> × <i>N</i><sub>1</sub> + <i>w</i><sub>2</sub> × <i>N</i><sub>2</sub> + … "
        "+ <i>w</i><sub>8</sub> × <i>N</i><sub>8</sub>",
        "N = nota de cada criterio (de 0 a 100) · w = lo que pesa (los pesos suman 1)",
        "El color del mapa y el bloque «Por qué saca esta nota» de la ficha.",
    ),
    Concepto(
        "regresion_lineal", "trending_up", "Regresión lineal",
        "Dibuja la recta que mejor pasa por una nube de puntos. Sirve para ver si un dato sube o baja "
        "cuando cambia otro, y cuánto. Por ejemplo, cuánto cambia la demanda de luz de un año al siguiente.",
        "<i>y</i> = <i>a</i> + <i>b</i> × <i>x</i>",
        "b = pendiente: cuánto cambia y por cada unidad de x · a = punto de partida · "
        "R² = qué parte de los cambios explica la recta (de 0 a 1)",
        "En el análisis de datos: la tendencia de la demanda eléctrica de España.",
    ),
    Concepto(
        "correlacion", "scatter_plot", "Correlación",
        "Mide si dos datos se mueven juntos. Va de −1 a +1: cerca de +1, cuando uno sube el otro también; "
        "cerca de −1, al revés; cerca de 0, no van juntos. Que dos datos vayan juntos no quiere decir que "
        "uno cause el otro.",
        "−1 ← <i>ρ</i> → +1",
        "ρ (rho) = correlación de Spearman: compara el puesto de cada municipio en las dos listas",
        "En el análisis de datos: qué indicadores van juntos, para no contar dos veces lo mismo en la nota.",
    ),
    Concepto(
        "significancia", "verified", "Significancia estadística",
        "Dice si un resultado es de fiar o podría ser casualidad. Se mide con el p-valor: la probabilidad "
        "de ver una diferencia así de grande si en realidad no hubiera ninguna.",
        "p-valor &lt; 0,05 → significativo",
        "Por debajo de 0,05 (5 %), es muy poco probable que sea casualidad. Por encima, no se puede afirmar.",
        "En el análisis de datos: si los municipios con CPD sacan de verdad mejor nota o si el modelo "
        "mejora de verdad a la regla «más población, más CPD».",
    ),
    Concepto(
        "regresion_logistica", "hub", "Regresión logística",
        "Es el modelo de aprendizaje automático del proyecto. Aprende de los municipios que ya tienen un "
        "CPD y le da a cada municipio un número de 0 a 1: cuánto se parece a ellos.",
        "<i>p</i> = 1 / (1 + <i>e</i><sup>−(<i>b</i><sub>0</sub> + <i>b</i><sub>1</sub><i>x</i><sub>1</sub> "
        "+ … + <i>b</i><sub><i>n</i></sub><i>x</i><sub><i>n</i></sub>)</sup>)",
        "x = datos del municipio (población, demanda de luz…) · b = lo que pesa cada dato, aprendido de "
        "los ejemplos · p = parecido, de 0 (nada) a 1 (mucho). La app enseña el puesto de p: un 80 % "
        "quiere decir que se parece más que el 80 % de los municipios, no que sea una probabilidad.",
        "«Similitud con CPD reales» en la ficha del municipio.",
    ),
    Concepto(
        "prevision", "timeline", "Previsión con series temporales",
        "Aprende cómo cambian los datos mes a mes (si suben con los años y qué se repite cada año, como el "
        "pico de luz en verano) para seguir la serie diez años. Se esconden los dos últimos años, se "
        "prueban varios modelos y gana el que menos se equivoca en ellos.",
        "previsión = nivel + tendencia + estacionalidad",
        "Es la idea de Holt-Winters. El error se mide con el RMSE: cuánto se aleja, de media, lo previsto "
        "de lo real.",
        "«Demanda de luz en…» en la ficha: la línea continua está comprobada con datos reales; "
        "la discontinua es la previsión.",
    ),
    Concepto(
        "van_tir", "payments", "VAN y TIR",
        "El VAN suma lo que deja el centro de datos cada año, pasado a euros de hoy, y le resta la "
        "inversión: si sale positivo, compensa. La TIR es la rentabilidad al año con la que el VAN "
        "daría justo 0.",
        "VAN = −inversión + <i>F</i><sub>1</sub>/(1+<i>r</i>) + <i>F</i><sub>2</sub>/(1+<i>r</i>)<sup>2</sup> "
        "+ … + <i>F</i><sub><i>n</i></sub>/(1+<i>r</i>)<sup><i>n</i></sup>",
        "F = dinero que entra menos el que sale cada año · r = lo que se pide que rinda el dinero al año · "
        "n = años",
        "«Tu centro de datos aquí» en la ficha (VAN, TIR y años de recuperación) y, debajo del coste, en el "
        "ranking.",
    ),
    Concepto(
        "pue_wue", "ac_unit", "PUE y WUE",
        "Miden lo eficiente que es enfriar los servidores. El PUE dice cuánta luz gasta el edificio entero "
        "por cada kWh de los servidores; el WUE, cuántos litros de agua.",
        "PUE = energía total ÷ energía TI<br>WUE = litros de agua ÷ kWh TI",
        "TI = los equipos informáticos (los servidores). Un PUE de 1 sería perfecto: nada se gasta fuera de "
        "ellos. Cuanto más bajos, mejor.",
        "El paso «¿Cómo se enfría?» de «Tu proyecto».",
    ),
)

CSS = """
<style>
.conceptos { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(330px, 100%), 1fr)); gap: 14px;
  margin-top: 6px; }
/* min-width: 0 deja encoger la tarjeta en pantallas estrechas: si una fórmula no cabe, solo ella se desplaza */
.concepto { border: 1px solid var(--borde); border-radius: 16px; padding: 16px 18px 14px; background: var(--campo);
  display: flex; flex-direction: column; gap: 8px; min-width: 0; }
.concepto-cabeza { display: flex; align-items: center; gap: 10px; }
.concepto-cabeza .material-symbols-rounded { color: var(--acento); background: var(--acento-suave); border-radius: 10px;
  padding: 5px; }
.concepto-cabeza b { font-size: 1rem; }
.concepto p { margin: 0; font-size: 0.84rem; line-height: 1.5; color: var(--texto); text-wrap: pretty; }
.concepto .formula { font-family: var(--serif); font-size: 1.16rem; line-height: 1.5; padding: 9px 12px; border-radius: 10px;
  background: var(--panel-solido); border: 1px solid var(--borde); overflow-x: auto; white-space: nowrap; }
.concepto .formula sub, .concepto .formula sup { font-size: 0.72em; }
.concepto .formula sup { font-size: 0.82em; }
.concepto .formula sup sub { font-size: 0.8em; }
.concepto .letras { font-size: 0.76rem; color: var(--suave); line-height: 1.45; }
.concepto .donde { display: flex; gap: 6px; align-items: flex-start; font-size: 0.78rem; color: var(--suave);
  border-top: 1px solid var(--borde); padding-top: 8px; margin-top: auto; }
.concepto .donde .material-symbols-rounded { color: var(--acento); flex-shrink: 0; }
</style>"""


def tarjeta(concepto):
    """HTML de un concepto: nombre, qué es, fórmula, qué es cada letra y dónde se ve."""
    return (f"<article class='concepto' id='concepto-{concepto.clave}'>"
            f"<div class='concepto-cabeza'>{ui.icono(concepto.icono, 20)}<b>{tr(concepto.nombre)}</b></div>"
            f"<p>{tr(concepto.que_es)}</p>"
            f"<div class='formula'>{tr(concepto.formula)}</div>"
            f"<div class='letras'>{tr(concepto.letras)}</div>"
            f"<div class='donde'>{ui.icono('location_on', 15)}<span>{tr(concepto.donde)}</span></div></article>")


def dibujar():
    with st.container(key="vista_conceptos"):
        texto = tr("Las palabras técnicas del proyecto en lenguaje sencillo: qué son, su fórmula y dónde las ves. "
                   "El detalle completo está en la documentación.")
        ui.html(f"{CSS}<div class='cejilla'>{tr('Cómo funciona')}</div>"
                f"<div class='titular'>{tr('InfraScope')} <em>{tr('en ocho ideas')}</em></div>"
                f"<div class='aviso' style='margin:2px 0 14px'>{texto}</div>"
                "<div class='conceptos'>" + "".join(tarjeta(c) for c in CONCEPTOS) + "</div>")
