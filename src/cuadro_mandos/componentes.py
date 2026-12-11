"""Piezas visuales en HTML para los paneles: nota, barras por dimensión, métricas, filas de lista.

Los iconos son de Material Symbols (la misma familia que usa Streamlit), no emojis.
"""
from enum import Enum
from html import escape

import pandas as pd
import streamlit as st

from src.cuadro_mandos.datos import c
from src.cuadro_mandos.idioma import numero, traducir as tr

ICONO_DIMENSION = {
    c.Dimension.ENERGIA: "bolt", c.Dimension.AGUA: "water_drop", c.Dimension.CLIMA: "thermostat",
    c.Dimension.TELECOMUNICACIONES: "cell_tower", c.Dimension.SUELO_Y_RIESGOS: "landslide",
    c.Dimension.TRANSPORTE: "flight", c.Dimension.SOCIOECONOMICO: "groups", c.Dimension.REGULATORIO_AMBIENTAL: "eco",
}
DIMENSION_POR_ETIQUETA = {d.etiqueta: d for d in c.Dimension}


class ModeloPendiente(Enum):
    """Lo que muestran los modelos en la ficha (título, unidad y columna de la tabla del modo Real). Mientras
    la columna no está en la tabla, el dato sale como «pendiente»."""
    RECUPERACION = ("Recuperación", "años", "anios_recuperacion")
    VAN = ("VAN", "M€", "van_meur")
    TIR = ("TIR", "%", "tir_pct")
    PROBABILIDAD = ("Similitud con CPD reales", "%", "probabilidad_cpd")

    def __init__(self, titulo, unidad, columna):
        self.titulo, self.unidad, self.columna = titulo, unidad, columna


def html(contenido):
    st.markdown(contenido, unsafe_allow_html=True)


def icono(nombre, tamano=18):
    return f"<span class='material-symbols-rounded' style='font-size:{tamano}px'>{nombre}</span>"


def chip(nota, estilo):
    """Veredicto de la nota (muy recomendable, con reservas...) con un punto del color del mapa."""
    s = c.Semaforo.de_nota(nota)
    return f"<span class='chip'><i style='background:{estilo.hex_nota(nota)}'></i>{escape(tr(s.etiqueta))}</span>"


def seccion(texto, paso=None):
    numero_paso = f"<span class='paso'>{paso}</span>" if paso else ""
    return f"<div class='seccion'>{numero_paso}{escape(texto)}</div>"


def plegable(titulo, contenido, abierto=True):
    """Apartado que se puede esconder, como un menú: el título lleva una flecha y al pulsarlo se pliega o se
    despliega el contenido (<details> de HTML, sin recargar la app). Empieza abierto."""
    return (f"<details class='plegable'{' open' if abierto else ''}><summary class='seccion'>{escape(titulo)}"
            f"{icono('expand_more', 18)}</summary>{contenido}</details>")


def valor_control(etiqueta, valor):
    return f"<div class='valor-control'><span>{escape(etiqueta)}</span><b>{escape(valor)}</b></div>"


def bloque_nota(nota, estilo, lineas):
    """Nota grande con su veredicto y datos de contexto; debajo, la regla de colores del mapa con su posición."""
    datos = "".join(f"<span>{linea}</span>" for linea in lineas)
    return (f"<div class='nota'><div class='cifra'>{numero(nota)}<small> / 100</small></div>"
            f"<div class='datos'>{chip(nota, estilo)}{datos}</div></div>"
            f"<div class='regla'><i style='left:{nota:.1f}%;background:{estilo.hex_nota(nota)}'></i></div>")


