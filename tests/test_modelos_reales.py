"""Tests del modo Real del cuadro de mandos conectado al modelo de Olalla (viabilidad_olalla) y al
simulador (src/simulador.py). Los primeros no necesitan datos; el último se salta si faltan."""
import pandas as pd
import pytest

from src.cuadro_mandos import datos, modelos_reales
from src.cuadro_mandos.datos import c
from src.modelos import viabilidad_olalla


def proyecto(inversion=450, anios=10, prioridad=c.Prioridad.EQUILIBRADA, fuente=datos.Fuente.REAL):
    return datos.Proyecto(inversion, anios, c.Refrigeracion.EVAPORATIVA, datos.pesos_como_tupla(prioridad.pesos),
                          fuente=fuente)


# ---------------- Pesos ----------------

def test_equilibrada_usa_los_pesos_del_modelo_de_olalla():
    configuracion = viabilidad_olalla.cargar_configuracion()

    pesos = modelos_reales.pesos_del_modelo(c.Prioridad.EQUILIBRADA.pesos, configuracion)

    assert pesos == configuracion.pesos           # no los de pesos_score (los de la vista previa)


def test_otro_perfil_pasa_sus_pesos_al_modelo():
    configuracion = viabilidad_olalla.cargar_configuracion()

    pesos = modelos_reales.pesos_del_modelo(c.Prioridad.BAJO_RIESGO.pesos, configuracion)

    assert pesos["suelo_y_riesgos"] == pytest.approx(0.35)
    assert set(pesos) == {d.clave for d in c.Dimension}


def test_la_ficha_ensena_los_pesos_con_los_que_el_modelo_calcula_la_nota():
    configuracion = viabilidad_olalla.cargar_configuracion()

    pesos = modelos_reales.pesos_de_la_nota(c.Prioridad.EQUILIBRADA.pesos)

    total = sum(configuracion.pesos.values())
    for d in c.Dimension:
        assert pesos[d] == pytest.approx(configuracion.pesos[d.clave] / total)


def test_el_empleo_se_escala_con_la_potencia():
    from types import SimpleNamespace
    referencia = SimpleNamespace(personal=120, potencia_ti_mw=30)       # el CPD de referencia: 4 personas/MW

    assert modelos_reales.personal_del_proyecto(referencia, 30) == 120
    assert modelos_reales.personal_del_proyecto(referencia, 1.3) == 5
    assert modelos_reales.personal_del_proyecto(referencia, 0.01) == 1   # al menos una persona


# ---------------- Nota del modelo en la tabla del mapa ----------------

def test_municipio_sin_nota_del_modelo_queda_no_apto_con_su_motivo():
    municipios = pd.DataFrame({"codigo_ine": ["45001", "45002"], "apto": [True, True],
                               "motivo_descarte": [None, None]})
    modelo = pd.DataFrame({
        "nota": [7.5, None], "estado": ["con nota", "datos insuficientes"], "motivo": [None, "Faltan datos de: energia"],
        **{d.columna: [6.0, None] for d in c.Dimension}, "superficie_industrial_ha": [10.0, 0.0]})

    tabla = modelos_reales.unir_modelo(municipios, modelo)

    assert tabla["nota"].tolist() == [7.5, 0.0]
    assert tabla["apto"].tolist() == [True, False]
    assert tabla.loc[1, "motivo_descarte"] == "Faltan datos de: energia"
    assert pd.isna(tabla.loc[1, "dim_energia"])                    # sin datos: no se inventa un 5
    assert (tabla["fuente_nota"] == modelos_reales.FUENTE_NOTA).all()


