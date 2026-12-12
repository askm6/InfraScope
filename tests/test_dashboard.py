"""Tests del cuadro de mandos con AppTest (sin navegador).

Necesitan los datos que prepara `python -m src.cuadro_mandos.preparar_datos` y los del modelo de Olalla
(data/gold/tabla_integrada.parquet y Silver); sin ellos se saltan."""
import json
import math
import re

from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.cuadro_mandos import contrato, estado
from src.cuadro_mandos.datos import c
from src.cuadro_mandos.estilo import CLAVE_ESTILO, Estilo

TIEMPO = 60
FILAS_ESPANA = 10


ARRANQUE = Path(__file__).resolve().parents[1] / "src" / "dashboard.py"
pytestmark = pytest.mark.skipif(not (contrato.DATOS / "municipios_puntuacion.parquet").exists()
                                or not (contrato.RAIZ / "data" / "gold" / "tabla_integrada.parquet").exists(),
                                reason="faltan los datos: python -m src.cuadro_mandos.preparar_datos")


def numero_1():
    """(provincia, nota escrita como en el mapa) de la provincia n.º 1 con el modelo de Olalla y la prioridad
    equilibrada (lo que sale al abrir la app). Depende de los datos, así que no se escribe a mano."""
    from src.cuadro_mandos import datos
    proyecto = datos.Proyecto(20, 10, c.Refrigeracion.EVAPORATIVA, datos.pesos_como_tupla(c.Prioridad.EQUILIBRADA.pesos))
    mejor = datos.provincias(proyecto).iloc[0]
    return mejor["provincia"], f"{mejor['nota']:.1f}".replace(".", ",")


def provincias_con_nota():
    """El ranking de provincias que sale al abrir la app (las que tienen algún municipio con nota del modelo)."""
    from src.cuadro_mandos import datos
    proyecto = datos.Proyecto(20, 10, c.Refrigeracion.EVAPORATIVA, datos.pesos_como_tupla(c.Prioridad.EQUILIBRADA.pesos))
    return datos.provincias(proyecto)


def arrancar():
    return AppTest.from_file(str(ARRANQUE), default_timeout=TIEMPO).run()


def filas_pulsables(at):
    return [b for b in at.button if b.key and b.key.startswith("boton_")]


def texto(at):
    return " ".join(m.value for m in at.markdown)


def test_carga_sin_errores_y_muestra_las_mejores_provincias():
    at = arrancar()
    assert not at.exception
    assert len(filas_pulsables(at)) == FILAS_ESPANA + 1               # + la tarjeta del mejor sitio de España
    assert "Mejor sitio de España" in texto(at)
    assert "Mejores provincias" in texto(at)
    assert not at.get("code")                                       # sin tarjeta hasta pulsar una provincia


def test_pulsar_una_provincia_abre_su_tarjeta_y_cerrarla():
    at = arrancar()
    filas_pulsables(at)[1].click().run()
    assert not at.exception
    assert at.session_state[estado.PROVINCIA] is not None
    assert "Por qué saca esta nota" in texto(at)
    assert re.search(r"\d+\.\d{4,5}, -?\d+\.\d{4,5}", texto(at))     # coordenadas para copiar (5 decimales si es un polígono)
    assert not at.get("code")                                     # sin st.code: congelaba la página al abrirla
    at.button(key="cerrar").click().run()
    assert at.session_state[estado.PROVINCIA] is None


def test_elegir_otro_municipio_de_la_provincia():
    at = arrancar()
    filas_pulsables(at)[0].click().run()
    filas_pulsables(at)[2].click().run()
    assert not at.exception
    assert at.session_state[estado.MUNICIPIO] is not None
    assert "elegido en el mapa" in texto(at)


def test_la_provincia_se_ve_plana_con_sus_mejores_sitios_numerados():
    at = arrancar()
    filas_pulsables(at)[0].click().run()
    assert not at.exception
    mapa_json = at.get("deck_gl_json_chart")[0].proto.json
    assert '"pitch":0' in mapa_json                                   # plana, desde arriba
    assert '"numero":"1"' in mapa_json and "borde_provincia" in mapa_json
    assert "mejores sitios" in texto(at) and "Protegido" in texto(at)       # leyenda en fila, arriba


