import numpy as np
import pandas as pd
import pytest
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression

from src.validacion_modelos import (
    CLAVE, GRUPO, OBJETIVO, ClasificadorPorVariable, asignar_cpd_a_municipios,
    asignar_por_poligono, calcular_metricas, columnas_con_fuga, comprobar_clases,
    comprobar_sin_solapamiento, construir_objetivo, dividir, evaluar_modelo, leer_semilla,
    predictores, preparar_conjunto, punto_en_anillo, resumen_objetivo, resumir_resultados,
    separar_xy,
)

# Un cuadrado de 1 x 1 grado (lat, lon) con un hueco en el centro
CUADRADO = np.array([[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]], dtype=float)
HUECO = np.array([[0.4, 0.4], [0.4, 0.6], [0.6, 0.6], [0.6, 0.4], [0.4, 0.4]], dtype=float)


@pytest.fixture
def municipios():
    return pd.DataFrame({
        CLAVE: ["01001", "01002", "02001"],
        "municipio": ["Uno", "Elx/Elche", "Tres"],
        "latitud": [0.5, 2.5, 10.0],
        "longitud": [0.5, 0.5, 10.0],
    })


def conjunto_sintetico(provincias=20, por_provincia=25, positivos=3, semilla=0):
    """20 provincias de 25 municipios; 3 municipios con CPD en cada provincia."""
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
                OBJETIVO: objetivo,
            })
    return pd.DataFrame(filas)


# ---------------- Asignación y objetivo ----------------

def test_punto_en_poligono_con_hueco():
    lat = np.array([0.2, 0.5, 1.5])
    lon = np.array([0.2, 0.5, 0.5])
    dentro = punto_en_anillo(lat, lon, CUADRADO) & ~punto_en_anillo(lat, lon, HUECO)
    assert dentro.tolist() == [True, False, False]


def test_asignar_por_poligono():
    recintos = [("01001", [(CUADRADO, [HUECO])])]
    codigos = asignar_por_poligono([0.2, 0.5], [0.2, 0.5], recintos)
    assert codigos.tolist() == ["01001", None]


def test_asignacion_por_poligono_centroide_y_nombre(municipios):
    cpd = pd.DataFrame({
        "id_cpd": ["CPD001", "CPD002", "CPD003", "CPD004"],
        "ciudad": [None, None, "Elche", "Desconocida"],
        "latitud": [0.2, 2.4, np.nan, np.nan],
        "longitud": [0.2, 0.6, np.nan, np.nan],
    })
    recintos = [("01001", [(CUADRADO, [])])]
    res = asignar_cpd_a_municipios(cpd, municipios, recintos)
    assert res["metodo_asignacion"].tolist() == [
        "poligono_ign", "centroide_mas_cercano", "nombre_ciudad", "sin_asignar"]
    assert res[CLAVE].tolist()[:3] == ["01001", "01002", "01002"]
    assert pd.isna(res[CLAVE].iloc[3])


def test_varios_cpd_en_un_municipio_dan_una_etiqueta(municipios):
    asignados = pd.DataFrame({"id_cpd": ["CPD002", "CPD001", "CPD003"],
                              CLAVE: ["01001", "01001", None]})
    objetivo = construir_objetivo(asignados, municipios).set_index(CLAVE)
    assert objetivo.loc["01001", OBJETIVO] == 1
    assert objetivo.loc["01001", "n_cpd"] == 2
    assert objetivo.loc["01001", "ids_cpd"] == "CPD001; CPD002"
    assert objetivo[OBJETIVO].tolist() == [1, 0, 0]


def test_objetivo_rechaza_codigos_fuera_de_la_lista(municipios):
    asignados = pd.DataFrame({"id_cpd": ["CPD001"], CLAVE: ["99999"]})
    with pytest.raises(ValueError, match="lista maestra"):
        construir_objetivo(asignados, municipios)


# ---------------- Conjunto de datos y fuga ----------------

def test_columnas_con_fuga():
    columnas = ["poblacion", "dist_cpd_km", "n_cpd_50km", "nota", "dim_telecomunicaciones",
                "aporte_energia", "n_hiperescala_50km", "renovable_pct"]
    assert columnas_con_fuga(columnas) == [
        "dist_cpd_km", "n_cpd_50km", "nota", "dim_telecomunicaciones",
        "aporte_energia", "n_hiperescala_50km"]


def test_preparar_conjunto_quita_fuga_y_comprueba_codigos():
    indicadores = pd.DataFrame({CLAVE: ["01001", "02001"], GRUPO: ["01", "02"],
                                "poblacion": [10.0, 20.0], "dist_cpd_km": [1.0, 2.0]})
    objetivo = pd.DataFrame({CLAVE: ["01001", "02001"], OBJETIVO: [1, 0]})
    datos = preparar_conjunto(indicadores, objetivo)
    assert "dist_cpd_km" not in datos.columns
    assert predictores(datos) == ["poblacion"]

    with pytest.raises(ValueError, match="no coinciden"):
        preparar_conjunto(indicadores, objetivo.iloc[:1])
    with pytest.raises(ValueError, match="5 cifras"):
        preparar_conjunto(indicadores.assign(**{CLAVE: ["1001", "02001"]}), objetivo)
    with pytest.raises(ValueError, match="repetidos"):
        preparar_conjunto(indicadores, pd.concat([objetivo, objetivo]))


