import numpy as np
import pandas as pd
import pytest
from sklearn.pipeline import Pipeline

from src.modelos.modelo_olalla import (TOLERANCIA, coeficientes, coeficientes_por_pliegue,
                                       crear_modelo, elegir_c, log_con_signo)
from src.validacion_modelos import (CLAVE, GRUPO, OBJETIVO, dividir, evaluar_modelo,
                                    separar_xy)


def conjunto_sintetico(provincias=20, por_provincia=25, positivos=3, semilla=0):
    """20 provincias de 25 municipios; 3 con CPD en cada una. Los municipios con CPD tienen
    más población. Incluye una columna constante y otra con vacíos, como en los datos reales."""
    rng = np.random.default_rng(semilla)
    filas = []
    for p in range(1, provincias + 1):
        for i in range(por_provincia):
            objetivo = int(i < positivos)
            filas.append({
                CLAVE: f"{p:02d}{i:03d}",
                GRUPO: f"{p:02d}",
                "municipio": f"M{p}-{i}",
                "poblacion": float(rng.integers(100, 1000) + 5000 * objetivo),
                "renovable_pct": float(rng.uniform(0, 100)),
                "exportacion_neta_mwh_estimada": float(rng.normal(0, 1000)),
                "precio_medio_eur_mwh": 65.28,
                "tasa_paro_aprox": np.nan if i % 7 == 0 else float(rng.uniform(0, 20)),
                OBJETIVO: objetivo,
            })
    return pd.DataFrame(filas)


@pytest.fixture
def datos():
    return conjunto_sintetico()


def test_es_un_pipeline_con_el_preprocesado_dentro():
    modelo = crear_modelo()
    assert isinstance(modelo, Pipeline)
    assert list(modelo.named_steps) == ["comprobar", "imputar", "quitar_constantes", "log",
                                        "escalar", "logistica"]
    logistica = modelo.named_steps["logistica"]
    assert logistica.class_weight == "balanced"
    assert logistica.random_state == 42                 # semilla de config/config.yaml


def test_log_con_signo_admite_negativos_y_ceros():
    resultado = log_con_signo(np.array([[-np.e + 1, 0.0, np.e - 1]]))
    np.testing.assert_allclose(resultado, [[-1.0, 0.0, 1.0]])


def test_misma_configuracion_y_semilla_dan_los_mismos_resultados(datos):
    division = dividir(datos, semilla=42)
    primera = evaluar_modelo(crear_modelo(), datos, division=division)
    segunda = evaluar_modelo(crear_modelo(), datos, division=dividir(datos, semilla=42))
    metricas = ["precision", "exhaustividad", "f1", "auc_pr", "auc_roc", "precision_en_k"]
    diferencia = (primera[metricas] - segunda[metricas]).abs().to_numpy().max()
    assert diferencia <= TOLERANCIA


def test_usa_la_division_comun_por_provincias(datos):
    division = dividir(datos, semilla=42)
    resultados = evaluar_modelo(crear_modelo(), datos, division=division)
    assert list(resultados["conjunto"]) == [f"validacion_{i}" for i in range(1, 6)] + ["prueba"]
    provincias = datos[GRUPO].to_numpy()
    assert not set(provincias[division.entrenamiento]) & set(provincias[division.prueba])
    for ent, val in division.pliegues:
        assert not set(datos[CLAVE].iloc[ent]) & set(datos[CLAVE].iloc[val])
        assert not set(provincias[ent]) & set(provincias[val])


def test_supera_al_azar_en_datos_con_senal(datos):
    resultados = evaluar_modelo(crear_modelo(), datos, division=dividir(datos, semilla=42))
    prevalencia = datos[OBJETIVO].mean()
    assert (resultados["auc_pr"] > prevalencia).all()


def test_falta_un_predictor_da_error_claro(datos):
    X, y, _ = separar_xy(datos)
    modelo = crear_modelo().fit(X, y)
    with pytest.raises(ValueError, match="Faltan predictores.*poblacion"):
        modelo.predict_proba(X.drop(columns="poblacion"))


def test_predictor_no_numerico_da_error_claro(datos):
    X, y, _ = separar_xy(datos)
    X = X.assign(poblacion=X["poblacion"].astype(str))
    with pytest.raises(ValueError, match="no son numéricos.*poblacion"):
        crear_modelo().fit(X, y)


def test_sin_dataframe_da_error_claro(datos):
    X, y, _ = separar_xy(datos)
    with pytest.raises(TypeError, match="DataFrame"):
        crear_modelo().fit(X.to_numpy(), y)


def test_el_preprocesado_se_ajusta_solo_con_el_entrenamiento(datos):
    division = dividir(datos, semilla=42)
    X, y, _ = separar_xy(datos)
    entrenamiento = X.iloc[division.entrenamiento]
    modelo = crear_modelo().fit(entrenamiento, y[division.entrenamiento])

    medianas = modelo.named_steps["imputar"].statistics_
    np.testing.assert_allclose(medianas, entrenamiento.median().to_numpy())
    assert not np.allclose(medianas, X.median().to_numpy())       # todos los datos darían otra

    transformado = modelo[:-2].transform(entrenamiento)           # antes de escalar
    np.testing.assert_allclose(modelo.named_steps["escalar"].mean_, transformado.mean(axis=0))


def test_entrenar_con_una_sola_clase_da_error(datos):
    X, y, _ = separar_xy(datos)
    with pytest.raises(ValueError):
        crear_modelo().fit(X, np.zeros_like(y))


def test_sin_positivos_predichos_avisa_y_no_falla(datos):
    with pytest.warns(UserWarning, match="ningún municipio"):
        resultados = evaluar_modelo(crear_modelo(), datos, division=dividir(datos, semilla=42),
                                    umbral=1.01)              # ninguna probabilidad llega
    assert (resultados["predichos_con_cpd"] == 0).all()
    assert (resultados["precision"] == 0).all() and (resultados["f1"] == 0).all()
    assert (resultados["auc_pr"] > 0).all()                   # el ranking sí se puede evaluar


def test_coeficientes_con_nombres_y_sin_columnas_constantes(datos):
    X, y, _ = separar_xy(datos)
    tabla = coeficientes(crear_modelo().fit(X, y))
    assert "precio_medio_eur_mwh" not in set(tabla["variable"])     # constante: se quita
    assert "missingindicator_tasa_paro_aprox" in set(tabla["variable"])
    assert tabla["coeficiente"].abs().is_monotonic_decreasing
    assert tabla.iloc[0]["variable"] == "poblacion"                 # la variable con señal
    np.testing.assert_allclose(tabla["odds_ratio"], np.exp(tabla["coeficiente"]))


def test_coeficientes_por_pliegue_y_eleccion_de_c(datos):
    division = dividir(datos, semilla=42)
    resumen = coeficientes_por_pliegue(crear_modelo(), datos, division)
    assert resumen.loc["poblacion", "media"] > 0 and resumen.loc["poblacion", "signo_estable"]
    tabla = elegir_c(datos, division, valores=[0.1, 1.0])
    assert list(tabla["C"]) == [0.1, 1.0]
    assert tabla["auc_pr_val_media"].between(0, 1).all()
