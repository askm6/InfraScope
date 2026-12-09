"""Pantalla Modelos (issue #64): qué tal funciona cada modelo y cómo leerlo, con el escenario elegido.

Cuatro pestañas: la nota de viabilidad (#56), el clasificador de sitios parecidos a los CPD que ya existen
(#58/#59), las previsiones (#60) y la rentabilidad (#62). Solo lee lo que escribe cada modelo al entrenarse; si
falta algo, dice qué orden lo crea.
"""
from dataclasses import replace
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.cuadro_mandos import componentes as ui
from src.cuadro_mandos import datos
from src.cuadro_mandos import escenario
from src.cuadro_mandos import graficos
from src.cuadro_mandos import modelos_reales
from src.cuadro_mandos.datos import Fuente, c

REFERENCIA = "estacional_ingenuo"
NOMBRES_SERIES = {"precio_luz": "Precio de la luz", "demanda_electrica": "Demanda de España",
                  "demanda_electrica_ccaa": "Demanda por comunidad", "renovable_pct": "% renovable por comunidad",
                  "embalses_pct": "Embalses por cuenca"}
CSS = """<style>
.tabla-modelos { display: grid; font-size: 0.8rem; margin: 6px 0 4px; }
.tabla-modelos > span { padding: 6px 10px 6px 0; border-bottom: 1px solid var(--borde); font-variant-numeric: tabular-nums; }
.tabla-modelos .cab { font-size: 0.62rem; letter-spacing: 0.1em; text-transform: uppercase; color: var(--suave); font-weight: 600; }
.tabla-modelos .elegido { font-weight: 700; color: var(--acento); }
.lectura { display: grid; gap: 6px; margin-top: 8px; }
</style>"""


def _tabla(cabecera, filas, elegida=None):
    """Tabla HTML simple: `filas` es una lista de listas de textos; la fila `elegida` va resaltada."""
    columnas = f"grid-template-columns: minmax(0, 1.6fr) repeat({len(cabecera) - 1}, minmax(0, 1fr))"
    celdas = [f"<span class='cab'>{escape(t)}</span>" for t in cabecera]
    for i, fila in enumerate(filas):
        clase = " class='elegido'" if i == elegida else ""
        celdas += [f"<span{clase}>{t}</span>" for t in fila]
    return f"<div class='tabla-modelos' style='{columnas}'>" + "".join(celdas) + "</div>"


def _lectura(*frases):
    return "<div class='lectura'>" + "".join(ui.nota_aviso(f) for f in frases) + "</div>"


# ---------------- Nota de viabilidad ----------------

def _nota(proyecto, estilo):
    tabla = datos.municipios(proyecto)
    notas = tabla.loc[tabla["apto"], "nota"]
    tramos = [(notas >= 7).sum(), ((notas >= 5) & (notas < 7)).sum(), (notas < 5).sum()]
    piezas = [ui.metrica("Nota más baja", ui.numero(notas.min()), "de 10"),
              ui.metrica("Mediana", ui.numero(notas.median()), "de 10"),
              ui.metrica("Nota más alta", ui.numero(notas.max()), "de 10"),
              ui.metrica("Datos insuficientes", ui.numero((~tabla["datos_suficientes"]).sum(), 0),
                         f"de {ui.numero(len(tabla), 0)} municipios")]
    origen = ("la nota provisional de la vista previa (reescalada de 0 a 10)" if proyecto.fuente is Fuente.PREVIA
              else "la nota de src/scoring.py (de 1 a 10, sin estirar)")
    ui.html(ui.seccion("Cómo se reparte") + ui.rejilla(piezas)
            + f"<div class='aviso' style='margin-top:6px'>Con {escape(origen)} y la prioridad del escenario: "
            f"{ui.numero(tramos[0], 0)} municipios aptos muy recomendables, {ui.numero(tramos[1], 0)} con reservas y "
            f"{ui.numero(tramos[2], 0)} poco recomendables.</div>")
    _nota_frente_a_cpd(proyecto, tabla)
    ui.html(ui.seccion("Cómo se parecen las dimensiones entre sí"))
    st.plotly_chart(_correlaciones(tabla, estilo), width="stretch", config={"displayModeBar": False},
                    key="correlaciones_dimensiones")
    ui.html(_lectura("Correlación de Spearman entre las notas de las 8 dimensiones en los 8.132 municipios: cerca de 1, "
                     "las dos suben a la vez; cerca de 0, no tienen que ver. Si dos dimensiones se parecieran mucho, "
                     "contarían dos veces lo mismo en la nota."))