def test_separar_xy_rechaza_fuga_y_columnas_que_faltan():
    datos = conjunto_sintetico().assign(n_cpd_50km=1)
    with pytest.raises(ValueError, match="fuga"):
        separar_xy(datos, ["poblacion", "n_cpd_50km"])
    with pytest.raises(ValueError, match="Faltan"):
        separar_xy(datos, ["no_existe"])
    X, y, grupos = separar_xy(datos)
    assert list(X.columns) == ["poblacion", "renovable_pct"]
    assert len(X) == len(y) == len(grupos)


def test_resumen_objetivo():
    resumen = resumen_objetivo(conjunto_sintetico())
    assert resumen["municipios"] == 500
    assert resumen["con_cpd"] == 60
    assert resumen["provincias_con_cpd"] == 20
    assert resumen["prevalencia_pct"] == 12.0


# ---------------- División ----------------

def test_division_sin_solapamiento_y_reproducible():
    datos = conjunto_sintetico()
    division = dividir(datos, semilla=42)
    claves, grupos = datos[CLAVE].to_numpy(), datos[GRUPO].to_numpy()
    assert not set(claves[division.entrenamiento]) & set(claves[division.prueba])
    assert not set(grupos[division.entrenamiento]) & set(grupos[division.prueba])
    for ent, val in division.pliegues:
        assert not set(grupos[ent]) & set(grupos[val])
        assert set(val) <= set(division.entrenamiento)

    otra = dividir(datos, semilla=42)
    assert np.array_equal(division.prueba, otra.prueba)
    assert all(np.array_equal(a[1], b[1]) for a, b in zip(division.pliegues, otra.pliegues))


def test_comprobar_sin_solapamiento():
    with pytest.raises(ValueError, match="01001"):
        comprobar_sin_solapamiento(["01001", "01002"], ["01001"], "prueba")


def test_conjunto_de_una_sola_clase_da_error_claro():
    with pytest.raises(ValueError, match="solo contiene la clase 0"):
        comprobar_clases([0, 0, 0], "prueba")
    with pytest.raises(ValueError, match="mínimo 5"):
        comprobar_clases([0] * 10 + [1] * 2, "prueba")


def test_division_con_cpd_en_una_sola_provincia_da_error():
    datos = conjunto_sintetico()
    datos[OBJETIVO] = (datos[GRUPO] == "01").astype(int)
    with pytest.raises(ValueError, match="clase"):
        dividir(datos, semilla=42)


def test_semilla_del_config(tmp_path):
    ruta = tmp_path / "config.yaml"
    ruta.write_text("semilla: 7\n", encoding="utf-8")
    assert leer_semilla(ruta) == 7
    ruta.write_text("semilla: true\n", encoding="utf-8")
    with pytest.raises(ValueError, match="semilla"):
        leer_semilla(ruta)


# ---------------- Métricas y evaluación ----------------

def test_metricas_a_mano():
    y = [1, 0, 1, 0]
    p = [0.9, 0.8, 0.3, 0.1]
    m = calcular_metricas(y, p)
    assert m["predichos_con_cpd"] == 2
    assert m["precision"] == 0.5
    assert m["exhaustividad"] == 0.5
    assert m["precision_en_k"] == 0.5          # top-2: 0.9 (sí) y 0.8 (no)
    assert m["auc_roc"] == 0.75


def test_metricas_sin_positivos_predichos_avisa():
    with pytest.warns(UserWarning, match="ningún municipio"):
        m = calcular_metricas([1, 0, 0], [0.2, 0.1, 0.1])
    assert m["precision"] == 0 and m["f1"] == 0


def test_metricas_con_una_sola_clase_dan_error():
    with pytest.raises(ValueError, match="una sola clase"):
        calcular_metricas([0, 0], [0.1, 0.2])


def test_evaluar_modelo_misma_division_para_todos():
    datos = conjunto_sintetico()
    division = dividir(datos, semilla=42)
    modelos = {
        "proporcion": DummyClassifier(strategy="prior"),
        "poblacion": ClasificadorPorVariable("poblacion"),
        "logistica": LogisticRegression(max_iter=1000),
    }
    with pytest.warns(UserWarning):              # la base de proporción no predice positivos
        resultados = pd.concat([evaluar_modelo(m, datos, nombre=n, division=division)
                                for n, m in modelos.items()], ignore_index=True)
    assert len(resultados) == 3 * (len(division.pliegues) + 1)
    resumen = resumir_resultados(resultados)
    assert resumen.loc["proporcion", "auc_roc_prueba"] == 0.5
    assert resumen.loc["poblacion", "auc_pr_prueba"] > resumen.loc["proporcion", "auc_pr_prueba"]

    repetido = evaluar_modelo(LogisticRegression(max_iter=1000), datos, nombre="logistica",
                              division=division)
    pd.testing.assert_frame_equal(repetido, resultados[resultados["modelo"] == "logistica"]
                                  .reset_index(drop=True))
