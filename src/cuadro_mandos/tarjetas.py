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
from src.cuadro_mandos import modelos_reales
from src.cuadro_mandos.datos import c
from src.cuadro_mandos.estilo import Estilo, TRAMOS_CLASE, UMBRAL_MUY, UMBRAL_RESERVAS

TOP_ESPANA, TOP_PROVINCIA = 10, 3
CLASES = (("Muy recomendable", "7 a 10"), ("Con reservas", "5 a 7"), ("Poco recomendable", "menos de 5"))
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
        ui.html(f"<div class='eyebrow'><span class='vivo'></span>Atlas de viabilidad"
                f"<span>{ui.numero(len(todos), 0)} municipios</span></div>"
                "<div class='titular'>Dónde construir tu <em>centro de datos</em></div>")
        ui.fila_pulsable("ganador", _ganador(mejor, proyecto), f"Ver {mejor['provincia']}", estado.elegir_provincia,
                         (mejor["codigo_provincia"],))
        ui.html(_como_leer(ranking, estilo)
                + "<div class='lista-cabeza'><span class='cejilla'>Mejores provincias</span>"
                "<span class='aviso'>nota de su mejor municipio</span></div>")
        with st.container(key="lista_top"):                  # se desplaza dentro de la tarjeta si no cabe
            for _, p in ranking.head(TOP_ESPANA).iterrows():
                ui.fila_pulsable(p["codigo_provincia"],
                                 ui.fila(p["posicion"], p["provincia"], p["municipio_recomendado"], p["nota"], estilo),
                                 f"Ver {p['provincia']}", estado.elegir_provincia, (p["codigo_provincia"],))
        ui.html(f"<span class='pista-uso'>{ui.icono('touch_app', 15)}"
                "Pulsa una provincia para ver sus municipios</span>")


def _ganador(mejor, proyecto):
    """Tarjeta del mejor sitio de España (sello y borde dorados): se pulsa para abrir su provincia."""
    return (f"<div class='ganador'><div class='ganador-arriba'><span class='sello'>{ui.icono('trophy', 14)}"
            f"Mejor sitio de España</span><span class='ganador-ir'>{ui.icono('arrow_outward', 18)}</span></div>"
            f"<div class='ganador-medio'><div><b>{escape(mejor['municipio_recomendado'])}</b>"
            f"<small>{escape(mejor['provincia'])} · {proyecto.inversion_meur:.0f} M€ · recuperar en {proyecto.anios} años</small>"
            f"</div><div class='ganador-nota'>{ui.numero(mejor['nota'])}<small>/10</small></div></div></div>")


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
                     f"<b>{n}</b><span>{nombre}</span><small>{rango}</small></div>"
                     for (desde, hasta), (nombre, rango), n in zip(TRAMOS_CLASE, CLASES, cuenta))
    return ("<div class='reparto'><div class='cabeza'><span class='cejilla'>Cómo leer el mapa</span>"
            "<span class='aviso'>más fuerte = mejor nota</span></div>"
            f"<div class='barra'>{barra}</div><div class='claves'>{claves}</div></div>")


# ---------------- Modo Real sin los modelos ----------------

def _fila_modelo(modelo):
    """Un modelo: qué da, si hace falta para el mapa y si está conectado (en la app no se enseñan issues)."""
    conectado = modelos_reales.conectado(modelo)
    necesario = "<em>necesario para el mapa</em>" if modelo.necesario else ""
    return (f"<div class='modelo {'conectado' if conectado else 'pendiente'}'><i></i>"
            f"<div><b>{escape(modelo.nombre)}</b><small>Da {escape(modelo.da)}.</small>{necesario}</div>"
            f"<span class='issue'>{'listo' if conectado else 'pendiente'}</span></div>")