def test_cambiar_la_prioridad_cambia_el_orden():
    at = arrancar()
    antes = [b.label for b in filas_pulsables(at)]
    at.button_group(key="prioridad").set_value(c.Prioridad.CONECTIVIDAD).run()
    assert not at.exception
    assert [b.label for b in filas_pulsables(at)] != antes


def filas_ranking(at):
    return [b for b in at.button if b.key and b.key.startswith("boton_r_")]


def test_ranking_con_las_provincias_con_nota_y_descarga_csv():
    at = arrancar()
    at.button_group(key=estado.PANTALLA).set_value(estado.Pantalla.RANKING).run()
    assert not at.exception
    # Con el modelo de Olalla, Ceuta y Melilla no tienen ningún municipio con nota: salen 50 de 52
    assert len(filas_ranking(at)) == len(provincias_con_nota())
    assert at.get("download_button")


def test_pulsar_una_fila_del_ranking_la_abre_en_el_mapa():
    at = arrancar()
    at.button_group(key=estado.PANTALLA).set_value(estado.Pantalla.RANKING).run()
    next(b for b in filas_ranking(at) if b.key == "boton_r_28").click().run()
    assert not at.exception
    assert at.session_state[estado.PROVINCIA] == "28"
    assert at.session_state[estado.PANTALLA] is estado.Pantalla.MAPA


def test_inicio_y_volver_conservan_el_proyecto_y_el_tema():
    at = AppTest.from_file(str(ARRANQUE), default_timeout=180)
    ajustes = {
        "inversion": 30,
        "anios": 15,
        "refrigeracion": c.Refrigeracion.INMERSION,
        "prioridad": c.Prioridad.CONECTIVIDAD,
        CLAVE_ESTILO: Estilo.CLARO,
    }
    for clave, valor in ajustes.items():
        at.session_state[clave] = valor
    at.session_state[estado.PANTALLA] = estado.Pantalla.RANKING
    at.run()
    at.button(key="inicio_espana").click().run()
    assert not at.exception
    assert at.session_state[estado.PANTALLA] is estado.Pantalla.MAPA
    assert at.session_state[estado.PROVINCIA] is None
    assert {clave: at.session_state[clave] for clave in ajustes} == ajustes

    filas_pulsables(at)[1].click().run()
    assert at.session_state[estado.PROVINCIA] is not None
    at.button(key="volver_espana").click().run()
    assert not at.exception
    assert at.session_state[estado.PROVINCIA] is None
    assert at.session_state[estado.MUNICIPIO] is None
    assert {clave: at.session_state[clave] for clave in ajustes} == ajustes


def test_el_mapa_de_espana_escribe_el_nombre_y_la_nota_de_cada_provincia():
    at = arrancar()
    mapa_json = at.get("deck_gl_json_chart")[0].proto.json
    from src.cuadro_mandos.mapa import NOMBRE_CORTO
    provincia, nota = numero_1()
    nombre = json.dumps(NOMBRE_CORTO.get(provincia, provincia))[1:-1]       # el JSON del mapa escapa los acentos
    assert f'"texto":"{nombre}"' in mapa_json and f'"texto":"{nota}"' in mapa_json
    assert "recuadro_canarias" in mapa_json and "mejor_insignia" in mapa_json  # Canarias en su recuadro; la n.º 1, señalada
    assert not [b for b in at.button if b.key == "ir_a_canarias"]


def test_el_menu_del_proyecto_cambia_inversion_y_refrigeracion():
    at = arrancar()
    at.select_slider(key="inversion").set_value(100).run()           # un solo deslizador, con paradas
    assert not at.exception
    assert at.select_slider(key="inversion").value == 100
    at.button_group(key="refrigeracion").set_value(c.Refrigeracion.INMERSION).run()
    assert not at.exception
    assert at.session_state["refrigeracion"] is c.Refrigeracion.INMERSION
    assert "Lo que más pesa" in texto(at) and "mil m³/año" in texto(at)          # pista y resultado del menú


def test_el_mapa_va_ligero_sin_mapa_base_ni_filtros():
    at = arrancar()
    mapa_json = at.get("deck_gl_json_chart")[0].proto.json
    assert '"mapStyle":"__MAP_STYLE__"' in mapa_json                   # sin el segundo motor de mapas debajo
    assert '"doubleClickZoom":false' in mapa_json                      # el doble clic no hace saltar el mapa
    assert '"id":"sombra"' in mapa_json                                # la sombra es una imagen fija
    assert not [h for h in at.get("html") if "drop-shadow" in h.proto.body]