def separacion(notas, positivos):
    """AUC: la probabilidad de que un municipio con CPD, cogido al azar, saque más nota que uno sin CPD (0,5 = al
    azar; los empates cuentan la mitad). Es la U de Mann-Whitney dividida entre el número de parejas."""
    rangos = notas.rank()
    n_con, n_sin = int(positivos.sum()), int((~positivos).sum())
    return (rangos[positivos].sum() - n_con * (n_con + 1) / 2) / (n_con * n_sin)


def _lectura_separacion(auc):
    if auc >= 0.7:
        return f"Con esta prioridad la nota separa bien los sitios que ya tienen CPD (AUC de {ui.numero(auc, 2)}): salen arriba."
    if auc >= 0.55:
        return f"Con esta prioridad la nota separa poco los sitios que ya tienen CPD (AUC de {ui.numero(auc, 2)}; 0,5 sería al azar)."
    if auc > 0.45:
        return f"Con esta prioridad la nota no distingue los sitios que ya tienen CPD (AUC de {ui.numero(auc, 2)}, como al azar)."
    return f"Con esta prioridad la nota da peor nota a los sitios que ya tienen CPD que al resto (AUC de {ui.numero(auc, 2)})."


NO_INDEPENDIENTE = ("Ojo: no es una prueba independiente. La dimensión Conectividad cuenta los CPD que hay a menos "
                    "de 50 km, así que favorece a los municipios que ya tienen uno.")


def _nota_frente_a_cpd(proyecto, tabla):
    """¿Sacan buena nota los municipios que ya tienen CPD? No es independiente (Conectividad cuenta los CPD
    cercanos) y depende de la prioridad: las dos cosas se dicen, y la lectura sale de los números."""
    try:
        etiqueta = modelos_reales.municipios_con_cpd()
    except modelos_reales.ModeloNoConectado as falta:
        ui.html(_lectura(f"Sin la comparación con los CPD que ya existen: {falta}"))
        return
    con_cpd = tabla["codigo_ine"].map(etiqueta).fillna(0).astype(bool)
    auc = separacion(tabla["nota"], con_cpd)
    arriba = (tabla.loc[con_cpd, "ranking"] <= len(tabla) * 0.1).mean() * 100
    frases = [_lectura_separacion(auc) + f" El {ui.numero(arriba, 0)} % de ellos está entre el 10 % mejor de España.",
              NO_INDEPENDIENTE]
    if proyecto.prioridad != c.Prioridad.CONECTIVIDAD.name:
        conectividad = replace(proyecto, pesos=datos.pesos_como_tupla(c.Prioridad.CONECTIVIDAD.pesos),
                               prioridad=c.Prioridad.CONECTIVIDAD.name, aviso="")
        auc_conectividad = separacion(datos.municipios(conectividad)["nota"], con_cpd)
        comparacion = "sube" if auc_conectividad > auc + 0.05 else "baja" if auc_conectividad < auc - 0.05 else "queda"
        frases.append(f"Con la prioridad «Conectividad», que pesa sobre todo esa dimensión, la AUC {comparacion} "
                      f"{'en' if comparacion == 'queda' else 'a'} {ui.numero(auc_conectividad, 2)}. La nota mide lo que "
                      "tú priorizas; el clasificador, el parecido con lo que ya existe.")
    ui.html(ui.seccion("¿Sacan buena nota los sitios que ya tienen CPD?")
            + ui.rejilla([ui.metrica("Mediana con CPD", ui.numero(tabla.loc[con_cpd, "nota"].median()),
                                     f"({int(con_cpd.sum())} municipios)"),
                          ui.metrica("Mediana sin CPD", ui.numero(tabla.loc[~con_cpd, "nota"].median()),
                                     f"({ui.numero(int((~con_cpd).sum()), 0)})"),
                          ui.metrica("Separación (AUC)", ui.numero(auc, 2), "0,5 = al azar"),
                          ui.metrica("Entre el 10 % mejor", ui.numero(arriba, 0), "% de los que tienen CPD")])
            + _lectura(*frases))


