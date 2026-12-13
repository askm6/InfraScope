"""Lo que flota sobre el mapa.

- España: a la izquierda, una tarjeta con el titular, el mejor sitio de España, cómo leer el mapa y las 10
  mejores provincias (con medallas), todo con entrada animada.
- Provincia elegida: botón para volver, la tarjeta de detalle a la derecha y la leyenda abajo a la izquierda.
"""
import re
from html import escape

import pandas as pd
import streamlit as st

from src.cuadro_mandos import componentes as ui
from src.cuadro_mandos import datos
from src.cuadro_mandos import estado
from src.cuadro_mandos import mapa
from src.cuadro_mandos import modelos_reales
from src.cuadro_mandos.datos import c
from src.cuadro_mandos.estilo import Estilo, TRAMOS_CLASE, UMBRAL_MUY, UMBRAL_RESERVAS
from src.cuadro_mandos.idioma import motivo_del_modelo, traducir as tr

TOP_ESPANA, TOP_PROVINCIA = 10, 3
CLASES = (("Muy recomendable", "67 a 100"), ("Con reservas", "44 a 67"), ("Poco recomendable", "menos de 44"))
COLOR_NOTA = {"VERDE": ("nota-verde", "Muy recomendable"),
              "NARANJA": ("nota-amarilla", "Con reservas"),
              "ROJO": ("nota-roja", "Poco recomendable")}


def _color_categoria(clase, estilo):
    oscuro = estilo is Estilo.OSCURO
    return {"nota-verde": "#62d18b" if oscuro else "#187a3d",
            "nota-amarilla": "#f2cd62" if oscuro else "#8a6500",
            "nota-roja": "#ff7777" if oscuro else "#c62828",
            "nota-protegido": "#9ba5b9" if oscuro else "#64748b"}[clase]


# ---------------- España: titular + mejores provincias + leyenda ----------------

def top(ranking, proyecto, estilo):
    mejor = ranking.iloc[0]
    todos = datos.municipios(proyecto)
    with st.container(key="top"):
        cantidad = tr("{cantidad} municipios", cantidad=ui.numero(len(todos), 0))
        ui.html(f"<div class='eyebrow'><span class='vivo'></span>{tr('Atlas de viabilidad')}"
                f"<span>{cantidad}</span></div>"
                f"<div class='titular'>{tr('Dónde construir tu')} <em>{tr('centro de datos')}</em></div>")
        ui.fila_pulsable("ganador", _ganador(mejor, proyecto), tr("Ver {nombre}", nombre=mejor["provincia"]), estado.elegir_provincia,
                         (mejor["codigo_provincia"],))
        ui.html(_como_leer(ranking, estilo)
                + f"<div class='lista-cabeza'><span class='cejilla'>{tr('Mejores provincias')}</span>"
                f"<span class='aviso'>{tr('nota de su mejor municipio')}</span></div>")
        with st.container(key="lista_top"):                  # se desplaza dentro de la tarjeta si no cabe
            for _, p in ranking.head(TOP_ESPANA).iterrows():
                ui.fila_pulsable(p["codigo_provincia"],
                                 ui.fila(p["posicion"], p["provincia"], p["municipio_recomendado"], p["nota"], estilo),
                                 tr("Ver {nombre}", nombre=p["provincia"]), estado.elegir_provincia,
                                 (p["codigo_provincia"],))
        ui.html(f"<span class='pista-uso'>{ui.icono('touch_app', 15)}"
                f"{tr('Pulsa una provincia para ver sus municipios')}</span>")


def _ganador(mejor, proyecto):
    """Tarjeta del mejor sitio de España (sello y borde dorados): se pulsa para abrir su provincia."""
    escenario = tr("{inversion} M€ · recuperar en {anios} años",
                   inversion=ui.numero(proyecto.inversion_meur, 0), anios=proyecto.anios)
    return (f"<div class='ganador'><div class='ganador-arriba'><span class='sello'>{ui.icono('trophy', 14)}"
            f"{tr('Mejor sitio de España')}</span><span class='ganador-ir'>{ui.icono('arrow_outward', 18)}</span></div>"
            f"<div class='ganador-medio'><div><b>{escape(mejor['municipio_recomendado'])}</b>"
            f"<small>{escape(mejor['provincia'])} · {escenario}</small>"
            f"</div><div class='ganador-nota'>{ui.numero(mejor['nota'])}<small>/100</small></div></div></div>")


def _clase(fila):
    """Clase del municipio, para teñir la tarjeta con su color (el brillo de arriba)."""
    if not fila["apto"]:
        return "descartado"
    return "muy" if fila["nota"] >= UMBRAL_MUY else "reservas" if fila["nota"] >= UMBRAL_RESERVAS else "poco"


