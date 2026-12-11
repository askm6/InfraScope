"""Modelo de idoneidad de CPD del factor «Agua» (issue #115).

Regresión logística entrenada solo con las variables de este factor (partición 80/20 por
provincia). Ejecutar solo este modelo:
    python -m src.modelos.factores.agua
"""
from src.modelos.modelos_por_factor import ejecutar_factor

FACTOR = "agua"
NOMBRE = "Agua"
COLUMNAS = [
    "coste_unitario_eur_m3",
    "pct_perdidas_reales",
    "estres_hidrico_pct",
    "sequia_historica_pct",
]
AVISO = "dato por cuenca, no municipal: municipios vecinos comparten valor"


def main():
    ejecutar_factor(FACTOR, COLUMNAS)


if __name__ == "__main__":
    main()
