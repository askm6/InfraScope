"""Piezas visuales en HTML para los paneles: nota, barras por dimensión, métricas, filas de lista.

Los iconos son de Material Symbols (la misma familia que usa Streamlit), no emojis.
"""
from enum import Enum
from html import escape

import pandas as pd
import streamlit as st

from src.cuadro_mandos.datos import c

ICONO_DIMENSION = {
    c.Dimension.ENERGIA: "bolt", c.Dimension.AGUA: "water_drop", c.Dimension.CLIMA: "thermostat",
    c.Dimension.TELECOMUNICACIONES: "cell_tower", c.Dimension.SUELO_Y_RIESGOS: "landslide",
    c.Dimension.TRANSPORTE: "flight", c.Dimension.SOCIOECONOMICO: "groups", c.Dimension.REGULATORIO_AMBIENTAL: "eco",
}
DIMENSION_POR_ETIQUETA = {d.etiqueta: d for d in c.Dimension}


class ModeloPendiente(Enum):
    """Lo que mostrarán los modelos cuando estén listos (issue, título, unidad)."""
    RECUPERACION = ("#62", "Recuperación", "años")
    VAN = ("#62", "VAN", "M€")
    TIR = ("#62", "TIR", "%")
    PROBABILIDAD = ("#59", "Similitud con CPD reales", "%")

    def __init__(self, issue, titulo, unidad):
        self.issue, self.titulo, self.unidad = issue, titulo, unidad


def html(contenido):
    st.markdown(contenido, unsafe_allow_html=True)


def estilos(*bloques):
    """Une varios «<style>…</style>» en uno solo. Dos seguidos en el mismo texto rompen el Markdown: el segundo
    empieza en la línea en la que acaba el primero y todo lo que va detrás acaba dentro del estilo, sin verse."""
    return "<style>" + "\n".join(b.strip().removeprefix("<style>").removesuffix("</style>") for b in bloques) + "</style>"


def icono(nombre, tamano=18):
    return f"<span class='material-symbols-rounded' style='font-size:{tamano}px'>{nombre}</span>"


def numero(valor, decimales=1):
    """Número con formato español (coma decimal y punto de miles)."""
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "§").replace(".", ",").replace("§", ".")


def chip(nota, estilo):
    """Veredicto de la nota (muy recomendable, con reservas...) con un punto del color del mapa."""
    s = c.Semaforo.de_nota(nota)
    return f"<span class='chip'><i style='background:{estilo.hex_nota(nota)}'></i>{escape(s.etiqueta)}</span>"


def seccion(texto, paso=None):
    numero_paso = f"<span class='paso'>{paso}</span>" if paso else ""
    return f"<div class='seccion'>{numero_paso}{escape(texto)}</div>"


def valor_control(etiqueta, valor):
    return f"<div class='valor-control'><span>{escape(etiqueta)}</span><b>{escape(valor)}</b></div>"


def bloque_nota(nota, estilo, lineas):
    """Nota grande con su veredicto y datos de contexto; debajo, la regla de colores del mapa con su posición."""
    datos = "".join(f"<span>{linea}</span>" for linea in lineas)
    return (f"<div class='nota'><div class='cifra'>{numero(nota)}<small> / 10</small></div>"
            f"<div class='datos'>{chip(nota, estilo)}{datos}</div></div>"
            f"<div class='regla'><i style='left:{nota * 10:.1f}%;background:{estilo.hex_nota(nota)}'></i></div>")


def barras_dimensiones(fila, pesos, estilo):
    """Una barra por dimensión, ordenadas por lo que aportan a la nota, con su peso. Cada barra, del color
    de su nota (vivo lo fuerte, apagado lo flojo), como el mapa."""
    filas = []
    for _, d in c.desglose(fila, pesos).iterrows():
        dimension = DIMENSION_POR_ETIQUETA[d["dimension"]]
        filas.append(
            f"<div class='dim' style='--i:{len(filas)}' title='{escape(dimension.descripcion)}'><div class='ico'>{icono(ICONO_DIMENSION[dimension], 16)}</div>"
            f"<div><div class='nombre'>{escape(dimension.etiqueta)}<span>pesa {d['peso'] * 100:.0f} %</span></div>"
            f"<div class='pista'><div style='width:{d['nota_dimension'] * 10:.0f}%;"
            f"background:{estilo.hex_nota(d['nota_dimension'])}'></div></div></div>"
            f"<b>{numero(d['nota_dimension'])}</b></div>")
    return "".join(filas)