def modelos_pendientes(pendientes):
    """En modo Real, mientras falten modelos: en el sitio de la columna de España, qué modelos faltan, qué da
    cada uno y si está listo. En cuanto se conecten (modelos_reales.py), sale el mapa con sus notas."""
    faltan = " y ".join(f"«{m.nombre}»" for m in pendientes)
    with st.container(key="top"):                  # mismo sitio y estilo que la columna de España
        ui.html("<div class='eyebrow'><span class='vivo esperando'></span>Modo real<span>modelos del proyecto</span></div>"
                "<div class='titular'>Aquí saldrán las notas <em>de los modelos</em></div>"
                f"<p class='resumen'>Para el mapa falta conectar {faltan}. En cuanto estén, el mapa, las tarjetas y el "
                "ranking saldrán con sus datos, sin cambiar nada más.</p>")
        ui.html("<div class='lista-cabeza'><span class='cejilla'>Los modelos</span><span class='aviso'>estado</span></div>"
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
                "<div class='coordenadas'><code>python -m src.cuadro_mandos.preparar_datos</code></div>"
                f"<p class='aviso'>No se encuentran: {escape(', '.join(archivos))}.</p></div>")


# ---------------- Provincia elegida ----------------

def volver():
    with st.container(key="volver"):
        st.button("España", icon=":material/arrow_back:", key="volver_espana", on_click=estado.volver_a_espana)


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
            ui.html(ui.nota_aviso(aviso))
        ui.html(ui.plegable("Por qué saca esta nota",
                            ui.barras_dimensiones(fila, modelos_reales.pesos_de_la_nota(proyecto.pesos_dict), estilo)))
        _tu_cpd(fila, proyecto)
        _otros_sitios(proyecto, codigo, elegido, estilo)


def _cabecera(fila, prov, total_provincias, es_mejor, estilo):
    with st.container(horizontal=True, vertical_alignment="center", key="detalle_arriba"):
        ui.html(f"<div class='cejilla'>{escape(str(prov['ccaa']))} · puesto {prov['posicion']} de {total_provincias}</div>")
        st.button("", icon=":material/close:", type="tertiary", on_click=estado.volver_a_espana,
                  help="Cerrar y volver a toda España", key="cerrar")
    subtitulo = (f"Mejor sitio de {prov['provincia']}: <b>{escape(fila['municipio'])}</b>" if es_mejor
                 else f"Municipio de {prov['provincia']} elegido en el mapa")
    ui.html(f"<div class='titulo t-{_clase(fila)}'>{escape(prov['provincia'] if es_mejor else fila['municipio'])}</div>"
            f"<div class='lugar'>{subtitulo}</div>"
            + ui.bloque_nota(fila["nota"], estilo,
                             [f"Puesto {ui.numero(fila['ranking'], 0)} de "
                              f"{ui.numero(len(datos.municipios_de_espana()), 0)} municipios"]))


def _coordenadas(fila):
    izquierda, derecha = st.columns([1.6, 1], vertical_alignment="center", gap="small")
    # Sin st.code: su coloreador de código congelaba la página ~400 ms la primera vez. Un clic las
    # selecciona enteras (user-select: all) y se copian con Ctrl+C
    latitud, longitud, decimales, que_son = c.coordenadas_del_sitio(fila)     # las del modelo de Olalla
    with izquierda:
        ui.html(f"<div class='coordenadas' title='Pulsa para seleccionarlas y cópialas con Ctrl+C'>"
                f"{ui.icono('my_location', 15)}<code>{c.coordenadas_texto(latitud, longitud, decimales)}</code></div>")
    derecha.link_button("Maps", c.enlace_google_maps(latitud, longitud), icon=":material/map:",
                        use_container_width=True)
    ui.html(f"<div class='aviso coordenadas-que-son'>{escape(que_son)}</div>")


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
    return "sin datos" if valor is None or pd.isna(valor) else texto


AVISO_ECONOMIA = "Simulador económico con las hipótesis de config.yaml, a precios constantes."


def _valor_modelo(modelo, fila, proyecto):
    """Texto de la cifra de un modelo en la ficha. «—» si el modelo no la puede dar en este municipio."""
    valor = fila[modelo.columna]
    if pd.isna(valor):
        if modelo is ui.ModeloPendiente.RECUPERACION and pd.notna(fila.get("van_meur")):
            return f"más de {modelos_reales.vida_util_anios()}"      # no se recupera durante la vida útil del CPD
        return "—"
    if modelo is ui.ModeloPendiente.PROBABILIDAD:
        return ui.numero(valor * 100, 0)
    return ui.numero(valor)


