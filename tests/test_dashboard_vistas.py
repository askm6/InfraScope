"""Tests de las vistas de la issue #64: escenario visible, ranking completo, ficha completa, comparar,
previsiones, resultados de los modelos y exportación con parámetros y versiones.

Los primeros no necesitan datos; los de la app usan los de `python -m src.cuadro_mandos.preparar_datos`
(y los de los modelos de Pol) y se saltan si no están."""
import io
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.cuadro_mandos import contrato, estado
from src.cuadro_mandos.datos import c

TIEMPO = 60
ARRANQUE = Path(__file__).resolve().parents[1] / "src" / "dashboard.py"
HAY_DATOS = (contrato.DATOS / "municipios_puntuacion.parquet").exists()
con_datos = pytest.mark.skipif(not HAY_DATOS, reason="faltan los datos: python -m src.cuadro_mandos.preparar_datos")


def _tabla_calidad():
    """Tres municipios: uno con todo, uno sin datos de energía (como Ceuta) y otro con el clima estimado."""
    indicadores = {i["columna"]: [1.0, 1.0, 1.0] for lista in contrato.cargar_metadatos()["dimensiones"].values()
                   for i in lista}
    tabla = pd.DataFrame({"codigo_ine": ["1", "2", "3"], **indicadores,
                          "estimado_clima": [False, False, True], "fuente_clima": [None, None, "Madrid (12 km)"],
                          "estimado_suelo_y_riesgos": [False, False, False], "fuente_suelo_y_riesgos": [None] * 3})
    tabla.loc[1, ["renovable_pct", "autoabastecimiento_pct"]] = float("nan")
    return tabla


# ---------------- Calidad de los datos ----------------

@con_datos
def test_la_calidad_dice_que_falta_que_es_estimado_y_si_hay_datos_suficientes():
    calidad = contrato.calidad_datos(_tabla_calidad())
    assert calidad["datos_suficientes"].tolist() == [True, False, True]          # sin energía no es fiable
    assert calidad["dimensiones_sin_datos"].tolist() == ["", "Energía", ""]
    assert calidad["datos_estimados"].tolist() == ["", "", "Clima (de Madrid (12 km))"]
    assert calidad.loc[0, "cobertura_pct"] == 100 and calidad.loc[1, "cobertura_pct"] < 100


@con_datos
def test_los_municipios_cargados_llevan_su_calidad_y_ceuta_y_melilla_no_tienen_datos_suficientes():
    tabla = contrato.cargar_municipios()
    insuficientes = tabla.loc[~tabla["datos_suficientes"], "municipio"].tolist()
    assert sorted(insuficientes) == ["Ceuta", "Melilla"]
    assert tabla["datos_estimados"].str.contains("Clima").sum() > 8000          # el clima solo existe en 29 sitios


# ---------------- Escenario y exportación ----------------

def _proyecto(fuente=None, **cambios):
    from src.cuadro_mandos import datos
    base = dict(inversion_meur=20, anios=10, refrigeracion=c.Refrigeracion.EVAPORATIVA,
                pesos=datos.pesos_como_tupla(c.Prioridad.EQUILIBRADA.pesos), fuente=fuente or datos.Fuente.PREVIA)
    return datos.Proyecto(**{**base, **cambios})


def _leer_csv(contenido):
    return pd.read_csv(io.BytesIO(contenido), comment="#", encoding="utf-8-sig", dtype={"codigo_ine": str})


@con_datos
def test_el_csv_lleva_los_parametros_las_unidades_y_las_versiones_del_escenario_visible():
    from src.cuadro_mandos import datos, escenario
    proyecto = _proyecto()
    ranking = datos.provincias(proyecto)
    contenido = escenario.csv(ranking, proyecto, escenario.Vista.RANKING, metrica="nota",
                              filtros={"comunidad": "Todas"})
    cabecera = [linea for linea in contenido.decode("utf-8-sig").splitlines() if linea.startswith("#")]
    texto = "\n".join(cabecera)
    for esperado in ("inversion_meur: 20", "anios: 10", "refrigeracion: Evaporativa", "prioridad: Equilibrada",
                     "metrica: nota", "filtro_comunidad: Todas", "version_datos:", "version_app:", "van_meur" if
                     "van_meur" in ranking else "coste_operativo_meur: M€"):
        assert esperado in texto, esperado
    leido = _leer_csv(contenido)
    assert leido["provincia"].tolist() == ranking["provincia"].tolist()             # lo mismo que la pantalla
    assert leido["nota"].round(2).tolist() == ranking["nota"].round(2).tolist()