def test_ranking_de_provincias_con_la_regla_del_modelo():
    """El municipio recomendado es el de mejor nota CON suelo industrial (como por_provincia)."""
    base = dict(codigo_ccaa="00", ccaa="X", semaforo="VERDE", color="#1a9850", latitud=40.0, longitud=-3.0, apto=True)
    tabla = pd.DataFrame([
        dict(base, codigo_provincia="45", provincia="Toledo", codigo_ine="45001", municipio="A", nota=8.0,
             superficie_industrial_ha=0.0),
        dict(base, codigo_provincia="45", provincia="Toledo", codigo_ine="45002", municipio="B", nota=7.0,
             superficie_industrial_ha=12.0),
        dict(base, codigo_provincia="09", provincia="Burgos", codigo_ine="09001", municipio="C", nota=7.5,
             superficie_industrial_ha=5.0),
    ])

    ranking = modelos_reales.ranking_provincias(tabla)

    assert ranking["provincia"].tolist() == ["Burgos", "Toledo"]
    assert ranking.set_index("provincia").loc["Toledo", "municipio_recomendado"] == "B"
    assert ranking.set_index("provincia").loc["Toledo", "n_aptos"] == 2          # cuenta todos los aptos


# ---------------- Consumos desde el simulador ----------------

def test_consumos_salen_del_simulador():
    """30 MW (270 M€ ÷ 9 M€/MW), utilización 0,7 y refrigeración evaporativa (PUE 1,35, WUE 1,2), como el CPD de
    referencia: 248.346 MWh y 220.752 m³ al año (docs/evidencias/P12.md). Precios de prueba: 100 €/MWh y 2 €/m³."""
    municipios = pd.DataFrame({"precio_medio_eur_mwh": [100.0], "coste_unitario_eur_m3": [2.0]})

    tabla = modelos_reales.consumos(municipios, proyecto(inversion=270, anios=20))

    fila = tabla.iloc[0]
    assert fila["potencia_mw"] == pytest.approx(30)
    assert fila["energia_gwh_anual"] == pytest.approx(248.3)
    assert fila["agua_m3_anual"] == pytest.approx(220752)
    assert fila["coste_energia_meur"] == pytest.approx(496.69)          # 248.346 × 100 × 20 / 10⁶ (plazo de 20 años)
    assert fila["coste_agua_meur"] == pytest.approx(8.83)               # 220.752 × 2 × 20 / 10⁶
    assert list(tabla.columns) == list(modelos_reales.COLUMNAS_CONSUMOS)


def test_indice_consumos_y_clasificador_estan_conectados():
    assert modelos_reales.conectado(modelos_reales.INDICE)
    assert modelos_reales.conectado(modelos_reales.CONSUMOS)
    assert modelos_reales.conectado(modelos_reales.CLASIFICADOR)


def test_el_simulador_economico_solo_cuenta_como_conectado_con_todas_las_hipotesis(monkeypatch):
    monkeypatch.setattr(modelos_reales, "_finanzas", lambda: finanzas_de_prueba(tasa_descuento=None))
    assert not modelos_reales.conectado(modelos_reales.SIMULADOR)
    monkeypatch.setattr(modelos_reales, "_finanzas", finanzas_de_prueba)
    assert modelos_reales.conectado(modelos_reales.SIMULADOR)


# ---------------- Clasificador: similitud con CPD reales ----------------

def test_la_similitud_es_el_percentil_del_parecido_con_los_cpd(monkeypatch):
    """parecido_cpd = 100 × percentil, así que la similitud (0-1) es parecido / 100."""
    parecido = pd.Series([0.0, 50.0, 100.0], index=["28079", "08019", "41091"])
    monkeypatch.setattr(modelos_reales, "_parecido_cpd", lambda: parecido)
    municipios = pd.DataFrame({"codigo_ine": ["41091", "28079", "08019", "99999"]}, index=[10, 11, 12, 13])

    similitud = modelos_reales.probabilidad_cpd(municipios)

    assert similitud.index.tolist() == [10, 11, 12, 13]                 # mismo índice que la tabla
    assert similitud.iloc[:3].tolist() == pytest.approx([1.0, 0.0, 0.5])
    assert pd.isna(similitud.iloc[3])                                   # sin dato: no se inventa


# ---------------- Simulador económico: VAN, TIR y recuperación ----------------

def finanzas_de_prueba(**cambios):
    """Hipótesis financieras de PRUEBA (no son las de config.yaml ni tienen fuente): solo para los tests."""
    from src.simulador import HipotesisFinancieras
    valores = dict(horizonte_anios=10, tasa_descuento=0.07, precio_electricidad_eur_mwh=80.0, precio_agua_eur_m3=2.0,
                   coste_persona_eur_anio=50_000.0, mantenimiento_pct_inversion=2.0, ocupacion=0.8,
                   precio_alquiler_eur_kw_mes=150.0)
    valores.update(cambios)
    return HipotesisFinancieras(**valores)


