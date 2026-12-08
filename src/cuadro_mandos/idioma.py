"""Traducciones de presentación y formato numérico del dashboard."""

import json
from pathlib import Path

import streamlit as st


CLAVE_IDIOMA = "idioma_dashboard"
_CATALOGO = json.loads(
    Path(__file__).with_name("mensajes.en.json").read_text(encoding="utf-8")
)


def actual():
    return st.session_state.get(CLAVE_IDIOMA, "es")


def traducir(mensaje, **valores):
    plantilla = _CATALOGO.get(mensaje, mensaje) if actual() == "en" else mensaje
    return plantilla.format(**valores) if valores else plantilla


def numero(valor, decimales=1):
    texto = f"{valor:,.{decimales}f}"
    return texto if actual() == "en" else texto.translate(str.maketrans(",.", ".,"))


def motivo_del_modelo(texto):
    """Localiza los avisos sin alterar los códigos de dimensión del modelo."""
    prefijo = "Faltan datos de: "
    if texto.startswith(prefijo):
        codigos = texto.removeprefix(prefijo).split(", ")
        return traducir("Faltan datos de: {criterios}",
                        criterios=", ".join(traducir(codigo) for codigo in codigos))
    return traducir(texto)