def test_el_boton_cambia_entre_modo_oscuro_y_claro():
    at = arrancar()
    assert Estilo.OSCURO.paleta.fondo in at.get("html")[0].proto.body
    at.button_group(key=CLAVE_ESTILO).set_value(Estilo.CLARO).run()
    assert not at.exception
    assert Estilo.CLARO.paleta.fondo in at.get("html")[0].proto.body


def _capa(at, prefijo):
    capas = json.loads(at.get("deck_gl_json_chart")[0].proto.json)["layers"]
    return next(capa for capa in capas if capa["id"].startswith(prefijo))


def _con_el_color_del_numero_1(filas):
    top = [*Estilo.OSCURO.paleta.torre_mejor, 255]
    return {f["titulo"] for f in filas if f["color"] == top}               # una provincia puede ir en varios trozos


def test_el_numero_1_es_el_unico_con_el_amarillo_mas_fuerte():
    at = arrancar()
    assert _con_el_color_del_numero_1(_capa(at, "provincias")["data"]) == {numero_1()[0]}


def test_los_de_un_mismo_color_no_son_iguales_sino_un_degradado():
    at = arrancar()
    por_etiqueta = {}
    for f in _capa(at, "provincias")["data"]:
        por_etiqueta.setdefault(f["linea1"].split(" ", 3)[-1], []).append(tuple(f["color"]))
    mayor = max(por_etiqueta.values(), key=len)                         # el color con más provincias
    assert len(mayor) > 1 and len(set(mayor)) > 1                       # no todo el mismo color es igual
    filas_pulsables(at)[0].click().run()
    municipios = _capa(at, "municipios")["data"]
    assert len({tuple(f["color"]) for f in municipios}) > 10              # dentro de la provincia, también


def _luminosidad(rgb):
    lineal = [(v / 255) / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in rgb]
    return 0.2126 * lineal[0] + 0.7152 * lineal[1] + 0.0722 * lineal[2]


def _distancias_al_fondo(estilo, notas):
    fondo = _luminosidad(tuple(int(estilo.paleta.fondo[i:i + 2], 16) for i in (1, 3, 5)))
    return [abs(_luminosidad(estilo.rgb_nota(n)) - fondo) for n in notas]


def _crece(valores):
    return all(a < b for a, b in zip(valores, valores[1:]))


def test_dentro_de_cada_color_cuanto_mejor_la_nota_mas_fuerte():
    for tramo in ((5, 25, 40), (46, 55, 64), (70, 85, 98)):           # morado, turquesa y amarillo
        assert _crece(_distancias_al_fondo(Estilo.CLARO, tramo)), tramo     # (en oscuro, los mismos colores)


def _oklch(rgb):
    """(luz, viveza, tono) de un color: OKLCH, el espacio en el que está calculada la rampa."""
    lineal = [(v / 255) / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in rgb]
    r, g, b = lineal
    l, m, s = ((0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3),
               (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3),
               (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3))
    luz = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    bb = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return luz, math.hypot(a, bb), math.degrees(math.atan2(bb, a)) % 360


def test_en_oscuro_el_mapa_lleva_los_mismos_colores_que_en_claro():
    oscuro, claro = Estilo.OSCURO.paleta, Estilo.CLARO.paleta
    assert oscuro.rampa == claro.rampa
    assert (oscuro.torre_mejor, oscuro.descartado, oscuro.rayas) == (claro.torre_mejor, claro.descartado, claro.rayas)


def test_el_amarillo_flojo_es_dorado_y_no_mostaza_sucia():
    assert 78 <= _oklch(Estilo.OSCURO.rgb_nota(67))[2] <= 92          # tono dorado (el oliva va de 95 en adelante)


def _diferencia(rgb1, rgb2):
    """Diferencia entre dos colores (ΔE en OKLab): por debajo de 0,15 cuesta distinguirlos a simple vista."""
    puntos = []
    for luz, viveza, tono in (_oklch(rgb1), _oklch(rgb2)):
        puntos.append((luz, viveza * math.cos(math.radians(tono)), viveza * math.sin(math.radians(tono))))
    return math.dist(*puntos)


def test_el_lila_y_el_turquesa_se_distinguen_bien():
    estilo = Estilo.CLARO                                              # (en oscuro, los mismos colores)
    assert _diferencia(estilo.rgb_nota(43.9), estilo.rgb_nota(44)) >= 0.15    # justo en el cambio de clase
    assert _diferencia(estilo.rgb_nota(38), estilo.rgb_nota(50)) >= 0.15