def test_economia_da_lo_mismo_que_el_simulador_con_los_precios_del_municipio_y_el_plazo_elegido(monkeypatch):
    from dataclasses import replace

    from src.simulador import calcular_balance, cargar_hipotesis, evaluar_inversion, tir
    monkeypatch.setattr(modelos_reales, "_finanzas", finanzas_de_prueba)
    municipios = pd.DataFrame({"precio_medio_eur_mwh": [100.0, None], "coste_unitario_eur_m3": [3.0, None]})

    tabla = modelos_reales.economia(municipios, proyecto(anios=20))

    cpd = modelos_reales.cpd_para_finanzas(proyecto(anios=20))
    balance = calcular_balance(cpd, cargar_hipotesis(c.CONFIG))
    # El horizonte es la vida útil del CPD (20 años): el plazo del usuario no lo acorta
    horizonte = replace(finanzas_de_prueba(), horizonte_anios=cpd.vida_util_anios)
    con_precio = evaluar_inversion(cpd, balance, replace(horizonte, precio_electricidad_eur_mwh=100.0,
                                                         precio_agua_eur_m3=3.0))
    sin_precio = evaluar_inversion(cpd, balance, horizonte)       # usa los precios de config
    assert list(tabla.columns) == list(modelos_reales.COLUMNAS_ECONOMIA)
    for fila, resultado in zip(tabla.itertuples(), (con_precio, sin_precio)):
        assert fila.van_meur == pytest.approx(resultado.van_eur / 1e6, abs=0.01)
        valor_tir, _ = tir(resultado.flujos_eur)
        if valor_tir is None:
            assert pd.isna(fila.tir_pct)
        else:
            assert fila.tir_pct == pytest.approx(valor_tir * 100, abs=0.1)
        if resultado.payback_anios is None:     # no se recupera en la vida útil: la app lo busca hasta 50 años
            assert pd.isna(fila.anios_recuperacion) or fila.anios_recuperacion > cpd.vida_util_anios
        else:
            assert fila.anios_recuperacion == pytest.approx(resultado.payback_anios, abs=0.1)


def test_economia_usa_el_plazo_que_elige_el_usuario_para_el_van_pero_no_para_la_recuperacion(monkeypatch):
    monkeypatch.setattr(modelos_reales, "_finanzas", finanzas_de_prueba)
    municipios = pd.DataFrame({"precio_medio_eur_mwh": [100.0], "coste_unitario_eur_m3": [3.0]})

    corto = modelos_reales.economia(municipios, proyecto(anios=10))
    largo = modelos_reales.economia(municipios, proyecto(anios=20))

    assert corto["van_meur"].iloc[0] != largo["van_meur"].iloc[0]          # el VAN cuenta los años elegidos
    pd.testing.assert_series_equal(corto["anios_recuperacion"], largo["anios_recuperacion"])   # la recuperación es la misma


def test_plazo_minimo_es_el_payback_mas_corto_redondeado_hacia_arriba(monkeypatch):
    monkeypatch.setattr(modelos_reales, "_finanzas", finanzas_de_prueba)

    minimo = modelos_reales.plazo_minimo_anios()

    assert isinstance(minimo, int) and 1 <= minimo <= modelos_reales.vida_util_anios()
    assert modelos_reales.plazo_minimo_anios(inversion_meur=200.0) == minimo     # casi no depende de la inversión


def test_plazo_minimo_sin_hipotesis_no_se_inventa(monkeypatch):
    monkeypatch.setattr(modelos_reales, "_finanzas", lambda: finanzas_de_prueba(ocupacion=None))

    assert modelos_reales.plazo_minimo_anios() is None


def test_economia_sin_hipotesis_avisa_en_vez_de_inventar(monkeypatch):
    monkeypatch.setattr(modelos_reales, "_finanzas", lambda: finanzas_de_prueba(ocupacion=None))
    municipios = pd.DataFrame({"precio_medio_eur_mwh": [100.0], "coste_unitario_eur_m3": [3.0]})

    with pytest.raises(modelos_reales.ModeloNoConectado, match="ocupacion"):
        modelos_reales.economia(municipios, proyecto())