@con_datos
def test_en_el_csv_de_municipios_los_valores_estimados_siguen_marcados():
    from src.cuadro_mandos import datos, escenario
    proyecto = _proyecto()
    tabla = datos.municipios(proyecto)
    leido = _leer_csv(escenario.csv(tabla, proyecto, escenario.Vista.MUNICIPIOS))
    assert len(leido) == 8132
    assert {"estimado_clima", "fuente_clima", "datos_estimados", "datos_suficientes"} <= set(leido.columns)
    assert leido["estimado_clima"].sum() > 8000
    assert not leido.set_index("codigo_ine").loc["51001", "datos_suficientes"]          # Ceuta, sin energía


@con_datos
def test_en_modo_real_el_csv_dice_con_que_modelos_y_datos_se_hizo():
    from src.cuadro_mandos import escenario, modelos_reales
    from src.cuadro_mandos.datos import Fuente
    texto = "\n".join(f"{clave}: {valor}" for clave, valor in escenario.versiones(_proyecto(Fuente.REAL)))
    assert "scoring.py" in texto and "simulador_pol.py" in texto
    if modelos_reales.PREVISIONES_PARQUET.exists():
        assert "previsiones_pol.parquet" in texto and "sha256" in texto
    if modelos_reales.CLASIFICADOR_JSON.exists():
        assert "regresion_logistica" in texto or "random_forest" in texto or "gradient" in texto


def test_la_prioridad_ajustada_a_mano_se_nombra_asi():
    from src.cuadro_mandos import escenario
    pesos = {**c.Prioridad.EQUILIBRADA.pesos, c.Dimension.AGUA: 0.5}
    from src.cuadro_mandos import datos
    proyecto = _proyecto(pesos=datos.pesos_como_tupla(c.normalizar_pesos(pesos)))
    assert "ajustada a mano" in escenario.prioridad_texto(proyecto)
    assert "ajustada a mano" not in escenario.prioridad_texto(_proyecto())


# ---------------- La app (AppTest, sin navegador) ----------------

def arrancar(fuente=None):
    from src.cuadro_mandos.datos import Fuente
    at = AppTest.from_file(str(ARRANQUE), default_timeout=TIEMPO).run()
    if fuente is Fuente.REAL:
        at.button_group(key="fuente_datos").set_value(Fuente.REAL).run()
    return at


def ir_a(at, pantalla):
    at.button_group(key=estado.PANTALLA).set_value(pantalla).run()
    assert not at.exception, at.exception[0].value if at.exception else ""
    return at


def texto(at):
    return " ".join(m.value for m in at.markdown)


NUEVAS = (estado.Pantalla.COMPARAR, estado.Pantalla.PREVISIONES, estado.Pantalla.MODELOS)


@con_datos
@pytest.mark.parametrize("pantalla", NUEVAS, ids=lambda p: p.name)
def test_cada_pantalla_nueva_carga_y_dice_el_escenario(pantalla):
    at = ir_a(arrancar(), pantalla)
    assert "Escenario" in texto(at) and "20 M€" in texto(at) and "10 años" in texto(at) and "Prioridad" in texto(at)


@con_datos
def test_el_ranking_dice_metrica_filtros_y_prioridad_y_aguanta_un_solo_resultado():
    at = ir_a(arrancar(), estado.Pantalla.RANKING)
    assert "Ordenado por" in texto(at) and "Comunidad" in texto(at) and "Equilibrada" in texto(at)
    assert len(at.get("download_button")) == 2                          # el ranking y todos los municipios
    at.selectbox(key="filtro_comunidad").set_value("Comunidad de Madrid").run()
    assert not at.exception
    filas = [b for b in at.button if b.key and b.key.startswith("boton_r_")]
    assert [b.key for b in filas] == ["boton_r_28"] and "1 provincia" in texto(at)
    assert "Comunidad de Madrid" in texto(at)                          # el filtro activo, en la tira del escenario


