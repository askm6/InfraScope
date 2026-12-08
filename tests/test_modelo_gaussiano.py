import numpy as np
import pandas as pd
import pytest

from src.modelos.modelo_gaussiano import crear_candidato


def test_candidato_ajusta_mediana_y_valida_esquema():
    entrenamiento = pd.DataFrame({
        "poblacion": [1.0, np.nan, 3.0, 5.0],
        "demanda": [2.0, 3.0, 7.0, 8.0],
    })
    candidato = crear_candidato().fit(entrenamiento, [0, 0, 1, 1])
    prueba = pd.DataFrame({"poblacion": [100.0], "demanda": [20.0]})
    probabilidades = candidato.predict_proba(prueba)

    assert candidato.named_steps["imputacion"].statistics_[0] == 3.0
    assert probabilidades.shape == (1, 2)
    assert probabilidades.sum() == pytest.approx(1.0)
    with pytest.raises(ValueError, match="demanda"):
        candidato.predict_proba(prueba.drop(columns="demanda"))