# ---------------- Ficha: las preguntas del enunciado ----------------

def previsiones_falsas():
    """Dos años de previsión mensual (12 meses × 1.000 MWh): solo el primero comprobado con datos reales."""
    fechas = pd.date_range("2026-01-01", periods=24, freq="MS")
    return pd.DataFrame({"ambito": "Madrid", "fecha": fechas, "prevision": 1000.0,
                         "dentro_horizonte_evaluado": [True] * 12 + [False] * 12})


def test_demanda_de_la_comunidad_encuentra_su_serie_y_suma_por_anio():
    anual = modelos_reales.demanda_anual_ccaa(previsiones_falsas(), "Comunidad de Madrid")

    assert anual["anio"].tolist() == [2026, 2027]
    assert anual["gwh"].tolist() == pytest.approx([12.0, 12.0])        # 12 × 1.000 MWh = 12 GWh
    assert anual["comprobado"].tolist() == [True, False]


def test_comunidad_sin_serie_de_prevision_no_da_grafica():
    assert modelos_reales.demanda_anual_ccaa(previsiones_falsas(), "Ciudad Autónoma de Ceuta") is None
    assert modelos_reales.demanda_anual_ccaa(previsiones_falsas(), float("nan")) is None


def test_ficha_calcula_el_peso_sobre_el_municipio_y_la_red():
    from types import SimpleNamespace
    fila = pd.Series({"demanda_mwh_estimada": 200_000.0, "poblacion": 10_000, "coste_operativo_meur": 50.0})
    extra = pd.Series({"suministro_total_l_hab_dia": 200.0, "nudo_con_capacidad_cercano": "NUDO 220",
                       "nudo_con_capacidad_km": 12.0, "nudo_con_capacidad_disp_rdt_demanda_mw": 30.0,
                       "riesgo_ambiental": "bajo"})
    balance = SimpleNamespace(energia_red_mwh=100_000.0, agua_m3_anio=73_000.0, empleo_directo=50)
    p = proyecto(anios=10)

    f = modelos_reales.ficha(fila, extra, balance, p)

    assert f["luz_pct"] == pytest.approx(50.0)                         # 100.000 / 200.000 MWh
    assert f["agua_municipio_m3"] == pytest.approx(730_000.0)          # 200 L × 10.000 hab × 365 / 1.000
    assert f["agua_pct"] == pytest.approx(10.0)
    assert f["mw_necesarios"] == pytest.approx(p.potencia_mw * p.refrigeracion.pue)
    assert f["cabe_en_la_red"] == (30.0 >= f["mw_necesarios"])
    assert f["coste_anual_meur"] == pytest.approx(50.0 / proyecto().anios)   # coste del plazo elegido
    assert f["co2_t_anio"] is None                                     # sin factor de emisión


def test_ficha_sin_datos_del_municipio_no_inventa_porcentajes():
    from types import SimpleNamespace
    fila = pd.Series({"demanda_mwh_estimada": float("nan"), "poblacion": 10_000, "coste_operativo_meur": 50.0})
    balance = SimpleNamespace(energia_red_mwh=100_000.0, agua_m3_anio=73_000.0, empleo_directo=50)

    f = modelos_reales.ficha(fila, None, balance, proyecto())

    assert f["luz_pct"] is None and f["agua_pct"] is None
    assert f["mw_libres"] is None and f["cabe_en_la_red"] is None


def test_explicaciones_dicen_con_palabras_que_significa_cada_dato():
    fila = pd.Series({"municipio": "Villa", "pct_perdidas_reales": 20.0, "dist_min_km": 5.0,
                      "coste_energia_meur": 9.0, "coste_agua_meur": 1.0})
    f = {"luz_pct": 130.0, "cabe_en_la_red": False, "mw_libres": 16.0, "mw_necesarios": 40.5}
    demanda = pd.DataFrame({"anio": [2026, 2035], "gwh": [100.0, 120.0], "comprobado": [True, False]})

    textos = modelos_reales.explicaciones(f, fila, demanda)

    assert textos["peso"].startswith("Más que todo el municipio")
    assert textos["red"].startswith("No cabe")
    assert "se pierden 20" in textos["agua"]
    assert "90 %" in textos["coste"]                                    # 9 / (9 + 1)
    assert "sube (+20,0 %" in textos["demanda"]