@con_datos
def test_solo_rentables_sin_ninguna_explica_por_que():
    from src.cuadro_mandos.datos import Fuente
    at = ir_a(arrancar(Fuente.REAL), estado.Pantalla.RANKING)
    at.toggle(key="solo_rentables").set_value(True).run()
    assert not at.exception
    filas = [b for b in at.button if b.key and b.key.startswith("boton_r_")]
    if not filas:
        assert "ninguna provincia" in texto(at) and "VAN positivo" in texto(at)
    assert "solo VAN positivo" in texto(at)


@con_datos
def test_la_ficha_completa_ensena_cada_dato_con_su_fuente_su_fecha_y_si_es_estimado():
    at = arrancar()
    next(b for b in at.button if b.key and b.key.startswith("boton_")).click().run()     # el mejor sitio de España
    at.button(key="abrir_ficha").click().run()
    assert not at.exception
    contenido = texto(at)
    assert "Cada dato, con su fuente" in contenido
    for fuente in ("REE", "INE", "AEMET", "MITECO", "Wikidata"):
        assert fuente in contenido, fuente
    assert "estimado" in contenido and "2025" in contenido


@con_datos
def test_desde_la_ficha_se_lleva_a_comparar_y_se_puede_quitar():
    at = arrancar()
    next(b for b in at.button if b.key and b.key.startswith("boton_")).click().run()
    codigo = at.session_state[estado.MUNICIPIO] or None
    at.button(key="llevar_a_comparar").click().run()
    assert not at.exception
    assert at.session_state[estado.PANTALLA] is estado.Pantalla.COMPARAR
    elegidos = at.session_state[estado.COMPARADOS]
    assert len(elegidos) == 1 and (codigo is None or elegidos == [codigo])
    assert "Solo hay uno" in texto(at)
    at.button(key=f"quitar_{elegidos[0]}").click().run()
    assert not at.exception and "Elige dos o tres municipios" in texto(at)


@con_datos
def test_comparar_empieza_con_los_tres_mejores_sitios_en_la_misma_escala():
    from src.cuadro_mandos import datos
    at = ir_a(arrancar(), estado.Pantalla.COMPARAR)
    proyecto = datos.Proyecto(20, 10, c.Refrigeracion.EVAPORATIVA, datos.pesos_como_tupla(c.Prioridad.EQUILIBRADA.pesos))
    assert at.session_state[estado.COMPARADOS] == datos.provincias(proyecto)["codigo_ine_recomendado"].head(3).tolist()
    assert at.get("plotly_chart") and "Indicadores lado a lado" in texto(at)
    assert '"range":[0,10]' in at.get("plotly_chart")[0].proto.spec.replace(" ", "")   # radar de 0 a 10
    assert len(at.get("download_button")) == 1


@con_datos
def test_las_previsiones_salen_con_su_intervalo_y_sus_limites():
    at = ir_a(arrancar(), estado.Pantalla.PREVISIONES)
    from src.cuadro_mandos import modelos_reales
    if not modelos_reales.PREVISIONES_PARQUET.exists():
        pytest.skip("faltan las previsiones: python -m src.previsiones_pol")
    assert at.get("plotly_chart") and "Intervalo aprox. del 95 %" in at.get("plotly_chart")[0].proto.spec
    assert "Límites de esta previsión" in texto(at) and "repetir el año anterior" in texto(at)
    at.selectbox(key="serie_prevista").set_value("coste_agua").run()
    assert not at.exception and "Solo hay 5 datos" in texto(at)


@con_datos
def test_sin_previsiones_se_explica_que_falta_y_como_crearlas(monkeypatch, tmp_path):
    from src.cuadro_mandos import modelos_reales
    monkeypatch.setattr(modelos_reales, "HISTORIA_PREVISIONES_PARQUET", tmp_path / "no_existe.parquet")
    at = ir_a(arrancar(), estado.Pantalla.PREVISIONES)
    assert "Aún no hay previsiones" in texto(at) and "python -m src.previsiones_pol" in texto(at)
    assert not at.get("plotly_chart")


@con_datos
def test_la_pantalla_de_modelos_ensena_resultados_y_como_leerlos():
    from src.cuadro_mandos.datos import Fuente
    at = ir_a(arrancar(Fuente.REAL), estado.Pantalla.MODELOS)
    contenido = texto(at)
    for esperado in ("Cómo se reparte", "ROC-AUC", "tirar una moneda", "Contra repetir el año anterior",
                     "Supuestos del simulador", "Con VAN positivo"):
        assert esperado in contenido, esperado