def _como_leer(ranking, estilo):
    """La leyenda del mapa: una barra con el reparto de las provincias (cada tramo, de ancho proporcional a
    cuántas tiene y con su degradado, de mejor a peor) y debajo, en tres columnas, cuántas hay de cada color
    (en grande) y qué significa."""
    notas = ranking["nota"]
    cuenta = [(notas >= UMBRAL_MUY).sum(), ((notas >= UMBRAL_RESERVAS) & (notas < UMBRAL_MUY)).sum(),
              (notas < UMBRAL_RESERVAS).sum()]
    barra = "".join(f"<i style='flex:{n};background:{estilo.degradado_tramo(desde, hasta, 270)}'></i>"
                    for n, (desde, hasta) in zip(cuenta, TRAMOS_CLASE) if n)
    claves = "".join(f"<div class='clave'><i style='background:{estilo.degradado_tramo(desde, hasta)}'></i>"
                     f"<b>{n}</b><span>{tr(nombre)}</span><small>{tr(rango)}</small></div>"
                     for (desde, hasta), (nombre, rango), n in zip(TRAMOS_CLASE, CLASES, cuenta))
    return (f"<div class='reparto'><div class='cabeza'><span class='cejilla'>{tr('Cómo leer el mapa')}</span>"
            f"<span class='aviso'>{tr('más fuerte = mejor nota')}</span></div>"
            f"<div class='barra'>{barra}</div><div class='claves'>{claves}</div></div>")


# ---------------- Modo Real sin los modelos ----------------

def _fila_modelo(modelo):
    """Un modelo: qué da, si hace falta para el mapa y si está conectado (en la app no se enseñan issues)."""
    conectado = modelos_reales.conectado(modelo)
    necesario = f"<em>{tr('necesario para el mapa')}</em>" if modelo.necesario else ""
    return (f"<div class='modelo {'conectado' if conectado else 'pendiente'}'><i></i>"
            f"<div><b>{escape(tr(modelo.nombre))}</b><small>{escape(tr(modelo.da))}.</small>{necesario}</div>"
            f"<span class='issue'>{tr('listo' if conectado else 'pendiente')}</span></div>")


def modelos_pendientes(pendientes):
    """En modo Real, mientras falten modelos: en el sitio de la columna de España, qué modelos faltan, qué da
    cada uno y si está listo. En cuanto se conecten (modelos_reales.py), sale el mapa con sus notas."""
    faltan = tr(" y ").join(escape(tr(m.nombre)) for m in pendientes)
    with st.container(key="top"):                  # mismo sitio y estilo que la columna de España
        ui.html(f"<div class='eyebrow'><span class='vivo esperando'></span>{tr('Modo real')}"
                f"<span>{tr('modelos del proyecto')}</span></div>"
                f"<div class='titular'>{tr('Aquí saldrán las notas de los modelos')}</div>"
                f"<p class='resumen'>{tr('Para el mapa falta conectar {modelos}.', modelos=faltan)}</p>")
        ui.html(f"<div class='lista-cabeza'><span class='cejilla'>{tr('Los modelos')}</span>"
                f"<span class='aviso'>{tr('estado')}</span></div>"
                "<div class='modelos'>" + "".join(_fila_modelo(m) for m in modelos_reales.MODELOS) + "</div>")


# ---------------- Sin los datos preparados ----------------

# Sin mapa detrás, la tarjeta se ajusta a lo que lleva (la de España baja hasta el borde para la lista)
CSS_SIN_DATOS = """<style>
.st-key-top:has(.sin-datos) { bottom: auto !important; }
.st-key-top:has(.sin-datos) > div:last-child { margin-top: 0 !important; }
.sin-datos .coordenadas { margin-top: 4px; overflow-x: auto; }
.sin-datos .coordenadas code { font-size: 0.74rem; }
.sin-datos .aviso { margin-top: 12px; }
</style>"""


def faltan_datos(archivos):
    """Si no están los datos de data/gold/cuadro_mandos/, en el sitio de la columna de España: qué falta y la
    orden que lo prepara (en vez del error de Python)."""
    with st.container(key="top"):
        ui.html(f"{CSS_SIN_DATOS}<div class='sin-datos'>"
                "<div class='eyebrow'><span class='vivo esperando'></span>Sin datos<span>data/gold/cuadro_mandos</span></div>"
                "<div class='titular'>Faltan los datos <em>del mapa</em></div>"
                "<p class='resumen'>Prepáralos una vez desde la carpeta del proyecto (tarda unos segundos) y recarga "
                "la página:</p>"
                "<div class='coordenadas'><code>python run_pipeline.py</code></div>"
                f"<p class='aviso'>No se encuentran: {escape(', '.join(archivos))}.</p></div>")


# ---------------- Provincia elegida ----------------

def volver():
    with st.container(key="volver"):
        st.button(tr("España"), icon=":material/arrow_back:", key="volver_espana", on_click=estado.volver_a_espana)