def _correlaciones(tabla, estilo):
    dimensiones = list(c.Dimension)
    matriz = tabla[[d.columna for d in dimensiones]].corr(method="spearman").round(2)
    etiquetas = [d.etiqueta for d in dimensiones]
    figura = go.Figure(go.Heatmap(z=matriz.to_numpy(), x=etiquetas, y=etiquetas, zmin=-1, zmax=1,
                                  colorscale="RdBu", text=matriz.to_numpy(), texttemplate="%{text:.2f}",
                                  hovertemplate="%{y} y %{x}: %{z:.2f}<extra></extra>",
                                  colorbar=dict(thickness=10, len=0.8)))
    figura.update_yaxes(autorange="reversed")
    return graficos.tema(figura, estilo, alto=420)


# ---------------- Clasificador ----------------

def _clasificador(estilo):
    try:
        modelo = modelos_reales.evaluacion_clasificador()
    except modelos_reales.ModeloNoConectado as falta:
        ui.html(_lectura(f"Aún no hay clasificador. {falta}"))
        return
    metricas = pd.DataFrame(modelo["metricas"]).sort_values("pr_auc_validacion", ascending=False, ignore_index=True)
    if not metricas["elegido"].any():
        ui.html(_lectura("El archivo del clasificador no dice qué candidato se eligió: vuelve a entrenarlo con "
                         "python -m src.modelos_pol."))
        return
    elegido = metricas.index[metricas["elegido"]][0]
    filas = [[escape(m["candidato"]), escape(m["autor"]), ui.numero(m["pr_auc_validacion"], 3),
              ui.numero(m["roc_auc_validacion"], 3), f"{m['aciertos_10_validacion']} de 10", ui.numero(m["roc_auc_prueba"], 3)]
             for _, m in metricas.iterrows()]
    tamanos, positivos = modelo["tamanos"], modelo["positivos"]
    final = metricas.loc[elegido]
    ui.html(ui.seccion("Los candidatos")
            + _tabla(["Candidato", "Autor", "PR-AUC valid.", "ROC-AUC valid.", "Aciertos top 10", "ROC-AUC prueba"],
                     filas, elegido)
            + f"<div class='aviso'>Reparto 60/20/20 estratificado: {ui.numero(tamanos[0], 0)} municipios para entrenar "
            f"({positivos[0]} con CPD), {ui.numero(tamanos[1], 0)} para validar ({positivos[1]}) y "
            f"{ui.numero(tamanos[2], 0)} para la prueba final ({positivos[2]}). Se elige con la validación (en 5 partes) "
            "y la prueba solo se mira al final. Gana el de más PR-AUC en la validación (la primera columna): con tan pocos "
            "municipios con CPD, premia acertar arriba de la lista, que es lo que importa para recomendar.</div>")
    ui.html(_lectura(
        f"Elegido: {final['candidato']}. Su ROC-AUC en la prueba es {ui.numero(final['roc_auc_prueba'], 3)}: "
        "si se coge al azar un municipio con CPD y otro sin él, el modelo da más probabilidad al que lo tiene en ese "
        "porcentaje de las veces (0,5 sería tirar una moneda).",
        f"Hay muy pocos municipios con CPD ({sum(positivos)} de {ui.numero(sum(tamanos), 0)}, un "
        f"{ui.numero(sum(positivos) / sum(tamanos) * 100, 1)} %). Por eso el PR-AUC se compara con esa proporción, que es "
        f"lo que sacaría tirar una moneda: el elegido saca {ui.numero(final['pr_auc_validacion'], 3)} en la validación "
        f"frente a {ui.numero(sum(positivos) / sum(tamanos), 3)}. Con tan pocos casos, la precisión sube y baja mucho "
        "con un solo acierto.",
        "La probabilidad de la app está corregida a la proporción real: se lee como «cuánto se parece a los sitios "
        "que ya tienen CPD», no como un permiso.",
        "No dice dónde hay que construir: aprende dónde se ha construido hasta ahora."))
    _importancias(modelo["importancias"], estilo)