def test_explicacion_del_agua_de_refrigeracion():
    fila = pd.Series({"municipio": "Villa"})
    f = {"luz_pct": None, "cabe_en_la_red": None, "mw_libres": None, "mw_necesarios": 1.0,
         "refrigeracion": c.Refrigeracion.EVAPORATIVA, "agua_cpd_m3": 1200.0, "agua_habitantes": 30.0}

    texto = modelos_reales.explicaciones(f, fila)["refrigeracion"]

    assert "1,20 litros por cada kWh" in texto
    assert "unas 30 personas de Villa" in texto
    assert "unos 50 m³" in texto            # inmersión: 1.200 × 0,05 / 1,2


def test_sin_datos_no_hay_explicacion():
    fila = pd.Series({"municipio": "Villa"})
    f = {"luz_pct": None, "cabe_en_la_red": None, "mw_libres": None, "mw_necesarios": 1.0}

    textos = modelos_reales.explicaciones(f, fila)

    assert textos["peso"] is None and textos["agua"] is None and textos["demanda"] is None
    assert textos["red"].startswith("No se puede saber")


def test_grafica_separa_lo_comprobado_de_lo_extrapolado():
    from src.cuadro_mandos import componentes as ui

    svg = ui.grafica_anual([2026, 2027, 2028], [10.0, 11.0, 12.0], [True, True, False], "GWh")

    assert "class='real'" in svg and "class='extrapolado'" in svg
    assert "2026 · 10 GWh" in svg and "2028 · 12 GWh" in svg
    assert ui.grafica_anual([2026], [10.0], [True], "GWh") == ""


# ---------------- Con los datos reales ----------------

def test_el_mapa_recomienda_el_mejor_municipio_con_las_notas_por_factor():
    """Con los datos del proyecto, el modo Real puntúa con los 7 modelos por factor (#115): la provincia n.º 1
    es la del municipio con más nota y su sitio recomendado es ese municipio."""
    if c.archivos_que_faltan():
        pytest.skip("faltan los datos del cuadro de mandos: python -m src.cuadro_mandos.preparar_datos")
    try:
        tabla = modelos_reales.municipios(proyecto())
    except FileNotFoundError as error:
        pytest.skip(f"faltan los datos: {error}")

    ranking = modelos_reales.ranking_provincias(tabla)
    mejor = tabla[tabla["apto"]].sort_values("nota", ascending=False).iloc[0]

    assert ranking["codigo_provincia"].iloc[0] == mejor["codigo_provincia"]
    assert ranking["codigo_ine_recomendado"].iloc[0] == mejor["codigo_ine"]


# ---------------- Coordenadas del sitio del modelo ----------------

def test_las_coordenadas_son_las_del_poligono_del_modelo():
    sitios = pd.DataFrame({"sitio_poligono": ["45_344"], "sitio_hectareas": [79.5], "sitio_latitud": [40.11198],
                           "sitio_longitud": [-3.85957]}, index=pd.Index(["45081"], name="codigo_ine"))
    municipios = pd.DataFrame({"codigo_ine": ["45081", "45002"], "latitud": [40.12, 40.0], "longitud": [-3.84, -4.0]})

    tabla = modelos_reales.anadir_sitios(municipios, sitios)

    lat, lon, decimales, texto = c.coordenadas_del_sitio(tabla.iloc[0])
    assert (lat, lon, decimales) == (40.11198, -3.85957, 5)
    assert "45_344" in texto and "79,5 ha" in texto
    lat, lon, decimales, texto = c.coordenadas_del_sitio(tabla.iloc[1])   # sin polígono: el punto del municipio
    assert (lat, lon, decimales) == (40.0, -4.0, 4)
    assert "Punto de referencia" in texto