def detalle(proyecto, ranking, estilo):
    codigo = st.session_state[estado.PROVINCIA]
    prov = ranking.set_index("codigo_provincia").loc[codigo]
    elegido = st.session_state[estado.MUNICIPIO] or prov["codigo_ine_recomendado"]
    fila = datos.fila_municipio(proyecto, elegido)
    es_mejor = elegido == prov["codigo_ine_recomendado"]
    with st.container(key="detalle"):
        _cabecera(fila, prov, len(ranking), es_mejor, estilo)
        _coordenadas(fila)
        avisos = [fila["motivo_descarte"]] if not fila["apto"] else []
        for aviso in avisos + c.dimensiones_sin_datos(fila) + c.datos_estimados(fila):
            ui.html(ui.nota_aviso(aviso_localizado(aviso)))
        cobertura = c.cobertura_datos_pct(fila, modelos_reales.pesos_de_la_nota(proyecto.pesos_dict))
        ui.html(ui.nota_aviso(tr("Cobertura de datos: {pct} % del peso de la nota tiene dato", pct=ui.numero(cobertura, 0))))
        ui.html(ui.plegable(tr("Por qué saca esta nota"),
                            ui.barras_dimensiones(fila, modelos_reales.pesos_de_la_nota(proyecto.pesos_dict), estilo)))
        _tu_cpd(fila, proyecto)
        _otros_sitios(proyecto, codigo, elegido, estilo)


def _cabecera(fila, prov, total_provincias, es_mejor, estilo):
    with st.container(horizontal=True, vertical_alignment="center", key="detalle_arriba"):
        puesto = tr("puesto {puesto} de {total}", puesto=prov["posicion"], total=total_provincias)
        ui.html(f"<div class='cejilla'>{escape(str(prov['ccaa']))} · {puesto}</div>")
        st.button("", icon=":material/close:", type="tertiary", on_click=estado.volver_a_espana,
                  help=tr("Cerrar y volver a toda España"), key="cerrar")
    provincia = escape(prov["provincia"])
    subtitulo = (tr("Mejor sitio de {provincia}: {municipio}", provincia=provincia,
                   municipio=f"<b>{escape(fila['municipio'])}</b>") if es_mejor
                 else tr("Municipio de {provincia} elegido en el mapa", provincia=provincia))
    ui.html(f"<div class='titulo t-{_clase(fila)}'>{escape(prov['provincia'] if es_mejor else fila['municipio'])}</div>"
            f"<div class='lugar'>{subtitulo}</div>"
            + ui.bloque_nota(fila["nota"], estilo,
                             [tr("Puesto {puesto} de {total} municipios",
                                 puesto=ui.numero(fila["ranking"], 0),
                                 total=ui.numero(len(datos.municipios_de_espana()), 0))]))


def _coordenadas(fila):
    izquierda, derecha = st.columns([1.6, 1], vertical_alignment="center", gap="small")
    # Sin st.code: su coloreador de código congelaba la página ~400 ms la primera vez. Un clic las
    # selecciona enteras (user-select: all) y se copian con Ctrl+C
    latitud, longitud, decimales, que_son = c.coordenadas_del_sitio(fila)     # las del modelo de Olalla
    with izquierda:
        ayuda = escape(tr("Pulsa para seleccionarlas y cópialas con Ctrl+C"), quote=True)
        ui.html(f"<div class='coordenadas' title='{ayuda}'>"
                f"{ui.icono('my_location', 15)}<code>{c.coordenadas_texto(latitud, longitud, decimales)}</code></div>")
    derecha.link_button("Maps", c.enlace_google_maps(latitud, longitud), icon=":material/map:",
                        use_container_width=True)
    prefijo = "Polígono industrial "
    if que_son.startswith(prefijo):
        poligono = fila.get("sitio_poligono")
        hectareas = fila.get("sitio_hectareas")
        superficie = "" if hectareas is None or pd.isna(hectareas) else f", {ui.numero(hectareas)} ha"
        que_son = tr("Polígono industrial {poligono}{superficie}: el que elige el modelo, el más cercano al "
                     "nudo de REE con capacidad. No se sabe si tiene parcelas libres.",
                     poligono=poligono, superficie=superficie)
    ui.html(f"<div class='aviso coordenadas-que-son'>{escape(tr(que_son))}</div>")