def _a_pixeles(vista, ancho, alto, longitud, latitud):
    """Dónde cae un punto en la pantalla con esa cámara (Mercator, como deck.gl: el mundo mide 512 · 2^zoom)."""
    pixeles = 512 * 2 ** vista.zoom
    y = lambda lat: math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    return (ancho / 2 + (longitud - vista.longitude) * pixeles / 360,
            alto / 2 - (y(latitud) - y(vista.latitude)) * pixeles / (2 * math.pi))


def test_espana_entera_cabe_en_pantallas_pequenas_y_grandes():
    from src.cuadro_mandos import datos
    from src.cuadro_mandos import mapa
    poligonos = datos.poligonos_provincias(recuadro=True)
    oeste, sur = poligonos["oeste"].min(), poligonos["sur"].min()
    este, norte = poligonos["este"].max(), poligonos["norte"].max()
    for ancho, alto in ((1366, 657), (1431, 759), (1920, 960)):
        vista = mapa.vista_espana(poligonos, ancho, alto)
        izquierda, arriba = _a_pixeles(vista, ancho, alto, oeste, norte)
        derecha, abajo = _a_pixeles(vista, ancho, alto, este, sur)
        assert izquierda >= 400 and derecha <= ancho - 10, (ancho, alto)      # ni bajo la tarjeta ni fuera
        assert arriba >= 75 and abajo <= alto - 10, (ancho, alto)             # ni bajo la barra ni cortada abajo


def test_el_turquesa_va_tranquilo_y_el_amarillo_es_lo_que_mas_se_ve():
    estilo = Estilo.CLARO                                              # (en oscuro, los mismos colores)
    viveza_turquesa = max(_oklch(estilo.rgb_nota(n))[1] for n in (44.0, 55.0, 66.9))
    assert viveza_turquesa <= 0.6 * _oklch(estilo.rgb_nota(67.0))[1]   # un 6,69 no parece más importante que un 6,7


def test_el_menu_va_por_pasos_y_se_puede_restablecer():
    at = arrancar()
    assert "¿Cuánto vas a invertir?" in texto(at) and "¿Cómo se enfría?" in texto(at)     # cuatro preguntas
    at.select_slider(key="anios").set_value(20).run()                 # el plazo, con un deslizador
    at.select_slider(key="inversion").set_value(100).run()
    assert at.session_state["anios"] == 20 and at.select_slider(key="inversion").value == 100
    at.button(key="restablecer").click().run()
    assert not at.exception
    assert at.session_state["anios"] == 10 and at.select_slider(key="inversion").value == 20


def test_el_plazo_de_recuperacion_sale_en_rojo_y_no_deja_seguir_si_es_menor_que_el_real(monkeypatch):
    from src.cuadro_mandos import barra, modelos_reales
    at = arrancar()
    assert "¿En cuántos años quieres recuperar la inversión?" in texto(at)
    plazos = barra._plazos_posibles()
    assert plazos and all(a <= modelos_reales.vida_util_anios() for a in plazos)
    monkeypatch.setattr(modelos_reales, "plazo_recuperacion_anios", lambda inversion, refrigeracion, con_componentes=False: 20.0)   # recuperación real: 20 años
    at = arrancar()
    at.button(key="menu_siguiente").click().run()                 # paso 2: el plazo
    at.select_slider(key="anios").set_value(10).run()
    assert len(at.error) == 1 and at.button(key="menu_siguiente").disabled
    at.select_slider(key="anios").set_value(20).run()
    assert len(at.error) == 0 and not at.button(key="menu_siguiente").disabled


def test_el_menu_ensena_en_vivo_el_mejor_sitio_con_lo_elegido():
    at = arrancar()
    mejor = provincias_con_nota().iloc[0]["municipio_recomendado"]
    assert "El mejor sitio para tu centro de datos" in texto(at) and mejor in texto(at)