def test_desglose_de_componentes_escala_con_la_potencia_del_proyecto():
    from types import SimpleNamespace
    proyecto = SimpleNamespace(inversion_meur=450, potencia_mw=15, refrigeracion=c.Refrigeracion.EVAPORATIVA)
    tabla = modelos_reales.desglose_componentes(proyecto).tabla.set_index("componente")
    assert tabla.loc["Racks (con PDU)", "cantidad"] == 1000        # la mitad de la potencia de referencia (30 MW)


def test_cpd_para_finanzas_solo_cuenta_los_componentes_si_se_pide(monkeypatch):
    from dataclasses import replace
    from src import componentes_cpd
    precios = componentes_cpd.HipotesisComponentes(precio_servidor_eur=1_000_000)   # PRUEBA: miles de millones
    monkeypatch.setattr(componentes_cpd, "cargar_componentes", lambda ruta: precios)
    elegida = proyecto().inversion_meur * 1_000_000
    assert modelos_reales.cpd_para_finanzas(proyecto()).inversion_inicial_eur == elegida          # sin incluir: como siempre
    con = modelos_reales.cpd_para_finanzas(replace(proyecto(), con_componentes=True))
    assert con.inversion_inicial_eur > elegida                                                    # incluyendo: sube
    monkeypatch.setattr(componentes_cpd, "cargar_componentes", lambda ruta: componentes_cpd.HipotesisComponentes())
    sin_precios = replace(proyecto(), con_componentes=True)
    assert modelos_reales.cpd_para_finanzas(sin_precios).inversion_inicial_eur == elegida         # sin precios: no cambia


def test_comparar_componentes_da_los_dos_casos_y_el_desglose_no_cambia(monkeypatch):
    from dataclasses import replace
    from src import componentes_cpd
    monkeypatch.setattr(modelos_reales, "_finanzas", finanzas_de_prueba)
    precios = componentes_cpd.HipotesisComponentes(precio_servidor_eur=1_000_000)
    monkeypatch.setattr(componentes_cpd, "cargar_componentes", lambda ruta: precios)
    fila = {"precio_medio_eur_mwh": 100.0, "coste_unitario_eur_m3": 3.0}

    casos = modelos_reales.comparar_componentes(fila, proyecto())

    assert set(casos) == {False, True}
    assert casos[True]["inversion_meur"] > casos[False]["inversion_meur"] == proyecto().inversion_meur
    assert casos[True]["van_meur"] < casos[False]["van_meur"]                 # más inversión, menos VAN
    # el desglose se calcula igual con la opción activa o no: no se oculta nada
    sin = modelos_reales.desglose_componentes(proyecto())
    con = modelos_reales.desglose_componentes(replace(proyecto(), con_componentes=True))
    pd.testing.assert_frame_equal(sin.tabla, con.tabla)


def test_economia_con_componentes_es_la_del_simulador_con_esa_inversion(monkeypatch):
    from dataclasses import replace
    from src import componentes_cpd
    from src.simulador import calcular_balance, cargar_hipotesis, evaluar_inversion
    monkeypatch.setattr(modelos_reales, "_finanzas", finanzas_de_prueba)
    precios = componentes_cpd.HipotesisComponentes(precio_servidor_eur=100_000)
    monkeypatch.setattr(componentes_cpd, "cargar_componentes", lambda ruta: precios)
    municipios = pd.DataFrame({"precio_medio_eur_mwh": [100.0], "coste_unitario_eur_m3": [3.0]})
    caso = replace(proyecto(anios=20), con_componentes=True)

    tabla = modelos_reales.economia(municipios, caso)

    cpd = modelos_reales.cpd_para_finanzas(caso)
    assert cpd.inversion_inicial_eur > caso.inversion_meur * 1_000_000
    resultado = evaluar_inversion(cpd, calcular_balance(cpd, cargar_hipotesis(c.CONFIG)),
                                  replace(finanzas_de_prueba(), horizonte_anios=cpd.vida_util_anios,
                                          precio_electricidad_eur_mwh=100.0, precio_agua_eur_m3=3.0))
    assert tabla["van_meur"].iloc[0] == pytest.approx(resultado.van_eur / 1e6, abs=0.01)