@con_datos
def test_poner_todos_los_pesos_a_cero_lo_avisa_y_no_cambia_la_nota_a_escondidas():
    at = arrancar()
    antes = [b.label for b in at.button if b.key and b.key.startswith("boton_")]
    for d in c.Dimension:
        at.slider(key=f"peso_EQUILIBRADA_{d.name}").set_value(0)
    at.run()
    assert not at.exception
    assert "Todos los pesos están a 0" in texto(at)
    assert [b.label for b in at.button if b.key and b.key.startswith("boton_")] == antes     # los de la prioridad
    ir_a(at, estado.Pantalla.RANKING)
    assert "Todos los pesos están a 0" in texto(at)                      # y la tira del escenario lo sigue diciendo


@con_datos
def test_el_mapa_el_ranking_la_ficha_y_el_csv_dan_el_mismo_resultado():
    from src.cuadro_mandos import datos, escenario
    from src.cuadro_mandos.datos import Fuente
    for fuente in (Fuente.PREVIA, Fuente.REAL):
        proyecto = _proyecto(fuente)
        ranking = datos.provincias(proyecto)
        leido = _leer_csv(escenario.csv(ranking, proyecto, escenario.Vista.RANKING)).set_index("provincia")
        municipios = _leer_csv(escenario.csv(datos.municipios(proyecto), proyecto, escenario.Vista.MUNICIPIOS))
        municipios = municipios.set_index("codigo_ine")
        for _, fila in ranking.head(5).iterrows():
            ficha = datos.fila_municipio(proyecto, fila["codigo_ine_recomendado"])
            assert ficha["nota"] == fila["nota"] == leido.loc[fila["provincia"], "nota"]
            assert municipios.loc[fila["codigo_ine_recomendado"], "nota"] == fila["nota"]
            if fuente is Fuente.REAL:
                assert round(ficha["van_meur"], 6) == round(leido.loc[fila["provincia"], "van_meur"], 6)


@con_datos
def test_cambiar_el_escenario_cambia_la_tira_el_csv_y_los_resultados():
    from src.cuadro_mandos import datos, escenario
    pequeno, grande = _proyecto(), _proyecto(inversion_meur=100, refrigeracion=c.Refrigeracion.AIRE)
    tablas = [datos.municipios(p).set_index("codigo_ine")["coste_operativo_meur"] for p in (pequeno, grande)]
    assert (tablas[1] > tablas[0]).all()                                 # más inversión: más consumo en todas partes
    cabeceras = [escenario.csv(datos.provincias(p), p, escenario.Vista.RANKING).decode("utf-8-sig") for p in (pequeno, grande)]
    assert "inversion_meur: 20" in cabeceras[0] and "inversion_meur: 100" in cabeceras[1]
    assert "Aire" in escenario.tira(grande) and "Evaporativa" in escenario.tira(pequeno)


@con_datos
@pytest.mark.parametrize("pantalla", (estado.Pantalla.RANKING, *NUEVAS), ids=lambda p: p.name)
def test_ningun_texto_lleva_dos_estilos_seguidos_que_esconderian_lo_de_detras(pantalla):
    """Dos «<style>» en el mismo st.markdown rompen el Markdown y lo que va detrás no se ve (pasó con la tira del
    escenario): cada texto lleva como mucho uno (componentes.estilos los une)."""
    at = ir_a(arrancar(), pantalla)
    assert all(m.value.count("<style") <= 1 for m in at.markdown)
    assert any("class='escenario'" in m.value for m in at.markdown)


@con_datos
def test_con_un_solo_municipio_se_anade_otro_con_un_clic():
    at = arrancar()
    next(b for b in at.button if b.key and b.key.startswith("boton_")).click().run()
    at.button(key="llevar_a_comparar").click().run()
    sugerencias = [b for b in at.button if b.key and b.key.startswith("anadir_")]
    assert len(sugerencias) == 2                                          # caben dos más
    sugerencias[0].click().run()
    assert not at.exception and len(at.session_state[estado.COMPARADOS]) == 2
    assert "Solo hay uno" not in texto(at) and "Indicadores lado a lado" in texto(at)