# Estilo de los bloques de «Tu centro de datos aquí» (solo los usa la ficha)
CSS_FICHA = """<style>
.peso { margin-top: 10px; }
.peso .nombre { display: flex; justify-content: space-between; font-size: 0.8rem; }
.peso .nombre b { font-variant-numeric: tabular-nums; }
.peso .pista { height: 4px; border-radius: 4px; background: var(--borde); margin: 5px 0 3px; overflow: hidden; }
.peso .pista div { height: 100%; border-radius: 4px; background: var(--acento); }
.peso.alto .pista div { background: var(--c-poco); }
.dato-lista { display: grid; grid-template-columns: 18px 1fr auto; gap: 8px; align-items: start;
  font-size: 0.8rem; line-height: 1.4; margin-top: 8px; color: var(--texto); }
.dato-lista > .material-symbols-rounded { color: var(--suave); }
.dato-lista.si i { color: var(--c-muy); } .dato-lista.no i { color: var(--c-poco); }
.dato-lista i { font-style: normal; }
.grafica svg { width: 100%; height: 64px; display: block; margin-top: 8px; }
.grafica polyline { fill: none; stroke: var(--acento); stroke-width: 2; }
.grafica polyline.extrapolado { stroke-dasharray: 4 4; opacity: 0.7; }
.grafica circle { fill: var(--acento); }
.grafica .ejes { display: flex; justify-content: space-between; font-size: 0.7rem; color: var(--suave); }
.que-mide { font-size: 0.74rem; color: var(--suave); margin: -4px 0 8px; line-height: 1.4; }
.lectura { display: grid; grid-template-columns: 16px 1fr; gap: 7px; margin: 8px 0 4px; padding: 8px 10px;
  border-left: 2px solid var(--acento); background: var(--acento-suave); border-radius: 0 10px 10px 0;
  font-size: 0.76rem; line-height: 1.45; color: var(--texto); }
.lectura .material-symbols-rounded { color: var(--acento); }
.pista-marca { position: relative; }
.pista-marca .marca { position: absolute; top: -3px; width: 2px; height: 10px; margin-left: -1px;
  background: var(--texto); border-radius: 1px; }
.cifras { display: flex; gap: 6px; margin-top: 10px; }
.cifras > div { flex: 1; min-width: 0; border: 1px solid var(--borde); border-radius: 10px; padding: 6px 9px;
  background: var(--campo); }
.cifras span { display: block; font-size: 0.66rem; color: var(--suave); }
.cifras b { font-size: 0.82rem; font-variant-numeric: tabular-nums; }
.variacion { display: flex; align-items: center; gap: 4px; font-size: 0.76rem; color: var(--suave); margin-top: 4px; }
.variacion.sube { color: var(--c-muy); } .variacion.baja { color: var(--nota-amarilla); }
.aviso.fuente { margin-top: 8px; font-size: 0.68rem; }
</style>"""


def _sin_dato(valor, texto):
    return tr("sin datos") if valor is None or pd.isna(valor) else texto


AVISO_ECONOMIA = "Simulador económico con las hipótesis de config.yaml, a precios constantes."


def _valor_modelo(modelo, fila, proyecto):
    """Texto de la cifra de un modelo en la ficha. «—» si el modelo no la puede dar en este municipio."""
    valor = fila[modelo.columna]
    if pd.isna(valor):
        if modelo is ui.ModeloPendiente.RECUPERACION and pd.notna(fila.get("van_meur")):
            return f"más de {modelos_reales.HORIZONTE_PLAZOS_ANIOS}"      # ni en el horizonte máximo de plazos
        return "—"
    if modelo is ui.ModeloPendiente.PROBABILIDAD:
        return ui.numero(valor * 100, 0)
    return ui.numero(valor)


def _lecturas_de_los_modelos(fila, proyecto):
    """Qué significa, en lenguaje llano, la recuperación y el VAN (si ya están)."""
    textos = []
    recuperacion = fila.get("anios_recuperacion")
    if recuperacion is not None and pd.notna(recuperacion):
        plantilla = ("Se recupera en {anios} años, dentro del plazo de {plazo}."
                     if recuperacion <= proyecto.anios else
                     "Se recupera en {anios} años, fuera del plazo de {plazo}.")
        textos.append(tr(plantilla, anios=ui.numero(recuperacion), plazo=proyecto.anios))
    van = fila.get("van_meur")
    if van is not None and pd.notna(van):
        textos.append(tr("VAN positivo: la inversión compensa.") if van >= 0 else
                      tr("VAN negativo: en {anios} años la inversión no compensa.",
                         anios=proyecto.anios))
    return "".join(ui.lectura(t) for t in textos)


def _resultados_de_los_modelos(fila, proyecto):
    """VAN, TIR, recuperación y similitud con CPD reales: como cifra si su modelo ya da la columna en la tabla
    (modo Real, modelos_reales.municipios) y como «pendiente» si no."""
    listos = [m for m in ui.ModeloPendiente if m.columna in fila.index]
    faltan = [m for m in ui.ModeloPendiente if m not in listos]
    html = ""
    if listos:
        html += ui.rejilla([ui.metrica(tr(m.titulo), _valor_modelo(m, fila, proyecto), tr(m.unidad)) for m in listos])
        html += _lecturas_de_los_modelos(fila, proyecto)
    if faltan:
        html += "<div class='pendientes'>" + "".join(ui.pendiente(m) for m in faltan) + "</div>"
    aviso = AVISO_ECONOMIA if "van_meur" in fila.index else c.AVISO_COSTES
    return html + f"<div class='aviso' style='margin-top:6px'>{tr(aviso)}</div>"


