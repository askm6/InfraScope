"""Tests de la corrección del clima por altitud (src/clima_altitud.py)."""
import numpy as np
import pandas as pd
import pytest

from src import clima_altitud as ca
from src.modelos import mejor_sitio

hay_datos = all(r.exists() for r in (ca.RUTA_WIKIDATA, ca.RUTA_DEM, ca.RUTA_MENSUAL))


class CurvaLineal:
    """Curva de prueba: 2 días de calor por cada grado por encima de 20 (nunca negativa)."""

    def predict(self, valores):
        return np.maximum(0, 2 * (np.asarray(valores, dtype=float) - 20))


def test_el_gradiente_es_el_estandar_de_6_5_grados_por_km():
    assert ca.GRADIENTE_C_POR_M * 1000 == pytest.approx(-6.5)


def test_numero_de_aemet_con_dia_entre_parentesis():
    assert ca._numero(pd.Series(["35.8(28)", "21.4", "", "Ip"])).tolist()[:2] == [35.8, 21.4]


def test_cambio_de_dias_de_calor_baja_al_enfriar_y_no_baja_de_cero():
    mensual = pd.DataFrame({"mes": [7, 7, 8], "tm_max": [32.0, 34.0, 30.0], "nt_30": [0, 0, 0]})
    curvas = {7: CurvaLineal(), 8: CurvaLineal()}
    # julio (media 33 °C): de 26 a 14 días; agosto (30 °C): de 20 a 8 días
    assert ca.cambio_dias_de_calor(mensual, curvas, -6.0) == pytest.approx((14 - 26) + (8 - 20))
    assert ca.cambio_dias_de_calor(mensual, curvas, 0.0) == 0.0
    assert ca.cambio_dias_de_calor(mensual, curvas, -50.0) == pytest.approx(-(26 + 20))   # llega a 0 y no pasa de ahí


def test_sin_ajuste_la_nota_de_clima_no_cambia():
    notas = pd.DataFrame({"codigo_ine": ["44216"], "nota_clima": [28.0]})
    assert mejor_sitio.corregir_clima_por_altitud(notas, activo=False)["nota_clima"].tolist() == [28.0]


@pytest.mark.skipif(not hay_datos, reason="faltan los datos de altitud o AEMET en data/raw")
def test_con_datos_reales_un_municipio_alto_sale_mas_fresco_que_su_estacion():
    tabla = ca.tabla_clima().set_index("municipio")
    teruel = tabla.loc["Teruel"]
    assert teruel["altitud_m"] > 800 and teruel["ajustado_altitud"]
    valencia = tabla.loc["València"]
    assert not valencia["ajustado_altitud"]                              # con estación propia: valor medido
    assert teruel["tm_media"] < valencia["tm_media"] - 4                 # ≈ 6 °C menos por ~900 m de diferencia
    assert tabla["altitud_m"].notna().all()
    assert (tabla["dias_calor_30"] >= 0).all()
    nota = ca.nota_clima()
    assert nota.between(0, 100).all() and nota[teruel["codigo_ine"]] > 50
