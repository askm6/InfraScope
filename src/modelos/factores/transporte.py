"""Modelo de idoneidad de CPD del factor «Transporte» (issue #115).

Regresión logística entrenada solo con las variables de este factor (partición 80/20 por
provincia). Ejecutar solo este modelo:
    python -m src.modelos.factores.transporte
"""
from src.modelos.modelos_por_factor import ejecutar_factor

FACTOR = "transporte"
NOMBRE = "Transporte"
COLUMNAS = [
    "indice_accesibilidad_aerea",
]
AVISO = "una sola variable: el modelo será muy limitado"


def main():
    ejecutar_factor(FACTOR, COLUMNAS)


if __name__ == "__main__":
    main()
