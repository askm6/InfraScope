from contextlib import nullcontext
from string import Formatter

import pandas as pd
import pytest

from streamlit.testing.v1 import AppTest

from src.cuadro_mandos import idioma, modelos_reales, ranking, tarjetas
from src.cuadro_mandos.contrato import Refrigeracion
from src.cuadro_mandos.estilo import Estilo


@pytest.mark.parametrize(("lengua", "etiquetas", "cantidad"), [
    ("es", ("Muy recomendable", "Con reservas", "Poco recomendable", "Protegido"), "1.234"),
    ("en", ("Highly recommended", "With reservations", "Low recommendation", "Protected"), "1,234"),
])
def test_leyenda_agrupa_color_etiqueta_y_cantidad(monkeypatch, lengua, etiquetas, cantidad):
    tabla = pd.DataFrame({"apto": [True] * 1237 + [False] * 12,
                          "nota": [90] * 1234 + [60] * 2 + [40] + [0] * 12})
    salida = []
    monkeypatch.setattr(idioma, "actual", lambda: lengua)
    monkeypatch.setattr(tarjetas.st, "container", lambda **_: nullcontext())
    monkeypatch.setattr(tarjetas.ui, "html", salida.append)
    tarjetas.leyenda_provincia(tabla, Estilo.CLARO)
    entradas = salida[0].split("<li class='leyenda-entrada'")[1:]
    assert len(entradas) == 6
    for entrada, etiqueta, total in zip(entradas, etiquetas, (cantidad, "2", "1", "12")):
        assert "<i aria-hidden='true' style='background:" in entrada
        assert f"<span>{etiqueta}</span><b>{total}</b></li>" in entrada


def test_catalogo_conserva_los_parametros():
    def parametros(texto):
        return {campo for _, campo, _, _ in Formatter().parse(texto) if campo}

    for castellano, ingles in idioma._CATALOGO.items():
        assert parametros(castellano) == parametros(ingles)


def test_ranking_y_numeros_usando_idioma_de_la_sesion(monkeypatch):
    sesion = {
        idioma.CLAVE_IDIOMA: "es", "inversion": 30, "provincia": "28",
    }
    monkeypatch.setattr(idioma.st, "session_state", sesion)
    assert "Provincia" in ranking.cabecera()
    assert idioma.numero(1234.5) == "1.234,5"

    sesion[idioma.CLAVE_IDIOMA] = "en"
    assert "Province" in ranking.cabecera()
    assert idioma.numero(1234.5) == "1,234.5"
    assert idioma.traducir("Ver {provincia} en el mapa", provincia="A Coruña") == (
        "View A Coruña on the map"
    )
    assert (sesion["inversion"], sesion["provincia"]) == (30, "28")


def test_selector_cambia_el_proyecto_y_grafico_sin_cambiar_el_escenario(monkeypatch):
    monkeypatch.setattr(modelos_reales, "conectado", lambda modelo: True)

    def pantalla():
        import streamlit as st

        from src.cuadro_mandos import barra, componentes, estado
        from src.cuadro_mandos.estilo import Estilo

        estado.iniciar()
        barra._iniciar()
        barra._menu_perfil()
        st.markdown(barra._resumen())
        st.html(componentes.grafica_anual([2025, 2026], [1500, 1700], [True, False], "GWh"))
        st.write(Estilo.actual().name)

    prueba = AppTest.from_function(pantalla, default_timeout=20)
    prueba.session_state["inversion"] = 30
    prueba.session_state["anios"] = 15
    prueba.session_state["provincia"] = "28"
    prueba.session_state["municipio"] = "28079"
    prueba.session_state["estilo"] = Estilo.CLARO
    prueba.session_state["refrigeracion"] = Refrigeracion.INMERSION
    prueba.run()
    assert not prueba.exception
    assert any("Tu proyecto" in elemento.value for elemento in prueba.markdown)
    assert "Datos observados y previsión" in prueba.get("html")[-1].proto.body
    prueba.radio(key=idioma.CLAVE_IDIOMA).set_value("en").run()
    assert not prueba.exception
    assert any("Your project" in elemento.value and "15-year payback" in elemento.value
               for elemento in prueba.markdown)
    assert "Observed data and forecast" in prueba.get("html")[-1].proto.body
    assert prueba.session_state["provincia"] == "28"
    assert prueba.session_state["municipio"] == "28079"
    assert prueba.session_state["inversion"] == 30
    assert prueba.session_state["anios"] == 15
    assert prueba.session_state["estilo"] is Estilo.CLARO
    assert prueba.session_state["refrigeracion"] is Refrigeracion.INMERSION
    prueba.radio(key=idioma.CLAVE_IDIOMA).set_value("es").run()
    assert any("Tu proyecto" in elemento.value for elemento in prueba.markdown)


def test_leyenda_separa_protegidos_de_los_que_no_cumplen_el_cpd(monkeypatch):
    tabla = pd.DataFrame({"apto": [True, False, False, False], "nota": [60, 0, 0, 0],
                          "motivo_descarte": [None, "El centro del municipio está dentro de un espacio protegido (Red Natura 2000)",
                                              "el CPD no cabe en la red: x", "Sistema eléctrico aislado: x"]})
    salida = []
    monkeypatch.setattr(idioma, "actual", lambda: "es")
    monkeypatch.setattr(tarjetas.st, "container", lambda **_: nullcontext())
    monkeypatch.setattr(tarjetas.ui, "html", salida.append)
    tarjetas.leyenda_provincia(tabla, Estilo.CLARO)
    assert "<span>Protegido</span><b>1</b>" in salida[0]
    assert "<span>No cumple el CPD</span><b>2</b>" in salida[0]
