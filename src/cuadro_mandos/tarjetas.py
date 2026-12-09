"""Lo que flota sobre el mapa.

- España: a la izquierda, una tarjeta con el titular, el mejor sitio de España, cómo leer el mapa y las 10
  mejores provincias (con medallas), todo con entrada animada.
- Provincia elegida: botón para volver, la tarjeta de detalle a la derecha y la leyenda abajo a la izquierda.
"""
from html import escape

import pandas as pd
import streamlit as st

from src.cuadro_mandos import componentes as ui
from src.cuadro_mandos import datos
from src.cuadro_mandos import estado
from src.cuadro_mandos import ficha
from src.cuadro_mandos import modelos_reales
from src.cuadro_mandos.datos import c
from src.cuadro_mandos.estilo import TRAMOS_CLASE, UMBRAL_MUY, UMBRAL_RESERVAS

TOP_ESPANA, TOP_PROVINCIA = 10, 3
CLASES = (("Muy recomendable", "7 a 10"), ("Con reservas", "5 a 7"), ("Poco recomendable", "menos de 5"))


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
            f"<small>{escape(mejor['provincia'])} · {proyecto.inversion_meur:.0f} M€ durante {proyecto.anios} años</small>"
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

def _volver_a_vista_previa():
    st.session_state[datos.CLAVE_FUENTE] = datos.Fuente.PREVIA


def _fila_modelo(modelo):
    """Un modelo: qué da, si hace falta para el mapa, su issue y si está conectado."""
    conectado = modelos_reales.conectado(modelo)
    necesario = "<em>necesario para el mapa</em>" if modelo.necesario else ""
    return (f"<div class='modelo {'conectado' if conectado else 'pendiente'}'><i></i>"
            f"<div><b>{escape(modelo.nombre)}</b><small>Da {escape(modelo.da)}.</small>{necesario}</div>"
            f"<span class='issue'>{modelo.issue}</span></div>")


def modelos_pendientes(pendientes):
    """En modo Real, mientras falten modelos: en el sitio de la columna de España, qué modelos faltan, qué da
    cada uno y su issue. En cuanto se conecten (modelos_reales.py), sale el mapa con sus notas."""
    faltan = " y ".join(f"«{m.nombre}» ({m.issue})" for m in pendientes)
    with st.container(key="top"):                  # mismo sitio y estilo que la columna de España
        ui.html("<div class='eyebrow'><span class='vivo esperando'></span>Modo real<span>modelos del proyecto</span></div>"
                "<div class='titular'>Aquí saldrán las notas <em>de los modelos</em></div>"
                f"<p class='resumen'>Para el mapa falta conectar {faltan}. En cuanto estén, el mapa, las tarjetas y el "
                "ranking saldrán con sus datos, sin cambiar nada más.</p>")
        st.button("Ver la vista previa", icon=":material/visibility:", key="ver_vista_previa", type="primary",
                  on_click=_volver_a_vista_previa, use_container_width=True)
        ui.html("<div class='lista-cabeza'><span class='cejilla'>Los modelos</span><span class='aviso'>issue</span></div>"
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
        for aviso in ficha.avisos(fila):
            ui.html(ui.nota_aviso(aviso))
        _acciones(fila, proyecto, estilo)
        ui.html(ui.seccion("Por qué saca esta nota") + ui.barras_dimensiones(fila, proyecto.pesos_dict, estilo))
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
    with izquierda:
        ui.html(f"<div class='coordenadas' title='Pulsa para seleccionarlas y cópialas con Ctrl+C'>"
                f"{ui.icono('my_location', 15)}<code>{c.coordenadas_texto(fila['latitud'], fila['longitud'])}</code></div>")
    derecha.link_button("Maps", c.enlace_google_maps(fila["latitud"], fila["longitud"]), icon=":material/map:",
                        use_container_width=True)
    ui.html("<div class='aviso coordenadas-que-son'>Punto de referencia del municipio, no una parcela concreta.</div>")


def _tu_cpd(fila, proyecto):
    ui.html(ui.seccion("Tu centro de datos aquí") + ui.bloque_cpd(fila, proyecto))


def _acciones(fila, proyecto, estilo):
    """Abrir la ficha completa (todos los datos con su fuente) o llevar el municipio a Comparar."""
    with st.container(horizontal=True, key="detalle_acciones"):
        if st.button("Ficha completa", icon=":material/description:", key="abrir_ficha", width="stretch"):
            ficha.abrir(proyecto, fila["codigo_ine"], estilo)
        st.button("Comparar", icon=":material/compare_arrows:", key="llevar_a_comparar", width="stretch",
                  on_click=estado.comparar, args=(fila["codigo_ine"],), help="Ponerlo al lado de otros municipios")


def _otros_sitios(proyecto, codigo, elegido, estilo):
    tabla = datos.municipios_de(proyecto, codigo)
    ui.html(ui.seccion("Mejores sitios de la provincia"))
    for i, (_, m) in enumerate(tabla[tabla["apto"]].head(TOP_PROVINCIA).iterrows()):
        subtitulo = "Viendo ahora" if m["codigo_ine"] == elegido else f"Puesto {m['ranking']} de España"
        ui.fila_pulsable(m["codigo_ine"], ui.fila(i + 1, m["municipio"], subtitulo, m["nota"], estilo),
                         f"Ver {m['municipio']}", estado.elegir_municipio, (m["codigo_ine"],))


NOMBRES_CLASE = ("Muy recomendable", "Con reservas", "Poco recomendable", "Protegido")


def leyenda_provincia(municipios, estilo):
    """Arriba, junto a «España»: en una fila, los colores del mapa con cuántos municipios hay de cada uno
    y qué son los números y los puntos. En fila no tapa la provincia."""
    aptos = municipios[municipios["apto"]]
    cuenta = [(aptos["nota"] >= 7).sum(), ((aptos["nota"] >= 5) & (aptos["nota"] < 7)).sum(), (aptos["nota"] < 5).sum(),
              (~municipios["apto"]).sum()]
    muestras = [estilo.degradado_tramo(desde, hasta) for desde, hasta in TRAMOS_CLASE] + [estilo.rayado_css()]
    piezas = "".join(f"<span class='pieza'><i style='background:{muestra}'></i>{nombre}<b>{ui.numero(n, 0)}</b></span>"
                     for muestra, nombre, n in zip(muestras, NOMBRES_CLASE, cuenta))
    with st.container(key="leyenda_p"):
        ui.html(f"<div class='leyenda-fila'><span class='cejilla'>Municipios</span>{piezas}"
                f"<span class='pieza'><em>1</em>{TOP_PROVINCIA} mejores sitios</span>"   # cortos: la leyenda cabe en una línea
                "<span class='pieza' title='Los pueblos más grandes de la provincia'><i class='pueblo'></i>Pueblos</span></div>")
