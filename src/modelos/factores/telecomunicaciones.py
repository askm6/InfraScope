"""Modelo de idoneidad de CPD del factor «Telecomunicaciones» (issue #115).

Regresión logística entrenada solo con las variables de este factor (partición 80/20 por
provincia). Ejecutar solo este modelo:
    python -m src.modelos.factores.telecomunicaciones
"""
from src.modelos.modelos_por_factor import ejecutar_factor

FACTOR = "telecomunicaciones"
NOMBRE = "Telecomunicaciones"
COLUMNAS = [
    "n_cpd_50km",
    "redes_max_50km",
]
AVISO = "posible fuga: n_cpd_50km y redes_max_50km salen de PeeringDB/OSM, como la etiqueta tiene_cpd; el resultado puede ser demasiado optimista"


def main():
    ejecutar_factor(FACTOR, COLUMNAS)


if __name__ == "__main__":
    main()