def _tu_cpd(fila, proyecto):
    """Lo que supondría el CPD del usuario en este municipio. Cada bloque responde, sin escribir la pregunta, a
    una del enunciado (impacto sobre la luz y el agua, capacidad de la red, agua, entorno, demanda futura y
    coste); cifras y barras con etiquetas cortas, sin frases explicativas."""
    f = modelos_reales.ficha_del_municipio(fila, proyecto)
    demanda = modelos_reales.demanda_de_la_comunidad(fila.get("ccaa"))
    anual = f["coste_anual_meur"]
    ui.html(CSS_FICHA + ui.plegable(tr("Tu centro de datos aquí"), ui.rejilla([
                ui.metrica(tr("Energía y agua · {anios} años", anios=proyecto.anios),
                           ui.numero(fila["coste_operativo_meur"]), "M€"),
                ui.metrica(tr("Al año"), _sin_dato(anual, ui.numero(anual or 0, 2)), "M€"),
                ui.metrica(tr("Potencia"), ui.numero(proyecto.potencia_mw), "MW"),
                ui.metrica(tr("Empleo directo · estimado"), ui.numero(f["empleo_directo"], 0), tr("personas")),
                ui.metrica(tr("Agua para refrigerar"), ui.numero(f["agua_cpd_m3"], 0), tr("m³/año")),
                ui.metrica(tr("Agua al día"), ui.numero(f["agua_cpd_m3_dia"], 0), tr("m³/día"))])
            + _resultados_de_los_modelos(fila, proyecto)))

    # ¿En qué se gasta la inversión? Reparto de los equipos principales (no se suma a la inversión)
    ui.html(ui.plegable(tr("Componentes del CPD"), _componentes(proyecto, fila)))

    # ¿Cuánto pesa sobre el municipio?
    luz = f["luz_pct"]
    detalle_luz = tr("{factor} veces la luz de todo el municipio", factor=ui.numero(luz / 100)) if luz and luz >= 100 else ""
    ui.html(ui.plegable(tr("Cuánto pesa sobre el municipio"), ui.peso(tr("Luz"), luz, detalle_luz)
                        + ui.peso(tr("Agua"), f["agua_pct"])))

    # ¿Aguantan la red eléctrica y el agua?
    cifras_red = [(tr("Pide"), f"{ui.numero(f['mw_necesarios'])} MW")]
    if f["mw_libres"] is None:
        red = ui.dato_lista("bolt", tr("Sin datos de nudos con capacidad cerca"))
    else:
        cifras_red += [(tr("Libres en el nudo"), f"{ui.numero(f['mw_libres'], 0)} MW"),
                       (tr("A"), f"{ui.numero(f['nudo_km'])} km")]
        nudo = tr("Nudo más cercano: {nudo}", nudo=escape(str(f["nudo"])))
        aviso_red = tr("Capacidad publicada por REE; no garantiza el permiso de conexión.")
        red = ui.dato_lista("bolt", nudo, f["cabe_en_la_red"]) + f"<div class='aviso'>{aviso_red}</div>"
    perdidas = fila.get("pct_perdidas_reales")
    coste_agua = fila.get("coste_unitario_eur_m3")
    cifras_agua = [(tr("Agua"), _sin_dato(coste_agua, ui.numero(coste_agua or 0, 2) + " €/m³")),
                   (tr("Pérdidas de la red"), tr("sin datos") if perdidas is None or pd.isna(perdidas) else f"{ui.numero(perdidas, 0)} %"),
                   (tr("El CPD gasta"), f"{ui.numero(f['agua_cpd_m3'], 0)} {tr('m³/año')}")]
    ui.html(ui.plegable(tr("Red eléctrica y agua"), ui.cifras(cifras_red) + red + ui.cifras(cifras_agua)))

    # Entorno: renovables, CO2 y espacios protegidos
    renovable = fila.get("renovable_pct")
    texto_renovable = tr("{porcentaje} renovable", porcentaje=f"<b>{ui.numero(renovable or 0)} %</b>")
    lineas = [ui.dato_lista("solar_power", _sin_dato(renovable, f"{texto_renovable} · {escape(str(fila['ccaa']))}"))]
    if f["co2_t_anio"] is not None:
        cantidad = f"<b>{ui.numero(f['co2_t_anio'], 0)} {tr('t CO₂/año')}</b>"
        lineas.append(ui.dato_lista("co2", tr("{emisiones} con la media de la red", emisiones=cantidad)))
    espacio = fila.get("espacio_mas_cercano")
    if isinstance(espacio, str):
        riesgo = (tr("Riesgo ambiental: {riesgo}", riesgo=f"<b>{escape(tr(f['riesgo_ambiental']))}</b>") + " · "
                  if f["riesgo_ambiental"] else "")
        lineas.append(ui.dato_lista("forest", f"{riesgo}{tr('Espacio protegido')}: <b>{ui.numero(fila['dist_min_km'])} km</b> "
                                              f"({escape(espacio)})",
                                    {"bajo": True, "alto": False}.get(f["riesgo_ambiental"])))
    ui.html(ui.plegable(tr("Entorno"), "".join(lineas)))

    # ¿Cómo crecerá la demanda de luz de la comunidad?
    if demanda is not None:
        ultimo = demanda.iloc[-1]
        cuota = f["energia_cpd_mwh"] / 1000 / ultimo["gwh"] * 100
        comprobados = demanda.loc[demanda["comprobado"], "anio"]
        hasta = (tr("Datos reales hasta {anio}. Después, extrapolación.", anio=comprobados.max())
                 if len(comprobados) else tr("Ningún año comprobado con datos reales (extrapolación)."))
        cuota_cpd = tr("El CPD sería el {cuota} % de la demanda en {anio}.",
                       cuota=ui.numero(cuota), anio=ultimo["anio"])
        ui.html(ui.plegable(tr("Demanda de luz en {region}", region=escape(fila["ccaa"])),
                ui.grafica_anual(demanda["anio"].tolist(), demanda["gwh"].tolist(), demanda["comprobado"].tolist(), "GWh")
                + f"<div class='aviso'>{cuota_cpd} {hasta}</div>"))
    ui.html(ui.plegable(tr("Embalses de su cuenca"), _embalses_cuenca(f["embalses"], fila.get("codigo_provincia")), abierto=False))


