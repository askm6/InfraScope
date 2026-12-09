"""Tests del clasificador de Pol (issues #58 y #59, src/modelos_pol.py): qué municipios se parecen a los que
ya tienen un CPD. Los del final usan los datos reales (se saltan si no están)."""
import numpy as np
import pandas as pd
import pytest

from src import modelos_pol as mp

CUADRADO = [np.array([[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]], float)]
CON_HUECO = [np.array([[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]], float),
             np.array([[1, 1], [3, 1], [3, 3], [1, 3], [1, 1]], float)]


# ---------------- #58: el objetivo y el reparto ----------------

def test_un_punto_cae_dentro_o_fuera_de_un_contorno_y_respeta_los_huecos():
    assert mp.dentro(1, 1, CUADRADO) and not mp.dentro(3, 1, CUADRADO)
    assert mp.dentro(0.5, 0.5, CON_HUECO) and not mp.dentro(2, 2, CON_HUECO)


def test_cada_cpd_va_al_municipio_que_lo_contiene_y_si_no_al_mas_cercano():
    contornos = pd.DataFrame({"codigo_ine": ["00001", "00002"], "contorno": [CUADRADO, [CUADRADO[0] + [10, 0]]]})
    referencia = pd.DataFrame({"codigo_ine": ["00001", "00002"], "longitud": [1, 11], "latitud": [1, 1]})
    cpd = pd.DataFrame({"id_cpd": [1, 2, 3], "longitud": [1.5, 11, 8], "latitud": [0.5, 1, 1]})
    asignados = mp.asignar_cpd(cpd, contornos, referencia).set_index("id_cpd")
    assert asignados["codigo_ine"].tolist() == ["00001", "00002", "00002"]
    assert asignados["por_cercania"].tolist() == [False, False, True]


def test_un_cpd_sin_coordenadas_va_por_el_nombre_de_su_ciudad_o_no_cuenta():
    contornos = pd.DataFrame({"codigo_ine": ["00001"], "contorno": [CUADRADO]})
    referencia = pd.DataFrame({"codigo_ine": ["00001", "00002"], "municipio": ["Uno", "Arganda del Rey"],
                               "longitud": [1, 50], "latitud": [1, 50]})
    cpd = pd.DataFrame({"id_cpd": [1, 2], "longitud": [np.nan, np.nan], "latitud": [np.nan, np.nan],
                        "ciudad": ["arganda del rey", "Inventada"]})
    asignados = mp.asignar_cpd(cpd, contornos, referencia).set_index("id_cpd")
    assert asignados.loc[1, "codigo_ine"] == "00002" and asignados.loc[1, "metodo"] == "nombre"
    assert pd.isna(asignados.loc[2, "codigo_ine"]) and asignados.loc[2, "metodo"] == "sin_ubicacion"
    assert mp.etiquetar(referencia["codigo_ine"], asignados.reset_index()).tolist() == [0, 1]


def test_varios_cpd_en_un_municipio_dan_una_sola_etiqueta():
    asignados = pd.DataFrame({"codigo_ine": ["00001", "00001", "00003"]})
    etiqueta = mp.etiquetar(pd.Series(["00001", "00002", "00003"]), asignados)
    assert etiqueta.tolist() == [1, 0, 1]


def test_las_variables_que_salen_de_los_cpd_no_entran_en_el_modelo():
    columnas = ["poblacion", "n_cpd_50km", "dist_cpd_km", "redes_max_50km", "cpd_mas_cercano", "n_hiperescala_50km",
                "tm_media", "latitud", "longitud"]
    assert mp.variables_sin_fugas(columnas) == ["poblacion", "tm_media"]
    assert not set(mp.VARIABLES) & set(mp.FUGAS)


def _sintetico(n=500, positivos=40, semilla=0):
    rng = np.random.default_rng(semilla)
    etiqueta = np.zeros(n, int)
    etiqueta[:positivos] = 1
    datos = pd.DataFrame({v: rng.normal(size=n) for v in mp.VARIABLES})
    datos["poblacion"] = np.where(etiqueta == 1, rng.normal(3, 1, n), rng.normal(0, 1, n))   # algo que aprender
    datos.loc[rng.choice(n, 30, replace=False), "renta_persona"] = np.nan                       # huecos
    datos.insert(0, "codigo_ine", [f"{i:05d}" for i in range(n)])
    return datos, pd.Series(etiqueta)


def test_el_reparto_es_60_20_20_sin_municipios_repetidos_y_con_las_dos_clases():
    datos, etiqueta = _sintetico()
    partes = mp.repartir(datos, etiqueta)
    tamanos = [len(p[0]) for p in partes]
    assert tamanos == [300, 100, 100]
    codigos = [set(p[0]["codigo_ine"]) for p in partes]
    assert not (codigos[0] & codigos[1]) and not (codigos[0] & codigos[2]) and not (codigos[1] & codigos[2])
    assert all(p[1].sum() > 0 and (p[1] == 0).sum() > 0 for p in partes)


def test_si_no_hay_positivos_para_las_tres_partes_da_un_diagnostico_claro():
    datos, etiqueta = _sintetico(positivos=2)
    with pytest.raises(ValueError, match="positivos"):
        mp.repartir(datos, etiqueta)


# ---------------- #59: entrenar y evaluar ----------------