def _lecturas_de_los_modelos(fila, proyecto):
    """Qué significa, en lenguaje llano, la recuperación y el VAN (si ya están)."""
    textos = []
    recuperacion = fila.get("anios_recuperacion")
    if recuperacion is not None and pd.notna(recuperacion):
        textos.append(f"Se recupera en {ui.numero(recuperacion)} años: "
                      + (f"dentro de tu plazo de {proyecto.anios}." if recuperacion <= proyecto.anios
                         else f"más tarde que tu plazo de {proyecto.anios}."))
    van = fila.get("van_meur")
    if van is not None and pd.notna(van):
        textos.append("VAN positivo: la inversión compensa." if van >= 0
                      else f"VAN negativo: en {modelos_reales.vida_util_anios()} años la inversión no compensa.")
    return "".join(ui.lectura(t) for t in textos)


def _resultados_de_los_modelos(fila, proyecto):
    """VAN, TIR, recuperación y similitud con CPD reales: como cifra si su modelo ya da la columna en la tabla
    (modo Real, modelos_reales.municipios) y como «pendiente» si no."""
    listos = [m for m in ui.ModeloPendiente if m.columna in fila.index]
    faltan = [m for m in ui.ModeloPendiente if m not in listos]
    html = ""
    if listos:
        html += ui.rejilla([ui.metrica(m.titulo, _valor_modelo(m, fila, proyecto), m.unidad) for m in listos])
        html += _lecturas_de_los_modelos(fila, proyecto)
    if faltan:
        html += "<div class='pendientes'>" + "".join(ui.pendiente(m) for m in faltan) + "</div>"
    aviso = AVISO_ECONOMIA if "van_meur" in fila.index else c.AVISO_COSTES
    return html + f"<div class='aviso' style='margin-top:6px'>{aviso}</div>"