def _componentes(proyecto, fila=None):
    """Recomendación de componentes (cantidad, precio y coste de los equipos principales para la potencia
    elegida), qué opción de cálculo está activa y, con la `fila` del municipio, el VAN, la TIR y la recuperación
    sin y con su precio. Los precios sin fuente salen como «pendiente»: no se inventa ninguna cifra. El desglose se
    ve siempre; la opción de la barra solo decide si su coste entra en la inversión del cálculo económico."""
    d = modelos_reales.desglose_componentes(proyecto)
    lineas = [f"<div class='lectura'>{ui.icono('recommend', 15)}<span>"
              f"{escape(tr('Recomendación para {potencia} MW de potencia TI', potencia=ui.numero(proyecto.potencia_mw)))}"
              "</span></div>"]
    for fila_c in d.tabla.itertuples():
        cantidad = "—" if pd.isna(fila_c.cantidad) else f"{ui.numero(fila_c.cantidad, 0)} {tr(fila_c.unidad)}"
        if pd.isna(fila_c.coste_eur):
            coste = f"<i>{tr('pendiente')}</i>"
        else:
            coste = f"<b>{ui.numero(fila_c.coste_eur / 1e6)} M€</b> ({ui.numero(fila_c.pct_inversion)} %)"
        lineas.append(ui.dato_lista("memory", f"{escape(tr(fila_c.componente))} · {cantidad} · {coste}"))
    if d.total_eur > 0:
        cifras = [(tr("Con precio"), f"{ui.numero(d.total_eur / 1e6)} M€")]
        if d.resto_eur >= 0:
            cifras.append((tr("Resto de la inversión"), f"{ui.numero(d.resto_eur / 1e6)} M€"))
        lineas.append(ui.cifras(cifras))
        if d.resto_eur < 0:
            lineas.append(f"<div class='aviso'>{tr('Con estos precios los componentes superan la inversión elegida.')}</div>")
    html = "".join(lineas) + _comparacion_componentes(proyecto, fila)
    aviso = tr("Reparto de la inversión inicial, no un coste añadido. Los precios sin fuente publicada "
               "aparecen como pendientes.")
    return html + f"<div class='aviso'>{aviso}</div>"