def _importancias(importancias, estilo):
    tabla = pd.DataFrame(importancias).head(10).iloc[::-1]
    figura = go.Figure(go.Bar(x=tabla["importancia"], y=tabla["variable"], orientation="h",
                              marker_color=graficos.SERIES[1], hovertemplate="%{y}: %{x:.3f}<extra></extra>"))
    figura.update_xaxes(title_text="cuánto empeora la PR-AUC si se baraja la variable")
    ui.html(ui.seccion("Lo que más pesa en el clasificador"))
    st.plotly_chart(graficos.tema(figura, estilo, alto=340), width="stretch",
                    config={"displayModeBar": False}, key="importancias_clasificador")
    primeras = pd.DataFrame(importancias).head(2)["variable"].tolist()
    ui.html(_lectura("Importancia por permutación en la validación: se desordena una variable y se mira cuánto peor "
                     f"acierta el modelo. Las que más pesan son {' y '.join(primeras)}."))


# ---------------- Previsiones ----------------

def _previsiones():
    try:
        metricas = modelos_reales.metricas_previsiones()
    except modelos_reales.ModeloNoConectado as falta:
        ui.html(_lectura(f"Aún no hay previsiones. {falta}"))
        return
    elegidos = metricas[metricas["elegido"]].set_index(["serie", "ambito"])
    referencia = metricas[metricas["candidato"] == REFERENCIA].set_index(["serie", "ambito"])["mae_prueba"]
    elegidos = elegidos.assign(referencia=referencia, mejora=elegidos["mae_prueba"] < referencia)
    filas = []
    for serie, grupo in elegidos.groupby(level="serie"):
        frecuente = grupo["candidato"].value_counts()
        mejora = (1 - grupo["mae_prueba"] / grupo["referencia"]).median() * 100
        filas.append([escape(NOMBRES_SERIES.get(serie, serie)), str(len(grupo)),
                      f"{int(grupo['mejora'].sum())} de {len(grupo)}", escape(frecuente.index[0]),
                      f"{ui.numero(mejora, 0)} %"])
    autores = metricas[metricas["elegido"]]["autor"].value_counts()
    sin_mejora = [NOMBRES_SERIES.get(serie, serie) for serie, grupo in elegidos.groupby(level="serie")
                  if not grupo["mejora"].any()]
    final = (f"En {' y en '.join(n[0].lower() + n[1:] for n in sin_mejora)}, el elegido no gana a la referencia en la prueba: ver sus límites "
             "en la pantalla Previsiones." if sin_mejora else "En todos los tipos de serie gana en alguna.")
    ui.html(ui.seccion("Contra repetir el año anterior")
            + _tabla(["Serie", "Ámbitos", "Mejora a la referencia", "Modelo más elegido", "Mejora mediana"], filas)
            + _lectura(
                f"El elegido mejora a la referencia en la prueba en {int(elegidos['mejora'].sum())} de {len(elegidos)} "
                "series. La referencia es repetir el mismo mes del año anterior: un modelo que no la gana no aporta.",
                "La prueba es el 20 % más reciente de cada serie y no se usa para elegir: el modelo se elige con la "
                "validación año a año (entrenar hasta cada diciembre y predecir el año siguiente).",
                "Autores de los elegidos: " + ", ".join(f"{a} en {n}" for a, n in autores.items()) + ". " + final))


# ---------------- Rentabilidad ----------------

