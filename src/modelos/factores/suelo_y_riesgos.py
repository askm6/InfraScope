"""Modelo de idoneidad de CPD del factor «Suelo y riesgos» (issue #115).

Regresión logística entrenada solo con las variables de este factor (partición 80/20 por
provincia). Ejecutar solo este modelo:
    python -m src.modelos.factores.suelo_y_riesgos
"""
from src.modelos.modelos_por_factor import ejecutar_factor

FACTOR = "suelo_y_riesgos"
NOMBRE = "Suelo y riesgos"
COLUMNAS = [
    "indice_riesgo",
    "superficie_km2",
]
AVISO = "el índice de riesgo es estimado"


def main():
    ejecutar_factor(FACTOR, COLUMNAS)


if __name__ == "__main__":
    main()