def barras_dimensiones(fila, pesos, estilo):
    """Una barra por dimensión, ordenadas por lo que aportan a la nota, con su peso. Cada barra, del color
    de su nota (vivo lo fuerte, apagado lo flojo), como el mapa."""
    filas = []
    for _, d in c.desglose(fila, pesos).iterrows():
        dimension = DIMENSION_POR_ETIQUETA[d["dimension"]]
        if pd.isna(d["nota_dimension"]):         # modo Real: el modelo no tiene datos de esta dimensión
            filas.append(
                f"<div class='dim' style='--i:{len(filas)}' title='{escape(dimension.descripcion)}'><div class='ico'>{icono(ICONO_DIMENSION[dimension], 16)}</div>"
                f"<div><div class='nombre'>{escape(tr(dimension.etiqueta))}<span>{tr('sin datos: no cuenta')}</span></div>"
                f"<div class='pista'><div style='width:0%'></div></div></div><b>—</b></div>")
            continue
        filas.append(
            f"<div class='dim' style='--i:{len(filas)}' title='{escape(dimension.descripcion)}'><div class='ico'>{icono(ICONO_DIMENSION[dimension], 16)}</div>"
            f"<div><div class='nombre'>{escape(tr(dimension.etiqueta))}<span>pesa {d['peso'] * 100:.0f} %</span></div>"
            f"<div class='pista'><div style='width:{d['nota_dimension']:.0f}%;"
            f"background:{estilo.hex_nota(d['nota_dimension'])}'></div></div></div>"
            f"<b>{numero(d['nota_dimension'])}</b></div>")
    return "".join(filas)


def metrica(etiqueta, valor, unidad):
    return (f"<div class='metrica'><div class='cejilla'>{escape(etiqueta)}</div>"
            f"<div class='v'>{valor} <small>{escape(unidad)}</small></div></div>")


def pendiente(modelo):
    """Dato que dará un modelo todavía sin hacer: nombre, guion y «pendiente»."""
    return (f"<span class='pendiente' title='{escape(tr('Todavía no está disponible'))}'>"
            f"{escape(tr(modelo.titulo))} <b>—</b> <i>{tr('pendiente')}</i></span>")


def rejilla(piezas):
    return "<div class='metricas'>" + "".join(piezas) + "</div>"


def peso(etiqueta, porcentaje, detalle="", marca=None, texto_marca=""):
    """Barra de cuánto pesa el CPD sobre el municipio (luz o agua). Por encima del 100 % la barra se llena
    y se pinta de aviso: el CPD gastaría más que todo el municipio. `detalle` es opcional (línea pequeña
    bajo la barra). `marca` (0-100) dibuja una rayita en la barra, p. ej. el valor habitual."""
    if porcentaje is None:
        return (f"<div class='peso'><div class='nombre'>{escape(etiqueta)}<b>{tr('sin datos')}</b></div>"
                f"<div class='pista'><div style='width:0%'></div></div></div>")
    clase = " alto" if porcentaje >= 100 else ""
    rayita = ("" if marca is None else
              f"<i class='marca' style='left:{min(max(marca, 0), 100):.1f}%' title='{escape(texto_marca)}'></i>")
    pie = f"<div class='aviso'>{escape(detalle)}</div>" if detalle else ""
    return (f"<div class='peso{clase}'><div class='nombre'>{escape(etiqueta)}<b>{numero(porcentaje)} %</b></div>"
            f"<div class='pista-marca'><div class='pista'><div style='width:{min(porcentaje, 100):.0f}%'></div></div>"
            f"{rayita}</div>{pie}</div>")


def cifras(pares):
    """Fila compacta de cifras pequeñas: lista de (etiqueta, valor) con la etiqueta corta encima."""
    return ("<div class='cifras'>" + "".join(f"<div><span>{escape(e)}</span><b>{v}</b></div>" for e, v in pares)
            + "</div>")


def variacion(texto, positiva=None):
    """Etiqueta corta con flecha: verde con flecha arriba si `positiva`, ámbar con flecha abajo si no, neutra
    (sin flecha) si es None."""
    if positiva is None:
        return f"<div class='variacion'>{escape(texto)}</div>"
    clase, flecha = ("sube", "arrow_upward") if positiva else ("baja", "arrow_downward")
    return f"<div class='variacion {clase}'>{icono(flecha, 14)}{escape(texto)}</div>"


def dato_lista(icono_nombre, texto_html, marca=None):
    """Línea con icono y texto. `marca` True/False añade un ✓ verde o un ✗ rojo (p. ej. ¿cabe en la red?)."""
    simbolo = "" if marca is None else icono("check_circle" if marca else "cancel", 16)
    clase = "" if marca is None else (" si" if marca else " no")
    return (f"<div class='dato-lista{clase}'>{icono(icono_nombre, 16)}<span>{texto_html}</span>"
            f"<i>{simbolo}</i></div>")