def _rentabilidad(proyecto):
    from src import simulador_pol
    supuestos = simulador_pol.economia()
    filas = [["Tasa de descuento (real, sin inflación)", f"{ui.numero(supuestos['tasa_descuento'] * 100, 0)} %"],
             ["Ingreso por kW de TI ocupado", f"{ui.numero(supuestos['ingreso_kw_mes_eur'], 0)} € al mes"],
             ["Ocupación los años 1, 2 y 3", " · ".join(f"{ui.numero(o * 100, 0)} %" for o in supuestos["ocupacion"])],
             ["Coste por persona", f"{ui.numero(supuestos['sueldo_medio_eur'], 0)} € al año (según la renta)"],
             ["Mantenimiento", f"{ui.numero(supuestos['mantenimiento_pct_inversion'] * 100, 0)} % de la inversión al año"],
             ["Peajes de la red", f"{ui.numero(supuestos['peaje_red_eur_mwh'], 0)} €/MWh"]]
    ui.html(ui.seccion("Supuestos del simulador (config.yaml)") + _tabla(["Supuesto", "Valor"], filas))
    if proyecto.fuente is not Fuente.REAL:
        ui.html(_lectura("La rentabilidad (VAN, TIR y recuperación) sale en modo Real: elígelo en el círculo de "
                         "perfil, arriba a la derecha."))
        return
    tabla = datos.municipios(proyecto)
    aptos = tabla[tabla["apto"]]
    rentables = (aptos["van_meur"] > 0).sum()
    tasa = ui.numero(supuestos["tasa_descuento"] * 100, 0)
    resultado = (f"Con este escenario ningún sitio llega a la rentabilidad pedida: la TIR mediana es del "
                 f"{ui.numero(aptos['tir_pct'].median())} % y hace falta un {tasa} %. No es un fallo de la app, es lo "
                 "que dan los supuestos, que aún se tienen que acordar en el equipo (docs/simulacion_pol.md)."
                 if rentables == 0 else
                 f"{ui.numero(rentables, 0)} sitios superan el {tasa} % pedido. Los supuestos aún se tienen que acordar "
                 "en el equipo (docs/simulacion_pol.md).")
    tir, recuperan = aptos["tir_pct"].dropna(), aptos["anios_recuperacion"].dropna()
    ui.html(ui.rejilla([ui.metrica("Con VAN positivo", ui.numero(rentables, 0), f"de {ui.numero(len(aptos), 0)} aptos"),
                        ui.metrica("VAN mediano", ui.numero(aptos["van_meur"].median()), "M€"),
                        ui.metrica("TIR mediana", ui.numero(tir.median()) if len(tir) else "—", "%" if len(tir) else ""),
                        ui.metrica("Recuperación mediana", ui.numero(recuperan.median()),
                                   f"años ({ui.numero(len(recuperan), 0)} sitios la recuperan)") if len(recuperan) else
                        ui.metrica("Recuperan la inversión", "Ninguno", f"en {proyecto.anios} años")])
            + _lectura("Según la sensibilidad del simulador (docs/simulacion_pol.md), lo que más pesa en el VAN es el "
                       "precio de la luz y la ocupación. En el simulador la luz cuesta lo mismo en toda España, así que "
                       "las diferencias entre municipios salen del clima, el agua y los sueldos.", resultado))


PESTANAS = ("Nota de viabilidad", "Clasificador", "Previsiones", "Rentabilidad")


def dibujar(proyecto, estilo):
    with st.container(key="vista_modelos"):
        ui.html(f"{ui.estilos(CSS, escenario.CSS)}{escenario.tira(proyecto)}<div class='titular'>Cómo de buenos son <em>los modelos</em></div>"
                "<div class='aviso' style='margin:2px 0 6px'>Los modelos que aprenden (el clasificador y las "
                "previsiones) se evaluaron con datos que no vieron al entrenarse; la nota, con los CPD que ya existen. "
                "Aquí están sus resultados y cómo leerlos.</div>")
        nota, clasificador, previsiones, rentabilidad = st.tabs(PESTANAS)
        with nota:
            _nota(proyecto, estilo)
        with clasificador:
            _clasificador(estilo)
        with previsiones:
            _previsiones()
        with rentabilidad:
            _rentabilidad(proyecto)