def metrica(etiqueta, valor, unidad):
    return (f"<div class='metrica'><div class='cejilla'>{escape(etiqueta)}</div>"
            f"<div class='v'>{valor} <small>{escape(unidad)}</small></div></div>")


def pendiente(modelo):
    """Dato que dará un modelo todavía sin hacer: nombre, guion y la issue en la que llega."""
    return (f"<span class='pendiente' title='Llega con el modelo de la issue {modelo.issue}'>"
            f"{escape(modelo.titulo)} <b>—</b> <i>{modelo.issue}</i></span>")


def rejilla(piezas):
    return "<div class='metricas'>" + "".join(piezas) + "</div>"


def aviso_real(proyecto):
    """De dónde salen los números del modo Real (el precio de la luz puede ser la previsión o el fijo)."""
    from src.cuadro_mandos import modelos_reales
    texto = modelos_reales.precio_luz_texto(proyecto.anios)
    return (f"{texto[0].upper()}{texto[1:]}, y los supuestos del simulador (ingresos, ocupación, personal y "
            "mantenimiento), en euros de hoy.")


def _rentabilidad(fila, proyecto):
    """VAN, TIR, años para recuperar la inversión y parecido con los CPD reales (modo Real). Un valor que el
    simulador no pudo calcular sale como «—», nunca como un número."""
    van, tir, anios = fila.get("van_meur"), fila.get("tir_pct"), fila.get("anios_recuperacion")
    piezas = [metrica(f"VAN · {proyecto.anios} años", "—" if pd.isna(van) else numero(van), "" if pd.isna(van) else "M€"),
              metrica("TIR", "—" if pd.isna(tir) else numero(tir), "" if pd.isna(tir) else "%"),
              metrica("Recuperación", "No" if pd.isna(anios) else numero(anios),
                      f"en {proyecto.anios} años" if pd.isna(anios) else "años")]
    if pd.notna(fila.get("probabilidad_cpd")):
        piezas.append(metrica("Parecido a CPD", numero(fila["probabilidad_cpd"] * 100, 0), "%"))
    return piezas


def bloque_cpd(fila, proyecto):
    """«Tu centro de datos aquí»: coste de la luz y el agua, potencia y, en modo Real, la rentabilidad. Lo mismo
    en la tarjeta del mapa, en la ficha completa y en Comparar."""
    real = "van_meur" in fila.index                 # el simulador está conectado (aunque algún valor falte)
    piezas = [metrica(f"Energía y agua · {proyecto.anios} años", numero(fila["coste_operativo_meur"]), "M€"),
              metrica("Potencia", numero(proyecto.potencia_mw), "MW"), *(_rentabilidad(fila, proyecto) if real else [])]
    pendientes = "" if real else "<div class='pendientes'>" + "".join(pendiente(m) for m in ModeloPendiente) + "</div>"
    aviso = escape(aviso_real(proyecto)) if real else c.AVISO_COSTES
    return rejilla(piezas) + pendientes + f"<div class='aviso' style='margin-top:6px'>{aviso}</div>"


def nota_aviso(texto):
    return f"<div class='nota-aviso'>{icono('info', 16)}<span>{escape(texto)}</span></div>"


def fila(numero_fila, nombre, subtitulo, nota, estilo):
    return (f"<div class='fila' style='--i:{numero_fila}'><span class='n p{numero_fila}'>{numero_fila}</span>"
            f"<span class='nombre'>{escape(nombre)}<span class='sub'>{escape(subtitulo)}</span></span>"
            f"<div class='pista'><div style='width:{nota * 10:.0f}%;"
            f"background:{estilo.hex_nota(nota, primero=numero_fila == 1)}'></div></div>"
            f"<b>{numero(nota)}</b></div>")


def fila_pulsable(clave, contenido_html, etiqueta, al_pulsar, args):
    """Fila HTML entera que se puede pulsar (lleva un botón invisible encima)."""
    with st.container(key=f"fila_{clave}"):
        html(contenido_html)
        st.button(etiqueta, key=f"boton_{clave}", on_click=al_pulsar, args=args, use_container_width=True)