def _comparacion_componentes(proyecto, fila):
    """Qué opción de cálculo está activa y el VAN, la TIR y la recuperación de las dos, una debajo de la otra."""
    activa = bool(getattr(proyecto, "con_componentes", False))
    texto = ("Cálculo económico incluyendo el precio de los componentes en la inversión."
             if activa else "Cálculo económico sin incluir el precio de los componentes (como siempre).")
    html = f"<div class='lectura'>{ui.icono('info', 15)}<span><b>{escape(tr(texto))}</b></span></div>"
    if fila is None:
        return html
    try:
        casos = modelos_reales.comparar_componentes(fila, proyecto)
    except modelos_reales.ModeloNoConectado:
        return html + f"<div class='aviso'>{tr('Sin las hipótesis financieras no se puede comparar el VAN y la TIR.')}</div>"
    for con, etiqueta in ((False, "Sin incluir componentes"), (True, "Incluyendo componentes")):
        caso = casos[con]
        tir = caso["tir_pct"]
        recuperacion = caso["anios_recuperacion"]
        html += ui.dato_lista("payments", f"<b>{escape(tr(etiqueta))}</b>", True if con == activa else None)
        html += ui.cifras([(tr("Inversión"), f"{ui.numero(caso['inversion_meur'], 0)} M€"),
                           (tr("VAN"), f"{ui.numero(caso['van_meur'], 1)} M€"),
                           (tr("TIR"), tr("sin datos") if pd.isna(tir) else f"{ui.numero(tir, 1)} %"),
                           (tr("Recup."), tr("sin datos") if pd.isna(recuperacion)
                            else f"{ui.numero(recuperacion, 1)} {tr('años')}")])
    return html + f"<div class='aviso'>{tr('La marca ✓ indica la opción activa; la otra se muestra solo para comparar.')}</div>"


def _embalses_cuenca(embalses, codigo_provincia=None):
    """Contenido de «Embalses de su cuenca»: barra de llenado de la cuenca (con una marca en lo habitual de esa
    semana), tres cifras y la diferencia con lo habitual. Sin datos (sin cuenca o cuenca sin embalses), lo dice."""
    if embalses is None:
        if str(codigo_provincia) in c.PROVINCIAS_SIN_EMBALSES:      # islas y ciudades autónomas: no están en el boletín
            return f"<div class='aviso'>{tr('Sin embalses en el boletín hidrológico: las islas y las ciudades autónomas no pertenecen a ninguna de sus cuencas')}</div>"
        return f"<div class='aviso'>{tr('Sin datos de embalses para este municipio')}</div>"
    fecha = pd.to_datetime(embalses["fecha"]).strftime("%d/%m/%Y") if embalses["fecha"] else tr("desconocida")
    llenado, habitual = embalses["llenado_pct"], embalses["habitual_pct"]
    hm3 = lambda v: "—" if v is None else f"{ui.numero(v, 0)} hm³"
    if habitual is None:
        barra = ui.peso(tr("Cuenca {cuenca}", cuenca=embalses["cuenca"]), llenado)
        delta = ui.variacion(tr("Sin años anteriores para comparar"))
    else:
        dif = llenado - habitual
        barra = ui.peso(tr("Cuenca {cuenca}", cuenca=embalses["cuenca"]), llenado, marca=habitual,
                        texto_marca=tr("Llenado habitual de esta semana: {habitual} %", habitual=ui.numero(habitual)))
        signo = "+" if dif >= 0 else "−"
        delta = ui.variacion(tr("{diferencia} pts vs. lo habitual ({habitual} %)",
                                diferencia=f"{signo}{ui.numero(abs(dif))}", habitual=ui.numero(habitual)),
                             None if abs(dif) < 0.5 else dif > 0)
    cifras = ui.cifras([(tr("Reserva"), hm3(embalses["reserva_hm3"])), (tr("Capacidad"), hm3(embalses["capacidad_hm3"])),
                        (tr("Fecha"), fecha)])
    atribucion = tr("Datos semanales de embalses y demarcaciones hidrográficas © Ministerio para la Transición "
                    "Ecológica y el Reto Demográfico (CC BY 4.0). El municipio se asigna a la demarcación con la que más se solapa.")
    fuente = f"<div class='aviso fuente' title='{escape(atribucion)}'>{tr('Fuente: MITECO · CC BY 4.0')}</div>"
    return barra + delta + cifras + fuente