def test_la_poblacion_cercana_y_la_distancia_a_una_ciudad_grande():
    """En el ecuador, un grado son ~111,2 km. A es una ciudad grande; B está a ~33 km; C, a ~111 km."""
    tabla = pd.DataFrame({"codigo_ine": ["A", "B", "C", "D"], "latitud": [0.0, 0.0, 0.0, 0.0],
                          "longitud": [0.0, 0.3, 1.0, 0.1], "poblacion": [200_000, 1_000, 500, 100]})
    contexto = mp.contexto_metropolitano(tabla).set_index(tabla["codigo_ine"])
    assert contexto.loc["A", "poblacion_50km"] == 201_100           # ella misma y las de menos de 50 km
    assert contexto.loc["C", "poblacion_50km"] == 500
    assert contexto.loc["A", "dist_ciudad_grande_km"] == 0
    assert contexto.loc["B", "dist_ciudad_grande_km"] == pytest.approx(33.4, abs=0.1)
    assert contexto.loc["C", "dist_ciudad_grande_km"] == pytest.approx(111.2, abs=0.1)


def test_la_validacion_cruzada_predice_cada_municipio_una_vez_sin_verlo():
    datos, etiqueta = _sintetico()
    fuera, pliegues = mp.validacion_cruzada(datos[mp.VARIABLES], etiqueta, mp.CANDIDATOS[1])
    assert len(fuera) == len(datos) and np.isfinite(fuera).all() and pliegues == mp.PLIEGUES
    tabla = mp.evaluar(datos, etiqueta)["tabla"]
    assert (tabla["n_pliegues"] == mp.PLIEGUES).all()


def test_los_aciertos_en_los_primeros_cuentan_los_cpd_de_los_mas_probables():
    assert mp.aciertos_en_los_primeros([1, 0, 1, 0], [0.9, 0.8, 0.1, 0.2], 2) == 1
    assert mp.aciertos_en_los_primeros([1, 0, 1, 0], [0.9, 0.8, 0.1, 0.2], 4) == 2


def test_la_correccion_devuelve_la_probabilidad_a_la_proporcion_real_sin_cambiar_el_orden():
    corregida = mp.corregir_equilibrado([0.1, 0.5, 0.9], prevalencia=0.01)
    assert corregida[1] == pytest.approx(0.01)            # un 50 % «equilibrado» es la proporción real
    assert list(np.argsort(corregida)) == [0, 1, 2] and (corregida <= [0.1, 0.5, 0.9]).all()


def test_el_preprocesado_solo_aprende_del_entrenamiento():
    datos, etiqueta = _sintetico()
    (entrena, y_entrena), _, _ = mp.repartir(datos, etiqueta)
    modelo = mp.CANDIDATOS[1].crear().fit(entrena[mp.VARIABLES], y_entrena)
    medianas = modelo.named_steps["imputar"].statistics_
    assert np.allclose(medianas, entrena[mp.VARIABLES].median().to_numpy())


def test_faltan_variables_da_un_error_claro():
    datos, etiqueta = _sintetico()
    with pytest.raises(ValueError, match="renta_persona"):
        mp.evaluar(datos.drop(columns="renta_persona"), etiqueta)


def test_se_elige_por_validacion_y_la_prueba_da_la_nota_final():
    datos, etiqueta = _sintetico()
    resultado = mp.evaluar(datos, etiqueta)
    tabla = resultado["tabla"]
    elegido = tabla[tabla["elegido"]]
    assert len(elegido) == 1 and elegido["pr_auc_validacion"].iloc[0] == tabla["pr_auc_validacion"].max()
    for columna in ("pr_auc_prueba", "roc_auc_prueba", "precision_prueba", "recall_prueba", "f1_prueba"):
        assert tabla[columna].between(0, 1).all(), columna
    assert elegido["pr_auc_prueba"].iloc[0] > etiqueta.mean()        # mejor que adivinar


def test_repetir_con_la_misma_semilla_da_lo_mismo():
    datos, etiqueta = _sintetico()
    una, otra = mp.evaluar(datos, etiqueta)["tabla"], mp.evaluar(datos, etiqueta)["tabla"]
    pd.testing.assert_frame_equal(una, otra)


def test_sin_ningun_positivo_previsto_lo_dice_y_no_falla():
    metricas = mp.metricas(np.array([0, 1, 0, 1]), np.array([0.1, 0.2, 0.1, 0.3]), umbral=0.9)
    assert metricas["precision"] == 0 and metricas["recall"] == 0
    assert any("ningún positivo" in aviso for aviso in metricas["avisos"])


# ---------------- Con los datos reales ----------------

@pytest.fixture(scope="module")
def reales():
    try:
        return mp.preparar()
    except FileNotFoundError:
        pytest.skip("faltan los datos")


def test_con_los_datos_reales_hay_51_municipios_con_cpd(reales):
    datos, etiqueta, asignados = reales
    assert len(datos) == 8132 and int(etiqueta.sum()) == 51
    assert len(asignados) == 88 and asignados["metodo"].value_counts().to_dict() == {"contorno": 85, "nombre": 2, "sin_ubicacion": 1}


def test_con_los_datos_reales_se_entrena_y_se_evalua(reales):
    datos, etiqueta, _ = reales
    resultado = mp.evaluar(datos, etiqueta)
    assert resultado["tabla"]["elegido"].sum() == 1
    assert len(resultado["probabilidades"]) == 8132 and resultado["probabilidades"].between(0, 1).all()