def _tu_cpd(fila, proyecto):
    """Lo que supondría el CPD del usuario en este municipio. Cada bloque responde, sin escribir la pregunta, a
    una del enunciado (impacto sobre la luz y el agua, capacidad de la red, agua, entorno, demanda futura y
    coste); cifras y barras con etiquetas cortas, sin frases explicativas."""
    f = modelos_reales.ficha_del_municipio(fila, proyecto)
    demanda = modelos_reales.demanda_de_la_comunidad(fila.get("ccaa"))
    anual = f["coste_anual_meur"]
    ui.html(CSS_FICHA + ui.plegable("Tu centro de datos aquí", ui.rejilla([
                ui.metrica(f"Energía y agua · {modelos_reales.vida_util_anios()} años", ui.numero(fila["coste_operativo_meur"]), "M€"),
                ui.metrica("Al año", _sin_dato(anual, ui.numero(anual or 0, 2)), "M€"),
                ui.metrica("Potencia", ui.numero(proyecto.potencia_mw), "MW"),
                ui.metrica("Empleo directo · estimado", ui.numero(f["empleo_directo"], 0), "personas"),
                ui.metrica("Agua para refrigerar", ui.numero(f["agua_cpd_m3"], 0), "m³/año"),
                ui.metrica("Agua al día", ui.numero(f["agua_cpd_m3_dia"], 0), "m³/día")])
            + _resultados_de_los_modelos(fila, proyecto)))

    # ¿Cuánto pesa sobre el municipio?
    luz = f["luz_pct"]
    detalle_luz = f"{ui.numero(luz / 100)} veces la luz de todo el municipio" if luz and luz >= 100 else ""
    ui.html(ui.plegable("Cuánto pesa sobre el municipio", ui.peso("Luz", luz, detalle_luz)
                        + ui.peso("Agua", f["agua_pct"])))

    # ¿Aguantan la red eléctrica y el agua?
    cifras_red = [("Pide", f"{ui.numero(f['mw_necesarios'])} MW")]
    if f["mw_libres"] is None:
        red = ui.dato_lista("bolt", "Sin datos de nudos con capacidad cerca")
    else:
        cifras_red += [("Libres en el nudo", f"{ui.numero(f['mw_libres'], 0)} MW"), ("A", f"{ui.numero(f['nudo_km'])} km")]
        red = (ui.dato_lista("bolt", f"Nudo más cercano: {escape(str(f['nudo']))}", f["cabe_en_la_red"])
               + "<div class='aviso'>Capacidad publicada por REE; no garantiza el permiso de conexión.</div>")
    perdidas = fila.get("pct_perdidas_reales")
    coste_agua = fila.get("coste_unitario_eur_m3")
    cifras_agua = [("Agua", _sin_dato(coste_agua, ui.numero(coste_agua or 0, 2) + " €/m³")),
                   ("Pérdidas de la red", "sin datos" if perdidas is None or pd.isna(perdidas) else f"{ui.numero(perdidas, 0)} %"),
                   ("El CPD gasta", f"{ui.numero(f['agua_cpd_m3'], 0)} m³/año")]
    ui.html(ui.plegable("Red eléctrica y agua", ui.cifras(cifras_red) + red + ui.cifras(cifras_agua)))

    # Entorno: renovables, CO2 y espacios protegidos
    renovable = fila.get("renovable_pct")
    lineas = [ui.dato_lista("solar_power", _sin_dato(renovable, f"<b>{ui.numero(renovable or 0)} %</b> renovable "
                                                     f"· {escape(str(fila['ccaa']))}"))]
    if f["co2_t_anio"] is not None:
        lineas.append(ui.dato_lista("co2", f"<b>{ui.numero(f['co2_t_anio'], 0)} t CO₂/año</b> con la media de la red"))
    espacio = fila.get("espacio_mas_cercano")
    if isinstance(espacio, str):
        riesgo = f"Riesgo ambiental: <b>{escape(f['riesgo_ambiental'])}</b> · " if f["riesgo_ambiental"] else ""
        lineas.append(ui.dato_lista("forest", f"{riesgo}Espacio protegido: <b>{ui.numero(fila['dist_min_km'])} km</b> "
                                              f"({escape(espacio)})",
                                    {"bajo": True, "alto": False}.get(f["riesgo_ambiental"])))
    ui.html(ui.plegable("Entorno", "".join(lineas)))

    # ¿Cómo crecerá la demanda de luz de la comunidad?
    if demanda is not None:
        ultimo = demanda.iloc[-1]
        cuota = f["energia_cpd_mwh"] / 1000 / ultimo["gwh"] * 100
        comprobados = demanda.loc[demanda["comprobado"], "anio"]
        hasta = f"Real hasta {comprobados.max()}; después, extrapolación." if len(comprobados)             else "Ningún año comprobado con datos reales (extrapolación)."
        ui.html(ui.plegable(f"Demanda de luz en {fila['ccaa']}",
                ui.grafica_anual(demanda["anio"].tolist(), demanda["gwh"].tolist(), demanda["comprobado"].tolist(), "GWh")
                + f"<div class='aviso'>El CPD sería el {ui.numero(cuota)} % de la demanda en {ultimo['anio']}. "
                  f"{hasta}</div>"))
    ui.html(ui.plegable("Embalses de su cuenca", _embalses_cuenca(f["embalses"]), abierto=False))