def test_el_menu_es_un_asistente_paso_a_paso():
    at = arrancar()
    assert at.session_state["paso_menu"] == 0 and "Paso 1 de 4" in texto(at)
    at.button(key="menu_siguiente").click().run()                        # una pregunta cada vez
    assert at.session_state["paso_menu"] == 1
    at.button(key="menu_atras").click().run()
    assert at.session_state["paso_menu"] == 0
    for _ in range(4):
        at.button(key="menu_siguiente").click().run()
    assert not at.exception
    assert at.session_state["paso_menu"] == 4 and "Tu resultado" in texto(at)
    at.button(key="ir_paso_2").click().run()                             # desde el resultado, a cambiar algo
    assert at.session_state["paso_menu"] == 2


def test_el_modo_real_sin_modelos_dice_que_falta_y_no_inventa_notas(monkeypatch):
    import streamlit as st
    from src.cuadro_mandos import datos, modelos_reales
    # El índice ya está conectado (modelo de Olalla): aquí se desconecta para ver cómo avisa la app
    monkeypatch.setattr(modelos_reales, "nota_viabilidad", modelos_reales._sin_conectar)
    st.cache_data.clear()                                          # sin tablas cacheadas por otros tests
    at = arrancar()                                                                              # siempre en modo Real
    assert not at.exception
    assert "Índice de viabilidad" in texto(at)                                                  # qué falta
    assert not re.search(r"#\d{2}\b", texto(at))                                               # sin números de issue
    mapa_json = at.get("deck_gl_json_chart")[0].proto.json
    assert "provincias_sin_notas" in mapa_json                                               # España en gris, sin notas
    assert "fuente_datos" not in at.session_state                                           # sin botón de vista previa
    st.cache_data.clear()                                          # no dejar esta tabla a medias al siguiente test


def test_vista_previa_y_modo_real_dan_las_mismas_notas_y_el_mismo_ranking():
    """Las dos vistas usan el modelo de Olalla: mismas columnas, mismas notas y misma provincia n.º 1. Solo
    cambian los costes (provisionales en la vista previa; del simulador en el modo Real)."""
    import dataclasses
    from src.cuadro_mandos import datos
    from src.cuadro_mandos import modelos_reales
    from src.cuadro_mandos.datos import c
    previa = datos.Proyecto(20, 10, c.Refrigeracion.EVAPORATIVA, datos.pesos_como_tupla(c.Prioridad.EQUILIBRADA.pesos))
    real = dataclasses.replace(previa, fuente=datos.Fuente.REAL)
    assert modelos_reales.conectado(modelos_reales.INDICE)
    tabla_real, tabla_previa = modelos_reales.municipios(real), datos.municipios(previa)
    assert set(tabla_previa.columns) <= set(tabla_real.columns)
    assert tabla_real["nota"].equals(tabla_previa["nota"])
    assert datos.provincias(real)["provincia"].iloc[0] == datos.provincias(previa)["provincia"].iloc[0]


def test_datos_y_apariencia_van_escondidos_en_el_menu_de_perfil(monkeypatch):
    from src.cuadro_mandos import datos, modelos_reales
    monkeypatch.setattr(modelos_reales, "nota_viabilidad", modelos_reales._sin_conectar)   # sin leer el Data Lake
    at = arrancar()
    assert "Ajustes" in texto(at) and "Apariencia" in texto(at) and "Datos de ejemplo" not in texto(at)
    at.button_group(key=CLAVE_ESTILO).set_value(Estilo.CLARO).run()
    assert not at.exception
    assert "3 de 5 modelos conectados" in texto(at)          # consumos (#61), clasificador (#59) y simulador (#62); el índice, desconectado aquí
    assert at.session_state[CLAVE_ESTILO] is Estilo.CLARO


def test_el_css_no_lleva_nada_que_parezca_html():
    """Si el CSS lleva algo como «<p>» (aunque sea en un comentario), al limpiar el st.html se pierde todo
    el estilo y la página se descoloca."""
    from src.cuadro_mandos import estilo
    bloques = (estilo._BASE, estilo._PIEZAS, estilo._CONTROLES, estilo._INTERFAZ, estilo._PANEL_Y_BARRA, estilo._MENU,
               estilo._ASISTENTE, estilo._MODO_REAL, estilo._PERFIL, estilo._PULIDO)
    assert not [b for b in bloques if "<" in b]


# ---------------- Comprobaciones de la issue #63 (docs/evidencias/P14.md) ----------------

def _municipio(codigo_ine, nota):
    return {"codigo_provincia": codigo_ine[:2], "provincia": f"Provincia {codigo_ine[:2]}", "codigo_ccaa": "01",
            "ccaa": "Comunidad", "nota": nota, "semaforo": "VERDE", "color": "#000000", "codigo_ine": codigo_ine,
            "municipio": f"Municipio {codigo_ine}", "latitud": 40.0, "longitud": -3.0, "apto": True}


