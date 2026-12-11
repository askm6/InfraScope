"""Modelo de idoneidad de CPD del factor «Clima» (issue #115).

Regresión logística entrenada solo con las variables de este factor (partición 80/20 por
provincia). Ejecutar solo este modelo:
    python -m src.modelos.factores.clima
"""
from src.modelos.modelos_por_factor import ejecutar_factor

FACTOR = "clima"
NOMBRE = "Clima"
COLUMNAS = [
    "tm_media",
    "dias_calor_30",
]
AVISO = "dato real de pocos municipios; el resto es el del más cercano (estimado)"


def main():
    ejecutar_factor(FACTOR, COLUMNAS)


if __name__ == "__main__":
    main()