def _embalses_cuenca(embalses):
    """Contenido de «Embalses de su cuenca»: barra de llenado de la cuenca (con una marca en lo habitual de esa
    semana), tres cifras y la diferencia con lo habitual. Sin datos (sin cuenca o cuenca sin embalses), lo dice."""
    if embalses is None:
        return "<div class='aviso'>Sin datos de embalses para este municipio</div>"
    fecha = pd.to_datetime(embalses["fecha"]).strftime("%d/%m/%Y") if embalses["fecha"] else "desconocida"
    llenado, habitual = embalses["llenado_pct"], embalses["habitual_pct"]
    hm3 = lambda v: "—" if v is None else f"{ui.numero(v, 0)} hm³"
    if habitual is None:
        barra = ui.peso(f"Cuenca {embalses['cuenca']}", llenado)
        delta = ui.variacion("Sin años anteriores para comparar")
    else:
        dif = llenado - habitual
        barra = ui.peso(f"Cuenca {embalses['cuenca']}", llenado, marca=habitual,
                        texto_marca=f"Llenado habitual de esta semana: {ui.numero(habitual)} %")
        signo = "+" if dif >= 0 else "−"
        delta = ui.variacion(f"{signo}{ui.numero(abs(dif))} pts vs. lo habitual ({ui.numero(habitual)} %)",
                             None if abs(dif) < 0.5 else dif > 0)
    cifras = ui.cifras([("Reserva", hm3(embalses["reserva_hm3"])), ("Capacidad", hm3(embalses["capacidad_hm3"])),
                        ("Fecha", fecha)])
    fuente = ("<div class='aviso fuente' title='Datos semanales de embalses y demarcaciones hidrográficas © Ministerio "
              "para la Transición Ecológica y el Reto Demográfico (CC BY 4.0). El municipio se asigna a la "
              "demarcación con la que más se solapa.'>Fuente: MITECO · CC BY 4.0</div>")
    return barra + delta + cifras + fuente


def _otros_sitios(proyecto, codigo, elegido, estilo):
    tabla = datos.municipios_de(proyecto, codigo).sort_values(
        ["apto", "nota", "codigo_ine"], ascending=[False, False, True])
    ui.html(ui.seccion("Municipios de la provincia"))
    busqueda = st.text_input("Buscar municipio", placeholder="Escribe un nombre", key=f"buscar_municipio_{codigo}")
    encontrados = tabla
    if busqueda.strip():
        encontrados = tabla[tabla["municipio"].str.contains(re.escape(busqueda.strip()), case=False, na=False)]
    st.caption(f"{len(encontrados)} de {len(tabla)} municipios")
    if encontrados.empty:
        st.caption("No hay municipios con ese nombre.")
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
        subtitulo = f"Puesto {m['ranking']} de España"
        if m["codigo_ine"] == elegido:
            subtitulo = "Viendo ahora"
        ui.fila_pulsable(m["codigo_ine"],
                         ui.fila(i + 1, m["municipio"], subtitulo, m["nota"], estilo, clase_nota=clase,
                                 etiqueta_nota=etiqueta, color_nota=_color_categoria(clase, estilo)),
                         f"Ver {m['municipio']}", estado.elegir_municipio, (m["codigo_ine"],))


NOMBRES_CLASE = ("Muy recomendable", "Con reservas", "Poco recomendable", "Protegido")


def leyenda_provincia(municipios, estilo):
    """Leyenda provincial con una entrada por categoría y por símbolo."""
    aptos = municipios[municipios["apto"]]
    cuenta = [(aptos["nota"] >= 7).sum(), ((aptos["nota"] >= 5) & (aptos["nota"] < 7)).sum(),
              (aptos["nota"] < 5).sum(),
              (~municipios["apto"]).sum()]
    muestras = [estilo.degradado_tramo(desde, hasta) for desde, hasta in TRAMOS_CLASE] + [estilo.rayado_css()]
    piezas = "".join(f"<li class='leyenda-entrada'><i aria-hidden='true' style='background:{muestra}'></i>"
                     f"<span>{nombre}</span><b>{ui.numero(n, 0)}</b></li>"
                     for muestra, nombre, n in zip(muestras, NOMBRES_CLASE, cuenta))
    with st.container(key="leyenda_p"):
        ui.html("<section class='leyenda-municipios' aria-labelledby='titulo-leyenda-municipios'>"
                "<div id='titulo-leyenda-municipios' class='cejilla'>Municipios</div>"
                f"<ul>{piezas}<li class='leyenda-entrada'><em aria-hidden='true'>1</em>"
                f"<span>{TOP_PROVINCIA} mejores sitios</span></li>"
                "<li class='leyenda-entrada' title='Los pueblos más grandes de la provincia'>"
                "<i class='pueblo' aria-hidden='true'></i><span>Pueblos</span></li></ul></section>")