def test_con_notas_empatadas_la_recomendacion_no_depende_del_orden_de_las_filas():
    """Dos municipios empatados en la provincia 01 y dos provincias con la misma nota: gana siempre el código
    INE más bajo, y la provincia de código más bajo va antes, lleguen las filas en el orden que lleguen."""
    tabla = pd.DataFrame([_municipio("01002", 8.0), _municipio("01001", 8.0), _municipio("01003", 5.0),
                          _municipio("02001", 8.0)])
    for semilla in range(10):
        ranking = contrato.ranking_provincias(tabla.sample(frac=1, random_state=semilla))
        assert ranking["codigo_ine_recomendado"].tolist() == ["01001", "02001"]
        assert ranking["posicion"].tolist() == [1, 2]


def test_con_los_datos_reales_barajar_las_filas_no_cambia_el_ranking():
    from src.cuadro_mandos import modelos_reales
    municipios = c.cargar_municipios()
    for prioridad in c.Prioridad:
        tabla = modelos_reales.con_nota_del_modelo(municipios, prioridad.pesos)
        esperado = modelos_reales.ranking_provincias(tabla)[["codigo_provincia", "codigo_ine_recomendado"]]
        for semilla in range(3):
            barajado = modelos_reales.ranking_provincias(tabla.sample(frac=1, random_state=semilla))
            assert barajado[["codigo_provincia", "codigo_ine_recomendado"]].equals(esperado), prioridad


def test_los_municipios_de_una_provincia_van_por_nota_y_a_igual_nota_por_codigo():
    from src.cuadro_mandos import datos
    proyecto = datos.Proyecto(20, 10, c.Refrigeracion.EVAPORATIVA, datos.pesos_como_tupla(c.Prioridad.EQUILIBRADA.pesos))
    tabla = datos.municipios_de(proyecto, "05")                    # Ávila
    assert list(tabla["codigo_ine"]) == list(tabla.sort_values(["nota", "codigo_ine"],
                                                               ascending=[False, True])["codigo_ine"])


def test_sin_paquete_avisa_antes_de_mostrar_controles(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(contrato, "RAIZ", tmp_path)
    at = arrancar()
    assert not at.exception
    assert "no puede cargar los datos necesarios" in at.error[0].value
    assert not at.button_group
    assert "municipios_puntuacion.parquet" in caplog.text


def test_ceuta_y_melilla_avisan_de_que_no_tienen_datos_de_energia():
    municipios = c.cargar_municipios().set_index("codigo_ine")
    for codigo in ("51001", "52001"):
        assert [aviso for aviso in c.dimensiones_sin_datos(municipios.loc[codigo]) if aviso.startswith("Energía")]
    assert c.dimensiones_sin_datos(municipios.loc["28079"]) == []      # Madrid tiene todos los datos
    at = arrancar()
    at.session_state[estado.PROVINCIA] = "51"
    at.run()
    assert not at.exception
    # Con el modelo de Olalla Ceuta no tiene nota: no hay ficha, se vuelve a España y se avisa
    assert at.session_state[estado.PROVINCIA] is None
    assert any("no tiene nota" in t.value for t in at.toast)


def test_las_coordenadas_dicen_que_punto_son():
    assert c.coordenadas_texto(40.4168, -3.7038) == "40.4168, -3.7038"   # 4 decimales, como el dato de origen
    sin_poligono = pd.Series({"latitud": 40.4168, "longitud": -3.7038})
    assert c.coordenadas_del_sitio(sin_poligono)[3].startswith("Punto de referencia del municipio")
    at = arrancar()
    filas_pulsables(at)[1].click().run()
    assert "Polígono industrial" in texto(at) or "Punto de referencia del municipio" in texto(at)


def test_el_selector_de_componentes_cambia_el_proyecto_sin_ocultar_el_desglose():
    from src.cuadro_mandos import barra
    at = arrancar()
    assert at.session_state[barra.COMPONENTES] is False                 # por defecto, como siempre
    at.session_state[barra.COMPONENTES] = True
    at.run()
    assert not at.exception and at.session_state[barra.COMPONENTES] is True
    at.button(key="restablecer").click().run()
    assert at.session_state[barra.COMPONENTES] is False
