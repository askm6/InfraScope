"""Tests de la pantalla «Cómo funciona» (src/cuadro_mandos/conceptos.py). No necesitan datos."""
import re

import pytest

from src.cuadro_mandos import conceptos, idioma

CAMPOS = ("nombre", "que_es", "formula", "letras", "donde")


def test_pocas_ideas_y_todas_completas():
    assert len(conceptos.CONCEPTOS) == 8                            # pocas y sencillas; el título dice «en ocho ideas»
    assert len({c.clave for c in conceptos.CONCEPTOS}) == len(conceptos.CONCEPTOS)
    for concepto in conceptos.CONCEPTOS:
        assert all(getattr(concepto, campo).strip() for campo in CAMPOS), concepto.clave


def test_estan_las_ideas_que_pide_la_documentacion():
    nombres = {c.nombre for c in conceptos.CONCEPTOS}
    assert {"Nota de viabilidad", "Regresión lineal", "Significancia estadística", "Regresión logística",
            "Correlación", "VAN y TIR"} <= nombres


def _tiene_palabras(texto):
    """Las fórmulas solo con letras sueltas (y = a + b·x) se leen igual en los dos idiomas."""
    return re.search(r"[A-Za-zÁÉÍÓÚáéíóúñ]{3,}", re.sub(r"<[^>]+>", " ", texto)) is not None


def test_todos_los_textos_tienen_traduccion_al_ingles():
    sin_traducir = [getattr(c, campo) for c in conceptos.CONCEPTOS for campo in CAMPOS
                    if _tiene_palabras(getattr(c, campo)) and getattr(c, campo) not in idioma._CATALOGO]
    assert not sin_traducir


@pytest.mark.parametrize(("lengua", "nombre", "donde"), [
    ("es", "Regresión lineal", "En el análisis de datos"),
    ("en", "Linear regression", "In the data analysis"),
])
def test_la_tarjeta_lleva_nombre_formula_y_donde_se_ve(monkeypatch, lengua, nombre, donde):
    monkeypatch.setattr(idioma, "actual", lambda: lengua)
    concepto = next(c for c in conceptos.CONCEPTOS if c.clave == "regresion_lineal")
    html = conceptos.tarjeta(concepto)
    assert f"<b>{nombre}</b>" in html
    assert "<div class='formula'><i>y</i> = <i>a</i> + <i>b</i> × <i>x</i></div>" in html
    assert donde in html