def grafica_anual(anios, valores, comprobados, unidad, ancho=300, alto=64):
    """Línea pequeña en SVG con un punto por año. El tramo comprobado con datos reales va continuo y el
    resto (extrapolado) discontinuo, para que no parezca igual de seguro."""
    if len(valores) < 2:
        return ""
    bajo, alto_valor = min(valores), max(valores)
    margen = (alto_valor - bajo) * 0.15 or abs(alto_valor) * 0.05 or 1
    bajo, alto_valor = bajo - margen, alto_valor + margen
    x = [8 + i * (ancho - 16) / (len(valores) - 1) for i in range(len(valores))]
    y = [alto - 6 - (v - bajo) / (alto_valor - bajo) * (alto - 12) for v in valores]
    puntos = [f"{a:.1f},{b:.1f}" for a, b in zip(x, y)]
    ultimo = max([i for i, ok in enumerate(comprobados) if ok], default=0)
    continuo = " ".join(puntos[:ultimo + 1])
    discontinuo = " ".join(puntos[ultimo:])
    circulos = "".join(f"<circle cx='{a:.1f}' cy='{b:.1f}' r='2.2'/>" for a, b in zip(x, y))
    return (f"<div class='grafica'><svg role='img' aria-label='{tr("Datos observados y previsión")}' viewBox='0 0 {ancho} {alto}' preserveAspectRatio='none'>"
            f"<polyline class='real' points='{continuo}'/><polyline class='extrapolado' points='{discontinuo}'/>"
            f"{circulos}</svg><div class='ejes'><span>{anios[0]} · {numero(valores[0], 0)} {escape(unidad)}</span>"
            f"<span>{anios[-1]} · {numero(valores[-1], 0)} {escape(unidad)}</span></div></div>")


def lectura(texto):
    """Qué significa el dato, en una frase (debajo de cada bloque de la ficha). Nada si no hay texto."""
    if not texto:
        return ""
    return f"<div class='lectura'>{icono('lightbulb', 15)}<span>{escape(texto)}</span></div>"


def que_mide(texto):
    """Subtítulo pequeño bajo una sección: qué pregunta responde ese bloque."""
    return f"<div class='que-mide'>{escape(texto)}</div>"


def nota_aviso(texto):
    return f"<div class='nota-aviso'>{icono('info', 16)}<span>{escape(texto)}</span></div>"


def fila(numero_fila, nombre, subtitulo, nota, estilo, clase_nota=None, etiqueta_nota=None, color_nota=None):
    clase = f" {clase_nota}" if clase_nota else ""
    etiqueta = (f"<span class='estado-nota' style='--color-estado:{color_nota}'>"
                f"<i style='background:{color_nota}'></i>{escape(etiqueta_nota)}</span> · "
                if etiqueta_nota and color_nota else "")
    color_barra = color_nota or estilo.hex_nota(nota, primero=numero_fila == 1)
    color_valor = f" style='color:{color_nota}'" if color_nota else ""
    podio = f" podio podio{numero_fila}" if numero_fila <= 3 else ""      # los 3 más recomendados, destacados
    return (f"<div class='fila{clase}{podio}' style='--i:{numero_fila}'><span class='n p{numero_fila}'>{numero_fila}</span>"
            f"<span class='nombre'>{escape(nombre)}<span class='sub'>{etiqueta}{escape(subtitulo)}</span></span>"
            f"<div class='pista'><div style='width:{nota:.0f}%;"
            f"background:{color_barra}'></div></div>"
            f"<b{color_valor}>{numero(nota)}</b></div>")


def fila_pulsable(clave, contenido_html, etiqueta, al_pulsar, args):
    """Fila HTML entera que se puede pulsar (lleva un botón invisible encima)."""
    with st.container(key=f"fila_{clave}"):
        html(contenido_html)
        st.button(etiqueta, key=f"boton_{clave}", on_click=al_pulsar, args=args, use_container_width=True)