def _otros_sitios(proyecto, codigo, elegido, estilo):
    tabla = datos.municipios_de(proyecto, codigo).sort_values(
        ["apto", "nota", "codigo_ine"], ascending=[False, False, True])
    # El municipio recomendado (el mismo que se pinta en el mapa) va el primero; el resto sigue por nota.
    recomendado = mapa._recomendado(tabla[tabla["apto"]])
    if recomendado is not None:
        tabla = pd.concat([tabla[tabla["codigo_ine"] == recomendado],
                           tabla[tabla["codigo_ine"] != recomendado]])
    ui.html(ui.seccion(tr("Municipios de la provincia")))
    busqueda = st.text_input(tr("Buscar municipio"), placeholder=tr("Escribe un nombre"),
                             key=f"buscar_municipio_{codigo}")
    encontrados = tabla
    if busqueda.strip():
        encontrados = tabla[tabla["municipio"].str.contains(re.escape(busqueda.strip()), case=False, na=False)]
    st.caption(tr("{mostrados} de {total} municipios",
                 mostrados=ui.numero(len(encontrados), 0), total=ui.numero(len(tabla), 0)))
    if encontrados.empty:
        st.caption(tr("No hay municipios con ese nombre."))
        return
    for i, (_, m) in enumerate(encontrados.iterrows()):
        if not m["apto"]:
            clase, etiqueta = "nota-protegido", "No apto · protegido"
        elif m["nota"] >= UMBRAL_MUY:
            clase, etiqueta = COLOR_NOTA["VERDE"]
        elif m["nota"] >= UMBRAL_RESERVAS:
            clase, etiqueta = COLOR_NOTA["NARANJA"]
        else:
            clase, etiqueta = COLOR_NOTA["ROJO"]
        subtitulo = tr("Puesto {puesto} de España", puesto=m["ranking"])
        if m["codigo_ine"] == recomendado:
            subtitulo = tr("Recomendado · puesto {puesto} de España", puesto=m["ranking"])
        if m["codigo_ine"] == elegido:
            subtitulo = tr("Viendo ahora")
        ui.fila_pulsable(m["codigo_ine"],
                         ui.fila(i + 1, m["municipio"], subtitulo, m["nota"], estilo, clase_nota=clase,
                                 etiqueta_nota=tr(etiqueta), color_nota=_color_categoria(clase, estilo)),
                         tr("Ver {municipio}", municipio=m["municipio"]),
                         estado.elegir_municipio, (m["codigo_ine"],))


def aviso_localizado(aviso):
    if not isinstance(aviso, str):
        return aviso
    traducido = motivo_del_modelo(aviso)
    if traducido != aviso:
        return traducido
    nombre, separador, detalle = aviso.partition(": ")
    if separador and detalle.startswith("dato estimado a partir de "):
        return tr("{dimension}: dato estimado a partir de {fuente}",
                  dimension=tr(nombre), fuente=detalle.removeprefix("dato estimado a partir de "))
    return tr("{dimension}: {detalle}", dimension=tr(nombre), detalle=tr(detalle)) if separador else tr(aviso)


NOMBRES_CLASE = ("Muy recomendable", "Con reservas", "Poco recomendable", "Protegido", "No cumple el CPD")
AYUDA_CLASE = {"Protegido": "El centro del municipio está dentro de un espacio protegido (Red Natura 2000)",
               "No cumple el CPD": "El CPD de referencia no cabe: sin nudo de red con capacidad cerca, falta de agua o sistema eléctrico aislado"}


def _ayuda(nombre):
    return f" title='{escape(tr(AYUDA_CLASE[nombre]))}'" if nombre in AYUDA_CLASE else ""


def leyenda_provincia(municipios, estilo):
    """Leyenda provincial con una entrada por categoría y por símbolo."""
    aptos = municipios[municipios["apto"]]
    cuenta = [(aptos["nota"] >= UMBRAL_MUY).sum(),
              ((aptos["nota"] >= UMBRAL_RESERVAS) & (aptos["nota"] < UMBRAL_MUY)).sum(),
              (aptos["nota"] < UMBRAL_RESERVAS).sum(),
              ]
    # Los municipios sin nota: Red Natura (o sin motivo) frente a los que el filtro del CPD descarta (red, agua, sistema aislado)
    sin_nota = municipios[~municipios["apto"]]
    motivo = sin_nota["motivo_descarte"] if "motivo_descarte" in sin_nota else pd.Series("", index=sin_nota.index)
    protegido = motivo.isna() | (motivo.fillna("") == "") | motivo.fillna("").str.contains("protegido")
    cuenta += [protegido.sum(), (~protegido).sum()]
    muestras = [estilo.degradado_tramo(desde, hasta) for desde, hasta in TRAMOS_CLASE] + [estilo.rayado_css()] * 2
    piezas = "".join(f"<li class='leyenda-entrada'{_ayuda(nombre)}><i aria-hidden='true' style='background:{muestra}'></i>"
                     f"<span>{tr(nombre)}</span><b>{ui.numero(n, 0)}</b></li>"
                     for muestra, nombre, n in zip(muestras, NOMBRES_CLASE, cuenta) if n or nombre != "No cumple el CPD")
    with st.container(key="leyenda_p"):
        ui.html("<section class='leyenda-municipios' aria-labelledby='titulo-leyenda-municipios'>"
                f"<div id='titulo-leyenda-municipios' class='cejilla'>{tr('Municipios')}</div>"
                f"<ul>{piezas}<li class='leyenda-entrada'><em aria-hidden='true'>1</em>"
                f"<span>{tr('{n} mejores sitios', n=TOP_PROVINCIA)}</span></li>"
                f"<li class='leyenda-entrada' title='{tr('Los pueblos más grandes de la provincia')}'>"
                f"<i class='pueblo' aria-hidden='true'></i><span>{tr('Pueblos')}</span></li></ul></section>")