def test_la_separacion_es_la_probabilidad_de_que_uno_con_cpd_saque_mas_nota():
    from src.cuadro_mandos.vista_modelos import separacion
    notas = pd.Series([1.0, 2.0, 3.0, 4.0])
    assert separacion(notas, pd.Series([False, False, True, True])) == 1.0       # los de CPD, siempre arriba
    assert separacion(notas, pd.Series([True, True, False, False])) == 0.0       # siempre abajo
    assert separacion(pd.Series([5.0, 5.0]), pd.Series([True, False])) == 0.5   # empate: la mitad


@con_datos
def test_la_comprobacion_con_los_cpd_reales_depende_de_la_prioridad_y_lo_dice():
    from src.cuadro_mandos import modelos_reales
    if not modelos_reales.PROBABILIDAD_PARQUET.exists():
        pytest.skip("falta el clasificador: python -m src.modelos_pol")
    at = ir_a(arrancar(), estado.Pantalla.MODELOS)
    contenido = texto(at)
    assert "Separación (AUC)" in contenido and "Con la prioridad «Conectividad»" in contenido
    assert "no es una prueba independiente" in contenido            # Conectividad cuenta los CPD cercanos


# ---------------- Arreglos de la revisión del código ----------------

def test_si_la_prevision_no_llega_a_los_anos_del_proyecto_repite_el_ultimo_ano_y_lo_dice(monkeypatch):
    from src.cuadro_mandos import modelos_reales
    monkeypatch.setattr(modelos_reales, "_precios_anuales", lambda: pd.Series([161.0, 79.0, 80.0], index=[2027, 2028, 2029]))
    monkeypatch.setattr(modelos_reales, "PREVISIONES_PARQUET", Path(__file__))          # «existe»
    assert modelos_reales._precios_luz(5).tolist() == [161.0, 79.0, 80.0, 80.0, 80.0]  # antes repetía 2027 (161)
    assert modelos_reales._precios_luz(2).tolist() == [161.0, 79.0]
    assert "los 2 últimos años repiten el precio de 2029" in modelos_reales.precio_luz_texto(5)
    assert "repiten" not in modelos_reales.precio_luz_texto(3)


def test_en_modo_real_un_van_que_falta_sale_como_guion_y_no_como_vista_previa():
    from src.cuadro_mandos import componentes
    fila = pd.Series({"coste_operativo_meur": 7.3, "van_meur": float("nan"), "tir_pct": float("nan"),
                      "anios_recuperacion": float("nan"), "probabilidad_cpd": float("nan")})
    bloque = componentes.bloque_cpd(fila, _proyecto())
    assert "VAN · 10 años" in bloque and "—" in bloque
    assert "Llega con el modelo" not in bloque and c.AVISO_COSTES not in bloque


@con_datos
def test_el_boton_de_la_ficha_completa_lleva_a_comparar():
    at = arrancar()
    next(b for b in at.button if b.key and b.key.startswith("boton_")).click().run()
    at.button(key="abrir_ficha").click().run()
    at.button(key="ficha_a_comparar").click().run()
    assert not at.exception
    assert at.session_state[estado.PANTALLA] is estado.Pantalla.COMPARAR and len(at.session_state[estado.COMPARADOS]) == 1


@con_datos
def test_los_filtros_del_ranking_y_la_serie_de_previsiones_no_se_pierden_al_cambiar_de_pantalla():
    at = ir_a(arrancar(), estado.Pantalla.RANKING)
    at.selectbox(key="filtro_comunidad").set_value("Galicia").run()
    ir_a(at, estado.Pantalla.MAPA)
    ir_a(at, estado.Pantalla.RANKING)
    assert at.selectbox(key="filtro_comunidad").value == "Galicia"
    from src.cuadro_mandos import modelos_reales
    if modelos_reales.PREVISIONES_PARQUET.exists():
        ir_a(at, estado.Pantalla.PREVISIONES)
        at.selectbox(key="serie_prevista").set_value("embalses_pct").run()
        ir_a(at, estado.Pantalla.MAPA)
        ir_a(at, estado.Pantalla.PREVISIONES)
        assert at.selectbox(key="serie_prevista").value == "embalses_pct"


@con_datos
def test_ceuta_avisa_de_que_le_falta_la_energia_que_es_imprescindible():
    from src.cuadro_mandos import ficha
    ceuta = contrato.cargar_municipios().set_index("codigo_ine", drop=False).loc["51001"]
    aviso = next(a for a in ficha.avisos(ceuta) if a.startswith("Datos insuficientes"))
    assert "Energía" in aviso and "no es fiable" in aviso
