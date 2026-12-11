"""Modelo de idoneidad de CPD del factor «Energía» (issue #115).

Regresión logística entrenada solo con las variables de este factor (partición 80/20 por
provincia). Ejecutar solo este modelo:
    python -m src.modelos.factores.energia
"""
from src.modelos.modelos_por_factor import ejecutar_factor

FACTOR = "energia"
NOMBRE = "Energía"
COLUMNAS = [
    "renovable_pct",
    "autoabastecimiento_pct",
    "demanda_mwh_estimada",
    "exportacion_neta_mwh_estimada",
    "precio_medio_eur_mwh",
]
AVISO = "dato por comunidad autónoma: municipios vecinos comparten valor"


def main():
    ejecutar_factor(FACTOR, COLUMNAS)


if __name__ == "__main__":
    main()
